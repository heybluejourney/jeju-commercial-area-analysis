"""sub1 계산 규칙(DB 없이)과 API 계약(실제 DB) 검증.

실행 (저장소 루트): python -m pytest backend/tests/sub1 -v
API 계약 테스트는 DATABASE_URL 이 없거나 DB 에 연결할 수 없으면 건너뛴다.
"""

import pytest

from app.services import sub1 as service


# ---------------------------------------------------------------- 계산 규칙 (DB 없음)

def test_sum_present_keeps_missing_as_none():
    """Q7: 자료가 없으면 0 이 아니라 None."""
    assert service.sum_present([None, None]) is None
    assert service.sum_present([]) is None
    assert service.sum_present([None, 3, 4]) == 7
    assert service.sum_present([0]) == 0


def test_growth_rules():
    """Q14: 한쪽이 없거나 0 이거나 건수 10건 미만이면 None."""
    assert service.growth(110, 100) == pytest.approx(10)
    assert service.growth(None, 100) is None
    assert service.growth(100, None) is None
    assert service.growth(100, 0) is None
    assert service.growth(110, 100, 9, 500) is None
    assert service.growth(110, 100, 500, 9) is None
    assert service.growth(110, 100, 10, 10) == pytest.approx(10)


def test_sample_level():
    """Q8: 10건 미만 very_small, 30건 미만 small."""
    assert service.sample_level(9) == 'very_small'
    assert service.sample_level(10) == 'small'
    assert service.sample_level(29) == 'small'
    assert service.sample_level(30) == 'ok'


def test_rank_items_uses_summed_count():
    """Q15: 30건 기준은 순위를 매기는 단위의 합산 건수. 금액이 없으면 순위에서 뺀다."""
    ranked = service.rank_items([('a', 100, 29), ('b', 50, 30), ('c', None, 999), ('d', 80, 100)])
    assert ranked == [('d', 80), ('b', 50)]


def test_rank_items_ties_are_name_ascending():
    """팀 결정 Q1(2026-12-22): 금액이 같으면 이름 오름차순(가나다순). 코드로 받으면 name_of 로 바꾼 이름 기준."""
    assert service.rank_items([('한림읍', 100, 30), ('성산읍', 100, 30), ('애월읍', 200, 30)]) == [
        ('애월읍', 200), ('성산읍', 100), ('한림읍', 100)]
    names = {'1': '한림읍', '2': '성산읍'}
    assert service.rank_items([('1', 100, 30), ('2', 100, 30)], names.get) == [('2', 100), ('1', 100)]
    assert service.rank_items([('202402', 5, 30), ('202401', 5, 30)]) == [('202401', 5), ('202402', 5)]   # 달은 이른 달 먼저


def test_index_ties_are_name_ascending():
    """지수가 같아도 이름 오름차순(코드 순서와 반대인 이름으로 확인)."""
    amounts = {'A': {'01': 100}, 'B': {'01': 100}}
    visitors = {'A': {'01': 10}, 'B': {'01': 10}}
    counts = {'A': 100, 'B': 100}
    names = {'A': '한림읍', 'B': '안덕면'}
    assert [code for code, _ in service.calc_index(amounts, visitors, counts, ['A', 'B'], names.get)] == ['B', 'A']


def test_fit_insight_data_keeps_short_and_drops_in_order():
    """팀 결정 Q2(2026-12-22): 인사이트 프롬프트가 3800자를 넘으면 덜 중요한 항목부터 빼서 맞춘다. 넘지 않으면 그대로."""
    conditions = {'지역': '제주 전체'}
    short = {'분석_기간_전체': {'분석_기간': '2020.01~2026.09'}, '상세_연도': {'소비금액_억원': 1.0}}
    assert service.fit_insight_data(short, conditions) == short

    first_key = service.INSIGHT_DROP_ORDER[0][1]
    long_data = {
        '분석_기간_전체': {'분석_기간': '2020.01~2026.09', '연도별_소비_억원': {'2020년': '도민 1'}},
        '상세_연도': {'소비금액_억원': 1.0, first_key: '가' * 3000, '소비_상위_읍면동_억원': '연동 1'},
    }
    fitted = service.fit_insight_data(long_data, conditions)
    assert first_key not in fitted['상세_연도']                       # 가장 먼저 빼는 항목만 빠지고
    assert fitted['상세_연도']['소비_상위_읍면동_억원'] == '연동 1'     # 나머지는 남는다
    assert '가' * 3000 in long_data['상세_연도'][first_key]            # 원본은 건드리지 않는다
    prompt = service.build_prompt(service.ROLE, service.TOPIC, fitted, conditions, service.FOCUS)
    assert len(prompt) <= service.PROMPT_MAX_CHARS


