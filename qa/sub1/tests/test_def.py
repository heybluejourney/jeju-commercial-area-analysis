"""D(정렬·통계), E(연도 범위), F(한도·검사 순서), I(전체 흐름), J(DB) 항목."""

import pytest
from fastapi.testclient import TestClient
from qa_kit import record
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from exp import (B, INDEX_DOMESTIC_2024, INDEX_FOREIGN_2024, INDUSTRIES, TOTAL_2024, TOTAL_2024_NO_OUTLIER, TOTAL_2025, TYPES, Y2025, amount, growth,
                 months_of, r1)
from fakedb import DONGS

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]


def table_names(body, n=5):
    return [row['dong'] for row in body['table'][:n]]


def index_items(body, kind):
    return [(i['name'], round(i['value'], 2)) for i in body['index'][kind]['items']]


# ───────── D. 정렬과 통계 ─────────

def test_D4_table_sorted_by_total(client):
    """읍면동 표는 합계가 큰 순서다. 합계가 같은 한림읍·성산읍(각 119,160,000원)은 이름 오름차순(성산읍 → 한림읍)이다(팀 결정 Q1, 2026-12-22)."""
    r = client.get(f'{B}/summary')
    body = r.json()
    record.same(['연동', '애월읍', '성산읍', '한림읍', '안덕면'], table_names(body), '합계 큰 순(동점 포함)', resp=r)
    record.same([244320000, 178740000, 119160000, 119160000, 59580000], [row['cells'][-1]['amount'] for row in body['table'][:5]], '읍면동 합계', resp=r)


def test_D4_rows_without_data_go_last(client):
    """자료가 없는 읍면동(38곳)은 표 맨 뒤이고 금액은 0이 아니라 null이다."""
    r = client.get(f'{B}/summary')
    tail = r.json()['table'][5:]
    record.same([38, True], [len(tail), all(c['amount'] is None for row in tail for c in row['cells'])], '자료 없는 38곳은 null', resp=r)


def test_D4_index_order_and_ties(client):
    """방문 대비 소비 지수는 큰 순서다. 동점(내국인 한림읍=안덕면 112.5, 외국인 연동=한림읍 250)은 이름 오름차순이다(팀 결정 Q1)."""
    r = client.get(f'{B}/summary', params={'year': '2024'})
    body = r.json()
    record.same(INDEX_DOMESTIC_2024, index_items(body, 'domestic'), '내국인 지수 순서', resp=r)
    record.same(INDEX_FOREIGN_2024, index_items(body, 'foreign'), '외국인 지수 순서(숙박업 제외)', resp=r)


def test_D4_tie_order_does_not_change_between_calls(client):
    """같은 요청을 다시 보내도 동점 대상의 순서가 바뀌지 않는다."""
    first = client.get(f'{B}/summary', params={'year': '2024'}).json()
    r = client.get(f'{B}/summary', params={'year': '2024'})
    second = r.json()
    record.same([index_items(first, 'domestic'), table_names(first)], [index_items(second, 'domestic'), table_names(second)], '두 번 불러도 같은 순서', resp=r)


def test_D4_region_share_rows(client):
    """지역 비교: 제주 전체는 권역 6개(화면 순서), 권역을 고르면 그 권역 읍면동(합계 큰 순)이다."""
    r = client.get(f'{B}/summary', params={'area': '서귀포시 서부지역'})
    body = r.json()
    rows = [(row['label'], row['total']) for row in body['regionShare']['rows']]
    record.same(('서귀포시 서부지역 읍면동', ('안덕면', 59580000)), (body['regionShare']['title'], rows[0]), '권역의 읍면동, 자료 있는 안덕면이 먼저', resp=r)


def test_D4_overview_top_dongs(client):
    """완결된 해 묶음의 유형별 상위 읍면동 5곳은 금액이 큰 순이다(이상치는 빼고 센다). 동점인 성산읍·한림읍은 이름 오름차순."""
    r = client.get(f'{B}/overview')
    tops = r.json()['full']['topDongs']
    record.same([['연동', '애월읍', '성산읍', '한림읍', '안덕면']] * 3, [[i['name'] for i in t] for t in tops], '유형 3개의 상위 5곳', resp=r)
    record.same([1, 5], [tops[2][0]['rank'], tops[2][0]['rankOf']], '순위와 대상 수', resp=r)


