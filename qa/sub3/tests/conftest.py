"""sub3 QA 테스트 공통 설정 (qa_kit/공통_프롬프트.md 5단계).

- 공용 PostgreSQL 대신 메모리 SQLite(fakedb.py)를 쓴다. 앱 코드와 repository ORM 쿼리는 그대로다.
- 실제 AI 서버는 부르지 않는다. 가짜 AI(ai)와, AI 서버 HTTP 응답을 흉내 내는 가짜(ai_http)를 쓴다.
  둘 다 쓰지 않은 테스트가 AI 서버로 나가려 하면 막는다(guard).
실행 (저장소 루트): python qa/run.py sub3 test
"""

import json as json_module
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[3]   # 저장소 루트 (qa/sub3/tests 의 세 단계 위)
sys.path.insert(0, str(ROOT))                 # qa_kit
sys.path.insert(0, str(ROOT / 'backend'))

import fakedb  # noqa: E402
from qa_kit import record  # noqa: E402

from app import main as app_main  # noqa: E402
from app.common import ai_client  # noqa: E402
from app.core import database  # noqa: E402

ANSWER = '{"summary": "요약", "risks": ["위험"], "actions": ["제안"]}'
_current = {'engine': None}
record.snapshot = lambda: fakedb.snapshot_of(_current['engine']) if _current['engine'] is not None else ''


@pytest.fixture(autouse=True)
def guard_real_ai(monkeypatch):
    """실제 AI 서버로 나가는 요청을 막는다. 가짜(ai, ai_http)를 쓰는 테스트는 이것을 덮어쓴다."""
    class Blocked:
        def __init__(self, *args, **kwargs):
            raise RuntimeError('테스트에서 실제 AI 서버를 부르려 했습니다')

    monkeypatch.setattr(ai_client.httpx, 'AsyncClient', Blocked)
    monkeypatch.setattr(ai_client, 'settings', SimpleNamespace(ai_team_token='test-token', ai_server_url='http://ai.test', ai_timeout_seconds=30))


def _client_for(engine, monkeypatch):
    def fake_session():
        with Session(engine) as session:
            yield session
            session.commit()

    _current['engine'] = engine
    monkeypatch.setattr(app_main, 'open_pool', lambda: None)    # 공용 DB 연결을 시도하지 않는다
    monkeypatch.setattr(app_main, 'close_pool', lambda: None)
    app_main.app.dependency_overrides[database.get_session] = fake_session
    return TestClient(app_main.app, raise_server_exceptions=False)


@pytest.fixture(scope='session')
def engine():
    return fakedb.build()


@pytest.fixture
def client(engine, monkeypatch):
    try:
        with _client_for(engine, monkeypatch) as c:
            yield record.Client(c)
    finally:
        app_main.app.dependency_overrides.clear()
        _current['engine'] = None


@pytest.fixture
def client_with(monkeypatch):
    """표본을 바꾼 새 가짜 DB 로 요청하는 클라이언트를 만든다. 사용: c = client_with(stores={...}) 또는 client_with(snapshot=False)"""
    made = []

    def make(**kwargs):
        c = _client_for(fakedb.build(**kwargs), monkeypatch)
        c.__enter__()
        made.append(c)
        return record.Client(c)

    try:
        yield make
    finally:
        for c in made:
            c.__exit__(None, None, None)
        app_main.app.dependency_overrides.clear()
        _current['engine'] = None


class FakeAI:
    """ai_client.generate 를 가짜로 바꾼다. 받은 프롬프트를 prompts 에 남기고 reply 를 돌려준다. error 가 있으면 그것을 낸다."""

    def __init__(self):
        self.reply = ANSWER
        self.prompts = []
        self.error = None


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAI()

    async def generate(prompt):
        fake.prompts.append(prompt)
        if fake.error:
            raise fake.error
        return fake.reply

    monkeypatch.setattr(ai_client, 'generate', generate)
    return fake


class FakeHttp:
    """AI 서버가 HTTP 로 돌려줄 응답을 흉내 낸다. behavior 가 예외면 그 예외를, 아니면 (코드, 본문)을 돌려준다."""

    def __init__(self):
        self.behavior = (200, {'result': ANSWER})
        self.calls = 0
        self.sent = []


@pytest.fixture
def ai_http(monkeypatch):
    fake = FakeHttp()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, headers=None, json=None):
            fake.calls += 1
            fake.sent.append(dict(url=url, headers=headers, json=json))
            # httpx 와 같은 방식으로 본문을 만든다(깨진 유니코드는 여기서 오류)
            json_module.dumps(json, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
            if isinstance(fake.behavior, Exception):
                raise fake.behavior
            code, body = fake.behavior
            if isinstance(body, str):
                return httpx.Response(code, content=body.encode('utf8'), request=httpx.Request('POST', url))
            return httpx.Response(code, json=body, request=httpx.Request('POST', url))

    monkeypatch.setattr(ai_client.httpx, 'AsyncClient', FakeClient)
    return fake


# ───────── 공통 입력 검증 테스트(qa/common/input_cases.py, docs/SPEC_common.md)가 쓰는 주제 정보 ─────────

@pytest.fixture
def chat_url():
    return '/api/sub3/chat'


@pytest.fixture
def chat_body():
    return {}   # 조건 칸을 빼면 기본값(일반 상권형·전체)


@pytest.fixture
def summary_url():
    return '/api/sub3/summary'


@pytest.fixture
def condition_names():
    return ['region', 'industry', 'dong']


@pytest.fixture(autouse=True)
def _clear_insight_cache():
    """인사이트 저장을 테스트용 메모리 저장소로 바꾸고 테스트마다 비운다.

    2026-12-23 인사이트 DB 저장(common_insight): 테스트의 가짜 AI 결과가 공용 DB 에 저장되지 않게 한다.
    """
    from app.common import insight
    previous = insight.use_store(insight.MemoryInsightStore())
    insight.clear_insight_cache()
    yield
    insight.clear_insight_cache()
    insight.use_store(previous)
