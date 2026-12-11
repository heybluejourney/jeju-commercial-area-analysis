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
