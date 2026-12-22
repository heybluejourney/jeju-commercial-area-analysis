"""인사이트 보관(캐시) 규칙: sub1·sub2 인사이트 자동 표시(2026-12-22 강사 피드백)."""

import asyncio

import pytest
from fastapi import HTTPException

from app.common import ai_client, insight


@pytest.fixture
def calls(monkeypatch):
    state = {'prompts': [], 'reply': '{"summary": "요약", "risks": [], "actions": []}', 'error': None}

    async def generate(prompt):
        state['prompts'].append(prompt)
        await asyncio.sleep(0.01)
        if state['error']:
            raise state['error']
        return state['reply']

    monkeypatch.setattr(ai_client, 'generate', generate)
    return state


def make(summary, refresh=False):
    return asyncio.run(insight.create_insight_cached('분석가', '주제', summary, {'지역': '제주'}, refresh=refresh))


def test_same_prompt_calls_ai_once(calls):
    assert make({'값': 1}) == make({'값': 1})
    assert len(calls['prompts']) == 1
    make({'값': 2})                       # 집계값이 다르면 프롬프트가 달라 새로 만든다
    assert len(calls['prompts']) == 2


def test_refresh_makes_new_and_replaces(calls):
    make({'값': 1})
    calls['reply'] = '{"summary": "새 요약", "risks": [], "actions": []}'
    assert make({'값': 1}, refresh=True)['summary'] == '새 요약'
    assert make({'값': 1})['summary'] == '새 요약'
    assert len(calls['prompts']) == 2


def test_unparsed_and_failure_are_not_kept(calls):
    calls['reply'] = '그냥 글자'
    assert make({'값': 1})['parsed'] is False
    calls['error'] = HTTPException(status_code=502, detail='AI 서버 호출 실패')
    with pytest.raises(HTTPException):
        make({'값': 1})
    calls['error'] = None
    calls['reply'] = '{"summary": "요약", "risks": [], "actions": []}'
    assert make({'값': 1})['parsed'] is True
    assert len(calls['prompts']) == 3


def test_concurrent_same_prompt_calls_ai_once(calls):
    async def both():
        return await asyncio.gather(*(insight.create_insight_cached('분석가', '주제', {'값': 1}) for _ in range(3)))
    results = asyncio.run(both())
    assert len(calls['prompts']) == 1
    assert all(result == results[0] for result in results)


def test_returned_result_is_a_copy(calls):
    make({'값': 1})['summary'] = '바꿈'
    assert make({'값': 1})['summary'] == '요약'


def test_expired_result_is_made_again(calls, monkeypatch):
    make({'값': 1})
    monkeypatch.setattr(insight, 'CACHE_TTL_SECONDS', -1)
    make({'값': 1})
    assert len(calls['prompts']) == 2
