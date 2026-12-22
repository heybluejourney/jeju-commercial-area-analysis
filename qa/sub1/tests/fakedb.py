"""QA용 가짜 데이터베이스: 메모리 SQLite 에 작은 표본 데이터를 넣는다. 공용 PostgreSQL 은 부르지 않는다.

앱 코드(repository 의 ORM 쿼리 포함)는 그대로 두고 연결만 바꾼다. 값은 아래 규칙으로 정했고, 기대값은 exp.py 가 같은 규칙을 산술로 계산한다.

- 기간: 2022-01 ~ 2025-03 (2022~2024년은 12개월, 2025년은 1~3월만 → 마지막 해가 12개월이 안 된다)
- 읍면동: 코드표는 실제와 같은 43곳(backend/collectors/common/region.csv). 카드·방문객 자료는 5곳에만 있다
    연동(제주시 동지역, 가중 4), 애월읍(제주시 서부지역, 3), 한림읍(제주시 서부지역, 2), 성산읍(서귀포시 동부지역, 2), 안덕면(서귀포시 서부지역, 1)
- 업종: 소매업(가중 3), 음식점업(2), 숙박업(1)만 기본 자료가 있다. 예술스포츠여가업은 이상치 한 셀뿐, 기타서비스업은 도민·연동에만 있다
- 기본 셀(월 하나) 금액(원) = 방문객 유형·연도 단위(UNIT, 천 원) × 1,000 × 업종 가중 × 읍면동 가중. 이용건수 = 금액 ÷ 100,000 (소수점 버림)
- 달마다 다른 셀(최고·최저 달 확인용): 도민·연동·기타서비스업 = 월 번호(1~12) × 1,000,000 원, 이용건수 50건
- 이상치 셀: 2024-05 외국인 관광객·안덕면·예술스포츠여가업 900,000,000 원(이용건수 2건, quality_flag = outlier). 합계에는 들어가고 순위·지수에서는 빠져야 한다
- 방문객(월 하나, 명): VISITORS 표. 달마다 같다
"""

import csv
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'backend'))

from app.models.base import Base  # noqa: E402
from app.models.common import CommonRegion  # noqa: E402
from app.models.sub1 import Sub1CardConsumptionMonthly as Card, Sub1VisitorsMonthly as Visitors  # noqa: E402

YEARS = ['2022', '2023', '2024', '2025']
MONTHS = [f'{y}{m:02d}' for y in YEARS[:3] for m in range(1, 13)] + ['202501', '202502', '202503']

UNIT = {   # 방문객 유형 → 연도 → 천 원
    '도민':          {'2022': 900,  '2023': 1000, '2024': 1100, '2025': 1210},
    '내국인 관광객': {'2022': 1500, '2023': 2000, '2024': 1800, '2025': 1800},
    '외국인 관광객': {'2022': 50,   '2023': 100,  '2024': 200,  '2025': 300},
}
IND_W = {'소매업': 3, '음식점업': 2, '숙박업': 1}
DONGS = {   # 읍면동 이름 → (행정동 코드, 가중)
    '연동': ('5011065000', 4),
    '애월읍': ('5011025300', 3),
    '한림읍': ('5011025000', 2),
    '성산읍': ('5013025900', 2),
    '안덕면': ('5013031000', 1),
}
VISITORS = {'연동': (100000, 1000), '애월읍': (50000, 2000), '한림읍': (40000, 500), '성산읍': (60000, 3000), '안덕면': (20000, 1000)}   # (내국인, 외국인)
EXTRA_INDUSTRY = '기타서비스업'
OUTLIER = ('202405', '외국인 관광객', '안덕면', '예술스포츠여가업', 900_000_000, 2)


def base_amount(visitor, year, industry, dong):
    return UNIT[visitor][year] * 1000 * IND_W[industry] * DONGS[dong][1]


def extra_amount(month):
    return int(month[4:]) * 1_000_000


def regions():
    with open(ROOT / 'backend' / 'collectors' / 'common' / 'region.csv', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def build():
    """시드를 넣은 메모리 DB 엔진을 만든다."""
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[CommonRegion.__table__, Card.__table__, Visitors.__table__])
    with Session(engine) as s:
        for row in regions():
            s.add(CommonRegion(**row))
        for ym in MONTHS:
            year = ym[:4]
            for visitor in UNIT:
                for industry in IND_W:
                    for dong, (code, _) in DONGS.items():
                        amount = base_amount(visitor, year, industry, dong)
                        s.add(Card(year_month=ym, visitor_type=visitor, adm_dong_code=code, industry_name=industry,
                                   use_count=amount // 100000, amount=amount, source_row_count=1, quality_flag=None))
            s.add(Card(year_month=ym, visitor_type='도민', adm_dong_code=DONGS['연동'][0], industry_name=EXTRA_INDUSTRY,
                       use_count=50, amount=extra_amount(ym), source_row_count=1, quality_flag=None))
            for dong, (code, _) in DONGS.items():
                domestic, foreign = VISITORS[dong]
                s.add(Visitors(year_month=ym, adm_dong_code=code, domestic_visitors=domestic, foreign_visitors=foreign,
                               total_visitors=domestic + foreign))
        ym, visitor, dong, industry, amount, count = OUTLIER
        s.add(Card(year_month=ym, visitor_type=visitor, adm_dong_code=DONGS[dong][0], industry_name=industry,
                   use_count=count, amount=amount, source_row_count=1, quality_flag='outlier'))
        s.commit()
    return engine
