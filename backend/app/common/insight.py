"""주제별 서비스에서 한 줄로 인사이트를 만드는 도우미.

사용 예 (app/services/sub3.py):
    from app.common.insight import create_insight_stored

    async def get_insight(session, cond):
        summary = await read_then_release(session, calc_summary, cond)
        return await create_insight_stored('sub3', ROLE, TOPIC, _ai_summary(summary), _conditions(summary), FOCUS)

인사이트 하루 1회 생성·DB 저장 (2026-12-23 결정, 00_공통설계서.md 3.6)
- 조건 하나에 결과 한 행을 공통 테이블 common_insight 에 둔다. 키는 (주제, 조건 키), 조건 키는 프롬프트의 [조회 조건]
  (주제 서비스가 기본값을 채워 만든 dict)을 키 이름순 JSON 문자열로 만든 값이다.
- 저장된 행의 prompt_hash(프롬프트 SHA-256)가 지금 프롬프트와 같을 때만 그 결과를 돌려준다(AI 미호출).
  데이터를 다시 적재하거나 프롬프트 문구를 고치면 해시가 달라져 AI 로 새로 만들고 덮어쓴다.
- 대표 조건은 하루 1회 배치(backend/jobs/generate_insights.py, source='batch')가 미리 만들고,
  나머지 조건은 화면의 첫 요청이 만들어 저장한다(source='on_demand').
- 수치 검증(verify_insight)을 마치고 JSON 으로 읽은 결과(parsed=true)만 저장한다. 실패(502)·해석 실패는 저장하지 않는다.
- 같은 프롬프트의 AI 호출이 진행 중이면 새로 부르지 않고 그 호출 하나의 결과(실패 포함)를 함께 받는다
  (2026-12-23 코드 피드백 ④).
- DB 를 읽거나 쓰지 못해도(DATABASE_URL 미설정, 테이블 미적용 등) 인사이트는 지금처럼 AI 로 만들어 돌려주고 로그만 남긴다.
- 테스트는 MemoryInsightStore 로 바꿔(use_store) 공용 DB 에 가짜 AI 결과가 저장되지 않게 한다(tests/conftest.py).
"""

import asyncio
import contextlib
import hashlib
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text

from app.common import ai_client
from app.common.prompt import build_prompt, parse_ai_result
from app.common.verify import verify_insight
from app.core import database

logger = logging.getLogger(__name__)

RESULT_KEYS = ('summary', 'risks', 'actions', 'parsed', 'removed_count')


async def create_insight(role: str, topic: str, summary: dict, conditions: dict | None = None, focus: list[str] | None = None) -> dict:
    prompt = build_prompt(role, topic, summary, conditions, focus)
    raw = await ai_client.generate(prompt)
    # 숫자가 집계값과 다른 문장·항목은 빼고 돌려준다(common/verify.py). summary 가 모두 빠지면 502
    return verify_insight(parse_ai_result(raw), summary, conditions)


def condition_key(conditions: dict | None) -> str:
    """조회 조건 dict 를 키 이름순 JSON 문자열로 만든다. 같은 조건이면 늘 같은 글자다."""
    return json.dumps(conditions or {}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode('utf-8')).hexdigest()


# ---------------------------------------------------------------- 저장소
class DbInsightStore:
    """공용 DB 의 common_insight 테이블. 요청 세션과 따로 짧은 세션을 열고 닫는다(AI 를 기다리는 동안 연결을 잡지 않음)."""

    def load(self, topic: str, key: str) -> dict | None:
        if database.SessionLocal is None:
            return None
        with database.SessionLocal() as session:
            row = session.execute(
                text('SELECT prompt_hash, result, generated_at FROM common_insight '
                     'WHERE topic = :topic AND condition_key = :key'),
                {'topic': topic, 'key': key},
            ).mappings().first()
        return dict(row) if row else None

    def save(self, topic: str, key: str, hash_: str, result: dict, source: str, generated_at: datetime) -> None:
        if database.SessionLocal is None:
            return
        with database.SessionLocal() as session:
            session.execute(
                text('INSERT INTO common_insight (topic, condition_key, prompt_hash, result, removed_count, source, generated_at) '
                     'VALUES (:topic, :key, :hash, CAST(:result AS jsonb), :removed, :source, :generated_at) '
                     'ON CONFLICT (topic, condition_key) DO UPDATE SET prompt_hash = EXCLUDED.prompt_hash, '
                     'result = EXCLUDED.result, removed_count = EXCLUDED.removed_count, '
                     'source = EXCLUDED.source, generated_at = EXCLUDED.generated_at'),
                {'topic': topic, 'key': key, 'hash': hash_, 'result': json.dumps(result, ensure_ascii=False),
                 'removed': result.get('removed_count', 0), 'source': source, 'generated_at': generated_at},
            )
            session.commit()

    def purge_on_demand(self, older_than: datetime) -> int:
        """첫 요청 때 만든 행 중 older_than 보다 오래된 것을 지운다(배치가 부름). 지운 행 수를 돌려준다."""
        if database.SessionLocal is None:
            return 0
        with database.SessionLocal() as session:
            deleted = session.execute(
                text("DELETE FROM common_insight WHERE source = 'on_demand' AND generated_at < :older_than"),
                {'older_than': older_than},
            ).rowcount
            session.commit()
        return deleted