def test_D4_overview_top_dongs_within_area(client):
    """읍면동을 고르면 상위 읍면동은 그 권역 안 순위다(제주시 서부지역에서 자료가 있는 곳은 애월읍·한림읍 둘뿐)."""
    r = client.get(f'{B}/overview', params={'dong': '한림읍'})
    tops = r.json()['full']['topDongs']
    record.same([['애월읍', '한림읍']] * 3, [[i['name'] for i in t] for t in tops], '권역 안 순위', resp=r)


def test_D6_combined_conditions(client):
    """조건을 함께 넣으면(2024년·서귀포시·숙박업) 손계산과 같다."""
    r = client.get(f'{B}/summary', params={'year': '2024', 'sigungu': '서귀포시', 'industry': '숙박업'})
    body = record.check(r, 200, sample='2024 + 서귀포시 + 숙박업')
    dongs = ('성산읍', '안덕면')
    want = amount(months_of('2024'), dongs=dongs, industries=('숙박업',))
    record.same([want, r1(growth(want, amount(months_of('2023'), dongs=dongs, industries=('숙박업',))))], [body['kpi']['total'], r1(body['kpi']['growth'])], '합계와 증감률', resp=r)
    record.same(['성산읍', None], [body['kpi']['topDong']['name'], body['kpi']['topIndustry']], '업종을 고르면 최다 업종 대신 상위 읍면동', resp=r)


def test_D7_outlier_in_total_but_not_in_ranking(client):
    """이상치 셀(2024-05 안덕면 9억)은 합계에 들어가고, 최고 달·순위에서는 빠진다."""
    r = client.get(f'{B}/summary', params={'year': '2024'})
    body = r.json()
    record.same([TOTAL_2024, TOTAL_2024 - TOTAL_2024_NO_OUTLIER], [body['kpi']['total'], 900_000_000], '합계에 이상치 포함', resp=r)
    record.same(['202412', '202401'], [body['takeaways']['peak']['yearMonth'], body['takeaways']['low']['yearMonth']], '최고 달은 9억이 있는 5월이 아니라 12월', resp=r)
    record.same([True, 1], [body['table'][0]['cells'][-1]['outlier'], body['outlierInScope']], '표에 이상치 표시', resp=r)


def test_D7_outlier_only_industry_has_no_rank(client):
    """이상치 셀밖에 없는 업종(예술스포츠여가업)은 합계는 있지만 상위 읍면동이 없다."""
    r = client.get(f'{B}/summary', params={'year': '2024', 'industry': '예술스포츠여가업'})
    body = record.check(r, 200, sample='이상치만 있는 업종')
    record.same([900_000_000, None, None], [body['kpi']['total'], body['kpi']['topDong'], body['takeaways']['peak']], '합계만 있고 순위·최고 달 없음', resp=r)


def test_D7_no_data_is_null_not_zero(client):
    """자료가 없는 업종·지역은 0이 아니라 null이다."""
    r = client.get(f'{B}/summary', params={'industry': '예술스포츠여가업'})
    body = record.check(r, 200, sample='2025년 예술스포츠여가업(자료 없음)')
    record.same([None, None, None], [body['kpi']['total'], body['kpi']['growth'], body['kpi']['touristShare']], '합계·증감·비중 null', resp=r)
    r = client.get(f'{B}/summary', params={'dong': '우도면'})
    body = r.json()
    record.same([None, [None] * 3], [body['kpi']['total'], [t['amount'] for t in body['kpi']['byType']]], '자료 없는 읍면동', resp=r)


def test_D7_first_year_has_no_growth(client):
    """전년 자료가 없는 첫 해(2022)는 증감률이 null이고 전년 표시도 없다."""
    r = client.get(f'{B}/summary', params={'year': '2022'})
    body = r.json()
    record.same([None, None, None, [None] * 3], [body['scope']['prevYearLabel'], body['kpi']['prev'], body['kpi']['growth'], [t['growth'] for t in body['kpi']['byType']]], '첫 해 증감 없음', resp=r)


