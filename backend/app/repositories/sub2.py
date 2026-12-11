"""sub2 DB 접근 계층: ORM 세션으로 조회만 한다 (비율·지수·순위 계산과 제외 규칙은 services/sub2.py 에서).

1단계 단독판(sub2 테이블 3개 + common_region)용 조회다. sub1 결합 조회는 2단계에서 더한다.
설계: docs/01_서비스기획_아키텍처설계서/sub2.md 4.0·4.3·4.4·4.5절

사용: 라우터에서 `session = Depends(get_session)` 으로 받은 세션을 서비스를 거쳐 넘긴다.

    codes = repo.find_dong_codes(session, sigungu='서귀포시')
    rows = repo.sum_nav(session, by=('adm_dong_code', 'visitor_type'), year_months=months, dong_codes=codes)

규칙
- 원본 행 대신 DB 에서 GROUP BY 로 합친 값을 돌려준다. 외식물가만 행이 적어(최대 1,440행) 그대로 돌려준다.
- 결과는 dict 목록(키 = 컬럼 이름)이다. 서비스 계층이 SQLAlchemy 를 몰라도 쓸 수 있게 한다.
- 제외 규칙(EXCLUDED_DONGS 추자·우도, EXCLUDED_MENUS 삼겹살 환산 전)은 여기서 적용하지 않는다.
  도착 수·가격 자체는 보여 주고 지표·순위에서만 빼야 하므로, 서비스가 dong_codes·menu_codes 로 골라 넘긴다.
- 여기서는 커밋하지 않는다.
"""

from collections.abc import Sequence

from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.orm import Session

from app.models.common import CommonRegion
from app.models.sub2 import (
    Sub2DiningPriceMonthly as Price,
    Sub2DiningSpendMonthly as Spend,
    Sub2NavArrivalMonthly as Nav,
)

ALL = '전체'


def _sum_int(column):
    """PostgreSQL 의 SUM 은 numeric 을 돌려줘 파이썬에서 Decimal 이 된다. BIGINT 로 바꿔 int 로 받는다."""
    return cast(func.sum(column), BigInteger)


# ---------------------------------------------------------------- 읍면동 (common_region)

def list_dongs(session: Session) -> list[dict]:
    """읍면동 43개: adm_dong_code, emd_name, sigungu_name (제주시 → 서귀포시, 코드 순). 조회 조건 선택지에 쓴다."""
    stmt = (
        select(CommonRegion.adm_dong_code, CommonRegion.emd_name, CommonRegion.sigungu_name)
        .order_by(CommonRegion.sigungu_code, CommonRegion.adm_dong_code)
    )
    return [dict(row) for row in session.execute(stmt).mappings()]


def find_dong_codes(session: Session, sigungu: str = ALL, dong: str = ALL) -> list[str]:
    """시·읍면동 조건을 행정동 코드 목록으로 바꾼다.

    조건이 맞지 않으면(예: 없는 읍면동 이름, 시와 읍면동이 어긋남) 빈 목록을 돌려준다. 404 판단은 서비스에서 한다.
    """
    stmt = select(CommonRegion.adm_dong_code)
    if sigungu != ALL:
        stmt = stmt.where(CommonRegion.sigungu_name == sigungu)
    if dong != ALL:
        stmt = stmt.where(CommonRegion.emd_name == dong)
    return list(session.scalars(stmt.order_by(CommonRegion.adm_dong_code)))


# ---------------------------------------------------------------- 기간

def list_year_months(session: Session) -> list[str]:
    """세 테이블에 모두 있는 월(YYYYMM, 오름차순). 기간 선택지와 범위 밖 기간(422) 판단에 쓴다.

    지금은 세 테이블 모두 202601 ~ 202610 이다. 한 테이블만 먼저 갱신되면 겹치는 달까지만 고를 수 있다.
    """
    months = None
    for column in (Nav.year_month, Spend.year_month, Price.year_month):
        found = set(session.scalars(select(column).distinct()))
        months = found if months is None else months & found
    return sorted(months)


# ---------------------------------------------------------------- 내비 도착 (분석 5)

NAV_GROUP_COLUMNS = {
    'year_month': Nav.year_month,
    'adm_dong_code': Nav.adm_dong_code,
    'visitor_type': Nav.visitor_type,
}