def test_fit_insight_data_refuses_when_core_values_too_long():
    """덜어낼 항목을 다 빼도 넘으면 AI 를 부르지 않고 502."""
    from fastapi import HTTPException
    data = {'분석_기간_전체': {'분석_기간': '가' * 4000}, '상세_연도': {}}
    with pytest.raises(HTTPException) as error:
        service.fit_insight_data(data, {'지역': '제주 전체'})
    assert error.value.status_code == 502


def test_index_denominator_uses_same_months():
    """분모(방문객)는 분자(소비)가 있는 달만 더한다. 소비가 없는 달의 방문객까지 넣으면 지수가 낮게 나온다."""
    amounts = {'A': {'01': 100, '02': 100}, 'B': {'01': 100}}            # B 는 02월 소비 자료 없음
    visitors = {'A': {'01': 10, '02': 10}, 'B': {'01': 10, '02': 10}}
    counts = {'A': 100, 'B': 100}
    result = dict(service.calc_index(amounts, visitors, counts, ['A', 'B']))
    # 같은 달끼리면 A, B 모두 1인당 10 → 지수 100
    assert result['A'] == pytest.approx(100)
    assert result['B'] == pytest.approx(100)


def test_index_excludes_small_and_zero_visitors():
    amounts = {'A': {'01': 100}, 'B': {'01': 300}, 'C': {'01': 50}}
    visitors = {'A': {'01': 10}, 'B': {'01': 10}, 'C': {'01': 0}}
    counts = {'A': 100, 'B': 5, 'C': 100}
    result = service.calc_index(amounts, visitors, counts, ['A', 'B', 'C'])
    assert [code for code, _ in result] == ['A']                           # B 는 건수 부족, C 는 방문객 0
    assert result[0][1] == pytest.approx(100 / 10 / (400 / 20) * 100)      # 제주 평균은 방문객이 있는 읍면동 전체 기준


def test_fit_chat_messages_trims_old_history_only():
    """sub1 입력 상한(3800자, AI 서버 한도 4000자): 넘으면 오래된 대화부터 덜고, 마지막 질문은 남긴다. 넘지 않으면 그대로."""
    data, conditions = {'소비금액_억원': 1.0}, {'지역': '제주 전체'}
    short = [{'role': 'user', 'content': '질문'}]
    assert service.fit_chat_messages(data, conditions, short) == short

    long_chat = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'{i}' * 500} for i in range(10)]
    long_chat.append({'role': 'user', 'content': '마지막 질문'})
    fitted = service.fit_chat_messages(data, conditions, long_chat)
    assert fitted[-1] == long_chat[-1]
    assert fitted == long_chat[-len(fitted):]
    assert len(fitted) < len(long_chat)
    assert len(service.build_chat_prompt(service.ROLE, service.TOPIC, data, fitted, conditions)) <= service.PROMPT_MAX_CHARS


def test_input_output_limits_are_3800():
    """입력·출력 모두 3800자 이내(2026-12-16). AI 서버 한도 4000자보다 여유를 둔다."""
    assert service.PROMPT_MAX_CHARS == 3800
    assert service.OUTPUT_MAX_CHARS == 3800


def test_fit_insight_output_keeps_short_and_cuts_long():
    """출력(summary + risks + actions 합계)이 3800자를 넘으면 자르고, 넘지 않으면 그대로 둔다."""
    short = {'summary': '요약', 'risks': ['위험'], 'actions': ['제안'], 'parsed': True}
    assert service.fit_insight_output(short) == short

    long = {'summary': '가' * 3000, 'risks': ['나' * 600, '다' * 600], 'actions': ['라' * 600], 'parsed': False}
    fitted = service.fit_insight_output(long)
    total = len(fitted['summary']) + sum(map(len, fitted['risks'])) + sum(map(len, fitted['actions']))
    assert total <= service.OUTPUT_MAX_CHARS
    assert fitted['summary'] == long['summary']          # 앞에서부터 남긴다
    assert fitted['risks'][0] == long['risks'][0]
    assert fitted['risks'][1].endswith('…')
    assert fitted['actions'] == []
    assert fitted['parsed'] is False

    raw = service.fit_insight_output({'summary': '가' * 5000, 'risks': [], 'actions': [], 'parsed': False})
    assert len(raw['summary']) == service.OUTPUT_MAX_CHARS and raw['summary'].endswith('…')