def test_D7_partial_year_compares_same_months(client):
    """12개월이 안 되는 해(2025년 1~3월)는 전년 같은 달(2024년 1~3월)과만 비교한다."""
    r = client.get(f'{B}/summary')
    body = r.json()
    prev = amount(['202401', '202402', '202403'])
    record.same([prev, '2024년 1~3월'], [body['kpi']['prev'], body['scope']['prevYearLabel']], '전년 같은 달 합계', resp=r)


def test_D7_type_amounts_add_up(client):
    """방문객 유형 3개의 금액 합은 전체 합계와 같고, 관광객 비중 = (내국인 + 외국인) ÷ 전체다."""
    r = client.get(f'{B}/summary')
    k = r.json()['kpi']
    record.same([TOTAL_2025, r1((k['byType'][1]['amount'] + k['byType'][2]['amount']) / TOTAL_2025 * 100)], [sum(t['amount'] for t in k['byType']), r1(k['touristShare'])], '합계와 비중', resp=r)


def test_D7_top_industry_share(client):
    """최다 업종은 소매업이고 비중은 이상치를 뺀 합계 대비다(357,480,000 ÷ 720,960,000)."""
    r = client.get(f'{B}/summary')
    top = r.json()['kpi']['topIndustry']
    record.same(['소매업', 357480000, 49.6, 1, 4], [top['name'], top['amount'], r1(top['share']), top['rank'], top['rankOf']], '소매업 49.6%, 자료 있는 업종 4개 중 1위', resp=r)


def test_D7_takeaways_latest_is_base_month(client):
    """기준월 소비(takeaways.latest)는 고른 연도와 상관없이 자료의 마지막 달(2025-03)과 전년 같은 달 대비다."""
    for year in ('2023', '2025'):
        r = client.get(f'{B}/summary', params={'year': year})
        latest = r.json()['takeaways']['latest']
        record.same(['202503', 241320000, 6.7], [latest['yearMonth'], latest['amount'], r1(latest['growth'])], f'{year}년을 골라도 기준월은 2025-03', resp=r)


def test_D7_visitors(client):
    """월별 방문객과 외국인 비중(7,500 ÷ 277,500 = 2.7%)."""
    r = client.get(f'{B}/summary')
    v = r.json()['visitors']
    record.same([270000, 7500, 2.7, '202503', 0.0], [v['domestic'][0], v['foreign'][0], r1(v['foreignShare'][0]), v['takeaways']['yearMonth'], v['takeaways']['domestic']['growth']],
                '내국인·외국인·비중·마지막 달', resp=r)


def test_D7_map_ignores_region_condition(client):
    """지도는 지역 조건과 상관없이 제주 전체이고, 고른 지역만 inScope가 true다."""
    r = client.get(f'{B}/summary', params={'dong': '안덕면'})
    m = r.json()['map']
    zone = {z['name']: z['total'] for z in m['zones']}
    record.same([244320000, 59580000, None], [zone['제주 시내'], zone['남서부 해안'], zone['부속 섬']], '구역별 합계(안덕면을 골라도 제주 전체)', resp=r)
    record.same(['안덕면'], [d['name'] for d in m['dongs'] if d['inScope']], 'inScope는 안덕면만', resp=r)


def test_D7_foreign_index_blocked_before_2023(client):
    """외국인 방문 대비 소비 지수는 2023년 이후만 계산한다(2022년은 blocked)."""
    r = client.get(f'{B}/summary', params={'year': '2022'})
    idx = r.json()['index']
    record.same([True, [], 0, False], [idx['foreign']['blocked'], idx['foreign']['items'], idx['foreign']['count'], idx['domestic']['blocked']], '2022년 외국인 지수 없음', resp=r)
    r = client.get(f'{B}/summary', params={'year': '2023'})
    record.same(False, r.json()['index']['foreign']['blocked'], '2023년부터 계산', resp=r)


