"""sub5 테스트가 함께 쓰는 fixture (실제 DB 읽기 전용, AI 서버 호출은 가짜로 대체).

- client: 실제 DB 에 연결된 TestClient. DATABASE_URL 이 없거나 연결할 수 없으면 DB 테스트를 건너뛴다.
- engine, session: ORM·repository 검증용. 세션은 읽기만 하며 끝나면 rollback 한다.
- prompts: 공통 ai_client.generate 를 가짜로 바꾸고, AI 서버가 받은 프롬프트를 목록에 남긴다.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.common import ai_client
from app.core.config import settings
from app.main import app

JSON_ANSWER = '{"summary": "요약", "risks": ["위험"], "actions": ["제안"]}'


@pytest.fixture(scope='module')
def engine():
    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 DB 테스트를 건너뜁니다.')
    url = settings.database_url.replace('postgresql://', 'postgresql+psycopg://', 1)
    eng = create_engine(url, pool_pre_ping=True)
    try:
        with eng.connect():
            pass
    except OperationalError:
        eng.dispose()
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s
        s.rollback()   # 읽기만 하지만, 혹시 바뀐 것이 있어도 남기지 않는다


@pytest.fixture(scope='module')
def client(engine):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def prompts(monkeypatch):
    sent = []

    async def fake_generate(prompt):
        sent.append(prompt)
        return JSON_ANSWER

    monkeypatch.setattr(ai_client, 'generate', fake_generate)
    return sent
