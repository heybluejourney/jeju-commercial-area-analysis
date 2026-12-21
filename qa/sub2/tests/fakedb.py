"""QA용 가짜 데이터베이스: 메모리 SQLite 에 작은 표본 데이터를 넣는다. 공용 PostgreSQL 은 부르지 않는다.

앱 코드(repository 쿼리 포함)는 그대로 두고 연결만 바꾼다. 기대값은 exp.py 에 손으로 계산한 상수로 둔다.

표본 구성
- 읍면동 6곳: 애월읍·일도1동·우도면(섬, 지표에서 제외)·용담2동(제주시), 남원읍·정방동(서귀포시)
- sub2 세 테이블(내비·외식 소비·외식물가)은 2026-01~04. 내비만 2025-12가 더 있어 고를 수 있는 달은 세 테이블이 겹치는 01~04다
- sub1 카드·SKT 방문객은 2026-01~03(결합 분석은 03에서 잘린다). 내국인 관광객 용담2동에 이상치 칸 1개
- sub3 점포 스냅샷은 2026-03 한 달. 음식(I2) 한식·카페와 음식이 아닌 소매(G2) 점포를 함께 넣는다
"""

from datetime import datetime

from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.models.base import Base
from app.models.common import CommonRegion
from app.models.sub1 import Sub1CardConsumptionMonthly, Sub1VisitorsMonthly
from app.models.sub2 import Sub2DiningPriceMonthly, Sub2DiningSpendMonthly, Sub2NavArrivalMonthly
from app.models.sub3 import Sub3Industry, Sub3Snapshot, Sub3StoreCount

MONTHS = ['202601', '202602', '202603', '202604']
CARD_MONTHS = ['202601', '202602', '202603']
SNAPSHOT = '202603'
JEJU = '6490000'

# (행정동 코드, 시, 읍면동, 시 코드)
REGIONS = [
    ('5011025000', '제주시', '애월읍', '50110'),
    ('5011051000', '제주시', '일도1동', '50110'),
    ('5011033000', '제주시', '우도면', '50110'),
    ('5011066000', '제주시', '용담2동', '50110'),
    ('5013025300', '서귀포시', '남원읍', '50130'),
    ('5013052000', '서귀포시', '정방동', '50130'),
]
CODE = {name: code for code, _, name, _ in REGIONS}

# 내비 도착: 읍면동 → (관광객 01~04, 도민 01~04). 2025-12는 모든 읍면동 관광객·도민 1,000건씩
NAV = {
    '애월읍': ([30000, 20000, 25000, 40000], [10000] * 4),
    '일도1동': ([5000] * 4, [20000] * 4),
    '우도면': ([100, 50, 80, 200], [10] * 4),
    '용담2동': ([50000] * 4, [10000] * 4),
    '남원읍': ([20000, 10000, 15000, 20000], [5000] * 4),
    '정방동': ([24000, 6000, 12000, 18000], [3000] * 4),
}

# 도민 외식 소비: (코드, 이름, 01~04 금액). 기타 간이는 기간 구성비 1% 미만이라 증감 순위에서 빠진다
SPEND = [
    ('56111', '한식 일반 음식점업', [1000000, 1100000, 1200000, 900000]),
    ('56221', '커피 전문점', [500000, 400000, 450000, 600000]),
    ('5615', '제과점업', [300000] * 4),
    ('56199', '기타 간이 음식점업', [10000, 20000, 10000, 5000]),
]

# 외식물가: 메뉴 → (이름, 제주 01~04, 다른 시도 3곳 가격). 삼겹살 환산 전(BD)은 비교에서 빠진다
PRICE_REGIONS = [('6110000', '서울'), ('6260000', '부산'), ('6270000', '대구')]
PRICE = {
    'BA': ('냉면', [11000, 11000, 12000, 12000], [10000, 11000, 12000]),
    'BB': ('비빔밥', [9000] * 4, [10000, 10000, 10000]),
    'BC': ('김치찌개 백반', [8500, 8000, 8000, 8000], [8000, 7000, 9000]),
    'BD': ('삼겹살 환산 전', [20000] * 4, [15000, 15000, 15000]),
    'BE': ('삼겹살 환산 후', [17000, 18000, 17500, 18000], [17000, 18000, 19000]),
}

# sub1 카드(달마다 같은 값): (관광객구분, 읍면동, 업종) → (금액, 이용건수)
CARD = {
    ('내국인 관광객', '애월읍', '음식점업'): (3000000, 100),
    ('내국인 관광객', '애월읍', '숙박업'): (2000000, 20),
    ('내국인 관광객', '애월읍', '소매업'): (1000000, 50),
    ('내국인 관광객', '일도1동', '음식점업'): (1000000, 10),
    ('내국인 관광객', '우도면', '음식점업'): (500000, 40),
    ('내국인 관광객', '남원읍', '음식점업'): (2000000, 60),
    ('내국인 관광객', '남원읍', '숙박업'): (4000000, 30),
    ('내국인 관광객', '정방동', '음식점업'): (900000, 9),
    ('내국인 관광객', '용담2동', '음식점업'): (6000000, 200),
    ('도민', '애월읍', '음식점업'): (1000000, 40),
    ('도민', '애월읍', '소매업'): (3000000, 60),
    ('도민', '일도1동', '음식점업'): (2000000, 50),
    ('도민', '일도1동', '소매업'): (2000000, 50),
    ('외국인 관광객', '애월읍', '음식점업'): (99999999, 999),   # 외국인은 어디에도 들어가면 안 된다
}
# 이상치 칸: 합계에는 넣고, 1건당 소비 순위·1곳당 소비에서는 뺀다
OUTLIER = ('202602', '내국인 관광객', '용담2동', '기타서비스업', 900000000, 1)

