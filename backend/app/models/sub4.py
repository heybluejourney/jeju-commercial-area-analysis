"""sub4 시간대·연령대별 소비 패턴 테이블 ORM 모델.

- 테이블은 database/migrations 의 SQL 이 만든다. 모델은 이미 있는 테이블을 읽는 지도다.
- CHECK 제약은 DB 가 지키므로 여기서 다시 검사하지 않고, 코드에서 쓰는 값만 상수로 모은다.
"""

from sqlalchemy import CHAR, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

TIME_TYPES = ('오전', '점심', '오후', '저녁', '밤')
USER_TYPES = ('제주도민', '내국인', '법인', '일본', '중국', '동남아', '기타외국')


class Sub4CardTimeMonthly(Base):
    """월별 시간대·이용자 유형·연령대별 카드 이용 금액 (단위: 백만원)."""

    __tablename__ = 'sub4_card_time_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)
    time_type: Mapped[str] = mapped_column(String(5), primary_key=True)
    user_type: Mapped[str] = mapped_column(String(10), primary_key=True)
    age_range: Mapped[str] = mapped_column(String(10), primary_key=True)

    amount_million: Mapped[int] = mapped_column(Integer)


class Sub4HolidayMonthly(Base):
    """월별 공휴일 수 (전체, 평일에 낀 공휴일)."""

    __tablename__ = 'sub4_holiday_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)

    holiday_count: Mapped[int] = mapped_column(SmallInteger)
    weekday_holiday_count: Mapped[int] = mapped_column(SmallInteger)