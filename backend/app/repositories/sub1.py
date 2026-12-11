"""sub1 DB 접근 계층: ORM 세션으로 조회만 한다 (집계 규칙·문구는 services/sub1.py 에서).

사용: 라우터에서 `session = Depends(get_session)` 으로 받은 세션을 넘긴다.

    codes = repo.find_dong_codes(session, area='제주시 동지역')
    rows = repo.sum_card(session, by=('year_month', 'visitor_type'), dong_codes=codes)

규칙
- 원본 행을 그대로 돌려주지 않고, DB 에서 GROUP BY 로 합계를 낸 뒤 돌려준다(48,598행을 파이썬으로 가져오지 않는다).
- 원본에 없는 조합은 결과에 나오지 않는다. 0 으로 채우지 않는다(자료 없음, sub1.md Q7).
- 이상치(quality_flag = 'outlier')는 기본으로 합계에 포함한다. 순위·지수용으로는 exclude_outlier=True 로 뺀다(Q6).
- 결과는 dict 목록(키 = 컬럼 이름)으로 돌려준다. 서비스 계층이 SQLAlchemy 를 몰라도 쓸 수 있게 한다.
"""

from collections.abc import Sequence

from sqlalchemy import BigInteger, Select, cast, func, select
from sqlalchemy.orm import Session

from app.models.common import CommonRegion
from app.models.sub1 import QUALITY_OUTLIER, Sub1CardConsumptionMonthly as Card, Sub1VisitorsMonthly as Visitors

ALL = '전체'

# sum_card(by=...) 에 쓸 수 있는 묶음 기준 → 실제 컬럼
CARD_GROUP_COLUMNS = {
    'year_month': Card.year_month,
    'visitor_type': Card.visitor_type,
    'adm_dong_code': Card.adm_dong_code,
    'industry_name': Card.industry_name,
}


def _sum_int(column):
    """PostgreSQL 의 SUM(BIGINT) 는 numeric 을 돌려줘 파이썬에서 Decimal 이 된다. BIGINT 로 바꿔 int 로 받는다.
    카드 금액 전체 합계(약 35조)도 BIGINT 범위(약 922경) 안이다."""
    return cast(func.sum(column), BigInteger)


# ---------------------------------------------------------------- 읍면동 (common_region)

def list_regions(session: Session) -> list[CommonRegion]:
    """읍면동 43개를 시 → 권역 → 코드 순으로. 조회 조건 선택지와 이름 표시에 쓴다."""
    stmt = select(CommonRegion).order_by(CommonRegion.sigungu_code, CommonRegion.area_name, CommonRegion.adm_dong_code)
    return list(session.scalars(stmt))


def find_dong_codes(session: Session, sigungu: str = ALL, area: str = ALL, dong: str = ALL) -> list[str]:
    """지역 단계(제주 전체 → 시 → 권역 → 읍면동) 조건을 행정동 코드 목록으로 바꾼다.

    조건이 맞지 않으면(예: 없는 읍면동 이름) 빈 목록을 돌려준다. 404 판단은 서비스 계층에서 한다.
    """
    stmt = select(CommonRegion.adm_dong_code)
    if sigungu != ALL:
        stmt = stmt.where(CommonRegion.sigungu_name == sigungu)
    if area != ALL:
        stmt = stmt.where(CommonRegion.area_name == area)
    if dong != ALL:
        stmt = stmt.where(CommonRegion.emd_name == dong)
    return list(session.scalars(stmt.order_by(CommonRegion.adm_dong_code)))


# ---------------------------------------------------------------- 카드 소비

def _card_filters(stmt: Select, *, year_months=None, dong_codes=None, industries=None, visitor_types=None,
                  exclude_outlier=False) -> Select:
    """여러 조회가 함께 쓰는 WHERE 조건. None 이면 그 조건을 걸지 않는다(= 전체)."""
    if year_months is not None:
        stmt = stmt.where(Card.year_month.in_(year_months))
    if dong_codes is not None:
        stmt = stmt.where(Card.adm_dong_code.in_(dong_codes))
    if industries is not None:
        stmt = stmt.where(Card.industry_name.in_(industries))
    if visitor_types is not None:
        stmt = stmt.where(Card.visitor_type.in_(visitor_types))
    if exclude_outlier:
        stmt = stmt.where(Card.quality_flag.is_(None))
    return stmt


def sum_card(
    session: Session,
    *,
    by: Sequence[str],
    year_months: Sequence[str] | None = None,
    dong_codes: Sequence[str] | None = None,
    industries: Sequence[str] | None = None,
    visitor_types: Sequence[str] | None = None,
    exclude_outlier: bool = False,
) -> list[dict]:
    """카드 소비 합계를 by 기준으로 묶어서 돌려준다.

    by: CARD_GROUP_COLUMNS 의 키 조합. 예) ('year_month', 'visitor_type') → 월 × 구분 추이
    돌려주는 키: by 의 컬럼들 + amount(원), use_count(건), cell_count(합친 셀 수), outlier_count(이상치 셀 수)
    """
    unknown = set(by) - CARD_GROUP_COLUMNS.keys()
    if unknown:
        raise ValueError(f'sum_card 묶음 기준이 잘못됐습니다: {sorted(unknown)}')
    group_cols = [CARD_GROUP_COLUMNS[name] for name in by]

    stmt = select(
        *group_cols,
        _sum_int(Card.amount).label('amount'),
        _sum_int(Card.use_count).label('use_count'),
        func.count().label('cell_count'),
        func.count().filter(Card.quality_flag == QUALITY_OUTLIER).label('outlier_count'),
    )
    stmt = _card_filters(stmt, year_months=year_months, dong_codes=dong_codes, industries=industries,
                         visitor_types=visitor_types, exclude_outlier=exclude_outlier)
    stmt = stmt.group_by(*group_cols).order_by(*group_cols)
    return [dict(row) for row in session.execute(stmt).mappings()]