def test_chat_answer_cut_to_output_limit(monkeypatch):
    """질문 답변도 3800자 이내로 자른다(AI 는 부르지 않고 공통 함수를 바꿔 끼움)."""
    import asyncio

    async def fake_answer(*args, **kwargs):
        return '답' * 5000

    monkeypatch.setattr(service, '_prompt_data', lambda session, cond: ({'소비금액_억원': 1.0}, {'지역': '제주 전체'}))
    monkeypatch.setattr(service, 'create_chat_answer', fake_answer)
    from app.schemas.common import ChatMessage
    answer = asyncio.run(service.get_chat(None, None, [ChatMessage(role='user', content='질문')]))
    assert len(answer) == service.OUTPUT_MAX_CHARS and answer.endswith('…')

# ---------------------------------------------------------------- API 계약 (실제 DB)

@pytest.fixture(scope='module')
def client():
    from fastapi.testclient import TestClient

    from app.core.config import settings
    from app.main import app

    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 API 테스트를 건너뜁니다.')
    with TestClient(app) as c:
        if c.get('/api/sub1/options').status_code != 200:
            pytest.skip('DB 에 연결할 수 없어 API 테스트를 건너뜁니다.')
        yield c


@pytest.fixture(scope='module')
def options(client):
    return client.get('/api/sub1/options').json()


def test_options_contract(options):
    assert len(options['dongs']) == 43
    assert len(options['areas']) == 6
    assert options['visitorTypes'] == ['도민', '내국인 관광객', '외국인 관광객']
    assert options['months'] == sorted(options['months'])
    assert options['baseYm'] == options['months'][-1]
    assert options['years'][-1] == options['baseYm'][:4]
    assert options['minCount'] == 30 and options['verySmallCount'] == 10


def test_summary_default_is_latest_year_same_months(client, options):
    data = client.get('/api/sub1/summary').json()
    scope = data['scope']
    assert scope['year'] == options['years'][-1]
    assert scope['level'] == 'jeju'
    # Q2: 전년도 비교는 같은 달끼리
    assert scope['prevYearLabel'].endswith(scope['yearLabel'][4:]) or scope['monthsInYear'] == 12
    months = len(options['months'])
    for series in data['trend']:
        assert len(series['amounts']) == months and len(series['outliers']) == months
    assert len(data['visitors']['domestic']) == months
    # 유형별 금액 합 = 전체 금액
    assert sum(t['amount'] or 0 for t in data['kpi']['byType']) == data['kpi']['total']
    # 금액은 원 단위 정수
    assert isinstance(data['kpi']['total'], int)


def test_summary_region_levels_add_up(client):
    """권역 합계 = 하위 읍면동 표 합계, 제주 전체 = 권역 비교 행 합계."""
    jeju = client.get('/api/sub1/summary', params={'year': '2025'}).json()
    assert sum(row['total'] for row in jeju['regionShare']['rows']) == jeju['kpi']['total']
    area = client.get('/api/sub1/summary', params={'year': '2025', 'area': '서귀포시 서부지역'}).json()
    assert sum(row['cells'][3]['amount'] or 0 for row in area['table']) == area['kpi']['total']
    assert {row['dong'] for row in area['table']} == {'대정읍', '안덕면'}


def test_summary_dong_fills_upper_levels(client):
    data = client.get('/api/sub1/summary', params={'dong': '추자면', 'sigungu': '서귀포시'}).json()
    assert data['scope']['sigungu'] == '제주시'           # 읍면동이 우선한다
    assert data['scope']['compareArea'] == data['scope']['area']
    assert sum(1 for row in data['table'] if row['active']) == 1


def test_summary_foreign_index_blocked_before_2023(client):
    assert client.get('/api/sub1/summary', params={'year': '2022'}).json()['index']['foreign']['blocked'] is True
    data = client.get('/api/sub1/summary', params={'year': '2023'}).json()
    assert data['index']['foreign']['blocked'] is False
    assert len(data['index']['domestic']['items']) <= 10