def test_D7_foreign_index_excludes_lodging(client_with_data):
    """외국인 지수는 숙박업을 빼고 계산한다. 성산읍 외국인 숙박업만 100배로 키워도 외국인 지수는 그대로이고, 내국인 지수는 바뀐다."""
    client = client_with_data("UPDATE sub1_card_consumption_monthly SET amount = amount * 100 WHERE visitor_type = '외국인 관광객' "
                              "AND industry_name = '숙박업' AND adm_dong_code = '5013025900' AND year_month LIKE '2024%'",
                              "UPDATE sub1_card_consumption_monthly SET amount = amount * 100 WHERE visitor_type = '내국인 관광객' "
                              "AND industry_name = '숙박업' AND adm_dong_code = '5013025900' AND year_month LIKE '2024%'")
    r = client.get(f'{B}/summary', params={'year': '2024'})
    body = record.check(r, 200, sample='성산읍 숙박업만 100배')
    record.same(INDEX_FOREIGN_2024, index_items(body, 'foreign'), '외국인 지수는 숙박업 금액과 상관없다', resp=r)
    record.same(True, index_items(body, 'domestic') != INDEX_DOMESTIC_2024, '내국인 지수는 숙박업을 넣어 계산한다', resp=r)


# ───────── E. 연도 범위 ─────────

@pytest.mark.parametrize('year,status', [('2021', 404), ('2022', 200), ('2025', 200), ('2026', 404)])
@pytest.mark.parametrize('path', ['/summary', '/overview'])
def test_E1_year_edges(client, path, year, status):
    """고를 수 있는 연도는 자료가 있는 2022~2025다. 앞뒤 경계 1년씩을 본다(summary·overview)."""
    r = client.get(B + path, params={'year': year})
    record.check(r, status, kind=None if status == 200 else '없는 조건', sample=f'{path} {year}년')


def test_E1_missing_year_message(client):
    """자료가 없는 연도는 무엇이 없는지 안내한다."""
    r = client.get(f'{B}/summary', params={'year': '2026'})
    record.check(r, 404, kind='없는 조건', sample='2026년', detail='자료가 없는 연도입니다: 2026')


# ───────── F. 한도와 검사 순서 ─────────

def _foreign_andeok_2025(n):
    """2025년 안덕면·숙박업·외국인 관광객 이용건수 합을 n으로(1월 한 행에 n, 나머지 0), 2024년 1~3월은 100건으로 맞춘다."""
    where = "visitor_type = '외국인 관광객' AND adm_dong_code = '5013031000' AND industry_name = '숙박업'"
    return [f"UPDATE sub1_card_consumption_monthly SET use_count = 0 WHERE {where} AND year_month LIKE '2025%'",
            f"UPDATE sub1_card_consumption_monthly SET use_count = {n} WHERE {where} AND year_month = '202501'",
            f"UPDATE sub1_card_consumption_monthly SET use_count = 100 WHERE {where} AND year_month = '202401'"]


@pytest.mark.parametrize('n,has_growth', [(9, False), (10, True)])
def test_F1_growth_needs_10_counts(client_with_data, n, has_growth):
    """한쪽 이용건수가 10건 미만이면 증감률이 null이다(9건과 10건)."""
    client = client_with_data(*_foreign_andeok_2025(n))
    r = client.get(f'{B}/summary', params={'dong': '안덕면', 'industry': '숙박업'})
    foreign = r.json()['kpi']['byType'][2]
    record.same([n, has_growth], [r.json()['table'][0]['cells'][2]['useCount'], foreign['growth'] is not None], f'{n}건: 증감률 있음', resp=r)


@pytest.mark.parametrize('n,level', [(9, 'very_small'), (10, 'small'), (29, 'small'), (30, 'ok')])
def test_F1_sample_levels(client_with_data, n, level):
    """표본 표시: 10건 미만 very_small, 10~29건 small, 30건 이상 ok(경계값)."""
    client = client_with_data(*_foreign_andeok_2025(n))
    r = client.get(f'{B}/summary', params={'dong': '안덕면', 'industry': '숙박업'})
    cell = r.json()['table'][0]['cells'][2]
    record.same([n, level], [cell['useCount'], cell['sample']], f'{n}건 → {level}', resp=r)


