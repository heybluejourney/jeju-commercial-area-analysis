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


def test_concurrent_requests_share_failure(calls):
    """첫 호출이 실패하면 기다리던 요청도 같은 502 를 받고 AI 를 다시 부르지 않는다(코드 피드백 ④)."""
    calls['error'] = HTTPException(status_code=502, detail='AI 서버 호출 실패')

    async def both():
        return await asyncio.gather(*(insight.create_insight_cached('분석가', '주제', {'값': 1}) for _ in range(3)),
                                    return_exceptions=True)
    results = asyncio.run(both())
    assert all(isinstance(r, HTTPException) and r.status_code == 502 for r in results)
    assert len(calls['prompts']) == 1


def test_no_overlap_after_failure(calls):
    """실패 직후 온 새 요청들은 AI 를 한 번만, 겹치지 않게 부른다(코드 피드백 ④)."""
    state = {'active': 0, 'max_active': 0}

    async def generate(prompt):
        calls['prompts'].append(prompt)
        state['active'] += 1
        state['max_active'] = max(state['max_active'], state['active'])
        await asyncio.sleep(0.02)
        state['active'] -= 1
        if len(calls['prompts']) == 1:
            raise HTTPException(status_code=502, detail='AI 서버 호출 실패')
        return '{"summary": "요약", "risks": [], "actions": []}'
    ai_client.generate = generate   # calls 픽스처의 monkeypatch 가 끝나면 원래대로 돌린다

    async def call():
        try:
            return await insight.create_insight_cached('분석가', '주제', {'값': 1})
        except HTTPException as error:
            return error.status_code

    async def scenario():
        first = [asyncio.create_task(call()) for _ in range(2)]   # 하나가 부르고 하나는 기다림
        await asyncio.sleep(0.03)                                  # 첫 호출 실패 직후
        later = [asyncio.create_task(call()) for _ in range(2)]   # 새 요청 2개
        return await asyncio.gather(*first), await asyncio.gather(*later)

    first, later = asyncio.run(scenario())
    assert first == [502, 502]
    assert all(r['parsed'] is True for r in later)
    assert len(calls['prompts']) == 2
    assert state['max_active'] == 1


def test_refresh_joins_call_in_progress(calls):
    """「다시 만들기」를 연달아 눌러도 진행 중인 호출에 합류해 AI 를 한 번만 부른다."""
    async def both():
        return await asyncio.gather(*(insight.create_insight_cached('분석가', '주제', {'값': 1}, refresh=True)
                                      for _ in range(2)))
    asyncio.run(both())
    assert len(calls['prompts']) == 1


def test_returned_result_is_a_copy(calls):
    make({'값': 1})['summary'] = '바꿈'
    assert make({'값': 1})['summary'] == '요약'


def test_expired_result_is_made_again(calls, monkeypatch):
    make({'값': 1})
    monkeypatch.setattr(insight, 'CACHE_TTL_SECONDS', -1)
    make({'값': 1})
    assert len(calls['prompts']) == 2
