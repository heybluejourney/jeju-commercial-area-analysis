"""sub5 모든 조회 조건에서 AI 프롬프트가 상한(3,800자) 이하인지 검증 (실제 DB 읽기 전용, AI 서버 호출은 가짜로 대체).

test_sub5_ai.py 는 시·군 × 방문객 유형 × 기간만 확인한다. 여기서는 업종과 읍면동까지 넣어, 조건을 어떻게 바꿔도
인사이트·질문하기 프롬프트가 AI 서버 한도(4,000자)를 넘지 않는지 확인한다. 조건 조합마다 집계를 하므로 시간이 걸린다.
실행 (저장소 루트): python -m pytest backend/tests/sub5/test_sub5_limits.py -v
"""

import pytest

from app.services import sub5 as service

BASE = '/api/sub5'
LIMIT = service.PROMPT_MAX_CHARS


@pytest.fixture(scope='module')
def options(client):
    return client.get(f'{BASE}/options').json()


def _longest_chat():
    """요청 한도(21개, 메시지당 500자)까지 꽉 채운 대화. 마지막은 사용자 질문."""
    history = []
    for i in range(10):
        history.append({'role': 'user', 'content': f'질문{i} ' + '가' * 480})
        history.append({'role': 'assistant', 'content': f'답{i} ' + '나' * 480})
    history.append({'role': 'user', 'content': '마지막 질문입니다'})
    return history


def test_insight_prompt_within_limit_for_every_visitor_industry_region(client, prompts, options):
    checked = 0
    for visitor in ['전체', *options['visitorTypes']]:
        for industry in ['전체', *options['industries']]:
            for region in options['regions']:
                res = client.get(f'{BASE}/insight', params={'visitorType': visitor, 'industry': industry, 'region': region})
                assert res.status_code == 200, (visitor, industry, region, res.text)
                assert len(prompts[-1]) <= LIMIT, (visitor, industry, region, len(prompts[-1]))
                checked += 1
    assert checked == len(prompts) > 0


@pytest.mark.parametrize('extra', [{}, {'visitorType': '도민', 'industry': '음식점업'}])
def test_insight_prompt_within_limit_for_every_dong(client, prompts, options, extra):
    for dong in options['dongs']:
        params = {'region': dong['sigungu'], 'dong': dong['name'], **extra}
        res = client.get(f'{BASE}/insight', params=params)
        assert res.status_code == 200, (params, res.text)
        assert len(prompts[-1]) <= LIMIT, (params, len(prompts[-1]))
    assert len(prompts) == len(options['dongs'])


def test_chat_prompt_within_limit_for_longest_conversation(client, prompts, options):
    history = _longest_chat()
    checked = 0
    for visitor in ['전체', *options['visitorTypes']]:
        for region in options['regions']:
            body = {'visitorType': visitor, 'region': region, 'messages': history}
            res = client.post(f'{BASE}/chat', json=body)
            assert res.status_code == 200, (visitor, region, res.text)
            assert len(prompts[-1]) <= LIMIT, (visitor, region, len(prompts[-1]))
            assert '마지막 질문입니다' in prompts[-1]
            checked += 1
    assert checked == len(prompts) > 0
