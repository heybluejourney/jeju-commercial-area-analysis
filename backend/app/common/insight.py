"""주제별 서비스에서 한 줄로 인사이트를 만드는 도우미.

사용 예 (app/services/sub1.py):
    from app.common.insight import create_insight

    async def get_insight(conn, ym_from, ym_to):
        summary = calc_summary(conn, ym_from, ym_to)
        return await create_insight(
            role='제주 관광 소비 데이터 분석가',
            topic='지역별 방문객 유형별 소비 동향',
            summary=summary,
            conditions={'기간': f'{ym_from}~{ym_to}'},
        )
"""

import asyncio
import time
from collections import OrderedDict

from app.common import ai_client
from app.common.prompt import build_prompt, parse_ai_result
from app.common.verify import verify_insight


async def create_insight(role: str, topic: str, summary: dict, conditions: dict | None = None, focus: list[str] | None = None) -> dict:
    prompt = build_prompt(role, topic, summary, conditions, focus)
    raw = await ai_client.generate(prompt)
    # 숫자가 집계값과 다른 문장·항목은 빼고 돌려준다(common/verify.py). summary 가 모두 빠지면 502
    return verify_insight(parse_ai_result(raw), summary, conditions)


# ---------------------------------------------------------------- 인사이트 자동 표시용 보관(캐시)
# 2026-12-22 강사 피드백: 버튼을 누르지 않아도 인사이트가 바로 보이게 한다(sub1·sub2 적용).
# 화면을 열거나 조건을 바꿀 때마다 AI 를 부르면 팀 호출 한도(1분 10회)를 넘기 쉬워,
# 같은 프롬프트(= 같은 조건·같은 집계값)의 결과를 서버 메모리에 잠시 보관해 다시 쓴다.
# - 키는 프롬프트 글자 그대로다. 데이터를 다시 적재해 값이 바뀌면 프롬프트가 달라져 새로 만든다.
# - JSON 으로 해석된 결과(parsed=true)만 보관한다. 실패(502)나 해석 실패는 보관하지 않아 다음에 다시 시도한다.
# - 같은 프롬프트 요청이 동시에 오면 AI 호출(작업) 하나를 함께 기다린다. 성공이든 실패든 같은 결과를 받는다
#   (2026-12-23 코드 피드백 ④: 전에는 첫 호출이 실패하면 기다리던 요청과 새 요청이 AI 를 따로 불러 호출이 겹쳤다).
#   실패를 함께 받으므로 AI 장애 중에 다시 불러 호출 한도를 쓰지 않는다. 다시 시도는 사용자가 한다.
# - 서버를 다시 켜면 비워진다(DB 에 저장하지 않는다).
# - 수치 검증(verify_insight)을 마친 결과를 보관한다. 검증에서 전체를 숨긴 경우(502)는 보관하지 않는다.
CACHE_TTL_SECONDS = 30 * 60
CACHE_MAX_ITEMS = 200
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_inflight: dict[str, asyncio.Task] = {}


def clear_insight_cache() -> None:
    """보관한 인사이트를 모두 지운다(테스트용)."""
    _cache.clear()
    _inflight.clear()


def _cached(prompt: str) -> dict | None:
    item = _cache.get(prompt)
    if item is None:
        return None
    saved_at, result = item
    if time.monotonic() - saved_at > CACHE_TTL_SECONDS:
        _cache.pop(prompt, None)
        return None
    _cache.move_to_end(prompt)
    return dict(result)


def _save(prompt: str, result: dict) -> None:
    _cache[prompt] = (time.monotonic(), dict(result))
    _cache.move_to_end(prompt)
    while len(_cache) > CACHE_MAX_ITEMS:
        _cache.popitem(last=False)


def _finish(prompt: str, task: asyncio.Task) -> None:
    """AI 호출 작업이 끝나면 진행 중 목록에서 빼고, JSON 으로 읽은 결과만 보관한다."""
    if _inflight.get(prompt) is task:
        del _inflight[prompt]
    if task.cancelled() or task.exception() is not None:   # 실패는 보관하지 않는다(exception() 호출로 미확인 경고도 막음)
        return
    if task.result().get('parsed'):
        _save(prompt, task.result())


async def create_insight_cached(role: str, topic: str, summary: dict, conditions: dict | None = None,
                                focus: list[str] | None = None, refresh: bool = False) -> dict:
    """create_insight 와 같지만, 같은 프롬프트의 결과가 보관돼 있으면 AI 를 부르지 않고 돌려준다.

    refresh=True 면 보관한 결과를 쓰지 않고 새로 만든다(화면의 「다시 만들기」).
    같은 프롬프트의 AI 호출이 진행 중이면 새로 부르지 않고 그 결과(실패 포함)를 함께 받는다.
    진행 중인 호출은 곧 새 결과이므로 refresh=True 여도 함께 기다린다.
    """
    prompt = build_prompt(role, topic, summary, conditions, focus)
    if not refresh and (hit := _cached(prompt)) is not None:
        return hit
    task = _inflight.get(prompt)
    if task is None:
        task = asyncio.create_task(create_insight(role, topic, summary, conditions, focus))
        _inflight[prompt] = task
        task.add_done_callback(lambda done: _finish(prompt, done))
    # shield: 한 요청이 취소돼도 같은 작업을 기다리는 다른 요청의 AI 호출은 취소하지 않는다
    return dict(await asyncio.shield(task))
