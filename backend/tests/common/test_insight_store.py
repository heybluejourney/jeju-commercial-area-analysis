"""인사이트 저장 규칙: 하루 1회 생성·DB 저장(2026-12-23 결정, 00_공통설계서.md 3.6).

conftest.py 가 저장소를 MemoryInsightStore 로 바꿔 두므로 공용 DB 에는 쓰지 않는다.
"""

import asyncio
from datetime import datetime, timedelta, timezone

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


def make(summary, conditions=None, subject='sub1'):
    return asyncio.run(insight.create_insight_stored(subject, '분석가', '주제', summary, conditions or {'지역': '제주'}))


def rows():
    return insight.get_store().rows


def test_same_prompt_calls_ai_once_and_saves(calls):
    first = make({'값': 1})
    assert make({'값': 1}) == first
    assert len(calls['prompts']) == 1
    row = rows()[('sub1', '{"지역":"제주"}')]
    assert row['source'] == 'on_demand'
    assert row['result']['summary'] == '요약'
    assert row['prompt_hash'] == insight.prompt_hash(calls['prompts'][0])
    assert isinstance(first['generated_at'], datetime)


def test_data_change_makes_new_and_replaces_row(calls):
    """같은 조건이어도 집계값(데이터)이 바뀌면 프롬프트 해시가 달라 새로 만들고 행을 덮어쓴다."""
    make({'값': 1})
    calls['reply'] = '{"summary": "새 요약", "risks": [], "actions": []}'
    assert make({'값': 2})['summary'] == '새 요약'
    assert len(calls['prompts']) == 2
    assert len(rows()) == 1
    assert make({'값': 2})['summary'] == '새 요약'
    assert len(calls['prompts']) == 2


def test_conditions_and_topics_are_separate_keys(calls):
    make({'값': 1}, {'지역': '제주'})
    make({'값': 1}, {'지역': '서귀포'})
    make({'값': 1}, {'지역': '제주'}, subject='sub3')
    assert len(calls['prompts']) == 3
    assert len(rows()) == 3


def test_condition_key_is_sorted_json():
    assert insight.condition_key({'b': '나', 'a': '가'}) == insight.condition_key({'a': '가', 'b': '나'}) == '{"a":"가","b":"나"}'
    assert insight.condition_key(None) == '{}'


def test_unparsed_and_failure_are_not_saved(calls):
    calls['reply'] = '그냥 글자'
    assert make({'값': 1})['parsed'] is False
    calls['error'] = HTTPException(status_code=502, detail='AI 서버 호출 실패')
    with pytest.raises(HTTPException):
        make({'값': 1})
    assert rows() == {}
    calls['error'] = None
    calls['reply'] = '{"summary": "요약", "risks": [], "actions": []}'
    assert make({'값': 1})['parsed'] is True
    assert len(calls['prompts']) == 3


def test_saved_result_is_returned_without_ai(calls):
    """배치나 다른 서버가 저장한 결과도 프롬프트 해시가 같으면 그대로 돌려준다(서버끼리 공유)."""
    make({'값': 1})
    store = insight.get_store()
    saved_at = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
    prompt = calls['prompts'][0]
    store.save('sub1', '{"지역":"제주"}', insight.prompt_hash(prompt),
               {'summary': '저장된 요약', 'risks': [], 'actions': [], 'parsed': True, 'removed_count': 0}, 'batch', saved_at)
    before = len(calls['prompts'])
    out = make({'값': 1})
    assert out['summary'] == '저장된 요약' and out['generated_at'] == saved_at
    assert len(calls['prompts']) == before


def test_batch_mode_saves_as_batch_and_force_remakes(calls):
    async def run(force):
        with insight.batch_mode(force=force):
            return await insight.create_insight_stored('sub4', '분석가', '주제', {'값': 1}, {'기간': '전체 기간'})
    asyncio.run(run(False))
    asyncio.run(run(False))                  # 같은 데이터면 건너뜀
    assert len(calls['prompts']) == 1
    assert rows()[('sub4', '{"기간":"전체 기간"}')]['source'] == 'batch'
    asyncio.run(run(True))                   # --force
    assert len(calls['prompts']) == 2


def test_store_error_still_returns_insight(calls, monkeypatch):
    """DB 를 읽거나 쓰지 못해도(테이블 미적용 등) 인사이트는 AI 로 만들어 돌려준다."""
    store = insight.get_store()

    def broken(*args, **kwargs):
        raise RuntimeError('relation "common_insight" does not exist')
    monkeypatch.setattr(store, 'load', broken)
    monkeypatch.setattr(store, 'save', broken)
    assert make({'값': 1})['summary'] == '요약'


def test_purge_on_demand_keeps_batch_rows():
    store = insight.get_store()
    old = datetime.now(timezone.utc) - timedelta(days=8)
    result = {'summary': '요약', 'risks': [], 'actions': [], 'parsed': True}
    store.save('sub1', 'a', 'h', result, 'on_demand', old)
    store.save('sub1', 'b', 'h', result, 'batch', old)
    store.save('sub1', 'c', 'h', result, 'on_demand', datetime.now(timezone.utc))
    assert insight.purge_on_demand(7) == 1
    assert set(k for _, k in store.rows) == {'b', 'c'}


def test_concurrent_same_prompt_calls_ai_once(calls):
    async def both():
        return await asyncio.gather(*(insight.create_insight_stored('sub1', '분석가', '주제', {'값': 1}) for _ in range(3)))
    results = asyncio.run(both())
    assert len(calls['prompts']) == 1
    assert all(result == results[0] for result in results)


def test_concurrent_requests_share_failure(calls):
    """첫 호출이 실패하면 기다리던 요청도 같은 502 를 받고 AI 를 다시 부르지 않는다(코드 피드백 ④)."""
    calls['error'] = HTTPException(status_code=502, detail='AI 서버 호출 실패')

    async def both():
        return await asyncio.gather(*(insight.create_insight_stored('sub1', '분석가', '주제', {'값': 1}) for _ in range(3)),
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
            return await insight.create_insight_stored('sub1', '분석가', '주제', {'값': 1})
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


def test_returned_result_is_a_copy(calls):
    make({'값': 1})['summary'] = '바꿈'
    assert make({'값': 1})['summary'] == '요약'
