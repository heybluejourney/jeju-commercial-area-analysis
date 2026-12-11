"""sub2 ORM 매핑·repository 검증 (실제 DB 사용, 읽기만 한다).

루트 .env 의 DATABASE_URL 로 접속한다. 값이 없거나 DB 에 연결할 수 없으면 건너뛴다.
기대값은 load.py 적재 검증 값과 sub2.md 4.3·4.4·4.5·9절 1단계 참고 값(2026-01 ~ 10)이다. 데이터를 다시 받아 값이 바뀌면 여기도 고친다.
실행 (저장소 루트): python -m pytest backend/tests/sub2 -v
"""

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import InvalidRequestError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sub2 import (
    JEJU_REGION_CODE,
    VISITOR_TYPES,
    Sub2DiningPriceMonthly as Price,
    Sub2DiningSpendMonthly as Spend,
    Sub2NavArrivalMonthly as Nav,
)
from app.repositories import sub2 as repo
from app.services.sub2 import EXCLUDED_DONGS, EXCLUDED_MENUS, MENU_INDUSTRY

MONTHS = [f'2026{m:02d}' for m in range(1, 11)]
NAV_ROWS = 860
NAV_TOTAL = 15_849_557
NAV_TOURIST = 8_234_628
SPEND_ROWS = 190
SPEND_TOTAL = 778_890_278_807
PRICE_ROWS = 1_440
DONGS = 43


@pytest.fixture(scope='module')
def engine():
    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 DB 테스트를 건너뜁니다.')
    url = settings.database_url.replace('postgresql://', 'postgresql+psycopg://', 1)
    eng = create_engine(url, pool_pre_ping=True)
    try:
        with eng.connect():
            pass
    except OperationalError:
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s
        s.rollback()   # 읽기만 하지만, 혹시 바뀐 것이 있어도 남기지 않는다


# ---------------------------------------------------------------- 매핑이 실제 테이블과 맞는가

@pytest.mark.parametrize('model', [Nav, Spend, Price])
def test_model_columns_match_db(engine, model):
    """모델의 컬럼·기본 키가 마이그레이션으로 만든 테이블과 같아야 한다."""
    insp = inspect(engine)
    db_columns = {col['name'] for col in insp.get_columns(model.__tablename__)}
    assert {col.name for col in model.__table__.columns} == db_columns
    db_pk = set(insp.get_pk_constraint(model.__tablename__)['constrained_columns'])
    assert {col.name for col in model.__table__.primary_key} == db_pk


def test_relationship_is_lazy_raise(session):
    """관계에 그냥 접근하면 에러가 나야 한다(몰래 SQL 이 나가는 N+1 방지)."""
    row = session.scalars(select(Nav).limit(1)).one()
    with pytest.raises(InvalidRequestError):
        _ = row.region


# ---------------------------------------------------------------- 상수가 DB 값과 맞는가

def test_constants_match_db(session):
    menu_codes = {row['menu_code'] for row in repo.list_menus(session)}
    industry_codes = {row['industry_code'] for row in repo.sum_dining_spend(session, by_month=False)}
    assert set(MENU_INDUSTRY) == menu_codes                                   # 메뉴 9개 모두 연결
    assert {code for code, _ in MENU_INDUSTRY.values()} <= industry_codes     # 연결 업종이 소비 데이터에 있음
    assert set(EXCLUDED_MENUS) <= menu_codes
    assert {name for name, _ in EXCLUDED_MENUS.values()} <= {row['menu_name'] for row in repo.list_menus(session)}
    assert set(EXCLUDED_DONGS) <= set(repo.find_dong_codes(session))
    regions = {row['region_code'] for row in repo.list_dining_prices(session, year_months=['202610'])}
    assert JEJU_REGION_CODE in regions and len(regions) == 16


# ---------------------------------------------------------------- 읍면동·기간

def test_dongs_and_dong_codes(session):
    assert len(repo.list_dongs(session)) == DONGS
    assert len(repo.find_dong_codes(session)) == DONGS
    assert len(repo.find_dong_codes(session, sigungu='제주시')) + len(repo.find_dong_codes(session, sigungu='서귀포시')) == DONGS
    assert len(repo.find_dong_codes(session, sigungu='서귀포시')) == 17
    assert len(repo.find_dong_codes(session, dong='애월읍')) == 1
    assert repo.find_dong_codes(session, sigungu='서귀포시', dong='애월읍') == []   # 시와 읍면동이 어긋남
    assert repo.find_dong_codes(session, dong='없는동') == []


