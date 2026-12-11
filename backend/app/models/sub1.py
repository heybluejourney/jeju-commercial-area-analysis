"""sub1 지역별 도민·내국인 관광객·외국인 관광객 소비 동향 테이블 매핑.

테이블 정의: database/migrations/202612101051__sub1__create_tables.sql,
             202612101125__sub1__use_common_region.sql (읍면동 FK 를 common_region 으로 변경)
설계: docs/01_서비스기획_아키텍처설계서/sub1.md, sub1_DB_ERD.md

- 테이블은 마이그레이션 SQL 이 만든다. 이 파일은 이미 있는 테이블을 파이썬 클래스로 "매핑"만 한다.
- 데이터는 backend/collectors/sub1/load.py 가 적재한다. API 에서는 읽기만 한다.
- CHECK 제약(관광객구분 3개, 업종 5개, 금액 ≥ 1 등)은 DB 에 있으므로 모델에서 다시 검사하지 않는다.
  다만 코드에서 쓰는 값은 아래 상수로 모아 두어, 오타가 나면 조회 결과가 비는 일을 막는다.
- 관계(relationship)는 lazy='raise' 다. `row.region` 처럼 접근만 해서 몰래 SQL 이 나가는 일(N+1)을 막고,
  필요하면 repository 에서 join 이나 selectinload 로 명시해서 불러온다.
"""

from sqlalchemy import BigInteger, CHAR, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.common import CommonRegion

# DB CHECK 제약과 같은 값. 화면·서비스는 이 상수를 쓴다.
VISITOR_TYPES = ('도민', '내국인 관광객', '외국인 관광객')
INDUSTRIES = ('소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업')
QUALITY_OUTLIER = 'outlier'
# 권역(제공처 구분) 6개의 화면 순서 (sub1.md Q12). common_region.area_name 값과 같다.
# 지도 구역: 읍면동 43곳을 해안·중산간·부속 섬 8구역으로 묶는다(sub1.md Q16).
# 데이터는 읍면동 단위라 한 읍면동 안을 해안·산간으로 나누지 않는다. 생활권(마을·시가지)이 어디에 있는지로 묶었다.
# (이름, 종류 coast/mountain/island, 읍면동 이름들). 순서가 화면 순서다.
ZONES = (
    ('제주 시내', 'coast', ('일도1동', '일도2동', '이도1동', '이도2동', '삼도1동', '삼도2동', '용담1동', '용담2동',
                          '건입동', '화북동', '삼양동', '연동', '노형동', '외도동', '이호동', '도두동')),
    ('제주 중산간', 'mountain', ('아라동', '오라동', '봉개동')),
    ('북동부 해안', 'coast', ('조천읍', '구좌읍')),
    ('북서부 해안', 'coast', ('애월읍', '한림읍', '한경면')),
    ('남동부 해안', 'coast', ('성산읍', '표선면', '남원읍')),
    ('서귀포 시내', 'coast', ('송산동', '정방동', '중앙동', '천지동', '효돈동', '영천동', '동홍동', '서홍동',
                            '대륜동', '대천동', '중문동', '예래동')),
    ('남서부 해안', 'coast', ('대정읍', '안덕면')),
    ('부속 섬', 'island', ('우도면', '추자면')),
)

AREA_ORDER = ('제주시 동지역', '제주시 동부지역', '제주시 서부지역', '서귀포시 동지역', '서귀포시 동부지역', '서귀포시 서부지역')


class Sub1CardConsumptionMonthly(Base):
    """BC카드 개인 결제 소비: 월 × 관광객구분 × 읍면동(가맹점 소재지) × 업종 (48,598행).

    원본에 없는 조합은 행이 없다(0 으로 채우지 않음). 화면에서는 "자료 없음"으로 보여 준다.
    """

    __tablename__ = 'sub1_card_consumption_monthly'

    # 기본 키 4개 = 한 행을 구분하는 조합
    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)               # 기준연월 YYYYMM
    visitor_type: Mapped[str] = mapped_column(String(10), primary_key=True)          # VISITOR_TYPES 중 하나
    adm_dong_code: Mapped[str] = mapped_column(
        ForeignKey('common_region.adm_dong_code'), primary_key=True)                 # 가맹점 소재 읍면동
    industry_name: Mapped[str] = mapped_column(String(20), primary_key=True)         # INDUSTRIES 중 하나

    use_count: Mapped[int] = mapped_column(BigInteger)          # 이용건수. 30건 미만은 순위 제외, 10건 미만은 건당 금액 미표시
    amount: Mapped[int] = mapped_column(BigInteger)             # 소비금액(원). 합계가 수십조라 BIGINT
    source_row_count: Mapped[int] = mapped_column(Integer)      # 합친 원본 행 수 (도민 1, 내국인 ≤ 16, 외국인 ≤ 105)
    quality_flag: Mapped[str | None] = mapped_column(String(10))  # 'outlier' 또는 NULL. 합계에는 포함, 순위·지수에서 제외

    region: Mapped[CommonRegion] = relationship(lazy='raise')

    @property
    def is_outlier(self) -> bool:
        return self.quality_flag == QUALITY_OUTLIER


class Sub1VisitorsMonthly(Base):
    """읍면동별 방문객 추정치: 월 × 읍면동 (3,483행 = 81개월 × 43개 읍면동).

    SKT 통신 기반 연인원(읍면동 간 중복 포함)이라 사람 수가 아니다. "1인당 소비"에 쓰지 않는다.
    """

    __tablename__ = 'sub1_visitors_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)
    adm_dong_code: Mapped[str] = mapped_column(ForeignKey('common_region.adm_dong_code'), primary_key=True)

    domestic_visitors: Mapped[int] = mapped_column(Integer)    # 내국인 방문객 추정치
    foreign_visitors: Mapped[int] = mapped_column(Integer)     # 외국인 방문객 추정치 (0 가능)
    total_visitors: Mapped[int] = mapped_column(Integer)       # 내국인 + 외국인 (DB CHECK 로 보장)

    region: Mapped[CommonRegion] = relationship(lazy='raise')