def sum_card_by_dong(
    session: Session,
    *,
    year_months: Sequence[str] | None = None,
    dong_codes: Sequence[str] | None = None,
    industries: Sequence[str] | None = None,
    visitor_types: Sequence[str] | None = None,
    exclude_outlier: bool = False,
) -> list[dict]:
    """읍면동별 합계에 읍면동 이름·시·권역을 붙여서(JOIN common_region) 금액이 큰 순으로 돌려준다.

    순위를 매길 때는 서비스 계층에서 use_count < 30 인 읍면동을 뺀다(Q8). 여기서는 빼지 않는다.
    """
    stmt = (
        select(
            CommonRegion.adm_dong_code,
            CommonRegion.emd_name,
            CommonRegion.sigungu_name,
            CommonRegion.area_name,
            _sum_int(Card.amount).label('amount'),
            _sum_int(Card.use_count).label('use_count'),
            func.count().filter(Card.quality_flag == QUALITY_OUTLIER).label('outlier_count'),
        )
        .join(CommonRegion, Card.adm_dong_code == CommonRegion.adm_dong_code)
    )
    stmt = _card_filters(stmt, year_months=year_months, dong_codes=dong_codes, industries=industries,
                         visitor_types=visitor_types, exclude_outlier=exclude_outlier)
    stmt = (
        stmt.group_by(CommonRegion.adm_dong_code, CommonRegion.emd_name, CommonRegion.sigungu_name, CommonRegion.area_name)
        .order_by(func.sum(Card.amount).desc())
    )
    return [dict(row) for row in session.execute(stmt).mappings()]


def list_outlier_cells(session: Session, *, year_months=None, dong_codes=None) -> list[Card]:
    """이상치로 표시된 셀(16개) 원본 행. 차트에 점을 찍고 툴팁을 달 때 쓴다.

    행 객체(Card)를 그대로 돌려주는 예: 읍면동 이름이 필요하면 join 해서 함께 가져와야 한다
    (relationship 이 lazy='raise' 라 cell.region 에 그냥 접근하면 에러가 난다).
    """
    stmt = select(Card).where(Card.quality_flag == QUALITY_OUTLIER)
    stmt = _card_filters(stmt, year_months=year_months, dong_codes=dong_codes)
    stmt = stmt.order_by(Card.year_month, Card.adm_dong_code)
    return list(session.scalars(stmt))


def list_year_months(session: Session) -> list[str]:
    """카드 자료가 있는 월(YYYYMM) 목록, 오래된 순. 화면 월별 배열의 순서·길이 기준이 된다."""
    return list(session.scalars(select(Card.year_month).distinct().order_by(Card.year_month)))


def count_outlier_cells(session: Session) -> int:
    """이상치(quality_flag = 'outlier') 표시 셀 수, 전체 기간. 화면 각주에 쓴다."""
    return session.scalar(select(func.count()).select_from(Card).where(Card.quality_flag == QUALITY_OUTLIER)) or 0


def latest_year_month(session: Session) -> str | None:
    """데이터 기준월(가장 최근 월). 화면의 "데이터 기준월 2026-09" 표시에 쓴다."""
    return session.scalar(select(func.max(Card.year_month)))


# ---------------------------------------------------------------- 방문객

def sum_visitors(
    session: Session,
    *,
    by: Sequence[str] = ('year_month',),
    year_months: Sequence[str] | None = None,
    dong_codes: Sequence[str] | None = None,
) -> list[dict]:
    """방문객 추정치 합계. by 는 'year_month', 'adm_dong_code' 중에서 고른다.

    돌려주는 키: by 의 컬럼들 + domestic_visitors, foreign_visitors, total_visitors
    """
    columns = {'year_month': Visitors.year_month, 'adm_dong_code': Visitors.adm_dong_code}
    unknown = set(by) - columns.keys()
    if unknown:
        raise ValueError(f'sum_visitors 묶음 기준이 잘못됐습니다: {sorted(unknown)}')
    group_cols = [columns[name] for name in by]

    stmt = select(
        *group_cols,
        _sum_int(Visitors.domestic_visitors).label('domestic_visitors'),
        _sum_int(Visitors.foreign_visitors).label('foreign_visitors'),
        _sum_int(Visitors.total_visitors).label('total_visitors'),
    )
    if year_months is not None:
        stmt = stmt.where(Visitors.year_month.in_(year_months))
    if dong_codes is not None:
        stmt = stmt.where(Visitors.adm_dong_code.in_(dong_codes))
    stmt = stmt.group_by(*group_cols).order_by(*group_cols)
    return [dict(row) for row in session.execute(stmt).mappings()]
