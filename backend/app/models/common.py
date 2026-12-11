"""공통 코드 테이블 매핑 (여러 주제가 함께 쓴다).

테이블 정의: database/migrations/202612101123__common__create_region.sql
읽기 전용으로 쓴다. 값은 마이그레이션이 넣으므로 코드에서 고치지 않는다.
"""

from sqlalchemy import CHAR, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CommonRegion(Base):
    """팀 공통 읍면동 코드표 (43행)."""

    __tablename__ = 'common_region'

    adm_dong_code: Mapped[str] = mapped_column(CHAR(10), primary_key=True)  # 행정동 코드 10자리
    adm_dong_code8: Mapped[str] = mapped_column(CHAR(8))      # 앞 8자리. 상가(상권)정보(sub3) adongCd
    ijto_code7: Mapped[str] = mapped_column(CHAR(7))          # 제주관광빅데이터플랫폼 7자리. BC카드(sub1)
    ijto_code8: Mapped[str] = mapped_column(CHAR(8))          # 제주관광빅데이터플랫폼 8자리. 내비 도착(sub2)
    sigungu_code: Mapped[str] = mapped_column(CHAR(5))        # 50110 제주시, 50130 서귀포시
    sigungu_name: Mapped[str] = mapped_column(String(10))     # 제주시 / 서귀포시
    emd_name: Mapped[str] = mapped_column(String(20))         # 읍면동명
    emd_type: Mapped[str] = mapped_column(String(2))          # 읍 / 면 / 동
    area_name: Mapped[str] = mapped_column(String(20))        # 권역(관광빅데이터플랫폼 구분)
