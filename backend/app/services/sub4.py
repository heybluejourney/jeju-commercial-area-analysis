"""sub4 시간대·연령대별 소비 패턴 비즈니스 계층.

흐름: routers/sub4.py → 이 파일 → repositories/sub4.py → models/sub4.py
- 연도(year)를 월 목록(months)으로 바꿔 repository 에 넘긴다.
- 비율·정렬·KPI 계산은 모두 여기서 한 번만 한다 (calc_summary). 화면은 받은 값을 그리기만 한다.
- 금액은 백만원 그대로, ratio 는 0~100(%) 소수 2자리, 지수는 소수 1자리.
"""

from collections import defaultdict

from sqlalchemy.orm import Session

from app.repositories import sub4 as repository
from app.schemas.sub4 import (
    HolidayGap,
    HourlyItem,
    Sub4Kpi,
    Sub4Summary,
    TopAge,
    TopTime,
    TrendItem,
    UserAgeItem,
)

# 표시 순서. 원본 값은 바꾸지 않고 순서만 정한다 (이용자 유형은 원본 7개 그대로).
TIME_ORDER = ('오전', '점심', '오후', '저녁', '밤')
USER_ORDER = ('제주도민', '내국인', '법인', '중국', '일본', '동남아', '기타외국')
AGE_ORDER = ('10대', '20대', '30대', '40대', '50대', '60대', '70대 이상', '알수없음')
UNKNOWN_AGE = '알수없음'
RESIDENT = '제주도민'
MANY_HOLIDAYS = 2   # 평일 공휴일이 이 값 이상이면 "공휴일 많은 달"
FEW_HOLIDAYS = 0    # 평일 공휴일이 이 값이면 "공휴일 적은 달"


class NoDataError(Exception):
    """조회 조건에 맞는 데이터가 없을 때. 라우터가 404 로 바꾼다."""


def year_to_months(year: str | None) -> list[str] | None:
    """'2025' → ['202501', ..., '202512']. 비우면 None(전체 기간)."""
    if not year:
        return None
    return [f'{year}{month:02d}' for month in range(1, 13)]


def get_summary(session: Session, year: str | None = None) -> Sub4Summary:
    """연도(비우면 전체 기간)의 시간대·이용자 유형·연령대·월별 추이와 KPI 를 한 번에 돌려준다."""
    months = year_to_months(year)
    time_rows = repository.sum_by_time(session, months)
    user_age_rows = repository.sum_by_user_age(session, months)
    trend_rows = repository.monthly_trend_with_holiday(session, months)
    if not time_rows:
        raise NoDataError(f'{year}년 데이터가 없습니다.' if year else '데이터가 없습니다.')
    return calc_summary(time_rows, user_age_rows, trend_rows)


# ───────── 계산 (DB 없이 테스트할 수 있게 순수 함수로 둔다) ─────────

def _ratio(part: int, total: int) -> float | None:
    return round(part / total * 100, 2) if total else None


def _order_key(order: tuple[str, ...], value: str) -> int:
    """정해 둔 순서의 위치. 모르는 값이 들어오면 맨 뒤로 보낸다."""
    return order.index(value) if value in order else len(order)


def calc_summary(time_rows: list[dict], user_age_rows: list[dict], trend_rows: list[dict]) -> Sub4Summary:
    """repository 가 준 합계 행으로 응답 전체를 만든다.

    time_rows:     [{time_type, amount_million}]
    user_age_rows: [{user_type, age_range, amount_million}]  (원본에 없는 조합은 행이 없다 → 그대로 뺀다)
    trend_rows:    [{year_month, amount_million, holiday_count, weekday_holiday_count}]
    """
    total = sum(int(row['amount_million']) for row in time_rows)

    hourly = [
        HourlyItem(time_type=row['time_type'], amount_million=int(row['amount_million']),
                   ratio=_ratio(int(row['amount_million']), total))
        for row in sorted(time_rows, key=lambda row: _order_key(TIME_ORDER, row['time_type']))
    ]

    user_age = [
        UserAgeItem(user_type=row['user_type'], age_range=row['age_range'],
                    amount_million=int(row['amount_million']), ratio=_ratio(int(row['amount_million']), total))
        for row in sorted(user_age_rows, key=lambda row: (_order_key(USER_ORDER, row['user_type']),
                                                          _order_key(AGE_ORDER, row['age_range'])))
    ]

    trend = [
        TrendItem(year_month=row['year_month'], amount_million=int(row['amount_million']),
                  holiday_count=int(row['holiday_count']), weekday_holiday_count=int(row['weekday_holiday_count']))
        for row in sorted(trend_rows, key=lambda row: row['year_month'])
    ]

    kpi = _calc_kpi(hourly, user_age_rows, trend, total)
    return Sub4Summary(hourly=hourly, user_age=user_age, trend=trend, kpi=kpi)


def _calc_kpi(hourly: list[HourlyItem], user_age_rows: list[dict], trend: list[TrendItem], total: int) -> Sub4Kpi:
    top_time = max(hourly, key=lambda item: item.amount_million, default=None)

    by_age: dict[str, int] = defaultdict(int)
    by_user: dict[str, int] = defaultdict(int)
    for row in user_age_rows:
        by_age[row['age_range']] += int(row['amount_million'])
        by_user[row['user_type']] += int(row['amount_million'])
    # 최다 연령대는 '알수없음'(법인·외국인 결제 대부분)을 빼고 고른다
    known_ages = [age for age in by_age if age != UNKNOWN_AGE]
    top_age = max(known_ages, key=lambda age: (by_age[age], -_order_key(AGE_ORDER, age)), default=None)

    return Sub4Kpi(
        top_time=TopTime(time_type=top_time.time_type, ratio=top_time.ratio) if top_time and total else None,
        top_age=TopAge(age_range=top_age, ratio=_ratio(by_age[top_age], total)) if top_age and total else None,
        unknown_age_ratio=_ratio(by_age.get(UNKNOWN_AGE, 0), total),
        resident_ratio=_ratio(by_user.get(RESIDENT, 0), total),
        holiday_gap=_calc_holiday_gap(trend),
    )


def _calc_holiday_gap(trend: list[TrendItem]) -> HolidayGap:
    """각 달 금액을 그 해 월평균 = 100 인 지수로 바꾼 뒤, 공휴일 많은 달과 적은 달의 평균을 비교한다.
    연도마다 소비 규모(성장, 코로나)가 달라 금액을 그대로 비교하면 연도 차이가 섞이기 때문이다.
    명절·휴가철 같은 계절 영향은 남아 있으므로 공휴일 효과로 단정하지 않는다."""
    by_year: dict[str, list[int]] = defaultdict(list)
    for item in trend:
        by_year[item.year_month[:4]].append(item.amount_million)
    year_avg = {year: sum(amounts) / len(amounts) for year, amounts in by_year.items()}

    many: list[float] = []
    few: list[float] = []
    for item in trend:
        avg = year_avg[item.year_month[:4]]
        if not avg:
            continue
        index = item.amount_million / avg * 100
        if item.weekday_holiday_count >= MANY_HOLIDAYS:
            many.append(index)
        elif item.weekday_holiday_count == FEW_HOLIDAYS:
            few.append(index)

    many_index = round(sum(many) / len(many), 1) if many else None
    few_index = round(sum(few) / len(few), 1) if few else None
    return HolidayGap(
        many_index=many_index,
        few_index=few_index,
        gap=round(many_index - few_index, 1) if many_index is not None and few_index is not None else None,
        many_months=len(many),
        few_months=len(few),
    )
