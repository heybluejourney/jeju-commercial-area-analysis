"""sub4 service 계산 테스트.

실행 (저장소 루트에서): python -m pytest backend/tests/sub4 -v

1. 순수 계산: 가짜 합계 행으로 calc_summary 의 비율·정렬·KPI 를 확인한다 (DB 필요 없음).
2. 샘플 일치: data/processed/sub4 CSV 로 계산한 결과가 화면 샘플(sampleData.js)과 같은지 확인한다.
3. 실제 DB: 전체 기간 시간대 합계 18,904,041(백만원), 최근 월 202609 를 확인한다.
   DATABASE_URL 이 없거나 DB 에 연결할 수 없으면 건너뛴다(접속 정보는 출력하지 않는다).
"""

import csv
import json
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.services import sub4 as service

ROOT_DIR = Path(__file__).resolve().parents[3]
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub4'
SAMPLE_JS = ROOT_DIR / 'frontend' / 'js' / 'sub4' / 'sampleData.js'

EXPECTED_TOTAL = 18_904_041   # 전체 기간 시간대 합계 (백만원)
EXPECTED_LATEST = '202609'


# ───────── 1. 순수 계산 ─────────

def _trend(year_month, amount, weekday_holidays, holidays=None):
    return {
        'year_month': year_month,
        'amount_million': amount,
        'holiday_count': weekday_holidays if holidays is None else holidays,
        'weekday_holiday_count': weekday_holidays,
    }


TIME_ROWS = [   # 일부러 순서를 섞어 둔다
    {'time_type': '밤', 'amount_million': 100},
    {'time_type': '오전', 'amount_million': 200},
    {'time_type': '오후', 'amount_million': 400},
    {'time_type': '저녁', 'amount_million': 200},
    {'time_type': '점심', 'amount_million': 100},
]
USER_AGE_ROWS = [   # 합계 1,000. 법인·중국은 연령 미제공이라 '알수없음' 한 행뿐
    {'user_type': '중국', 'age_range': '알수없음', 'amount_million': 50},
    {'user_type': '제주도민', 'age_range': '50대', 'amount_million': 300},
    {'user_type': '제주도민', 'age_range': '20대', 'amount_million': 100},
    {'user_type': '법인', 'age_range': '알수없음', 'amount_million': 350},
    {'user_type': '내국인', 'age_range': '30대', 'amount_million': 200},
]
TREND_ROWS = [   # 2025년 월평균 100 → 지수 = 금액
    _trend('202502', 90, 0),
    _trend('202501', 120, 2),
    _trend('202503', 80, 0),
    _trend('202504', 110, 3),
    _trend('202505', 100, 1),
    _trend('202506', 100, 0, holidays=2),   # 주말 공휴일만 있는 달은 "적은 달"
]


def test_year_to_months():
    assert service.year_to_months(None) is None
    assert service.year_to_months('') is None
    months = service.year_to_months('2025')
    assert months[0] == '202501' and months[-1] == '202512' and len(months) == 12


def test_hourly_order_and_ratio():
    result = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, TREND_ROWS)
    assert [item.time_type for item in result.hourly] == ['오전', '점심', '오후', '저녁', '밤']
    assert [item.ratio for item in result.hourly] == [20.0, 10.0, 40.0, 20.0, 10.0]
    assert sum(item.ratio for item in result.hourly) == pytest.approx(100)


def test_user_age_keeps_rows_as_is_and_sorts():
    result = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, TREND_ROWS)
    # 원본에 없는 조합을 채우지 않는다 (5행 그대로), 유형 → 연령 순서로 정렬
    assert [(item.user_type, item.age_range) for item in result.user_age] == [
        ('제주도민', '20대'), ('제주도민', '50대'), ('내국인', '30대'), ('법인', '알수없음'), ('중국', '알수없음'),
    ]
    assert result.user_age[3].ratio == 35.0


def test_kpi():
    kpi = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, TREND_ROWS).kpi
    assert kpi.top_time.time_type == '오후' and kpi.top_time.ratio == 40.0
    # 알수없음(40%)이 가장 크지만 최다 연령대에서는 뺀다
    assert kpi.top_age.age_range == '50대' and kpi.top_age.ratio == 30.0
    assert kpi.unknown_age_ratio == 40.0
    assert kpi.resident_ratio == 40.0


def test_holiday_gap():
    gap = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, TREND_ROWS).kpi.holiday_gap
    assert gap.many_months == 2 and gap.many_index == 115.0   # 120, 110
    assert gap.few_months == 3 and gap.few_index == 90.0      # 90, 80, 100
    assert gap.gap == 25.0


def test_holiday_gap_none_when_group_empty():
    trend = [_trend('202501', 100, 1), _trend('202502', 100, 0)]
    gap = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, trend).kpi.holiday_gap
    assert gap.many_index is None and gap.gap is None and gap.few_months == 1