def test_summary_industry_rank(client):
    data = client.get('/api/sub1/summary', params={'dong': '안덕면', 'industry': '숙박업'}).json()
    assert data['kpi']['topIndustry'] is None
    top = data['kpi']['topDong']
    assert top['name'] == '안덕면' and 1 <= top['rank'] <= top['rankOf']


@pytest.mark.parametrize('params', [{'dong': '없는동'}, {'area': '없는권역'}, {'sigungu': '부산시'},
                                    {'industry': '없는업종'}, {'year': '1999'}])
def test_summary_unknown_condition_404(client, params):
    assert client.get('/api/sub1/summary', params=params).status_code == 404


def test_summary_bad_year_format_422(client):
    assert client.get('/api/sub1/summary', params={'year': '26'}).status_code == 422


def test_condition_blank_and_spaces():
    """빈 값은 기본값(전체·가장 최근 연도), 앞뒤 공백은 지운다."""
    from app.schemas.sub1 import ALL, Sub1Condition
    cond = Sub1Condition(sigungu='', area=None, dong=' 안덕면 ', year=' ', industry='음식점업 ')
    assert (cond.sigungu, cond.area, cond.dong, cond.year, cond.industry) == (ALL, ALL, '안덕면', None, '음식점업')


def test_summary_blank_params_mean_default(client):
    base = client.get('/api/sub1/summary').json()['kpi']['total']
    res = client.get('/api/sub1/summary', params={'dong': '', 'year': '', 'industry': ' '})
    assert res.status_code == 200
    assert res.json()['kpi']['total'] == base
    assert client.get('/api/sub1/summary', params={'dong': ' 안덕면 '}).json()['scope']['dong'] == '안덕면'


def test_insight_unknown_condition_404_before_ai(client):
    """없는 조건은 AI 서버를 부르기 전에 404(토큰이 없어도 502 가 아님)."""
    assert client.get('/api/sub1/insight', params={'dong': '없는동'}).status_code == 404


def test_chat_requires_user_last(client):
    body = {'messages': [{'role': 'assistant', 'content': '안녕하세요'}]}
    assert client.post('/api/sub1/chat', json=body).status_code == 422


def test_zones_cover_every_dong_once():
    """Q16: 지도 구역 8개가 읍면동 43곳을 빠짐없이, 겹치지 않게 나눈다."""
    from app.models.sub1 import ZONES
    names = [dong for _, _, dongs in ZONES for dong in dongs]
    assert len(ZONES) == 8 and len(names) == 43 and len(set(names)) == 43
    assert {kind for _, kind, _ in ZONES} == {'coast', 'mountain', 'island'}


def test_summary_map_adds_up(client, options):
    """지도는 지역 조건과 상관없이 제주 전체: 구역 합 = 읍면동 합 = 제주 전체 금액, 고른 지역만 inScope."""
    jeju = client.get('/api/sub1/summary', params={'year': '2025'}).json()
    area = client.get('/api/sub1/summary', params={'year': '2025', 'area': '서귀포시 서부지역'}).json()
    assert [zone['name'] for zone in jeju['map']['zones']] == [zone['name'] for zone in options['zones']]
    assert len(jeju['map']['dongs']) == 43
    zone_sum = sum(zone['total'] or 0 for zone in jeju['map']['zones'])
    assert zone_sum == sum(dong['total'] or 0 for dong in jeju['map']['dongs']) == jeju['kpi']['total']
    assert area['map'] == {**jeju['map'], 'dongs': area['map']['dongs']}   # 구역 값은 지역 조건과 무관
    assert {dong['name'] for dong in area['map']['dongs'] if dong['inScope']} == {'대정읍', '안덕면'}
    assert all(dong['inScope'] for dong in jeju['map']['dongs'])   # 제주 전체면 모두 inScope


# ---------------------------------------------------------------- 분석 기간 전체 (overview)