def sum_nav(
    session: Session,
    *,
    by: Sequence[str],
    year_months: Sequence[str] | None = None,
    dong_codes: Sequence[str] | None = None,
    visitor_types: Sequence[str] | None = None,
) -> list[dict]:
    """내비 도착 수 합계를 by 기준으로 묶어서 돌려준다. None 인 조건은 걸지 않는다(= 전체).

    by: NAV_GROUP_COLUMNS 의 키 조합.
        ('year_month', 'visitor_type')                  → 월 × 도민/관광객 추이
        ('adm_dong_code', 'visitor_type')               → 읍면동별 관광객 비중
        ('adm_dong_code', 'year_month')  + 관광객만     → 계절 변동폭 (최대 월 ÷ 최소 월)
    돌려주는 키: by 의 컬럼들 + arrival_count. by 에 adm_dong_code 가 있으면 emd_name, sigungu_name 도 붙인다.
    """
    unknown = set(by) - NAV_GROUP_COLUMNS.keys()
    if unknown:
        raise ValueError(f'sum_nav 묶음 기준이 잘못됐습니다: {sorted(unknown)}')
    group_cols = [NAV_GROUP_COLUMNS[name] for name in by]
    with_region = 'adm_dong_code' in by
    if with_region:
        group_cols += [CommonRegion.emd_name, CommonRegion.sigungu_name]

    stmt = select(*group_cols, _sum_int(Nav.arrival_count).label('arrival_count'))
    if with_region:
        stmt = stmt.join(CommonRegion, CommonRegion.adm_dong_code == Nav.adm_dong_code)
    if year_months is not None:
        stmt = stmt.where(Nav.year_month.in_(year_months))
    if dong_codes is not None:
        stmt = stmt.where(Nav.adm_dong_code.in_(dong_codes))
    if visitor_types is not None:
        stmt = stmt.where(Nav.visitor_type.in_(visitor_types))
    stmt = stmt.group_by(*group_cols).order_by(*[NAV_GROUP_COLUMNS[name] for name in by])
    return [dict(row) for row in session.execute(stmt).mappings()]


# ---------------------------------------------------------------- 도민 외식 소비 (분석 3 지표 2, 분석 4)

def sum_dining_spend(
    session: Session,
    *,
    by_month: bool = True,
    year_months: Sequence[str] | None = None,
    industry_codes: Sequence[str] | None = None,
) -> list[dict]:
    """세부업종별 도민 외식 소비(원). 제주 전체 값이라 지역 조건이 없다.

    by_month=True  → 월 × 업종 (구성비 변화, 업종 소비 지수, 월 총액)
    by_month=False → 기간 합계 업종별 (기간 구성비)
    돌려주는 키: (year_month), industry_code, industry_name, spend_amount. 업종 코드 하나에 이름 하나다(preprocess.py 확인).
    """
    group_cols = [Spend.industry_code, Spend.industry_name]
    if by_month:
        group_cols = [Spend.year_month, *group_cols]

    stmt = select(*group_cols, _sum_int(Spend.spend_amount).label('spend_amount'))
    if year_months is not None:
        stmt = stmt.where(Spend.year_month.in_(year_months))
    if industry_codes is not None:
        stmt = stmt.where(Spend.industry_code.in_(industry_codes))
    stmt = stmt.group_by(*group_cols).order_by(*group_cols[:-1])
    return [dict(row) for row in session.execute(stmt).mappings()]


# ---------------------------------------------------------------- 외식물가 (분석 4)

def list_menus(session: Session) -> list[dict]:
    """외식물가 메뉴 9개: menu_code, menu_name (코드 순). 제외 메뉴(EXCLUDED_MENUS)도 포함해 돌려준다."""
    stmt = select(Price.menu_code, Price.menu_name).distinct().order_by(Price.menu_code)
    return [dict(row) for row in session.execute(stmt).mappings()]


def list_dining_prices(
    session: Session,
    *,
    year_months: Sequence[str] | None = None,
    menu_codes: Sequence[str] | None = None,
    region_codes: Sequence[str] | None = None,
) -> list[dict]:
    """외식물가 평균 가격 행 그대로: year_month, region_code, region_name, menu_code, menu_name, price.

    16개 시도를 모두 돌려준다. 제주(JEJU_REGION_CODE) vs 다른 시도 15개 평균, 16개 시도 중 순위, 가격 지수는 서비스가 계산한다.
    """
    stmt = select(Price.year_month, Price.region_code, Price.region_name, Price.menu_code, Price.menu_name, Price.price)
    if year_months is not None:
        stmt = stmt.where(Price.year_month.in_(year_months))
    if menu_codes is not None:
        stmt = stmt.where(Price.menu_code.in_(menu_codes))
    if region_codes is not None:
        stmt = stmt.where(Price.region_code.in_(region_codes))
    stmt = stmt.order_by(Price.year_month, Price.menu_code, Price.region_code)
    return [dict(row) for row in session.execute(stmt).mappings()]
