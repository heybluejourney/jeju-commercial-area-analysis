"""sub3 API 검증 (실제 DB 읽기 전용, AI 서버 호출은 가짜로 대체).

루트 .env 의 DATABASE_URL 로 접속한다. 값이 없거나 DB 에 연결할 수 없으면 건너뛴다.
기대값은 sub3.md 의 검증 결과(점포 수 합계 58,688 = 원본 59,100 - 중복 412)와 같다. 데이터를 다시 받으면 여기도 고친다.
실행 (저장소 루트): python -m pytest backend/tests/sub3/test_sub3_api.py -v
"""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app

BASE = '/api/sub3'


@pytest.fixture(scope='module')
def client(real_db):   # real_db 가 DB 없으면 건너뛴다
    with TestClient(app) as c:
        yield c


def test_options(client):
    body = client.get(f'{BASE}/options').json()
    assert len(body['yearMonth']) == 6
    assert body['regions'] == ['전체', '제주시', '서귀포시']
    assert [s['code'] for s in body['segments']] == ['general', 'specialized']
    assert all(s['industries'] for s in body['segments'])
    assert len(body['dongs']) == 43
    assert {d['sigungu'] for d in body['dongs']} == {'제주시', '서귀포시'}


def test_summary_total_matches_loaded_count(client):
    # 두 구분의 합계가 적재 검증값(중복 제외 58,688)과 같다
    totals = [client.get(f'{BASE}/summary', params={'segment': seg}).json()['kpi']['totalCount']
              for seg in ('general', 'specialized')]
    assert sum(totals) == 58688


def test_summary_response_shape_is_camel_case(client):
    body = client.get(f'{BASE}/summary').json()
    assert {'yearMonth', 'segmentName', 'minStores', 'kpi', 'industryChart', 'dongChart', 'heatmap', 'concentration'} <= body.keys()
    assert body['segment'] == 'general' and body['region'] == body['industry'] == body['dong'] == '전체'
    assert len(body['dongChart']) <= 10 and len(body['concentration']) <= 10
    assert len(body['heatmap']['dongs']) <= 10
    assert body['kpi']['dongRank'] is None


def test_summary_region_sums_to_total(client):
    def total(region):
        return client.get(f'{BASE}/summary', params={'region': region}).json()['kpi']['totalCount']
    assert total('제주시') + total('서귀포시') == total('전체')


def test_summary_industry_and_dong(client):
    options = client.get(f'{BASE}/options').json()
    industry = options['segments'][0]['industries'][0]
    dong = options['dongs'][0]['name']
    body = client.get(f'{BASE}/summary', params={'industry': industry, 'dong': dong}).json()
    assert body['industry'] == industry and body['dong'] == dong
    assert body['kpi']['dongRank'] is not None and body['kpi']['dongRankTotal'] == 43
    assert body['minStores']['applied'] == body['minStores']['selectedIndustry']


def test_concentration_is_sorted_and_above_min_stores(client):
    body = client.get(f'{BASE}/summary').json()
    indexes = [c['index'] for c in body['concentration']]
    assert indexes == sorted(indexes, reverse=True)
    assert all(c['count'] >= body['minStores']['applied'] for c in body['concentration'])
    assert all(c['index'] == pytest.approx(c['share'] / c['baseShare']) for c in body['concentration'])


@pytest.mark.parametrize('params', [
    {'region': '울릉군'}, {'industry': '없는업종'}, {'dong': '없는동'},
    {'region': '제주시', 'dong': '성산읍'},   # 성산읍은 서귀포시
])
def test_summary_not_found_is_404(client, params):
    res = client.get(f'{BASE}/summary', params=params)
    assert res.status_code == 404
    assert res.json()['detail']


def test_summary_invalid_segment_is_422(client):
    assert client.get(f'{BASE}/summary', params={'segment': 'x'}).status_code == 422


# ---------------------------------------------------------------- 인사이트·질문하기 (AI 는 가짜)

def test_insight_parses_json(client, fake_ai):
    fake_ai['reply'] = json.dumps({'summary': '요약', 'risks': ['위험'], 'actions': ['행동']}, ensure_ascii=False)
    body = client.get(f'{BASE}/insight').json()
    assert body['parsed'] is True and body['summary'] == '요약'
    assert body['risks'] == ['위험'] and body['actions'] == ['행동']
    prompt = fake_ai['prompts'][0]
    assert '제주 상권 데이터 분석가' in prompt and '쏠림 지수' in prompt


def test_insight_prompt_has_length_rule(client, fake_ai):
    """AI 서버가 긴 답을 중간에 자르면 JSON 이 깨져 parsed=false 가 된다(S3-02). 분량 지시가 프롬프트에 들어가야 한다."""
    fake_ai['reply'] = json.dumps({'summary': '요약', 'risks': [], 'actions': []}, ensure_ascii=False)
    client.get(f'{BASE}/insight')
    assert '답변 분량' in fake_ai['prompts'][0]


def test_insight_non_json_falls_back(client, fake_ai):
    fake_ai['reply'] = '[MOCK] 그냥 문장'
    body = client.get(f'{BASE}/insight').json()
    assert body['parsed'] is False and '그냥 문장' in body['summary']


def test_insight_404_does_not_call_ai(client, fake_ai):
    assert client.get(f'{BASE}/insight', params={'region': '울릉군'}).status_code == 404
    assert fake_ai['prompts'] == []


def test_insight_ai_failure_is_502(client, monkeypatch):
    from fastapi import HTTPException
    from app.common import ai_client

    async def boom(prompt):
        raise HTTPException(status_code=502, detail='AI 서버 연결에 실패했습니다.')
    monkeypatch.setattr(ai_client, 'generate', boom)
    res = client.get(f'{BASE}/insight')
    assert res.status_code == 502 and 'AI' in res.json()['detail']
    # 인사이트가 실패해도 차트(summary)는 정상이다
    assert client.get(f'{BASE}/summary').status_code == 200


def test_chat_returns_answer_and_sends_conversation(client, fake_ai):
    res = client.post(f'{BASE}/chat', json={
        'segment': 'general', 'region': '제주시',
        'messages': [{'role': 'user', 'content': '음식점이 가장 많은 동네는?'}]})
    assert res.status_code == 200 and res.json() == {'answer': '답변입니다.'}
    prompt = fake_ai['prompts'][0]
    assert '음식점이 가장 많은 동네는?' in prompt and '제주시' in prompt


def test_chat_invalid_requests(client, fake_ai):
    msg = [{'role': 'user', 'content': '질문'}]
    assert client.post(f'{BASE}/chat', json={'messages': []}).status_code == 422
    assert client.post(f'{BASE}/chat', json={'segment': 'x', 'messages': msg}).status_code == 422
    assert client.post(f'{BASE}/chat', json={'region': '울릉군', 'messages': msg}).status_code == 404
    assert fake_ai['prompts'] == []
