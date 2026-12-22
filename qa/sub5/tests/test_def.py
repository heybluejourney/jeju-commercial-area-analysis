"""D(정렬·통계), E(연도 범위), F(한도·검사 순서), I(전체 흐름), J(DB) 항목."""

import pytest
from fastapi.testclient import TestClient
from qa_kit import record
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from exp import B, DEFAULT_ROWS, TOTAL, rows_of

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]


def names(body, key='byVisitorType'):
    return [i['name'] for i in body[key]['items']]


# ───────── D. 정렬과 통계 ─────────

def test_D4_sorted_by_real_change_desc(client):
    """그룹 비교는 실질 증감률이 큰 순서다(2024년 방문객 유형별: 내국인 -4.5, 도민 -8.2, 외국인 -9.1)."""
    r = client.get(f'{B}/summary')
    body = r.json()
    record.same(['내국인 관광객', '도민', '외국인 관광객'], names(body), '실질 증감이 큰 순서', resp=r)
    record.same([-4.5, -8.2, -9.1], [i['realPct'] for i in body['byVisitorType']['items']], '실질 증감률', resp=r)


def test_D4_low_count_group_goes_last(client):
    """이용건수가 적은 그룹은 증감률이 가장 커도 맨 뒤다(2022년 남원읍 숙박업: 외국인 12건, 실질 +90.9%)."""
    r = client.get(f'{B}/summary', params={'fromYear': 2021, 'toYear': 2022, 'dong': '남원읍', 'industry': '숙박업', 'region': '서귀포시'})
    items = r.json()['byVisitorType']['items']
    record.same(['도민', '내국인 관광객', '외국인 관광객'], [i['name'] for i in items], '외국인(12건)이 맨 뒤', resp=r)
    record.same([True], [i['lowCount'] for i in items if i['name'] == '외국인 관광객'], '이용건수 12건은 lowCount', resp=r)


def test_D4_no_rate_group_goes_last(client):
    """증감률이 없는 그룹(이용건수 10건 미만)은 맨 뒤다(2021년 남원읍 숙박업: 외국인 0건)."""
    r = client.get(f'{B}/summary', params={'fromYear': 2021, 'toYear': 2021, 'dong': '남원읍', 'industry': '숙박업', 'region': '서귀포시'})
    items = r.json()['byVisitorType']['items']
    record.same('외국인 관광객', items[-1]['name'], '증감률 없는 그룹이 맨 뒤', resp=r)
    record.same([None, None], [items[-1]['nominalPct'], items[-1]['realPct']], '증감률은 null', resp=r)


def test_D4_tie_order_is_stable_by_name(client):
    """증감률이 같은 그룹(2024년 읍면동 4곳 모두 실질 -6.0%)은 이름 순서로 늘 같게 나온다."""
    r = client.get(f'{B}/summary')
    got = names(r.json(), 'byDong')
    record.same(['남원읍', '성산읍', '애월읍', '한림읍'], got, '동점 읍면동 4곳의 순서', resp=r)


def test_D4_tie_order_does_not_change_between_calls(client):
    """같은 요청을 다시 보내도 동점 그룹의 순서가 바뀌지 않는다."""
    first = names(client.get(f'{B}/summary').json(), 'byIndustry')
    second = names(client.get(f'{B}/summary').json(), 'byIndustry')
    record.same(first, second, '업종 3곳(모두 동점)의 순서가 같다')


def test_D7_first_year_has_no_change(client):
    """첫 연도(전년 자료 없음)는 증감률이 null이고 금액과 물가지수만 있다."""
    r = client.get(f'{B}/summary', params={'fromYear': 2020, 'toYear': 2020})
    body = record.check(r, 200, sample='2020~2020')
    record.same([('2020', TOTAL['2020'], None, 100.0, None, None)], rows_of(body), '2020년 한 줄')