def test_year_months(session):
    assert repo.list_year_months(session) == MONTHS


# ---------------------------------------------------------------- 내비 도착 (분석 5)

def test_sum_nav_totals(session):
    by_type = repo.sum_nav(session, by=('visitor_type',))
    assert [row['visitor_type'] for row in by_type] == sorted(VISITOR_TYPES)
    assert sum(row['arrival_count'] for row in by_type) == NAV_TOTAL
    assert {row['visitor_type']: row['arrival_count'] for row in by_type}['관광객'] == NAV_TOURIST
    assert all(type(row['arrival_count']) is int for row in by_type)          # Decimal 이 아니라 int
    assert len(repo.sum_nav(session, by=('year_month', 'adm_dong_code', 'visitor_type'))) == NAV_ROWS


def test_sum_nav_by_dong_reference_values(session):
    rows = repo.sum_nav(session, by=('adm_dong_code', 'visitor_type'), year_months=MONTHS)
    assert len(rows) == DONGS * 2
    assert {'emd_name', 'sigungu_name'} <= rows[0].keys()
    table = {(row['emd_name'], row['visitor_type']): row['arrival_count'] for row in rows}
    assert table[('애월읍', '관광객')] == 723_958
    hwabuk = table[('화북동', '관광객')] / (table[('화북동', '관광객')] + table[('화북동', '도민')])
    assert round(hwabuk * 100, 1) == 14.6                                     # 관광객 비중 최저


def test_sum_nav_seasonality_reference_value(session):
    codes = repo.find_dong_codes(session, dong='남원읍')
    rows = repo.sum_nav(session, by=('adm_dong_code', 'year_month'), dong_codes=codes, visitor_types=['관광객'])
    counts = [row['arrival_count'] for row in rows]
    assert len(counts) == 10
    assert round(max(counts) / min(counts), 2) == 2.58                       # 계절 변동폭 최대


def test_sum_nav_filter_adds_up(session):
    """시 조건 합계 = 그 시 읍면동 합계 (지역 조건이 맞게 걸리는지)."""
    jeju = repo.sum_nav(session, by=(), dong_codes=repo.find_dong_codes(session, sigungu='제주시'))[0]['arrival_count']
    seogwipo = repo.sum_nav(session, by=(), dong_codes=repo.find_dong_codes(session, sigungu='서귀포시'))[0]['arrival_count']
    assert jeju + seogwipo == NAV_TOTAL


def test_sum_nav_rejects_unknown_group(session):
    with pytest.raises(ValueError):
        repo.sum_nav(session, by=('arrival_count',))


# ---------------------------------------------------------------- 도민 외식 소비 (분석 3 지표 2)

def test_sum_dining_spend(session):
    monthly = repo.sum_dining_spend(session)
    assert len(monthly) == SPEND_ROWS
    assert sum(row['spend_amount'] for row in monthly) == SPEND_TOTAL
    assert sum(row['spend_amount'] for row in monthly if row['year_month'] == '202605') == 86_106_749_737   # 월 최고

    total = repo.sum_dining_spend(session, by_month=False)
    assert len(total) == 19
    korean = next(row for row in total if row['industry_code'] == '56111')
    assert round(korean['spend_amount'] / SPEND_TOTAL * 100, 1) == 30.1      # 한식 일반 구성비


# ---------------------------------------------------------------- 외식물가 (분석 4)

def test_list_dining_prices(session):
    assert len(repo.list_dining_prices(session)) == PRICE_ROWS
    assert len(repo.list_menus(session)) == 9

    jeju = {
        (row['year_month'], row['menu_code']): row['price']
        for row in repo.list_dining_prices(session, region_codes=[JEJU_REGION_CODE])
    }
    assert round(jeju[('202610', 'BG')] / jeju[('202601', 'BG')] * 100, 1) == 106.2   # 삼계탕 가격 지수

    kalguksu = repo.list_dining_prices(session, year_months=['202610'], menu_codes=['BH'])
    others = [row['price'] for row in kalguksu if row['region_code'] != JEJU_REGION_CODE]
    assert len(others) == 15
    assert jeju[('202610', 'BH')] == max(row['price'] for row in kalguksu)            # 칼국수 제주 1위
    assert round(jeju[('202610', 'BH')] / (sum(others) / len(others)) * 100, 1) == 115.0