def test_overview_period_blocks_add_up(client, options):
    """연도별 합 = 전체, 완결된 해 합 = full, full + partial = 전체. 진행 중인 해 증감은 summary 와 같다."""
    data = client.get('/api/sub1/overview').json()
    years = data['years']
    assert data['scope']['level'] == 'jeju'
    assert [y['year'] for y in years] == options['years']
    assert sum(y['total'] or 0 for y in years) == data['total']
    assert [sum(y['byType'][t] or 0 for y in years) for t in range(3)] == data['byType']
    full, partial = data['full'], data['partial']
    assert full['years'] == [y['year'] for y in years if y['months'] == 12]
    assert full['total'] == sum(y['total'] for y in years if y['months'] == 12)
    if partial:   # 마지막 해가 12개월이 아닐 때만 따로 보인다
        assert partial['years'] == [years[-1]['year']] and years[-1]['months'] < 12
        assert full['total'] + partial['total'] == data['total']
        latest = client.get('/api/sub1/summary').json()['kpi']
        assert partial['total'] == latest['total']
        assert partial['growth'] == pytest.approx(latest['growth'])
    # 지도는 분석 기간 전체: 구역 합 = 전체 금액
    assert sum(zone['total'] or 0 for zone in data['map']['zones']) == data['total']
    assert all(len(tops) <= service.TOP_DONGS for tops in full['topDongs'])


def test_overview_dong_ranks_in_compare_area(client):
    """읍면동을 고르면 상위 읍면동은 그 읍면동이 속한 권역 안에서 매기고, 고른 곳은 꼭 들어간다."""
    data = client.get('/api/sub1/overview', params={'dong': '애월읍'}).json()
    assert data['scope']['level'] == 'dong' and data['scope']['compareArea'] == '제주시 서부지역'
    area_dongs = {'애월읍', '한림읍', '한경면', '추자면'}
    for tops in data['full']['topDongs']:
        assert {top['name'] for top in tops} <= area_dongs
        assert '애월읍' in {top['name'] for top in tops}
    assert {dong['name'] for dong in data['map']['dongs'] if dong['inScope']} == {'애월읍'}
    assert data['total'] == sum(data['byType'])


@pytest.mark.parametrize('params', [{'dong': '없는동'}, {'area': '없는권역'}, {'industry': '없는업종'}])
def test_overview_unknown_condition_404(client, params):
    assert client.get('/api/sub1/overview', params=params).status_code == 404


def test_overview_blank_params_mean_default(client):
    blank = client.get('/api/sub1/overview', params={'sigungu': '', 'area': ' ', 'dong': '', 'industry': ''}).json()
    assert blank == client.get('/api/sub1/overview').json()


@pytest.mark.parametrize('year', ['2020', '2023', '2026'])
def test_overview_year_matches_summary(client, year):
    """기간 칩에서 연도를 고르면 overview 는 그 해만: 합계·증감은 summary 와 같고, 월별 합 = 합계, 지도 합 = 합계."""
    data = client.get('/api/sub1/overview', params={'year': year}).json()
    summary = client.get('/api/sub1/summary', params={'year': year}).json()
    assert data['scope']['year'] == year and data['full'] is None and data['partial'] is None
    selected = data['selected']
    assert data['total'] == selected['total'] == summary['kpi']['total']
    assert selected['growth'] == (pytest.approx(summary['kpi']['growth']) if summary['kpi']['growth'] is not None else None)
    assert [m['year'] for m in data['monthly']] == [m for m in client.get('/api/sub1/options').json()['months'] if m.startswith(year)]
    assert sum(m['total'] or 0 for m in data['monthly']) == data['total']
    assert sum(zone['total'] or 0 for zone in data['map']['zones']) == data['total']
    assert [y['year'] for y in data['years']] == client.get('/api/sub1/options').json()['years']   # 연도를 골라도 연도별 목록은 모두 준다


@pytest.mark.parametrize('params', [{}, {'year': '2023'}, {'dong': '봉개동', 'year': '2020'}])
def test_insight_prompt_within_ai_limit(client, params):
    """AI 서버는 4000자 넘는 프롬프트를 400 으로 거절한다. sub1 은 3800자 이내로 맞춘다. AI 를 부르지 않고 프롬프트 길이만 확인."""
    from app.common.prompt import build_prompt
    from app.core import database
    from app.schemas.sub1 import Sub1Condition

    session = database.SessionLocal()
    try:
        data, conditions = service._prompt_data(session, Sub1Condition(**params))
    finally:
        session.close()
    assert len(build_prompt(service.ROLE, service.TOPIC, data, conditions, service.FOCUS)) <= service.PROMPT_MAX_CHARS


def test_overview_year_unknown_or_bad(client):
    assert client.get('/api/sub1/overview', params={'year': '2019'}).status_code == 404
    assert client.get('/api/sub1/overview', params={'year': '23'}).status_code == 422
    assert client.get('/api/sub1/overview', params={'year': ' '}).json()['scope']['year'] is None   # 빈 값 = 분석 기간 전체