def test_D7_year_without_price(client):
    """물가가 없는 2025년은 물가 상승률·실질 증감이 null이고 명목은 계산한다."""
    r = client.get(f'{B}/summary', params={'toYear': 2025})
    body = record.check(r, 200, sample='2021~2025')
    record.same(('2025', TOTAL['2025'], 8.8, None, None, None), rows_of(body)[-1], '2025년 줄')
    record.same(True, any('물가' in n for n in body['notes']), '물가가 없다는 안내가 notes에 있다', resp=r)


def test_D7_single_year_range(client):
    """시작=끝 연도 하나만 골라도 계산된다."""
    r = client.get(f'{B}/summary', params={'fromYear': 2024, 'toYear': 2024})
    body = record.check(r, 200, sample='2024~2024')
    record.same([DEFAULT_ROWS[-1]], rows_of(body), '2024년 한 줄')


def test_D7_real_amount_not_divisible(client):
    """나누어떨어지지 않는 실질 금액(2021년 2,412,000,000 ÷ 1.05)도 맞게 계산한다."""
    body = client.get(f'{B}/summary').json()
    record.same(2297142857, round(body['years'][0]['realAmount']), '2021년 실질 금액 = 2,297,142,857.14…')


@pytest.mark.parametrize('name,amount', [('제주시', 1713600000), ('서귀포시', 734400000)])
def test_D7_region_totals(client, name, amount):
    """시·군별 합계(2024)가 읍면동 가중(제주시 7, 서귀포시 3)대로 나뉜다."""
    r = client.get(f'{B}/summary', params={'region': name})
    body = record.check(r, 200, sample=name)
    record.same(amount, body['years'][-1]['nominalAmount'], f'{name} 2024 합계', resp=r)


def test_D7_visitor_totals_add_up(client):
    """방문객 유형 3개의 2024년 합은 전체와 같다."""
    total = 0
    for visitor in ('도민', '내국인 관광객', '외국인 관광객'):
        total += client.get(f'{B}/summary', params={'visitorType': visitor}).json()['years'][-1]['nominalAmount']
    r = client.get(f'{B}/summary')
    record.same(TOTAL['2024'], total, '유형별 합 = 전체', resp=r)


def test_D6_combined_conditions(client):
    """조건을 4개 함께 넣으면(도민·음식점업·제주시·애월읍 포함 시·군) 손계산과 같다."""
    r = client.get(f'{B}/summary', params={'visitorType': '도민', 'industry': '음식점업', 'region': '제주시'})
    body = record.check(r, 200, sample='도민 + 음식점업 + 제주시')
    record.same([('2021', 184800000, 10.0, 105.0, 5.0, 4.8), ('2022', 203280000, 10.0, 110.0, 4.8, 5.0),
                 ('2023', 182952000, -10.0, 110.0, 0.0, -10.0), ('2024', 184800000, 1.0, 121.0, 10.0, -8.2)], rows_of(body), '연도별 4행')
    record.same(['도민', '내국인 관광객', '외국인 관광객'] if False else sorted(names(body)), sorted(['도민', '내국인 관광객', '외국인 관광객']), '방문객 유형 비교는 조건과 무관하게 3개')


# ───────── E. 연도 범위 ─────────

@pytest.mark.parametrize('year,status', [(2019, 422), (2020, 200), (2025, 200), (2026, 404)])
def test_E1_year_edges(client, year, status):
    """고를 수 있는 연도는 2020~2025다. 앞뒤 경계 1년씩을 본다."""
    r = client.get(f'{B}/summary', params={'fromYear': year, 'toYear': year} if year >= 2020 else {'fromYear': year})
    record.check(r, status, kind=None if status == 200 else ('잘못된 입력' if status == 422 else '없는 조건'), sample=f'{year}년')


