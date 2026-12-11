"""sub5 DB 조회 계층: SQL 만 다루고 계산은 services/sub5.py 가 한다.

카드 소비는 sub1 이 적재한 `sub1_card_consumption_monthly` 를 읽기만 한다. sub1 담당자가 같은 테이블의 ORM 모델을
models/sub1.py 에 만들면 같은 테이블이 두 번 매핑되는 충돌이 나므로, 여기서는 모델 대신 가벼운 테이블 정의(CARD)를 쓴다.
이상치(`quality_flag = 'outlier'`) 행은 모든 카드 조회에서 뺀다(설계: sub5.md 3.3).
"""

from sqlalchemy import column, distinct, func, select, table
from sqlalchemy.orm import Session

from app.models.common import CommonRegion
from app.models.sub5 import Sub5ConsumerSurveyMonthly, Sub5PriceIndexYearly

CARD = table(
    'sub1_card_consumption_monthly',
    column('year_month'),
    column('visitor_type'),
    column('adm_dong_code'),
    column('industry_name'),
    column('use_count'),
    column('amount'),
    column('quality_flag'),
)

SURVEY_REGION = '제주'
SURVEY_STAT_TYPE = '원자료'

_NOT_OUTLIER = CARD.c.quality_flag.is_distinct_from('outlier')
_GROUP_COLUMN = {
    'visitorType': CARD.c.visitor_type,
    'industry': CARD.c.industry_name,
    'dong': CARD.c.adm_dong_code,
}


def get_price_index(session: Session) -> dict[str, float]:
    """연도 → 소비자물가지수."""
    rows = session.execute(select(Sub5PriceIndexYearly.year, Sub5PriceIndexYearly.consumer_price)).all()
    return {year: float(price) for year, price in rows}


def get_complete_card_years(session: Session) -> list[str]:
    """카드 자료가 12개월 모두 있는 연도. 마지막 해가 12개월이 안 차면 빠진다."""
    year = func.left(CARD.c.year_month, 4)
    stmt = select(year).group_by(year).having(func.count(distinct(CARD.c.year_month)) == 12).order_by(year)
    return [row[0] for row in session.execute(stmt)]


def get_latest_card_month(session: Session) -> str:
    return session.execute(select(func.max(CARD.c.year_month))).scalar_one()


def list_visitor_types(session: Session) -> list[str]:
    stmt = select(CARD.c.visitor_type).distinct().order_by(CARD.c.visitor_type)
    return [row[0] for row in session.execute(stmt)]


def list_industries(session: Session) -> list[str]:
    stmt = select(CARD.c.industry_name).distinct().order_by(CARD.c.industry_name)
    return [row[0] for row in session.execute(stmt)]


def list_regions(session: Session) -> list[CommonRegion]:
    """읍면동 43개(행정동 코드 순)."""
    return list(session.scalars(select(CommonRegion).order_by(CommonRegion.adm_dong_code)))


def card_yearly(
    session: Session,
    years: list[str],
    group: str | None = None,
    visitor_type: str | None = None,
    industry: str | None = None,
    dong_codes: list[str] | None = None,
) -> dict[str, dict[str, tuple[float, int]]]:
    """카드 연 합계. 반환: {그룹 키: {연도: (금액 합계(원), 이용건수 합계)}}.

    group 이 None 이면 전체를 하나로 묶어 키 '전체' 로 돌려준다.
    group 은 'visitorType' / 'industry' / 'dong'(키는 행정동 코드). 없는 조합은 행이 없다.
    """
    year = func.left(CARD.c.year_month, 4)
    columns = [year.label('year')]
    group_by = [year]
    if group is not None:
        columns.append(_GROUP_COLUMN[group].label('key'))
        group_by.append(_GROUP_COLUMN[group])
    columns += [func.sum(CARD.c.amount).label('amount'), func.sum(CARD.c.use_count).label('use_count')]

    stmt = select(*columns).where(year.in_(years), _NOT_OUTLIER).group_by(*group_by)
    if visitor_type is not None:
        stmt = stmt.where(CARD.c.visitor_type == visitor_type)
    if industry is not None:
        stmt = stmt.where(CARD.c.industry_name == industry)
    if dong_codes is not None:
        stmt = stmt.where(CARD.c.adm_dong_code.in_(dong_codes))

    result: dict[str, dict[str, tuple[float, int]]] = {}
    for row in session.execute(stmt):
        key = row.key if group is not None else '전체'
        result.setdefault(key, {})[row.year] = (float(row.amount), int(row.use_count))
    return result


def card_monthly(session: Session, visitor_type: str) -> dict[str, float]:
    """월 → 카드 이용금액(원). 방문객 유형 하나, 이상치 제외."""
    stmt = (
        select(CARD.c.year_month, func.sum(CARD.c.amount))
        .where(CARD.c.visitor_type == visitor_type, _NOT_OUTLIER)
        .group_by(CARD.c.year_month)
    )
    return {ym: float(amount) for ym, amount in session.execute(stmt)}


def survey_values(session: Session, indicator: str) -> dict[str, float]:
    """월 → 소비자동향 지표 값(원자료, 제주). 값이 없는 달은 키가 없다."""
    stmt = select(Sub5ConsumerSurveyMonthly.year_month, Sub5ConsumerSurveyMonthly.value).where(
        Sub5ConsumerSurveyMonthly.indicator == indicator,
        Sub5ConsumerSurveyMonthly.stat_type == SURVEY_STAT_TYPE,
        Sub5ConsumerSurveyMonthly.region == SURVEY_REGION,
    )
    return {ym: float(value) for ym, value in session.execute(stmt)}
