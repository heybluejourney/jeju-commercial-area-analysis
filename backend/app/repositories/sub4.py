"""sub4 조회 함수. DB 에서 GROUP BY 로 합계를 내고 dict 목록으로 돌려준다."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.sub4 import Sub4CardTimeMonthly as Card
from app.models.sub4 import Sub4HolidayMonthly as Holiday


def latest_year_month(session: Session) -> str | None:
    """카드 데이터의 가장 최근 월 (예: '202609')."""
    return session.scalar(select(func.max(Card.year_month)))


def sum_by_time(session: Session, months: list[str] | None = None) -> list[dict]:
    """시간대별 금액 합계 (백만원)."""
    stmt = select(
        Card.time_type,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.time_type)
    if months:
        stmt = stmt.where(Card.year_month.in_(months))
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_by_user_age(session: Session, months: list[str] | None = None) -> list[dict]:
    """이용자 유형·연령대별 금액 합계 (백만원)."""
    stmt = select(
        Card.user_type,
        Card.age_range,
        func.sum(Card.amount_million).label('amount_million'),
    ).group_by(Card.user_type, Card.age_range)
    if months:
        stmt = stmt.where(Card.year_month.in_(months))
    return [dict(row) for row in session.execute(stmt).mappings()]


def monthly_trend_with_holiday(session: Session, months: list[str] | None = None) -> list[dict]:
    """월별 금액 합계 + 그 달 공휴일 수 (year_month 로 조인). months 를 주면 그 달만."""
    stmt = (
        select(
            Card.year_month,
            func.sum(Card.amount_million).label('amount_million'),
            Holiday.holiday_count,
            Holiday.weekday_holiday_count,
        )
        .join(Holiday, Holiday.year_month == Card.year_month)
        .group_by(Card.year_month, Holiday.holiday_count, Holiday.weekday_holiday_count)
        .order_by(Card.year_month)
    )
    if months:
        stmt = stmt.where(Card.year_month.in_(months))
    return [dict(row) for row in session.execute(stmt).mappings()]