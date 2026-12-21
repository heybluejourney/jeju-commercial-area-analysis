"""sub5 API 검증 (실제 DB 읽기 전용, AI 서버 호출은 가짜로 대체).

루트 .env 의 DATABASE_URL 로 접속한다. 값이 없거나 DB 에 연결할 수 없으면 건너뛴다.
기대값은 sub5.md 3.2절(이상치 제외, sub1 BC카드 기준)과 같다. 데이터를 다시 받아 값이 바뀌면 여기도 고친다.
실행 (저장소 루트): python -m pytest backend/tests/sub5 -v
"""

import pytest
from app.services import sub5 as service

BASE = '/api/sub5'
REAL_PCT = {'2021': 5.7, '2022': 5.4, '2023': -5.6, '2024': -1.5}   # 전체 조건 실질 증감(%)


def test_options(client):
    body = client.get(f'{BASE}/options').json()
    assert body['defaultFromYear'] == 2021 and body['defaultToYear'] == 2024
    assert {2021, 2022, 2023, 2024} <= set(body['years'])
    assert body['priceYears'] == [2020, 2021, 2022, 2023, 2024]
    assert '도민' in body['visitorTypes'] and '음식점업' in body['industries']
    assert len(body['dongs']) == 43
    assert body['outlierExcluded'] is True


def test_summary_default_matches_doc(client):
    res = client.get(f'{BASE}/summary')
    assert res.status_code == 200
    body = res.json()
    assert body['outlierExcluded'] is True
    got = {row['year']: row['realPct'] for row in body['years']}
    assert got.keys() == REAL_PCT.keys()
    for year, expected in REAL_PCT.items():
        assert got[year] == pytest.approx(expected, abs=0.05)
    assert body['kpi']['year'] == '2024'


def test_summary_nominal_equals_price_and_real(client):
    """명목 증감률 ≈ (1 + 물가) × (1 + 실질) - 1 이어야 한다(반올림 오차 허용)."""
    for row in client.get(f'{BASE}/summary').json()['years']:
        combined = ((1 + row['pricePct'] / 100) * (1 + row['realPct'] / 100) - 1) * 100
        assert combined == pytest.approx(row['nominalPct'], abs=0.2)


def test_summary_group_comparisons(client):
    body = client.get(f'{BASE}/summary').json()
    visitor = {item['name']: item['realPct'] for item in body['byVisitorType']['items']}
    assert set(visitor) == {'도민', '내국인 관광객', '외국인 관광객'}
    assert visitor['외국인 관광객'] > visitor['도민'] > visitor['내국인 관광객']
    assert {item['name'] for item in body['byIndustry']['items']} >= {'음식점업', '숙박업'}
    assert len(body['byDong']['items']) == 43
    reals = [i['realPct'] for i in body['byDong']['items'] if i['realPct'] is not None]
    assert reals == sorted(reals, reverse=True)        # 실질 증감률이 큰 순


def test_summary_filters_change_result(client):
    base = client.get(f'{BASE}/summary').json()['years']
    resident = client.get(f'{BASE}/summary', params={'visitorType': '도민'}).json()['years']
    assert [r['realPct'] for r in resident] != [r['realPct'] for r in base]
    assert resident[0]['realPct'] == pytest.approx(-9.6, abs=0.05)     # sub5.md 도민 2021
    seogwipo = client.get(f'{BASE}/summary', params={'region': '서귀포시'})
    assert seogwipo.status_code == 200
    dong = client.get(f'{BASE}/summary', params={'region': '제주시', 'dong': '애월읍'})
    assert dong.status_code == 200


def test_summary_period(client):
    years = client.get(f'{BASE}/summary', params={'fromYear': 2021, 'toYear': 2022}).json()['years']
    assert [row['year'] for row in years] == ['2021', '2022']


def test_summary_first_year_has_no_change(client):
    res = client.get(f'{BASE}/summary', params={'fromYear': 2020, 'toYear': 2020})
    assert res.status_code == 200
    row = res.json()['years'][0]
    assert row['nominalPct'] is None and row['realPct'] is None


@pytest.mark.parametrize('params', [
    {'visitorType': '없는유형'},
    {'industry': '없는업종'},
    {'region': '없는시'},
    {'dong': '없는동'},
    {'region': '서귀포시', 'dong': '애월읍'},     # 다른 시·군의 읍면동
    {'fromYear': 2026, 'toYear': 2026},          # 카드 12개월이 다 없는 연도
])
def test_summary_unknown_condition_is_404(client, params):
    res = client.get(f'{BASE}/summary', params=params)
    assert res.status_code == 404
    assert res.json()['detail']


def test_summary_reversed_period_is_swapped(client):
    # 시작 연도가 끝 연도보다 크면 오류(422)가 아니라 두 값을 바꿔서 조회한다
    reversed_res = client.get(f'{BASE}/summary', params={'fromYear': 2024, 'toYear': 2021})
    assert reversed_res.status_code == 200
    assert reversed_res.json() == client.get(f'{BASE}/summary', params={'fromYear': 2021, 'toYear': 2024}).json()


