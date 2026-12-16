"""sub3 AI 테스트가 함께 쓰는 가짜 AI 서버와 실제 DB 세션.

- fake_ai: 공통 ai_client.generate 를 가짜로 바꾼다. 실제 AI 서버는 부르지 않고, 받은 프롬프트를 state['prompts'] 에 남긴다.
- real_db: 프롬프트 길이를 실제 값으로 재는 테스트용. DATABASE_URL 이 없거나 연결할 수 없으면 건너뛴다.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.common import ai_client


@pytest.fixture
def fake_ai(monkeypatch):
    state = {'reply': '답변입니다.', 'prompts': []}

    async def fake_generate(prompt):
        state['prompts'].append(prompt)
        return state['reply']

    monkeypatch.setattr(ai_client, 'generate', fake_generate)
    return state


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
