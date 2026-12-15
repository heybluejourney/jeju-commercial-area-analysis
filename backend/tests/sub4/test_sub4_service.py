"""sub4 service 계산 테스트.

실행 (저장소 루트에서): python -m pytest backend/tests/sub4 -v

1. 순수 계산: 가짜 합계 행으로 calc_summary 의 비율·정렬·KPI·이용자 구분 × 시간대·연령대 × 시간대를 확인한다 (DB 필요 없음).
2. 샘플 일치: data/processed/sub4 CSV 로 계산한 결과가 화면 샘플(sampleData.js)과 같은지 확인한다.
3. 실제 DB: 법인 제외 전체 기간 시간대 합계 13,566,435(백만원), 최근 월 202609, 방문객 유형별 합계를 확인한다.
   (원본 전체 18,904,041 - 법인 5,337,606 = 13,566,435)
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

EXPECTED_TOTAL = 13_566_435   # 법인 제외 전체 기간 시간대 합계 (백만원) = 18,904,041 - 법인 5,337,606
EXPECTED_LATEST = '202609'


# ───────── 1. 순수 계산 ─────────

def _trend(year_month, amount, weekday_holidays, holidays=None):
    return {
        'year_month': year_month,
        'amount_million': amount,
        'holiday_count': weekday_holidays if holidays is None else holidays,
        'weekday_holiday_count': weekday_holidays,
    }


TIME_ROWS = [   # 일부러 순서를 섞어 둔다. 법인을 뺀 합계 1,000 (repository 가 법인을 빼고 준 값)
    {'time_type': '밤', 'amount_million': 100},
    {'time_type': '오전', 'amount_million': 200},
    {'time_type': '오후', 'amount_million': 400},
    {'time_type': '저녁', 'amount_million': 200},
    {'time_type': '점심', 'amount_million': 100},
]
USER_AGE_ROWS = [   # 원본 유형 그대로. 법인 제외 합계 1,000. 외국인은 연령 미제공이라 '알수없음' 한 행뿐
    {'user_type': '중국', 'age_range': '알수없음', 'amount_million': 150},
    {'user_type': '제주도민', 'age_range': '50대', 'amount_million': 300},
    {'user_type': '일본', 'age_range': '알수없음', 'amount_million': 100},
    {'user_type': '제주도민', 'age_range': '20대', 'amount_million': 100},
    {'user_type': '법인', 'age_range': '알수없음', 'amount_million': 350},   # 혹시 들어와도 빠져야 한다
    {'user_type': '기타외국', 'age_range': '알수없음', 'amount_million': 50},
    {'user_type': '동남아', 'age_range': '알수없음', 'amount_million': 50},
    {'user_type': '내국인', 'age_range': '30대', 'amount_million': 250},
]
USER_TIME_ROWS = [   # 원본 유형 그대로, 순서를 섞어 둔다. 도민 400 / 내국인 250 / 외국인 350, 법인은 빠져야 한다
    {'user_type': '일본', 'time_type': '저녁', 'amount_million': 100},
    {'user_type': '제주도민', 'time_type': '오후', 'amount_million': 200},
    {'user_type': '법인', 'time_type': '오후', 'amount_million': 999},
    {'user_type': '내국인', 'time_type': '밤', 'amount_million': 50},
    {'user_type': '중국', 'time_type': '저녁', 'amount_million': 50},
    {'user_type': '제주도민', 'time_type': '오전', 'amount_million': 80},
    {'user_type': '동남아', 'time_type': '오전', 'amount_million': 100},
    {'user_type': '내국인', 'time_type': '점심', 'amount_million': 50},
    {'user_type': '중국', 'time_type': '밤', 'amount_million': 50},
    {'user_type': '제주도민', 'time_type': '저녁', 'amount_million': 120},
    {'user_type': '기타외국', 'time_type': '오전', 'amount_million': 50},
    {'user_type': '내국인', 'time_type': '오후', 'amount_million': 150},
]
AGE_TIME_ROWS = [   # 순서를 섞어 둔다. '알수없음'은 히트맵에서 빠져야 한다
    {'age_range': '50대', 'time_type': '오후', 'amount_million': 150},
    {'age_range': '알수없음', 'time_type': '오전', 'amount_million': 350},
    {'age_range': '20대', 'time_type': '저녁', 'amount_million': 140},
    {'age_range': '30대', 'time_type': '저녁', 'amount_million': 250},
    {'age_range': '50대', 'time_type': '오전', 'amount_million': 90},
    {'age_range': '20대', 'time_type': '오후', 'amount_million': 60},
    {'age_range': '50대', 'time_type': '점심', 'amount_million': 60},
]
TREND_ROWS = [   # 2025년 월평균 100 → 지수 = 금액
    _trend('202502', 90, 0),
    _trend('202501', 120, 2),
    _trend('202503', 80, 0),
    _trend('202504', 110, 3),
    _trend('202505', 100, 1),
    _trend('202506', 100, 0, holidays=2),   # 주말 공휴일만 있는 달은 "적은 달"
]


def _summary(time=None, user_age=None, trend=None, user_time=None, age_time=None):
    """calc_summary 를 가짜 행으로 부른다. 넘기지 않은 인자는 위의 기본 가짜 행을 쓴다."""
    return service.calc_summary(
        TIME_ROWS if time is None else time,
        USER_AGE_ROWS if user_age is None else user_age,
        TREND_ROWS if trend is None else trend,
        USER_TIME_ROWS if user_time is None else user_time,
        AGE_TIME_ROWS if age_time is None else age_time,
    )


def test_year_to_months():
    assert service.year_to_months(None) is None
    assert service.year_to_months('') is None
    months = service.year_to_months('2025')
    assert months[0] == '202501' and months[-1] == '202512' and len(months) == 12


def test_hourly_order_and_ratio():
    result = _summary()
    assert [item.time_type for item in result.hourly] == ['오전', '점심', '오후', '저녁', '밤']
    assert [item.ratio for item in result.hourly] == [20.0, 10.0, 40.0, 20.0, 10.0]
    assert sum(item.ratio for item in result.hourly) == pytest.approx(100)


def test_user_group_map_covers_source_types():
    # 원본 7개 = 매핑 6개 + 제외 1개 (빠지거나 겹치는 유형이 없다)
    from app.models.sub4 import USER_TYPES
    assert set(service.USER_GROUP_MAP) | set(service.EXCLUDED_USER_TYPES) == set(USER_TYPES)
    assert not set(service.USER_GROUP_MAP) & set(service.EXCLUDED_USER_TYPES)
    assert set(service.USER_GROUP_MAP.values()) == set(service.USER_ORDER)


def test_user_age_groups_into_three_and_sorts():
    result = _summary()
    # 3개 구분으로 묶고 법인은 뺀다. 원본에 없는 조합을 채우지 않는다. 구분 → 연령 순서로 정렬
    assert [(item.user_type, item.age_range) for item in result.user_age] == [
        ('도민', '20대'), ('도민', '50대'), ('내국인 관광객', '30대'), ('외국인 관광객', '알수없음'),
    ]
    foreign = result.user_age[3]
    assert foreign.amount_million == 350 and foreign.ratio == 35.0   # 중국 150 + 일본 100 + 기타외국 50 + 동남아 50
    assert '법인' not in {item.user_type for item in result.user_age}
    assert sum(item.amount_million for item in result.user_age) == 1000
    assert sum(item.ratio for item in result.user_age) == pytest.approx(100)


def test_unmapped_user_type_kept_and_sorted_last():
    rows = [{'user_type': '신규유형', 'age_range': '알수없음', 'amount_million': 10},
            {'user_type': '제주도민', 'age_range': '30대', 'amount_million': 10}]
    result = _summary(user_age=rows)
    assert [item.user_type for item in result.user_age] == ['도민', '신규유형']


def test_user_time_groups_and_ratio_within_group():
    result = _summary()
    # 구분 → 시간대(오전~밤) 순서, 원본에 없는 조합은 채우지 않는다, 법인은 빠진다
    assert [(item.user_type, item.time_type, item.ratio) for item in result.user_time] == [
        ('도민', '오전', 20.0), ('도민', '오후', 50.0), ('도민', '저녁', 30.0),
        ('내국인 관광객', '점심', 20.0), ('내국인 관광객', '오후', 60.0), ('내국인 관광객', '밤', 20.0),
        ('외국인 관광객', '오전', 42.86), ('외국인 관광객', '저녁', 42.86), ('외국인 관광객', '밤', 14.29),
    ]
    # 외국인 관광객 오전 = 동남아 100 + 기타외국 50, 저녁 = 일본 100 + 중국 50
    foreign = {item.time_type: item.amount_million for item in result.user_time if item.user_type == '외국인 관광객'}
    assert foreign == {'오전': 150, '저녁': 150, '밤': 50}
    # 구분마다 비율 합이 100 (반올림 오차만 허용)
    for user in service.USER_ORDER:
        assert sum(item.ratio for item in result.user_time if item.user_type == user) == pytest.approx(100, abs=0.02)
    assert '법인' not in {item.user_type for item in result.user_time}
    assert sum(item.amount_million for item in result.user_time) == 1000


def test_age_time_excludes_unknown_and_ratio_within_age():
    result = _summary()
    # 연령대(10대 → 70대 이상) → 시간대(오전~밤) 순서, '알수없음'은 빠진다, 원본에 없는 조합은 채우지 않는다
    assert [(item.age_range, item.time_type, item.ratio) for item in result.age_time] == [
        ('20대', '오후', 30.0), ('20대', '저녁', 70.0),
        ('30대', '저녁', 100.0),
        ('50대', '오전', 30.0), ('50대', '점심', 20.0), ('50대', '오후', 50.0),
    ]
    assert service.UNKNOWN_AGE not in {item.age_range for item in result.age_time}
    for age in {item.age_range for item in result.age_time}:
        assert sum(item.ratio for item in result.age_time if item.age_range == age) == pytest.approx(100)
    assert sum(item.amount_million for item in result.age_time) == 750   # 알수없음 350 제외


def test_second_time():
    kpi = _summary().kpi
    # 오전·저녁이 200 으로 같으면 시간대 순서상 앞선 오전이 2위
    assert kpi.second_time.time_type == '오전' and kpi.second_time.ratio == 20.0
    one = _summary(time=[{'time_type': '밤', 'amount_million': 10}], user_age=[], trend=[], user_time=[], age_time=[]).kpi
    assert one.top_time.time_type == '밤' and one.second_time is None


def test_kpi():
    kpi = _summary().kpi
    assert kpi.top_time.time_type == '오후' and kpi.top_time.ratio == 40.0
    # 알수없음(35%)이 가장 크지만 최다 연령대에서는 뺀다
    assert kpi.top_age.age_range == '50대' and kpi.top_age.ratio == 30.0
    assert kpi.unknown_age_ratio == 35.0
    assert kpi.resident_ratio == 40.0   # 도민 400 / 법인 제외 합계 1,000


def test_holiday_gap():
    gap = _summary().kpi.holiday_gap
    assert gap.many_months == 2 and gap.many_index == 115.0   # 120, 110
    assert gap.few_months == 3 and gap.few_index == 90.0      # 90, 80, 100
    assert gap.gap == 25.0


def test_holiday_gap_none_when_group_empty():
    trend = [_trend('202501', 100, 1), _trend('202502', 100, 0)]
    gap = _summary(trend=trend).kpi.holiday_gap
    assert gap.many_index is None and gap.gap is None and gap.few_months == 1


def test_response_is_camel_case():
    body = _summary().model_dump(by_alias=True)
    assert set(body) == {'hourly', 'userAge', 'userTime', 'ageTime', 'trend', 'kpi'}
    assert set(body['ageTime'][0]) == {'ageRange', 'timeType', 'amountMillion', 'ratio'}
    assert set(body['hourly'][0]) == {'timeType', 'amountMillion', 'ratio'}
    assert set(body['userTime'][0]) == {'userType', 'timeType', 'amountMillion', 'ratio'}
    assert set(body['kpi']['secondTime']) == {'timeType', 'ratio'}
    assert set(body['trend'][0]) == {'yearMonth', 'amountMillion', 'holidayCount', 'weekdayHolidayCount'}
    assert set(body['kpi']['holidayGap']) == {'manyIndex', 'fewIndex', 'gap', 'manyMonths', 'fewMonths'}


def test_get_summary_passes_months_to_repository(monkeypatch):
    called = {}

    def fake(name, rows):
        def inner(session, months=None, exclude_user_types=None, include_user_types=None):
            called[name] = months
            called[f'{name}_exclude'] = exclude_user_types
            called[f'{name}_include'] = include_user_types
            return rows
        return inner

    monkeypatch.setattr(service.repository, 'sum_by_time', fake('time', TIME_ROWS))
    monkeypatch.setattr(service.repository, 'sum_by_user_age', fake('user_age', USER_AGE_ROWS))
    monkeypatch.setattr(service.repository, 'monthly_trend_with_holiday', fake('trend', TREND_ROWS))
    monkeypatch.setattr(service.repository, 'sum_by_user_time', fake('user_time', USER_TIME_ROWS))
    monkeypatch.setattr(service.repository, 'sum_by_age_time', fake('age_time', AGE_TIME_ROWS))

    service.get_summary(session=None, year='2025')
    assert (called['time'] == called['user_age'] == called['trend'] == called['user_time'] == called['age_time']
            == service.year_to_months('2025'))
    # 다섯 조회 모두 법인 제외 목록을 받는다
    assert (called['time_exclude'] == called['user_age_exclude'] == called['trend_exclude']
            == called['user_time_exclude'] == called['age_time_exclude'] == ('법인',))

    # 방문객 유형 '전체'면 좁히지 않는다
    assert called['time_include'] is None and called['age_time_include'] is None

    service.get_summary(session=None, year=None)
    assert called['time'] is None and called['trend'] is None


QUERY_NAMES = ('sum_by_time', 'sum_by_user_age', 'monthly_trend_with_holiday', 'sum_by_user_time', 'sum_by_age_time')


def test_visitor_to_user_types():
    assert service.visitor_to_user_types(None) is None
    assert service.visitor_to_user_types('전체') is None
    assert service.visitor_to_user_types('도민') == ('제주도민',)
    assert service.visitor_to_user_types('내국인 관광객') == ('내국인',)
    assert service.visitor_to_user_types('외국인 관광객') == ('일본', '중국', '동남아', '기타외국')
    with pytest.raises(service.UnknownVisitorTypeError):
        service.visitor_to_user_types('법인')   # 법인은 선택지가 아니다
    assert issubclass(service.UnknownVisitorTypeError, service.NoDataError)   # 라우터가 404 로 바꾼다


def test_get_summary_visitor_type_narrows_all_queries(monkeypatch):
    called = {}

    def fake(name):
        def inner(session, months=None, exclude_user_types=None, include_user_types=None):
            called[name] = (exclude_user_types, include_user_types)
            return TIME_ROWS if name == 'sum_by_time' else []
        return inner

    for name in QUERY_NAMES:
        monkeypatch.setattr(service.repository, name, fake(name))
    # 원본 유형별 합계: 제주도민 600 / 내국인 300 / 일본 60 / 중국 40 (법인은 혹시 들어와도 빠져야 한다)
    monkeypatch.setattr(service.repository, 'sum_by_user_type', lambda session, months=None, exclude_user_types=None: [
        {'user_type': '제주도민', 'amount_million': 600}, {'user_type': '내국인', 'amount_million': 300},
        {'user_type': '일본', 'amount_million': 60}, {'user_type': '중국', 'amount_million': 40},
        {'user_type': '법인', 'amount_million': 999},
    ])

    result = service.get_summary(session=None, visitor_type='외국인 관광객')
    # 다섯 조회 모두: 법인 제외 + 외국인 4개 유형만
    assert {called[name] for name in QUERY_NAMES} == {(('법인',), ('일본', '중국', '동남아', '기타외국'))}
    assert result.kpi.visitor_type == '외국인 관광객'
    assert result.kpi.visitor_share == 10.0      # (60 + 40) / 1,000
    assert result.kpi.resident_ratio is None     # 한 구분만 고르면 도민 비중은 의미가 없다

    assert service.get_summary(session=None, visitor_type='도민').kpi.visitor_share == 60.0
    total = service.get_summary(session=None, visitor_type='전체').kpi
    assert total.visitor_type is None and total.visitor_share is None

    with pytest.raises(service.UnknownVisitorTypeError):
        service.get_summary(session=None, visitor_type='관광객')


def test_calc_visitor_share():
    rows = [{'user_type': '제주도민', 'amount_million': 75}, {'user_type': '내국인', 'amount_million': 25},
            {'user_type': '법인', 'amount_million': 100}]
    assert service.calc_visitor_share(rows, None) is None
    assert service.calc_visitor_share(rows, ('제주도민',)) == 75.0   # 법인은 분모에서도 뺀다
    assert service.calc_visitor_share([], ('제주도민',)) is None


def test_foreign_has_no_age_data():
    # repository 가 외국인 관광객 원본 유형으로 좁혀 준 행: 연령은 모두 '알수없음'
    user_age = [{'user_type': '일본', 'age_range': '알수없음', 'amount_million': 400},
                {'user_type': '중국', 'age_range': '알수없음', 'amount_million': 600}]
    age_time = [{'age_range': '알수없음', 'time_type': '점심', 'amount_million': 1000}]
    user_time = [{'user_type': '일본', 'time_type': '점심', 'amount_million': 1000}]
    result = service.calc_summary(TIME_ROWS, user_age, TREND_ROWS, user_time, age_time,
                                  visitor_type='외국인 관광객', visitor_share=2.8)
    assert result.age_time == []                       # 히트맵 자료 없음
    assert result.kpi.top_age is None                  # 최다 연령대 없음
    assert result.kpi.unknown_age_ratio == 100.0
    assert [(item.user_type, item.age_range) for item in result.user_age] == [('외국인 관광객', '알수없음')]
    assert [item.user_type for item in result.user_time] == ['외국인 관광객']
    assert result.kpi.visitor_share == 2.8 and result.kpi.resident_ratio is None


def test_get_summary_raises_when_no_data(monkeypatch):
    for name in ('sum_by_time', 'sum_by_user_age', 'monthly_trend_with_holiday', 'sum_by_user_time', 'sum_by_age_time'):
        monkeypatch.setattr(service.repository, name,
                            lambda session, months=None, exclude_user_types=None, include_user_types=None: [])
    with pytest.raises(service.NoDataError):
        service.get_summary(session=None, year='2030')


# ───────── 2. 화면 샘플과 같은 값인지 ─────────

def _read_card(year=None):
    """가공 CSV 에서 그 연도(비우면 전체 기간)의 법인 제외 행만 읽는다."""
    with open(PROCESSED_DIR / 'card_time.csv', encoding='utf-8-sig') as file:
        return [row for row in csv.DictReader(file)
                if (year is None or row['year_month'].startswith(year))
                and row['user_type'] not in service.EXCLUDED_USER_TYPES]


def _rows_from_processed_csv(year=None, visitor_type=None):
    """가공 CSV 를 repository 가 돌려주는 모양(법인 제외 GROUP BY 합계, 원본 유형 그대로)으로 만든다.
    visitor_type 을 주면 repository 의 include_user_types 처럼 그 구분의 원본 유형만 남긴다."""
    include = service.visitor_to_user_types(visitor_type)
    card = [row for row in _read_card(year) if include is None or row['user_type'] in include]
    with open(PROCESSED_DIR / 'holidays_monthly.csv', encoding='utf-8-sig') as file:
        holidays = {row['year_month']: row for row in csv.DictReader(file)}

    by_time, by_user_age, by_month, by_user_time, by_age_time = Counter(), Counter(), Counter(), Counter(), Counter()
    for row in card:
        amount = int(row['amount_million'])
        by_time[row['time_type']] += amount
        by_user_age[(row['user_type'], row['age_range'])] += amount
        by_user_time[(row['user_type'], row['time_type'])] += amount
        by_age_time[(row['age_range'], row['time_type'])] += amount
        by_month[row['year_month']] += amount
    time_rows = [{'time_type': key, 'amount_million': value} for key, value in by_time.items()]
    user_age_rows = [{'user_type': u, 'age_range': a, 'amount_million': value} for (u, a), value in by_user_age.items()]
    trend_rows = [
        {'year_month': ym, 'amount_million': value,
         'holiday_count': int(holidays[ym]['holiday_count']), 'weekday_holiday_count': int(holidays[ym]['weekday_holiday_count'])}
        for ym, value in by_month.items() if ym in holidays
    ]
    user_time_rows = [{'user_type': u, 'time_type': t, 'amount_million': value} for (u, t), value in by_user_time.items()]
    age_time_rows = [{'age_range': a, 'time_type': t, 'amount_million': value} for (a, t), value in by_age_time.items()]
    return time_rows, user_age_rows, trend_rows, user_time_rows, age_time_rows


def _csv_summary(year=None, visitor_type=None):
    """가공 CSV 로 get_summary 와 같은 순서(좁힌 행 → 비중 → calc_summary)로 응답을 만든다. 샘플 생성에도 쓴다."""
    include = service.visitor_to_user_types(visitor_type)
    by_type = Counter()
    for row in _read_card(year):
        by_type[row['user_type']] += int(row['amount_million'])
    share = service.calc_visitor_share([{'user_type': k, 'amount_million': v} for k, v in by_type.items()], include)
    return service.calc_summary(*_rows_from_processed_csv(year, visitor_type),
                                visitor_type=None if include is None else visitor_type, visitor_share=share)


def _load_sample():
    text_js = SAMPLE_JS.read_text(encoding='utf-8')
    start = text_js.index('export const SAMPLE_RESPONSES = ') + len('export const SAMPLE_RESPONSES = ')
    return json.loads(text_js[start:].rstrip().rstrip(';'))


NEED_CSV = pytest.mark.skipif(not (PROCESSED_DIR / 'card_time.csv').exists(), reason='data/processed/sub4 가공 파일이 없습니다.')


@NEED_CSV
@pytest.mark.parametrize('year', [None, '2025', '2026'])
@pytest.mark.parametrize('visitor_type', ['전체', '도민', '외국인 관광객'])
def test_matches_frontend_sample(year, visitor_type):
    # 샘플 구조: SAMPLE_RESPONSES[연도 | 'all'][방문객 유형]
    sample = _load_sample()[year or 'all'][visitor_type]
    assert _csv_summary(year, visitor_type).model_dump(by_alias=True) == sample


@NEED_CSV
@pytest.mark.parametrize('year', [None, '2025'])
def test_visitor_type_totals_and_ratios_from_csv(year):
    card = _read_card(year)
    shares = []
    for visitor in service.USER_ORDER:
        include = service.visitor_to_user_types(visitor)
        expected = sum(int(row['amount_million']) for row in card if row['user_type'] in include)
        result = _csv_summary(year, visitor)
        # 그 구분 합계 = 원본 유형 합, 비율의 분모도 그 구분 합계 (합 100)
        assert sum(item.amount_million for item in result.hourly) == expected
        assert sum(item.amount_million for item in result.trend) == expected
        assert sum(item.ratio for item in result.hourly) == pytest.approx(100, abs=0.02)
        assert {item.user_type for item in result.user_time} == {visitor}
        shares.append(result.kpi.visitor_share)
    assert sum(shares) == pytest.approx(100, abs=0.02)   # 세 구분 비중 합 = 100


@NEED_CSV
def test_foreign_has_no_age_data_from_csv():
    result = _csv_summary(None, '외국인 관광객')
    assert result.age_time == [] and result.kpi.top_age is None
    assert {item.age_range for item in result.user_age} == {service.UNKNOWN_AGE}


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
    assert {item.user_type for item in result.user_time} == set(service.USER_ORDER)
    assert sum(item.amount_million for item in result.user_time) == EXPECTED_TOTAL
    # 히트맵은 알려진 연령대 7개만, 금액 합 = userAge 에서 '알수없음'을 뺀 합
    known_ages = set(service.AGE_ORDER) - {service.UNKNOWN_AGE}
    assert {item.age_range for item in result.age_time} == known_ages
    assert sum(item.amount_million for item in result.age_time) == sum(
        item.amount_million for item in result.user_age if item.age_range != service.UNKNOWN_AGE)


def test_db_visitor_types(db_session):
    results = {visitor: service.get_summary(db_session, visitor_type=visitor) for visitor in service.USER_ORDER}
    # 세 구분 합계를 더하면 법인 제외 전체와 같다
    assert sum(sum(item.amount_million for item in r.hourly) for r in results.values()) == EXPECTED_TOTAL
    assert sum(r.kpi.visitor_share for r in results.values()) == pytest.approx(100, abs=0.02)
    for visitor, r in results.items():
        assert r.kpi.visitor_type == visitor and r.kpi.resident_ratio is None
        assert {item.user_type for item in r.user_age} == {visitor}
    # 외국인 관광객은 연령 정보가 없다
    foreign = results['외국인 관광객']
    assert foreign.age_time == [] and foreign.kpi.top_age is None
    with pytest.raises(service.UnknownVisitorTypeError):
        service.get_summary(db_session, visitor_type='법인')


def test_db_year_filter(db_session):
    result = service.get_summary(db_session, '2026')
    assert {item.year_month[:4] for item in result.trend} == {'2026'}
    assert result.trend[-1].year_month == EXPECTED_LATEST


def test_db_unknown_year(db_session):
    with pytest.raises(service.NoDataError):
        service.get_summary(db_session, '2030')