def test_E1_reversed_years_are_swapped(client):
    """시작이 끝보다 크면 두 값을 바꿔 조회한다."""
    a = client.get(f'{B}/summary', params={'fromYear': 2024, 'toYear': 2021}).json()
    b = client.get(f'{B}/summary', params={'fromYear': 2021, 'toYear': 2024}).json()
    r = client.get(f'{B}/summary', params={'fromYear': 2024, 'toYear': 2021})
    record.same(rows_of(b), rows_of(a), '거꾸로 넣어도 같은 결과', resp=r)


# ───────── F. 한도와 검사 순서 ─────────

def _count_sql(n):
    """남원읍·숙박업·외국인 관광객의 2024년 이용건수 합을 n으로 맞춘다(1월 한 행에 n, 나머지 0)."""
    return ["UPDATE sub1_card_consumption_monthly SET use_count = 0 WHERE visitor_type = '외국인 관광객' AND adm_dong_code = '5013025000' AND industry_name = '숙박업' AND year_month LIKE '2024%'",
            f"UPDATE sub1_card_consumption_monthly SET use_count = {n} WHERE visitor_type = '외국인 관광객' AND adm_dong_code = '5013025000' AND industry_name = '숙박업' AND year_month = '202401'"]


@pytest.mark.parametrize('n,low,rate', [(29, True, True), (30, False, True), (9, True, False), (10, True, True)])
def test_F1_count_thresholds(client_with_data, n, low, rate):
    """이용건수 30건 미만이면 lowCount, 10건 미만이면 증감률이 없다(딱 맞는 값과 1 모자란 값)."""
    client = client_with_data(*_count_sql(n))
    r = client.get(f'{B}/summary', params={'dong': '남원읍', 'industry': '숙박업', 'region': '서귀포시'})
    item = next(i for i in r.json()['byVisitorType']['items'] if i['name'] == '외국인 관광객')
    record.same(n, item['useCount'], f'이용건수 {n}건', resp=r)
    record.same(low, item['lowCount'], f'{n}건: lowCount', resp=r)
    record.same(rate, item['nominalPct'] is not None, f'{n}건: 증감률이 있다', resp=r)


def test_F6_year_validation_before_condition_check(client):
    """연도 형식 오류(422)가 없는 조건(404)보다 먼저 나온다."""
    r = client.get(f'{B}/summary', params={'fromYear': 2019, 'visitorType': '없음'})
    record.check(r, 422, kind='잘못된 입력', sample='2019년 + 없는 유형')


def test_F6_year_range_before_visitor(client):
    """카드 자료가 없는 연도(404)가 없는 방문객 유형(404)보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'toYear': 2026, 'visitorType': '없음'})
    body = record.check(r, 404, kind='없는 조건', sample='2026년 + 없는 유형')
    record.same(True, '2026년' in body['detail'], '연도 안내가 먼저', resp=r)


def test_F6_visitor_before_industry(client):
    """없는 방문객 유형이 없는 업종보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'visitorType': '없음', 'industry': '없음'})
    body = record.check(r, 404, kind='없는 조건', sample='없는 유형 + 없는 업종')
    record.same(True, '방문객 유형' in body['detail'], '방문객 유형 안내가 먼저', resp=r)


