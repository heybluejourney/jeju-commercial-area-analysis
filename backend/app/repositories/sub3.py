"""sub3 점포·경쟁 강도 DB 조회 계층 (ORM 쿼리만 하고 계산은 services/sub3.py 가 한다).

- 세션은 라우터가 `Depends(get_session)` 으로 받아 서비스를 거쳐 넘긴다. 여기서는 커밋하지 않는다.
- 비중·쏠림 지수 같은 계산은 하지 않는다. DB 에서는 읍면동 × 업종 묶음(약 300행)까지만 집계해 가져온다.
- 반환값은 열 이름으로 읽는 Row 목록이다(예: row.emd_name).
- 점포 수(store_count)는 이미 중복을 뺀 값이다(load.py 가 적재).
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.common import CommonRegion
from app.models.sub3 import Sub3Industry, Sub3Snapshot, Sub3StoreCount


def get_latest_snapshot(session: Session) -> Sub3Snapshot | None:
    """가장 최근 기준월 한 건. 적재 전이면 None."""
    return session.scalars(select(Sub3Snapshot).order_by(Sub3Snapshot.year_month.desc()).limit(1)).first()


def list_dongs(session: Session, year_month: str):
    """점포가 있는 읍면동 목록: emd_name, sigungu_name (시·군, 이름 순)."""
    stmt = (
        select(CommonRegion.emd_name, CommonRegion.sigungu_name)
        .where(CommonRegion.adm_dong_code.in_(
            select(Sub3StoreCount.adm_dong_code).where(Sub3StoreCount.year_month == year_month)))
        .order_by(CommonRegion.sigungu_name.desc(), CommonRegion.emd_name)  # 제주시, 서귀포시 순
    )
    return session.execute(stmt).all()


def list_view_groups(session: Session, year_month: str, segment: str):
    """구분 안의 업종 묶음별 점포 수: view_name, store_count (많은 순)."""
    total = func.sum(Sub3StoreCount.store_count).label('store_count')
    stmt = (
        select(Sub3Industry.view_name, total)
        .join(Sub3StoreCount, Sub3StoreCount.scls_code == Sub3Industry.scls_code)
        .where(Sub3StoreCount.year_month == year_month, Sub3Industry.segment == segment)
        .group_by(Sub3Industry.view_name)
        .order_by(total.desc(), Sub3Industry.view_name)
    )
    return session.execute(stmt).all()


def count_by_dong_view(session: Session, year_month: str, segment: str):
    """구분 안의 읍면동 × 업종 묶음 점포 수: emd_name, sigungu_name, view_name, store_count.

    집계의 기본 단위다. 제주 전체 비중(쏠림 지수의 분모), 읍면동·업종별 합계, 히트맵이 모두 이 결과에서 나온다.
    """
    stmt = (
        select(
            CommonRegion.emd_name,
            CommonRegion.sigungu_name,
            Sub3Industry.view_name,
            func.sum(Sub3StoreCount.store_count).label('store_count'),
        )
        .join(CommonRegion, CommonRegion.adm_dong_code == Sub3StoreCount.adm_dong_code)
        .join(Sub3Industry, Sub3Industry.scls_code == Sub3StoreCount.scls_code)
        .where(Sub3StoreCount.year_month == year_month, Sub3Industry.segment == segment)
        .group_by(CommonRegion.emd_name, CommonRegion.sigungu_name, Sub3Industry.view_name)
    )
    return session.execute(stmt).all()


def count_by_dong_mcls(session: Session, year_month: str, segment: str, view_name: str):
    """업종 묶음 하나의 읍면동 × 중분류(세부 업종) 점포 수: emd_name, sigungu_name, mcls_name, store_count.

    업종을 골랐을 때 세부 업종 막대 차트에 쓴다. 시·군·읍면동 필터는 서비스가 적용한다.
    """
    stmt = (
        select(
            CommonRegion.emd_name,
            CommonRegion.sigungu_name,
            Sub3Industry.mcls_name,
            func.sum(Sub3StoreCount.store_count).label('store_count'),
        )
        .join(CommonRegion, CommonRegion.adm_dong_code == Sub3StoreCount.adm_dong_code)
        .join(Sub3Industry, Sub3Industry.scls_code == Sub3StoreCount.scls_code)
        .where(
            Sub3StoreCount.year_month == year_month,
            Sub3Industry.segment == segment,
            Sub3Industry.view_name == view_name,
        )
        .group_by(CommonRegion.emd_name, CommonRegion.sigungu_name, Sub3Industry.mcls_name)
    )
    return session.execute(stmt).all()
