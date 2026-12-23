"""read_then_release: AI 를 기다리기 전에 DB 집계를 스레드에서 돌리고 세션 연결을 돌려준다(2026-12-23 코드 피드백 ③)."""

import asyncio
import threading

import pytest

from app.core.database import read_then_release


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def test_runs_query_in_other_thread_and_closes_session():
    session = FakeSession()
    seen = {}

    def query(sess, a, b=0):
        seen['thread'] = threading.get_ident()
        seen['closed_while_query'] = sess.closed
        return a + b

    async def run():
        seen['loop_thread'] = threading.get_ident()
        return await read_then_release(session, query, 1, b=2)

    assert asyncio.run(run()) == 3
    assert seen['thread'] != seen['loop_thread']   # 이벤트 루프(다른 요청)를 막지 않는다
    assert seen['closed_while_query'] is False      # 집계하는 동안은 열려 있고
    assert session.closed is True                   # 끝나면 연결을 돌려준다


def test_closes_session_even_when_query_fails():
    session = FakeSession()

    def query(sess):
        raise LookupError('없음')

    with pytest.raises(LookupError):
        asyncio.run(read_then_release(session, query))
    assert session.closed is True


def test_accepts_fake_none_session():
    assert asyncio.run(read_then_release(None, lambda sess: 'ok')) == 'ok'


def test_session_is_closed_before_ai_call(monkeypatch):
    """서비스 흐름: 집계 → 세션 닫기 → AI 호출. AI 가 불릴 때 이미 연결을 돌려준 상태여야 한다."""
    session = FakeSession()
    closed_at_ai = []

    async def fake_ai():
        closed_at_ai.append(session.closed)
        return '답'

    async def service():
        data = await read_then_release(session, lambda sess: {'값': 1})
        return data, await fake_ai()

    assert asyncio.run(service()) == ({'값': 1}, '답')
    assert closed_at_ai == [True]