def test_F6_industry_before_region(client):
    """없는 업종이 없는 시·군보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'industry': '없음', 'region': '울릉군'})
    body = record.check(r, 404, kind='없는 조건', sample='없는 업종 + 없는 시·군')
    record.same(True, '업종' in body['detail'], '업종 안내가 먼저', resp=r)


def test_F6_region_before_dong(client):
    """없는 시·군이 없는 읍면동보다 먼저 안내된다."""
    r = client.get(f'{B}/summary', params={'region': '울릉군', 'dong': '없는동'})
    body = record.check(r, 404, kind='없는 조건', sample='없는 시·군 + 없는 읍면동')
    record.same(True, '시·군' in body['detail'], '시·군 안내가 먼저', resp=r)


def test_F6_body_validation_before_condition(client, ai):
    """질문하기는 본문 형식 오류(422)가 없는 조건(404)보다 먼저 나온다."""
    r = client.post(CHAT, json={'visitorType': '없음', 'messages': []})
    record.check(r, 422, kind='잘못된 입력', sample='빈 대화 + 없는 유형')


def test_F6_dong_region_mismatch(client):
    """시·군과 맞지 않는 읍면동은 404다."""
    r = client.get(f'{B}/summary', params={'region': '서귀포시', 'dong': '애월읍'})
    record.check(r, 404, kind='없는 조건', sample='서귀포시 + 애월읍')


# ───────── I. 전체 흐름 ─────────

def test_I1_resident_reads_then_asks(client, ai):
    """사용자 순서: 선택지 → 요약 → 소비자동향 → 조건별 요약 → 질문. 조건별 요약·질문 프롬프트에 화면과 같은 숫자가 들어 있다."""
    record.check(client.get(f'{B}/options'), 200, sample='1 선택지')
    summary = client.get(f'{B}/summary')
    body = record.check(summary, 200, sample='2 요약', kpi={'year': '2024', 'nominalPct': 3.4, 'pricePct': 10.0, 'realPct': -6.0})
    record.check(client.get(f'{B}/survey'), 200, sample='3 소비자동향')
    insight = client.get(f'{B}/insight')
    ibody = record.check(insight, 200, sample='4 조건별 요약', parsed=True)
    record.same(True, '2024년에 명목 +3.4%, 물가 +10.0%, 실질 -6.0%' in ibody['summary'], '조건별 요약에 화면과 같은 숫자', resp=insight)
    ai.reply = '실질로는 줄었습니다.'
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='5 질문', answer='실질로는 줄었습니다.')
    record.same(True, '2024년 명목 +3.4% 물가 +10.0% 실질 -6.0%' in ai.prompts[-1], '질문에도 같은 숫자', resp=summary)


def test_I1_changes_condition_and_rereads(client, ai):
    """사용자 순서: 조건 바꾸기(도민) → 요약 → 조건별 요약. 숫자가 바뀐다."""
    summary = client.get(f'{B}/summary', params={'visitorType': '도민'})
    record.check(summary, 200, sample='도민으로 바꿔 조회', kpi={'year': '2024', 'nominalPct': 1.0, 'pricePct': 10.0, 'realPct': -8.2})
    insight = client.get(f'{B}/insight', params={'visitorType': '도민'})
    record.same(True, '2024년에 명목 +1.0%, 물가 +10.0%, 실질 -8.2%' in insight.json()['summary'], '조건별 요약 숫자가 도민 기준', resp=summary)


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
    body = record.check(client.get(f'{B}/summary'), 503, kind='DB 사용 불가', sample='DATABASE_URL 없음')
    record.same(True, 'DATABASE_URL' in body['detail'], '원인 안내', resp=client.get(f'{B}/summary'))


def test_J3_database_down_is_503(monkeypatch, tmp_path):
    """DB에 연결할 수 없으면 503이다(서버 오류 500이 아니다)."""
    engine = create_engine(f'sqlite:///{tmp_path / "missing" / "x.db"}')
    client = _real_session_client(monkeypatch, sessionmaker(bind=engine))
    for path in ('/options', '/summary', '/survey'):
        record.check(client.get(B + path), 503, kind='DB 사용 불가', sample=f'DB 연결 실패 {path}')


# ───────── 소비자동향 상관(통계)과 이상치 ─────────

def test_D7_correlation_needs_enough_pairs(client_with_data):
    """두 값이 모두 있는 달이 10개 미만이면 상관은 내지 않는다(r이 null)."""
    client = client_with_data("DELETE FROM sub5_consumer_survey_monthly WHERE indicator = '소비자심리지수' AND year_month NOT IN ('202301', '202302', '202303', '202304', '202305')")
    r = client.get(f'{B}/survey')
    got = {(c['indicator'], c['scope']): [c['n'], c['r']] for c in r.json()['correlations']}
    record.same([5, None], got[('소비자심리지수', '전체 기간')], '5개월이면 r이 null', resp=r)
    record.same([24, -1.0], got[('소비지출전망CSI', '전체 기간')], '다른 지표는 그대로', resp=r)


def test_D7_covid_years_excluded_from_second_correlation(client):
    """코로나(2020~2021) 제외 상관은 2021년 달을 뺀다(전체 47개월 → 35개월)."""
    r = client.get(f'{B}/survey')
    got = {(c['indicator'], c['scope']): c['n'] for c in r.json()['correlations']}
    record.same([47, 35], [got[('소비자심리지수', '전체 기간')], got[('소비자심리지수', '코로나(2020~2021) 제외')]], '소비자심리지수 달 수', resp=r)


def test_D7_outlier_rows_are_excluded(client):
    """이상치로 표시된 행(2022-01 도민 소매업 애월읍, 금액 약 1조)은 합계에 들어가지 않는다."""
    r = client.get(f'{B}/summary', params={'fromYear': 2022, 'toYear': 2022})
    record.same(TOTAL['2022'], r.json()['years'][0]['nominalAmount'], '2022년 합계에 이상치 없음', resp=r)
    r = client.get(f'{B}/survey')
    record.same(True, all(abs(p['residentCardYoyPct']) < 11 for p in r.json()['points']), '소비자동향 비교에도 이상치 없음', resp=r)


def test_I1_board_steps(client, ai):
    """보드 2페이지의 단계를 순서대로 실행해 기대 동작과 비교한다(서버를 다시 켜는 단계는 같은 DB로 다시 시작)."""
    record.run_steps(client, reset=lambda: None)


def _only_sentiment_months(months):
    keep = ', '.join(f"'{m}'" for m in months)
    return f"DELETE FROM sub5_consumer_survey_monthly WHERE indicator = '소비자심리지수' AND year_month NOT IN ({keep})"


@pytest.mark.parametrize('extra,expect_r', [(4, None), (5, 1.0)], ids=['9pairs', '10pairs'])
def test_F1_correlation_needs_10_pairs(client_with_data, extra, expect_r):
    """두 값이 모두 있는 달이 9개면 상관을 내지 않고 10개면 낸다."""
    months = [f'2022{m:02d}' for m in (1, 2, 3, 4, 6)][:5] + [f'2023{m:02d}' for m in range(1, extra + 1)]
    client = client_with_data(_only_sentiment_months(months))
    r = client.get(f'{B}/survey')
    got = {(c['indicator'], c['scope']): [c['n'], c['r']] for c in r.json()['correlations']}
    record.same([len(months), expect_r], got[('소비자심리지수', '전체 기간')], f'{len(months)}개월', resp=r)


@pytest.mark.parametrize('months,text', [(5, '2022년 평균 없음(5개월뿐)'), (6, '2022년 120.0(6개월)')], ids=['5months', '6months'])
def test_F1_sentiment_yearly_average_needs_6_months(client_with_data, ai, months, text):
    """연도별 소비자심리 평균은 값이 있는 달이 6개월 이상일 때만 질문하기 프롬프트에 넣는다."""
    keep = [f'2022{m:02d}' for m in (1, 2, 3, 4, 6, 7)][:months]
    client = client_with_data("DELETE FROM sub5_consumer_survey_monthly WHERE indicator = '소비자심리지수' AND year_month LIKE '2022%' AND year_month NOT IN (" + ', '.join(f"'{m}'" for m in keep) + ')')
    r = client.post(f'{B}/chat', json={'messages': [{'role': 'user', 'content': '소비자심리를 알려 줘'}]})
    record.check(r, 200, sample=f'{months}개월')
    record.same(True, text in ai.prompts[-1], f'질문하기 프롬프트에 {text!r}', resp=r)
