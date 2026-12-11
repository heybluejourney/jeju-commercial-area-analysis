"""sub3 점포·경쟁 강도 테이블 매핑.

테이블 정의: database/migrations/202612110926__sub3__create_tables.sql, 설계: sub3_DB_ERD.md
읍면동은 `common_region`(models/common.py 의 CommonRegion)을 참조한다.
"""

from datetime import datetime

from sqlalchemy import CHAR, ForeignKey, Integer, String, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.common import CommonRegion


class Sub3Snapshot(Base):
    """수집 기준월. 지금은 최신 스냅샷 1행(202609)뿐이다."""

    __tablename__ = 'sub3_snapshot'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)      # 기준월 YYYYMM
    collected_at: Mapped[datetime] = mapped_column(TIMESTAMP)               # 수집 시각
    total_count: Mapped[int] = mapped_column(Integer)                       # 원본 총 건수(중복 포함)
    duplicate_count: Mapped[int] = mapped_column(Integer)                   # 중복으로 집계에서 뺀 건수
    source_endpoint: Mapped[str] = mapped_column(String(40))                # 호출한 API 엔드포인트


class Sub3Industry(Base):
    """업종 코드표 (소분류 247행). 중·대분류, 화면 묶음, 분석 구분을 같은 행에 둔다."""

    __tablename__ = 'sub3_industry'

    scls_code: Mapped[str] = mapped_column(String(10), primary_key=True)    # 소분류 코드
    scls_name: Mapped[str] = mapped_column(String(40))
    mcls_code: Mapped[str] = mapped_column(String(10))                      # 중분류
    mcls_name: Mapped[str] = mapped_column(String(40))
    lcls_code: Mapped[str] = mapped_column(String(10))                      # 대분류
    lcls_name: Mapped[str] = mapped_column(String(20))
    view_code: Mapped[str] = mapped_column(String(10))                      # 화면 업종 묶음(여행사·렌터카는 N1G)
    view_name: Mapped[str] = mapped_column(String(20))
    segment: Mapped[str] = mapped_column(String(12))                        # general / specialized


class Sub3StoreCount(Base):
    """읍면동 × 업종(소분류) 점포 수 (중복 제외). 분석의 중심 테이블."""

    __tablename__ = 'sub3_store_count'

    year_month: Mapped[str] = mapped_column(ForeignKey('sub3_snapshot.year_month'), primary_key=True)
    adm_dong_code: Mapped[str] = mapped_column(ForeignKey('common_region.adm_dong_code'), primary_key=True)
    scls_code: Mapped[str] = mapped_column(ForeignKey('sub3_industry.scls_code'), primary_key=True)
    store_count: Mapped[int] = mapped_column(Integer)                       # 점포 수 (1 이상)

    snapshot: Mapped[Sub3Snapshot] = relationship(lazy='raise')
    region: Mapped[CommonRegion] = relationship(lazy='raise')
    industry: Mapped[Sub3Industry] = relationship(lazy='raise')