def _foreign_andeok_2024(n):
    """2024년 안덕면·외국인 관광객(모든 업종, 이상치 포함) 이용건수 합을 n으로 맞춘다."""
    where = "visitor_type = '외국인 관광객' AND adm_dong_code = '5013031000' AND year_month LIKE '2024%'"
    return [f'UPDATE sub1_card_consumption_monthly SET use_count = 0 WHERE {where}',
            f"UPDATE sub1_card_consumption_monthly SET use_count = {n} WHERE {where} AND year_month = '202401' AND industry_name = '소매업'"]


@pytest.mark.parametrize('n,ranked', [(29, False), (30, True)])
def test_F1_rank_needs_30_counts(client_with_data, n, ranked):
    """순위(방문 대비 소비 지수)는 합산 이용건수가 30건 이상인 읍면동만 넣는다(29건과 30건)."""
    client = client_with_data(*_foreign_andeok_2024(n))
    r = client.get(f'{B}/summary', params={'year': '2024'})
    names = [i['name'] for i in r.json()['index']['foreign']['items']]
    record.same([ranked, 5 if ranked else 4], ['안덕면' in names, r.json()['index']['foreign']['count']], f'{n}건: 안덕면이 순위에 있다', resp=r)


def test_F6_format_before_region(client):
    """형식 오류(422)가 없는 조건(404)보다 먼저 나온다."""
    r = client.get(f'{B}/summary', params={'year': '24', 'dong': '없는동'})
    record.check(r, 422, kind='잘못된 입력', sample='연도 24 + 없는 읍면동')


def test_F6_dong_before_industry(client):
    """없는 읍면동이 없는 업종보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'dong': '없는동', 'industry': '없음'})
    record.check(r, 404, kind='없는 조건', sample='없는 읍면동 + 없는 업종', detail='없는 읍면동입니다: 없는동')


def test_F6_area_before_industry(client):
    """없는 권역이 없는 업종보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'area': '없는권역', 'industry': '없음'})
    record.check(r, 404, kind='없는 조건', sample='없는 권역 + 없는 업종', detail='없는 권역입니다: 없는권역')


def test_F6_sigungu_before_industry(client):
    """없는 시가 없는 업종보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'sigungu': '울릉군', 'industry': '없음'})
    record.check(r, 404, kind='없는 조건', sample='없는 시 + 없는 업종', detail='없는 시입니다: 울릉군')


def test_F6_industry_before_year(client):
    """없는 업종이 자료가 없는 연도보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'industry': '없음', 'year': '2030'})
    record.check(r, 404, kind='없는 조건', sample='없는 업종 + 없는 연도', detail='없는 업종입니다: 없음')


def test_F6_body_validation_before_condition(client, ai):
    """질문하기는 본문 형식 오류(422)가 없는 조건(404)보다 먼저 나온다."""
    r = client.post(CHAT, json={'dong': '없는동', 'messages': []})
    record.check(r, 422, kind='잘못된 입력', sample='빈 대화 + 없는 읍면동')


@pytest.mark.parametrize('params,label,area,sigungu', [({'sigungu': '제주시', 'dong': '안덕면'}, '제주시 + 안덕면', '서귀포시 서부지역', '서귀포시'),
                                                       ({'area': '제주시 동지역', 'dong': '안덕면'}, '제주시 동지역 + 안덕면', '서귀포시 서부지역', '서귀포시'),
                                                       ({'sigungu': '제주시', 'area': '서귀포시 동부지역'}, '제주시 + 서귀포시 동부지역', '서귀포시 동부지역', '서귀포시'),
                                                       ({'area': '없는권역', 'dong': '안덕면'}, '없는 권역 + 안덕면', '서귀포시 서부지역', '서귀포시')])
def test_F6_lower_level_wins(client, params, label, area, sigungu):
    """아래 단계(읍면동 → 권역 → 시)가 우선이다. 위 단계와 맞지 않아도 오류가 아니고 아래 단계에 맞춰 바꾼다."""
    r = client.get(f'{B}/summary', params=params)
    body = record.check(r, 200, sample=label)
    record.same([area, sigungu], [body['scope']['area'], body['scope']['sigungu']], f'{label}: 정리된 권역·시', resp=r)


