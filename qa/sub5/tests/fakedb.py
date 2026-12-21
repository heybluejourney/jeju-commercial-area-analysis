"""QA용 가짜 데이터베이스: 메모리 SQLite 에 작은 표본 데이터를 넣는다. 공용 PostgreSQL 은 부르지 않는다.

앱 코드(repository SQL 포함)는 그대로 두고 연결만 바꾼다. 값은 아래 규칙으로 정했고, 기대값은 테스트가 손으로 계산한 상수로 쓴다.
  카드 금액(원, 월 하나) = 방문객·연도 단위(UNIT, 천 원) × 1,000 × 업종 가중(IND_W) × 읍면동 가중(DONG_W)
  이용건수(월 하나) = 금액 ÷ 100,000 (소수점 버림). 연도 값은 12개월 합이다(2026년은 3개월).
"""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from app.models.base import Base  # noqa: E402
from app.models.common import CommonRegion  # noqa: E402
from app.models.sub5 import Sub5ConsumerSurveyMonthly, Sub5PriceIndexYearly  # noqa: E402

YEARS = ['2020', '2021', '2022', '2023', '2024', '2025']   # 12개월이 모두 있는 연도
LAST_MONTH = '202603'                                       # 2026년은 3개월뿐이라 연도 선택지에서 빠진다
PRICE = {'2020': 100.0, '2021': 105.0, '2022': 110.0, '2023': 110.0, '2024': 121.0}   # 2025년 물가는 없다

# 방문객 유형별 연도 단위(천 원). 유형마다 증감이 달라 순위가 갈린다.
UNIT = {
    '도민':          {'2020': 1000, '2021': 1100, '2022': 1210, '2023': 1089, '2024': 1100, '2025': 1100, '2026': 1100},
    '내국인 관광객': {'2020': 2000, '2021': 2200, '2022': 2200, '2023': 2000, '2024': 2100, '2025': 2200, '2026': 2200},
    '외국인 관광객': {'2020': 100,  '2021': 50,   '2022': 100,  '2023': 200,  '2024': 200,  '2025': 400,  '2026': 400},
}
IND_W = {'소매업': 3, '음식점업': 2, '숙박업': 1}
DONG_W = {'5011025000': 4, '5011025300': 3, '5013025300': 2, '5013025000': 1}
REGIONS = [   # (행정동 코드, 시·군, 읍면동)
    ('5011025000', '제주시', '애월읍'),
    ('5011025300', '제주시', '한림읍'),
    ('5013025000', '서귀포시', '남원읍'),
    ('5013025300', '서귀포시', '성산읍'),
]
# 소비자동향: 도민 카드 전년 동월 대비(%)가 2022년 +10.0, 2023년 -10.0, 2024년 +1.0101(= 1100/1089 - 1)이라는 것에 맞춰 정했다.
YOY = {'2022': 10.0, '2023': -10.0, '2024': (1100 / 1089 - 1) * 100}
SENTIMENT = {f'{y}{m:02d}': round(100 + 2 * YOY[y], 2) for y in YOY for m in range(1, 13) if f'{y}{m:02d}' != '202205'}   # 소비자심리 = 100 + 2×증감률(2022년 5월은 값 없음)
SENTIMENT.update({f'2021{m:02d}': 120.0 for m in range(1, 13)})                                                         # 2021년(코로나 구간) 증감률은 +10.0 이라 같은 관계(100 + 2×10)
OUTLOOK = {f'{y}{m:02d}': round(100 - YOY[y], 2) for y in ('2023', '2024') for m in range(1, 13)}                           # 소비지출전망 = 100 - 증감률


def amount(visitor, year, industry, dong):
    return UNIT[visitor][year] * 1000 * IND_W[industry] * DONG_W[dong]


def card_rows():
    for year in [*YEARS, '2026']:
        months = range(1, 13) if year != '2026' else range(1, 4)
        for month in months:
            for visitor in UNIT:
                for industry in IND_W:
                    for dong in DONG_W:
                        total = amount(visitor, year, industry, dong)
                        yield (f'{year}{month:02d}', visitor, dong, industry, total // 100000, total)


def build():
    """시드를 넣은 메모리 DB 엔진을 만든다."""
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})

    @event.listens_for(engine, 'connect')
    def _left(dbapi_conn, _):   # PostgreSQL 의 left() 를 SQLite 에서 흉내 낸다
        dbapi_conn.create_function('left', 2, lambda s, n: None if s is None else s[:n])

    Base.metadata.create_all(engine, tables=[CommonRegion.__table__, Sub5PriceIndexYearly.__table__, Sub5ConsumerSurveyMonthly.__table__])
    with engine.begin() as conn:
        conn.execute(text(
            'CREATE TABLE sub1_card_consumption_monthly (year_month CHAR(6), visitor_type TEXT, adm_dong_code CHAR(10), '
            'industry_name TEXT, use_count INTEGER, amount NUMERIC, quality_flag TEXT)'))
        conn.execute(text(
            'INSERT INTO sub1_card_consumption_monthly VALUES (:ym, :v, :d, :i, :u, :a, NULL)'),
            [dict(ym=ym, v=v, d=d, i=i, u=u, a=a) for ym, v, d, i, u, a in card_rows()])
        # 이상치 행: 앱이 제외해야 하므로 합계에 들어가면 모든 금액이 어긋난다.
        conn.execute(text(
            "INSERT INTO sub1_card_consumption_monthly VALUES ('202201', '도민', '5011025000', '소매업', 999999, 999999999999, 'outlier')"))
    with Session(engine) as s:
        for code, sigungu, name in REGIONS:
            s.add(CommonRegion(adm_dong_code=code, adm_dong_code8=code[:8], ijto_code7=code[:7], ijto_code8=code[:8],
                               sigungu_code='50110' if sigungu == '제주시' else '50130', sigungu_name=sigungu, emd_name=name,
                               emd_type=name[-1], area_name=sigungu))
        for year, value in PRICE.items():
            s.add(Sub5PriceIndexYearly(year=year, consumer_price=Decimal(str(value)), living_price=Decimal(str(value)),
                                       fresh_food_price=Decimal(str(value)), base_note='2020년=100%', data_date=date(2025, 1, 1)))
        for indicator, values in (('소비자심리지수', SENTIMENT), ('소비지출전망CSI', OUTLOOK)):
            for ym, value in values.items():
                s.add(Sub5ConsumerSurveyMonthly(year_month=ym, indicator=indicator, region='제주', stat_type='원자료',
                                                category='소비자동향', value=Decimal(str(value))))
        s.commit()
    return engine
