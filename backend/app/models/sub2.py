"""sub2 도민 외식·유입 대비 소비 테이블 매핑.

테이블 정의: database/migrations/202612101426__sub2__create_tables.sql,
             202612101541__sub2__move_menu_industry_to_service.sql (연결표 삭제, 가격 테이블에 menu_name 추가)
설계: docs/01_서비스기획_아키텍처설계서/sub2.md, sub2_DB_ERD.md

- 테이블은 마이그레이션 SQL 이 만든다. 이 파일은 이미 있는 테이블을 파이썬 클래스로 "매핑"만 한다.
- 데이터는 backend/collectors/sub2/load.py 가 적재한다. API 에서는 읽기만 한다.
- CHECK 제약은 DB 에 있으므로 모델에서 다시 검사하지 않는다. 코드에서 쓰는 값만 아래 상수로 모은다.
- sub1 테이블(BC카드, SKT 방문객)은 여기서 다시 매핑하지 않는다. 결합할 때는 app.models.sub1 을 import 한다.
- 관계(relationship)는 lazy='raise' 다. 몰래 SQL 이 나가는 일(N+1)을 막고, 필요하면 repository 에서 join 으로 명시한다.
- 분석 규칙(추자·우도 제외)은 테이블이 아니라 services/sub2.py 상수(EXCLUDED_DONGS)에 있다. 메뉴 → 업종 연결은 2026-12-15부터 쓰지 않는다.
"""

from sqlalchemy import BigInteger, CHAR, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.common import CommonRegion

# DB CHECK 제약과 같은 값. 내비에는 내·외국인 구분이 없다(관광객은 내국인 관광객으로 간주, services/sub2.py).
VISITOR_TYPES = ('도민', '관광객')

# 외식물가 시도 코드 (행정안전부 지자체 코드 7자리). 16개 시도, 세종 없음. 2026-12-11 DB 확인.
JEJU_REGION_CODE = '6490000'


class Sub2NavArrivalMonthly(Base):
    """내비게이션 도착 수: 월 × 읍면동 × 도민/관광객 (860행 = 10개월 × 43개 읍면동 × 2).

    내비 이용자 표본이라 실제 방문자 수가 아니다. 지역끼리·월끼리 비교하는 상대 지표로만 쓴다.
    추자면·우도면도 행은 있다. 도착을 분모로 쓰는 지표에서만 services/sub2.py 의 EXCLUDED_DONGS 로 뺀다.
    """

    __tablename__ = 'sub2_nav_arrival_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)               # 기준연월 YYYYMM
    adm_dong_code: Mapped[str] = mapped_column(
        ForeignKey('common_region.adm_dong_code'), primary_key=True)                 # 도착지 행정동 코드 10자리
    visitor_type: Mapped[str] = mapped_column(String(3), primary_key=True)           # VISITOR_TYPES 중 하나

    arrival_count: Mapped[int] = mapped_column(Integer)                              # 도착 수 (0 이상)

    region: Mapped[CommonRegion] = relationship(lazy='raise')


class Sub2DiningSpendMonthly(Base):
    """도민·개인 BC카드 외식 소비: 월 × 음식점 세부업종 19개 (190행). 지역 구분 없음(제주 전체).

    월 합계는 sub1 BC카드 도민 음식점업과 월마다 수십 원 이내로 같다(같은 원천).
    """

    __tablename__ = 'sub2_dining_spend_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)
    industry_code: Mapped[str] = mapped_column(String(5), primary_key=True)          # 한국표준산업분류(KSIC). 제과점업만 4자리 5615

    industry_name: Mapped[str] = mapped_column(String(40))                           # 세부업종명
    spend_amount: Mapped[int] = mapped_column(BigInteger)                            # 소비금액(원)


class Sub2DiningPriceMonthly(Base):
    """외식물가 평균 가격: 월 × 시도 16개 × 메뉴 9개 (1,440행). 행정안전부 지방물가정보.

    메뉴 → 음식점 세부업종 연결은 2026-12-15부터 쓰지 않는다(sub2.md L10).
    """

    __tablename__ = 'sub2_dining_price_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)
    region_code: Mapped[str] = mapped_column(CHAR(7), primary_key=True)              # 시도 코드. 제주는 JEJU_REGION_CODE
    menu_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)                # BA ~ BI

    region_name: Mapped[str] = mapped_column(String(20))                             # 시도명 (예: 제주)
    menu_name: Mapped[str] = mapped_column(String(20))                               # 메뉴명 (예: 삼겹살 환산 후)
    price: Mapped[int] = mapped_column(Integer)                                      # 평균 가격(원)
