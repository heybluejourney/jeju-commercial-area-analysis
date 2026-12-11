"""sub5 제주지역 물가지수 동향 테이블 매핑.

테이블 정의: database/migrations/202612091117__sub5__create_tables.sql, 설계: sub5_DB_ERD.md
카드 소비는 sub1 이 적재한 `sub1_card_consumption_monthly` 를 조회해 쓴다(repositories/sub5.py 참고).
읍면동 이름은 `common_region`(models/common.py 의 CommonRegion)으로 붙인다.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import CHAR, Date, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Sub5PriceIndexYearly(Base):
    """제주지역 물가지수 (연 단위, 2020년=100)."""

    __tablename__ = 'sub5_price_index_yearly'

    year: Mapped[str] = mapped_column(CHAR(4), primary_key=True)                # 연도 YYYY
    consumer_price: Mapped[Decimal] = mapped_column(Numeric(12, 5))             # 소비자물가지수
    living_price: Mapped[Decimal] = mapped_column(Numeric(12, 5))               # 생활물가지수
    fresh_food_price: Mapped[Decimal] = mapped_column(Numeric(12, 5))           # 신선식품지수
    base_note: Mapped[str] = mapped_column(String(20))                          # 기준 표기(2020년=100%)
    data_date: Mapped[date] = mapped_column(Date)                               # 데이터 기준 일자


class Sub5ConsumerSurveyMonthly(Base):
    """소비자동향조사(한국은행, 제주) 월별 지표. 세로형이며 값이 없는 달은 행이 없다."""

    __tablename__ = 'sub5_consumer_survey_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)          # 기준연월 YYYYMM
    indicator: Mapped[str] = mapped_column(String(40), primary_key=True)        # 지표명(소비자심리지수 등)
    region: Mapped[str] = mapped_column(String(10), primary_key=True)           # 지역(제주)
    stat_type: Mapped[str] = mapped_column(String(20), primary_key=True)        # 원자료 / 전기대비증감 / 전기대비증감률
    category: Mapped[str] = mapped_column(String(40))                           # 지표 분류
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2))                      # 값(CSI 는 100 기준)