# SKT 내국인 방문객(달마다 같은 값)
VISITORS = {'애월읍': 100000, '일도1동': 50000, '우도면': 1000, '용담2동': 400000, '남원읍': 40000, '정방동': 30000}

# sub3 점포 수(2026-03): (읍면동, 소분류) → 점포 수. I2 음식만 센다. G2(소매)는 빠져야 한다
INDUSTRY = [('I20101', '백반/한정식', 'I201', '한식', 'I2', '음식'), ('I21201', '카페', 'I212', '비알코올 음료점업', 'I2', '음식'),
            ('G20401', '슈퍼마켓', 'G204', '종합 소매', 'G2', '소매')]
STORES = {
    ('애월읍', 'I20101'): 30, ('애월읍', 'I21201'): 10, ('애월읍', 'G20401'): 100,
    ('일도1동', 'I20101'): 50, ('일도1동', 'I21201'): 30,
    ('우도면', 'I20101'): 5,
    ('용담2동', 'I20101'): 15, ('용담2동', 'I21201'): 5,
    ('남원읍', 'I20101'): 10,
    ('정방동', 'I20101'): 20, ('정방동', 'I21201'): 20,
}

TABLES = [CommonRegion, Sub2NavArrivalMonthly, Sub2DiningSpendMonthly, Sub2DiningPriceMonthly,
          Sub1CardConsumptionMonthly, Sub1VisitorsMonthly, Sub3Snapshot, Sub3Industry, Sub3StoreCount]


def build():
    """시드를 넣은 메모리 DB 엔진을 만든다."""
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLES])
    with engine.begin() as conn:
        def insert(table, rows):
            if rows:
                cols = list(rows[0])
                conn.execute(text(f'INSERT INTO {table} ({", ".join(cols)}) VALUES ({", ".join(":" + c for c in cols)})'), rows)

        insert('common_region', [dict(adm_dong_code=code, adm_dong_code8=code[:8], ijto_code7=code[:7], ijto_code8=code[:8],
                                      sigungu_code=sc, sigungu_name=sg, emd_name=name, emd_type=name[-1], area_name=sg)
                                 for code, sg, name, sc in REGIONS])
        nav = []
        for name, (tourist, resident) in NAV.items():
            nav += [dict(year_month='202512', adm_dong_code=CODE[name], visitor_type=v, arrival_count=1000) for v in ('관광객', '도민')]
            for i, ym in enumerate(MONTHS):
                nav += [dict(year_month=ym, adm_dong_code=CODE[name], visitor_type='관광객', arrival_count=tourist[i]),
                        dict(year_month=ym, adm_dong_code=CODE[name], visitor_type='도민', arrival_count=resident[i])]
        insert('sub2_nav_arrival_monthly', nav)
        insert('sub2_dining_spend_monthly', [dict(year_month=ym, industry_code=code, industry_name=name, spend_amount=values[i])
                                             for code, name, values in SPEND for i, ym in enumerate(MONTHS)])
        price = []
        for code, (name, jeju, others) in PRICE.items():
            for i, ym in enumerate(MONTHS):
                price.append(dict(year_month=ym, region_code=JEJU, region_name='제주', menu_code=code, menu_name=name, price=jeju[i]))
                price += [dict(year_month=ym, region_code=rc, region_name=rn, menu_code=code, menu_name=name, price=p)
                          for (rc, rn), p in zip(PRICE_REGIONS, others)]
        insert('sub2_dining_price_monthly', price)
        card = [dict(year_month=ym, visitor_type=v, adm_dong_code=CODE[d], industry_name=ind, use_count=uc, amount=amt,
                     source_row_count=1, quality_flag=None)
                for ym in CARD_MONTHS for (v, d, ind), (amt, uc) in CARD.items()]
        ym, v, d, ind, amt, uc = OUTLIER
        card.append(dict(year_month=ym, visitor_type=v, adm_dong_code=CODE[d], industry_name=ind, use_count=uc, amount=amt,
                         source_row_count=1, quality_flag='outlier'))
        insert('sub1_card_consumption_monthly', card)
        insert('sub1_visitors_monthly', [dict(year_month=ym, adm_dong_code=CODE[d], domestic_visitors=n, foreign_visitors=0, total_visitors=n)
                                         for ym in CARD_MONTHS for d, n in VISITORS.items()])
        insert('sub3_snapshot', [dict(year_month=SNAPSHOT, collected_at=datetime(2026, 3, 15), total_count=345, duplicate_count=0,
                                      source_endpoint='storeListInDong')])
        insert('sub3_industry', [dict(scls_code=s, scls_name=sn, mcls_code=m, mcls_name=mn, lcls_code=lc, lcls_name=ln,
                                      view_code=lc, view_name=ln, segment='general') for s, sn, m, mn, lc, ln in INDUSTRY])
        insert('sub3_store_count', [dict(year_month=SNAPSHOT, adm_dong_code=CODE[d], scls_code=s, store_count=n)
                                    for (d, s), n in STORES.items()])
    return engine