def test_survey(client):
    body = client.get(f'{BASE}/survey').json()
    assert body['outlierExcluded'] is True
    assert body['points'] and all(p['residentCardYoyPct'] is not None for p in body['points'])
    assert any(p['consumerSentiment'] is None for p in body['points'])      # 값이 없는 달은 null
    corr = {(c['indicator'], c['scope']): c for c in body['correlations']}
    sentiment = corr[('소비자심리지수', '전체 기간')]
    assert sentiment['n'] >= 10 and sentiment['r'] < 0.3     # 도민 소비와의 관계는 뚜렷하지 않음


def test_insight_uses_summary_values(client, monkeypatch):
    captured = {}

    async def fake_create_insight(role, topic, summary, conditions, focus):
        captured.update(role=role, summary=summary, conditions=conditions)
        return {'summary': '가짜 요약', 'risks': ['위험'], 'actions': ['제안'], 'parsed': True}

    monkeypatch.setattr(service, 'create_insight', fake_create_insight)
    res = client.get(f'{BASE}/insight', params={'visitorType': '도민'})
    assert res.status_code == 200
    assert res.json()['summary'] == '가짜 요약'
    assert captured['conditions']['방문객 유형'] == '도민'
    data = captured['summary']
    assert data['연도별(명목·물가·실질 증감률)'].count('실질') == 4      # 원본 행이 아니라 압축한 집계 문장만 전달
    assert all(isinstance(value, str) for value in data.values())
    assert '한계' in data
    assert '소비자심리지수 최근값' not in data    # 시점이 다른 최근값 한 개는 넣지 않는다
    sentiment = data['소비자심리지수 연도별 평균(값이 있는 달 기준, 100=장기 평균)']
    assert '2021년 ' in sentiment and '2024년 평균 없음' in sentiment   # 2021은 12개월, 2024는 2개월뿐


def test_chat_passes_conversation(client, monkeypatch):
    captured = {}

    async def fake_chat(role, topic, summary, messages, conditions):
        captured['messages'] = messages
        return '가짜 답변'

    monkeypatch.setattr(service, 'create_chat_answer', fake_chat)
    res = client.post(f'{BASE}/chat', json={'messages': [{'role': 'user', 'content': '물가 영향은?'}]})
    assert res.status_code == 200
    assert res.json() == {'answer': '가짜 답변'}
    assert captured['messages'][-1]['content'] == '물가 영향은?'


def test_chat_requires_user_last_message(client):
    res = client.post(f'{BASE}/chat', json={'messages': [{'role': 'assistant', 'content': '안녕'}]})
    assert res.status_code == 422


# ---------------------------------------------------------------- 응답 형식(camelCase)과 잘못된 요청

def test_summary_response_shape_is_camel_case(client):
    body = client.get(f'{BASE}/summary').json()
    assert {'outlierExcluded', 'source', 'years', 'kpi', 'byVisitorType', 'byIndustry', 'byDong', 'notes'} <= body.keys()
    assert {'nominalAmount', 'nominalPct', 'priceIndex', 'pricePct', 'realAmount', 'realPct'} <= body['years'][0].keys()
    assert {'year', 'nominalPct', 'pricePct', 'realPct'} <= body['kpi'].keys()
    assert {'dimension', 'year', 'items'} <= body['byDong'].keys()
    assert {'name', 'sigungu', 'nominalAmount', 'useCount', 'lowCount', 'nominalPct', 'realPct'} <= body['byDong']['items'][0].keys()
    assert not any('_' in key for key in body)   # 스네이크케이스 이름이 새어 나오지 않는다


def test_insight_response_shape(client, prompts):
    body = client.get(f'{BASE}/insight').json()
    assert {'summary', 'risks', 'actions', 'parsed', 'fallback'} <= body.keys()


@pytest.mark.parametrize('params', [
    {'visitorType': '없는유형'},
    {'industry': '없는업종'},
    {'region': '울릉군'},
    {'dong': '없는동'},
    {'toYear': 2026},
])
def test_unknown_condition_is_404_and_does_not_call_ai(client, prompts, params):
    assert client.get(f'{BASE}/insight', params=params).status_code == 404
    assert client.post(f'{BASE}/chat', json={**params, 'messages': [{'role': 'user', 'content': '질문'}]}).status_code == 404
    assert prompts == []


@pytest.mark.parametrize('params', [{'fromYear': 2019}, {'toYear': 'abc'}, {'fromYear': 3000}])
def test_invalid_year_is_422(client, prompts, params):
    assert client.get(f'{BASE}/summary', params=params).status_code == 422
    assert client.get(f'{BASE}/insight', params=params).status_code == 422
    assert prompts == []


def test_chat_invalid_requests_are_422_and_do_not_call_ai(client, prompts):
    user = {'role': 'user', 'content': '질문'}
    bad_bodies = [
        {'messages': []},                                                              # 빈 대화
        {},                                                                            # messages 없음
        {'messages': [{'role': 'user', 'content': ''}]},                               # 빈 내용
        {'messages': [{'role': 'user', 'content': '가' * 501}]},                       # 500자 초과
        {'messages': [{'role': 'system', 'content': '질문'}]},                         # 허용되지 않는 role
        {'messages': [user, {'role': 'assistant', 'content': '답'}]},                  # 마지막이 사용자 질문이 아님
        {'messages': [user] * 22},                                                     # 21개 초과
    ]
    for body in bad_bodies:
        assert client.post(f'{BASE}/chat', json=body).status_code == 422, body
    assert prompts == []