def test_response_is_camel_case():
    body = service.calc_summary(TIME_ROWS, USER_AGE_ROWS, TREND_ROWS).model_dump(by_alias=True)
    assert set(body) == {'hourly', 'userAge', 'trend', 'kpi'}
    assert set(body['hourly'][0]) == {'timeType', 'amountMillion', 'ratio'}
    assert set(body['trend'][0]) == {'yearMonth', 'amountMillion', 'holidayCount', 'weekdayHolidayCount'}
    assert set(body['kpi']['holidayGap']) == {'manyIndex', 'fewIndex', 'gap', 'manyMonths', 'fewMonths'}


def test_get_summary_passes_months_to_repository(monkeypatch):
    called = {}

    def fake(name, rows):
        def inner(session, months=None):
            called[name] = months
            return rows
        return inner

    monkeypatch.setattr(service.repository, 'sum_by_time', fake('time', TIME_ROWS))
    monkeypatch.setattr(service.repository, 'sum_by_user_age', fake('user_age', USER_AGE_ROWS))
    monkeypatch.setattr(service.repository, 'monthly_trend_with_holiday', fake('trend', TREND_ROWS))

    service.get_summary(session=None, year='2025')
    assert called['time'] == called['user_age'] == called['trend'] == service.year_to_months('2025')

    service.get_summary(session=None, year=None)
    assert called['time'] is None and called['trend'] is None


def test_get_summary_raises_when_no_data(monkeypatch):
    monkeypatch.setattr(service.repository, 'sum_by_time', lambda session, months=None: [])
    monkeypatch.setattr(service.repository, 'sum_by_user_age', lambda session, months=None: [])
    monkeypatch.setattr(service.repository, 'monthly_trend_with_holiday', lambda session, months=None: [])
    with pytest.raises(service.NoDataError):
        service.get_summary(session=None, year='2030')


# ───────── 2. 화면 샘플과 같은 값인지 ─────────

def _rows_from_processed_csv(year=None):
    """가공 CSV 를 repository 가 돌려주는 모양(GROUP BY 합계)으로 만든다."""
    with open(PROCESSED_DIR / 'card_time.csv', encoding='utf-8-sig') as file:
        card = [row for row in csv.DictReader(file) if year is None or row['year_month'].startswith(year)]
    with open(PROCESSED_DIR / 'holidays_monthly.csv', encoding='utf-8-sig') as file:
        holidays = {row['year_month']: row for row in csv.DictReader(file)}

    by_time, by_user_age, by_month = Counter(), Counter(), Counter()
    for row in card:
        amount = int(row['amount_million'])
        by_time[row['time_type']] += amount
        by_user_age[(row['user_type'], row['age_range'])] += amount
        by_month[row['year_month']] += amount
    time_rows = [{'time_type': key, 'amount_million': value} for key, value in by_time.items()]
    user_age_rows = [{'user_type': u, 'age_range': a, 'amount_million': value} for (u, a), value in by_user_age.items()]
    trend_rows = [
        {'year_month': ym, 'amount_million': value,
         'holiday_count': int(holidays[ym]['holiday_count']), 'weekday_holiday_count': int(holidays[ym]['weekday_holiday_count'])}
        for ym, value in by_month.items() if ym in holidays
    ]
    return time_rows, user_age_rows, trend_rows


def _load_sample():
    text_js = SAMPLE_JS.read_text(encoding='utf-8')
    start = text_js.index('export const SAMPLE_RESPONSES = ') + len('export const SAMPLE_RESPONSES = ')
    return json.loads(text_js[start:].rstrip().rstrip(';'))


@pytest.mark.skipif(not (PROCESSED_DIR / 'card_time.csv').exists(), reason='data/processed/sub4 가공 파일이 없습니다.')
@pytest.mark.parametrize('year', [None, '2025', '2026'])
def test_matches_frontend_sample(year):
    sample = _load_sample()[year or 'all']
    result = service.calc_summary(*_rows_from_processed_csv(year)).model_dump(by_alias=True)
    assert result == sample


# ───────── 3. 실제 DB ─────────

@pytest.fixture(scope='module')
def db_session():
    from app.core import database
    from app.core.config import settings

    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 DB 테스트를 건너뜁니다.')
    database.open_pool()
    session = database.SessionLocal()
    try:
        session.execute(text('SELECT 1'))
    except OperationalError:
        session.close()
        database.close_pool()
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')
    yield session
    session.rollback()
    session.close()
    database.close_pool()


def test_db_total_and_latest_month(db_session):
    result = service.get_summary(db_session)
    assert sum(item.amount_million for item in result.hourly) == EXPECTED_TOTAL
    assert result.trend[-1].year_month == EXPECTED_LATEST
    assert sum(item.amount_million for item in result.user_age) == EXPECTED_TOTAL
    assert {item.user_type for item in result.user_age} == set(service.USER_ORDER)


def test_db_year_filter(db_session):
    result = service.get_summary(db_session, '2026')
    assert {item.year_month[:4] for item in result.trend} == {'2026'}
    assert result.trend[-1].year_month == EXPECTED_LATEST


def test_db_unknown_year(db_session):
    with pytest.raises(service.NoDataError):
        service.get_summary(db_session, '2030')