# ───────── I. 전체 흐름 ─────────

def test_I1_first_visit_then_asks(client, ai):
    """사용자 순서: 선택지 → 분석 기간 전체 → 상세 → 인사이트 → 질문. 인사이트 프롬프트에 화면과 같은 숫자가 들어 있다."""
    record.check(client.get(f'{B}/options'), 200, sample='1 선택지')
    record.check(client.get(f'{B}/overview'), 200, sample='2 분석 기간 전체', total=sum(amount(months_of(y)) for y in ('2022', '2023', '2024', '2025')))
    summary = client.get(f'{B}/summary')
    record.check(summary, 200, sample='3 상세')
    record.check(client.get(f'{B}/insight'), 200, sample='4 인사이트', parsed=True)
    record.same(True, '"소비금액_억원": 7.2' in ai.prompts[-1] and '"전년_같은_기간_대비_증감률_퍼센트": 6.7' in ai.prompts[-1], '인사이트에 화면과 같은 숫자', resp=summary)
    ai.reply = '1~3월 소비가 늘었습니다.'
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='5 질문', answer='1~3월 소비가 늘었습니다.')
    record.same(True, '"소비금액_억원": 7.2' in ai.prompts[-1], '질문에도 같은 숫자', resp=summary)


def test_I1_picks_region_and_year(client, ai):
    """사용자 순서: 지역(안덕면)·연간(2024) 고르기 → 기간 화면 → 상세 → 인사이트. 숫자가 조건에 맞게 바뀐다."""
    params = {'dong': '안덕면', 'year': '2024'}
    andeok = amount(months_of('2024'), dongs=('안덕면',))
    o = client.get(f'{B}/overview', params=params)
    record.check(o, 200, sample='안덕면 2024년 기간 화면', total=andeok)
    s = client.get(f'{B}/summary', params=params)
    record.same([andeok, '서귀포시 서부지역'], [s.json()['kpi']['total'], s.json()['scope']['compareArea']], '상세 합계와 비교 권역', resp=s)
    client.get(f'{B}/insight', params=params)
    record.same(True, '"지역": "안덕면"' in ai.prompts[-1] and f'"소비금액_억원": {round(andeok / 1e8, 1)}' in ai.prompts[-1], '인사이트 조건과 숫자가 안덕면 2024년 기준', resp=s)


def test_I1_board_steps(client, ai):
    """보드 2페이지의 단계를 순서대로 실행해 기대 동작과 비교한다(서버를 다시 켜는 단계는 같은 DB로 다시 시작)."""
    record.run_steps(client, reset=lambda: None)


# ───────── J. 데이터베이스 ─────────

def _real_session_client(monkeypatch, session_local):
    from app import main as app_main
    from app.core import database
    monkeypatch.setattr(app_main, 'open_pool', lambda: None)
    monkeypatch.setattr(app_main, 'close_pool', lambda: None)
    app_main.app.dependency_overrides.clear()
    monkeypatch.setattr(database, 'SessionLocal', session_local)
    return record.Client(TestClient(app_main.app, raise_server_exceptions=False))


def test_J3_database_not_configured_is_503(monkeypatch):
    """DB 주소가 없으면 DB를 쓰는 API는 한국어 안내와 함께 503이다."""
    client = _real_session_client(monkeypatch, None)
    r = client.get(f'{B}/summary')
    body = record.check(r, 503, kind='DB 사용 불가', sample='DATABASE_URL 없음')
    record.same(True, 'DATABASE_URL' in body['detail'], '원인 안내', resp=r)


def test_J3_database_down_is_503(monkeypatch, tmp_path):
    """DB에 연결할 수 없으면 503이다(서버 오류 500이 아니다)."""
    engine = create_engine(f'sqlite:///{tmp_path / "missing" / "x.db"}')
    client = _real_session_client(monkeypatch, sessionmaker(bind=engine))
    for path in ('/options', '/overview', '/summary'):
        record.check(client.get(B + path), 503, kind='DB 사용 불가', sample=f'DB 연결 실패 {path}')