class MemoryInsightStore:
    """테스트용 저장소. DB 대신 dict 에 둔다."""

    def __init__(self):
        self.rows: dict[tuple[str, str], dict] = {}

    def load(self, topic, key):
        row = self.rows.get((topic, key))
        return None if row is None else {**row, 'result': dict(row['result'])}

    def save(self, topic, key, hash_, result, source, generated_at):
        self.rows[(topic, key)] = {'prompt_hash': hash_, 'result': dict(result), 'source': source, 'generated_at': generated_at}

    def purge_on_demand(self, older_than):
        old = [k for k, row in self.rows.items() if row['source'] == 'on_demand' and row['generated_at'] < older_than]
        for k in old:
            del self.rows[k]
        return len(old)

    def clear(self):
        self.rows.clear()


_store = DbInsightStore()
_inflight: dict[str, asyncio.Task] = {}
# 배치 실행 중인지: (force,) 또는 None. 배치는 주제 서비스의 get_insight 를 그대로 불러 화면과 같은 프롬프트를 만든다.
_batch: ContextVar[tuple[bool] | None] = ContextVar('insight_batch', default=None)


@contextlib.contextmanager
def batch_mode(force: bool = False):
    """이 안에서 부른 create_insight_stored 는 source='batch' 로 저장하고, force=True 면 저장값이 같아도 새로 만든다."""
    token = _batch.set((force,))
    try:
        yield
    finally:
        _batch.reset(token)


def use_store(store):
    """저장소를 바꾸고 이전 저장소를 돌려준다(테스트용)."""
    global _store
    previous, _store = _store, store
    return previous


def get_store():
    return _store


def clear_insight_cache() -> None:
    """진행 중 호출 목록과 테스트용 메모리 저장소를 비운다(테스트용). DB 저장소는 지우지 않는다."""
    _inflight.clear()
    if isinstance(_store, MemoryInsightStore):
        _store.clear()


def _with_time(result: dict, generated_at: datetime) -> dict:
    return {**result, 'generated_at': generated_at}


async def _load(topic: str, key: str) -> dict | None:
    try:
        return await run_in_threadpool(_store.load, topic, key)
    except Exception:   # 테이블 미적용·DB 장애여도 인사이트는 AI 로 만든다
        logger.warning('저장된 인사이트를 읽지 못했습니다(%s %s). AI 로 만듭니다.', topic, key, exc_info=True)
        return None


async def _generate_and_save(topic: str, key: str, hash_: str, source: str,
                             role: str, topic_name: str, summary: dict, conditions: dict | None, focus: list[str] | None) -> dict:
    result = await create_insight(role, topic_name, summary, conditions, focus)
    generated_at = datetime.now(timezone.utc)
    if result.get('parsed'):
        stored = {k: result[k] for k in RESULT_KEYS if k in result}
        try:
            await run_in_threadpool(_store.save, topic, key, hash_, stored, source, generated_at)
        except Exception:
            logger.warning('인사이트를 저장하지 못했습니다(%s %s). 결과는 그대로 돌려줍니다.', topic, key, exc_info=True)
    return _with_time(result, generated_at)


async def create_insight_stored(subject: str, role: str, topic: str, summary: dict, conditions: dict | None = None,
                                focus: list[str] | None = None) -> dict:
    """저장된 결과가 지금 프롬프트와 같으면 그대로, 아니면 AI 로 만들어 저장한 뒤 돌려준다.

    subject: 주제 코드(sub1~sub4), topic: 프롬프트에 들어가는 주제 설명.
    돌려주는 dict 에는 만든 시각 generated_at(datetime, UTC)이 들어 있다.
    batch_mode() 안이면 source='batch' 로 저장하고, batch_mode(force=True) 면 저장값을 쓰지 않고 새로 만든다
    (배치 --force 전용. 화면에는 「다시 만들기」가 없다, 2026-12-23 결정 D3).
    """
    batch = _batch.get()
    source, force = ('batch', batch[0]) if batch else ('on_demand', False)
    prompt = build_prompt(role, topic, summary, conditions, focus)
    key, hash_ = condition_key(conditions), prompt_hash(prompt)
    if not force:
        row = await _load(subject, key)
        if row is not None and row['prompt_hash'] == hash_:
            return _with_time(dict(row['result']), row['generated_at'])
    inflight_key = f'{subject}\n{prompt}'
    task = _inflight.get(inflight_key)
    if task is None:
        task = asyncio.create_task(
            _generate_and_save(subject, key, hash_, source, role, topic, summary, conditions, focus))
        _inflight[inflight_key] = task

        def _done(done, inflight_key=inflight_key):
            if _inflight.get(inflight_key) is done:
                del _inflight[inflight_key]
            if not done.cancelled():
                done.exception()   # 미확인 예외 경고를 막는다(예외는 await 한 쪽이 받는다)

        task.add_done_callback(_done)
    # shield: 한 요청이 취소돼도 같은 작업을 기다리는 다른 요청의 AI 호출은 취소하지 않는다
    return dict(await asyncio.shield(task))


def purge_on_demand(days: int = 7) -> int:
    """첫 요청 때 만든 지 days 일이 지난 행을 지운다(배치가 부름)."""
    return _store.purge_on_demand(datetime.now(timezone.utc) - timedelta(days=days))
