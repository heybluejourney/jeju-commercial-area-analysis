"""sub4 조회 함수. DB 에서 GROUP BY 로 합계를 내고 dict 목록으로 돌려준다.

exclude_user_types 에 원본 이용자 유형(예: ('법인',))을 주면 그 유형을 빼고 합계를 낸다.
include_user_types 를 주면 그 원본 유형만 더한다 (예: 외국인 관광객 → ('일본', '중국', '동남아', '기타외국')).
무엇을 빼고 넣을지는 service 가 정하고, 여기서는 조건만 건다.
"""

from collections.abc import Sequence

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models.sub4 import Sub4CardTimeMonthly as Card
from app.models.sub4 import Sub4HolidayMonthly as Holiday


def latest_year_month(session: Session) -> str | None:
    """카드 데이터의 가장 최근 월 (예: '202609')."""
    return session.scalar(select(func.max(Card.year_month)))


def _filter(
    stmt: Select, months: list[str] | None, exclude_user_types: Sequence[str] | None,
    include_user_types: Sequence[str] | None = None,
) -> Select:
    """기간(월 목록), 제외할 이용자 유형, 포함할 이용자 유형 조건을 붙인다. 비어 있으면 그 조건은 걸지 않는다."""
    if months:
        stmt = stmt.where(Card.year_month.in_(months))
    if exclude_user_types:
        stmt = stmt.where(Card.user_type.not_in(exclude_user_types))
    if include_user_types:
        stmt = stmt.where(Card.user_type.in_(include_user_types))
    return stmt


def sum_by_user_type(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """원본 이용자 유형별 금액 합계 (백만원). 선택한 구분이 전체에서 차지하는 비중을 낼 때 쓴다."""
    stmt = select(
        Card.user_type,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.user_type)
    stmt = _filter(stmt, months, exclude_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_by_time(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
    include_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """시간대별 금액 합계 (백만원)."""
    stmt = select(
        Card.time_type,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.time_type)
    stmt = _filter(stmt, months, exclude_user_types, include_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_by_user_age(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
    include_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """원본 이용자 유형·연령대별 금액 합계 (백만원). 3개 구분으로 묶는 일은 service 가 한다."""
    stmt = select(
        Card.user_type,
        Card.age_range,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.user_type, Card.age_range)
    stmt = _filter(stmt, months, exclude_user_types, include_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_by_user_time(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
    include_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """원본 이용자 유형·시간대별 금액 합계 (백만원). 3개 구분으로 묶는 일은 service 가 한다."""
    stmt = select(
        Card.user_type,
        Card.time_type,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.user_type, Card.time_type)
    stmt = _filter(stmt, months, exclude_user_types, include_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_by_age_time(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
    include_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """연령대·시간대별 금액 합계 (백만원). '알수없음'을 빼는 일은 service 가 한다."""
    stmt = select(
        Card.age_range,
        Card.time_type,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.age_range, Card.time_type)
    stmt = _filter(stmt, months, exclude_user_types, include_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]


def monthly_trend_with_holiday(
    session: Session, months: list[str] | None = None, exclude_user_types: Sequence[str] | None = None,
    include_user_types: Sequence[str] | None = None,
) -> list[dict]:
    """월별 금액 합계 + 그 달 공휴일 수 (year_month 로 조인). months 를 주면 그 달만.

    공휴일 자료가 없는 달도 매출이 합계에서 빠지지 않도록 LEFT OUTER JOIN 을 쓴다.
    그런 달은 공휴일 수를 0 으로 채우고 holiday_missing=True 로 표시한다 (공휴일 비교 계산에서 빼려고).
    """
    stmt = (
        select(
            Card.year_month,
            func.sum(Card.amount_million).label('amount_million'),
            func.coalesce(Holiday.holiday_count, 0).label('holiday_count'),
            func.coalesce(Holiday.weekday_holiday_count, 0).label('weekday_holiday_count'),
            Holiday.year_month.is_(None).label('holiday_missing'),
        )
        .outerjoin(Holiday, Holiday.year_month == Card.year_month)
        .group_by(Card.year_month, Holiday.year_month, Holiday.holiday_count, Holiday.weekday_holiday_count)
        .order_by(Card.year_month)
    )
    stmt = _filter(stmt, months, exclude_user_types, include_user_types)
    return [dict(row) for row in session.execute(stmt).mappings()]
