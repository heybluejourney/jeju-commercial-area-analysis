"""sub4 AI 테스트(insight·chat)가 함께 쓰는 가짜 DB·가짜 AI 서버·실제 DB 세션.

- fake_db: repository 조회 함수를 가짜 합계 행으로 바꾸고, 받은 월 목록·방문객 유형을 기록한다.
- fake_ai: 공통 ai_client.generate 를 가짜로 바꾼다. 실제 AI 서버는 부르지 않는다.
  state['reply'] 를 돌려주거나 state['error'] 를 던지고, 받은 프롬프트를 state['prompts'] 에 남긴다.
- client: get_session 을 가짜(None)로 바꾼 TestClient. with 를 쓰지 않아 lifespan(DB 풀 열기)이 돌지 않는다.
- real_db: 프롬프트 길이를 실제 값으로 재는 테스트용. DATABASE_URL 이 없거나 연결할 수 없으면 건너뛴다.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.common import ai_client
from app.core.database import get_session
from app.main import app
from app.services import sub4 as service
from sub4_ai_fakes import (
    AGE_TIME_ROWS, AI_JSON, QUERY_NAMES, TIME_ROWS, TREND_ROWS, USER_AGE_ROWS, USER_TIME_ROWS, USER_TYPE_ROWS,
)


@pytest.fixture
def fake_db(monkeypatch):
    called = {}

    def fake(name, rows):
        def inner(session, months=None, exclude_user_types=None, include_user_types=None):
            called[name] = {'months': months, 'include': include_user_types}
            return rows
        return inner

    for name, rows in zip(QUERY_NAMES, (TIME_ROWS, USER_AGE_ROWS, TREND_ROWS, USER_TIME_ROWS, AGE_TIME_ROWS)):
        monkeypatch.setattr(service.repository, name, fake(name, rows))
    monkeypatch.setattr(service.repository, 'sum_by_user_type',
                        lambda session, months=None, exclude_user_types=None: USER_TYPE_ROWS)
    return called


@pytest.fixture
def empty_db(monkeypatch):
    """어떤 조건에도 행이 없는 DB (없는 연도)."""
    for name in QUERY_NAMES:
        monkeypatch.setattr(service.repository, name,
                            lambda session, months=None, exclude_user_types=None, include_user_types=None: [])


@pytest.fixture
def fake_ai(monkeypatch):
    state = {'reply': AI_JSON, 'error': None, 'prompts': []}

    async def fake_generate(prompt):
        state['prompts'].append(prompt)
        if state['error']:
            raise state['error']
        return state['reply']

    monkeypatch.setattr(ai_client, 'generate', fake_generate)
    return state


@pytest.fixture
def client():
    app.dependency_overrides[get_session] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture(scope='module')
def real_db():
    from app.core import database
    from app.core.config import settings

    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 DB 테스트를 건너뜁니다.')
    database.open_pool()
    session = database.SessionLocal()
    try:
        session.execute(text('SELECT 1'))
    except OperationalError:
        session.close()
        database.close_pool()
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')
    yield session
    session.rollback()
    session.close()
    database.close_pool()
