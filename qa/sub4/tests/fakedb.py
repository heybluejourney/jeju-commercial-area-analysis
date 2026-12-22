"""QA용 가짜 데이터베이스: 메모리 SQLite 에 작은 표본 데이터를 넣는다. 공용 PostgreSQL 은 부르지 않는다.

앱 코드(repository 쿼리 포함)는 그대로 두고 연결만 바꾼다. 값은 아래 규칙으로 정했고, 기대값은 exp.py 에 손으로 계산한 상수로 둔다.
  한 달 금액(백만원) = 연령 가중(AGE_W) × 시간대 가중(TIME_W) × 연도 배수(YEAR_F) × 달 배수(MON_F)
  - 기간: 2017-01 ~ 2019-03 (2019년은 3개월뿐인 진행 중인 해)
  - 법인 행을 일부러 크게 넣는다(오전 96 + 50대). 법인이 섞이면 거의 모든 값이 어긋난다.
  - 외국인 관광객은 원본 유형 4개(일본·중국·동남아·기타외국)가 모두 있고 연령은 '알수없음'뿐이다.
  - 달 배수: 평일 공휴일 2일 이상인 달(1·5·10월)은 2, 나머지는 1.
공휴일 표는 2016-01 ~ 2019-12 (카드 자료보다 넓다).
"""

import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'backend'))

from app.models.base import Base  # noqa: E402
from app.models.sub4 import Sub4CardTimeMonthly, Sub4HolidayMonthly  # noqa: E402

TIMES = ('오전', '점심', '오후', '저녁', '밤')
TIME_W = {
    '도민': (2, 3, 4, 2, 1),
    '내국인': (1, 2, 3, 4, 2),
    '외국': (1, 1, 2, 2, 3),
    '법인': (96, 1, 1, 1, 1),
}
# (원본 이용자 유형, 연령대, 연령 가중, 시간대 가중 이름)
CELLS = [
    ('제주도민', '20대', 1, '도민'), ('제주도민', '30대', 2, '도민'), ('제주도민', '40대', 3, '도민'),
    ('내국인', '20대', 3, '내국인'), ('내국인', '30대', 3, '내국인'), ('내국인', '알수없음', 1, '내국인'),
    ('일본', '알수없음', 1, '외국'), ('중국', '알수없음', 1, '외국'), ('동남아', '알수없음', 1, '외국'), ('기타외국', '알수없음', 1, '외국'),
    ('법인', '50대', 1, '법인'), ('법인', '알수없음', 1, '법인'),
]
YEAR_F = {'2017': 1, '2018': 2, '2019': 3}
MONTH_COUNT = {'2017': 12, '2018': 12, '2019': 3}
WEEKDAY_HOLIDAY = {1: 2, 2: 0, 3: 1, 4: 0, 5: 2, 6: 1, 7: 0, 8: 0, 9: 1, 10: 2, 11: 0, 12: 1}
WEEKEND_HOLIDAY = {2: 1, 6: 1, 9: 1}   # 공휴일 수 = 평일 공휴일 + 주말과 겹친 공휴일


def mon_f(month):
    return 2 if WEEKDAY_HOLIDAY[month] >= 2 else 1


def card_rows():
    for year, count in MONTH_COUNT.items():
        for month in range(1, count + 1):
            for user, age, age_w, key in CELLS:
                for i, time in enumerate(TIMES):
                    yield dict(ym=f'{year}{month:02d}', t=time, u=user, a=age,
                               m=age_w * TIME_W[key][i] * YEAR_F[year] * mon_f(month))


def holiday_rows():
    for year in (2016, 2017, 2018, 2019):
        for month in range(1, 13):
            weekday = WEEKDAY_HOLIDAY[month]
            yield dict(ym=f'{year}{month:02d}', h=weekday + WEEKEND_HOLIDAY.get(month, 0), w=weekday)


def build():
    """시드를 넣은 메모리 DB 엔진을 만든다."""
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[Sub4CardTimeMonthly.__table__, Sub4HolidayMonthly.__table__])
    with engine.begin() as conn:
        conn.execute(text('INSERT INTO sub4_card_time_monthly (year_month, time_type, user_type, age_range, amount_million) '
                          'VALUES (:ym, :t, :u, :a, :m)'), list(card_rows()))
        conn.execute(text('INSERT INTO sub4_holiday_monthly (year_month, holiday_count, weekday_holiday_count) VALUES (:ym, :h, :w)'),
                     list(holiday_rows()))
    return engine


def dump(engine):
    """저장된 데이터 전체(거절된 요청이 데이터를 바꿨는지 비교용)."""
    with engine.connect() as conn:
        return (conn.execute(text('SELECT * FROM sub4_card_time_monthly ORDER BY 1, 2, 3, 4')).all(),
                conn.execute(text('SELECT * FROM sub4_holiday_monthly ORDER BY 1')).all())
