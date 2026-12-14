"""sub1 ORM 매핑·repository 검증 (실제 DB 사용).

루트 .env 의 DATABASE_URL 로 접속한다. 값이 없거나 DB 에 연결할 수 없으면 건너뛴다.
기대값은 적재 원본인 data/processed/sub1/*.csv 에서 계산한다. 데이터를 다시 받아도 테스트를 고칠 필요가 없다.
CSV 가 없는 PC(data/ 는 git 제외)에서는 2026-12-08 적재 기준 고정값(sub1_DB_ERD.md)을 쓴다.
실행 (저장소 루트): python -m pytest backend/tests/sub1 -v
"""

import csv
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import InvalidRequestError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sub1 import INDUSTRIES, VISITOR_TYPES, Sub1CardConsumptionMonthly as Card, Sub1VisitorsMonthly as Visitors
from app.repositories import sub1 as repo

PROCESSED = Path(__file__).resolve().parents[3] / 'data' / 'processed' / 'sub1'


def _expected() -> tuple[int, int, int, int, str]:
    """(카드 행 수, 카드 금액 합계, 방문객 행 수, 이상치 셀 수, 마지막 월)."""
    card_csv, visitor_csv = PROCESSED / 'card_consumption_monthly.csv', PROCESSED / 'visitors_monthly.csv'
    if not (card_csv.exists() and visitor_csv.exists()):
        return 48_598, 35_796_793_020_889, 3_483, 16, '202609'
    with card_csv.open(encoding='utf-8-sig', newline='') as f:
        cards = list(csv.DictReader(f))
    with visitor_csv.open(encoding='utf-8-sig', newline='') as f:
        visitor_rows = sum(1 for _ in csv.DictReader(f))
    return (len(cards), sum(int(row['amount']) for row in cards), visitor_rows,
            sum(1 for row in cards if row['quality_flag'] == 'outlier'), max(row['year_month'] for row in cards))


CARD_ROWS, CARD_AMOUNT, VISITOR_ROWS, OUTLIER_CELLS, LATEST_MONTH = _expected()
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

@pytest.mark.parametrize('model', [Card, Visitors])
def test_model_columns_match_db(engine, model):
    """모델의 컬럼·기본 키가 마이그레이션으로 만든 테이블과 같아야 한다."""
    insp = inspect(engine)
    db_columns = {col['name'] for col in insp.get_columns(model.__tablename__)}
    model_columns = {col.name for col in model.__table__.columns}
    assert model_columns == db_columns
    db_pk = set(insp.get_pk_constraint(model.__tablename__)['constrained_columns'])
    assert {col.name for col in model.__table__.primary_key} == db_pk


def test_row_counts_and_total(session):
    assert session.scalar(select(func.count()).select_from(Card)) == CARD_ROWS
    assert session.scalar(select(func.sum(Card.amount))) == CARD_AMOUNT
    assert session.scalar(select(func.count()).select_from(Visitors)) == VISITOR_ROWS


def test_code_values_match_constants(session):
    assert set(session.scalars(select(Card.visitor_type).distinct())) == set(VISITOR_TYPES)
    assert set(session.scalars(select(Card.industry_name).distinct())) == set(INDUSTRIES)


def test_relationship_is_lazy_raise(session):
    """관계에 그냥 접근하면 에러가 나야 한다(몰래 SQL 이 나가는 N+1 방지)."""
    cell = session.scalars(select(Card).limit(1)).one()
    with pytest.raises(InvalidRequestError):
        _ = cell.region


# ---------------------------------------------------------------- repository

def test_find_dong_codes_by_level(session):
    assert len(repo.find_dong_codes(session)) == DONGS
    assert len(repo.find_dong_codes(session, sigungu='제주시')) + len(repo.find_dong_codes(session, sigungu='서귀포시')) == DONGS
    assert len(repo.find_dong_codes(session, area='제주시 동지역')) == 19
    assert len(repo.find_dong_codes(session, dong='추자면')) == 1
    assert repo.find_dong_codes(session, dong='없는동') == []


def test_sum_card_groups_add_up_to_total(session):
    by_type = repo.sum_card(session, by=('visitor_type',))
    assert [row['visitor_type'] for row in by_type] == sorted(VISITOR_TYPES)
    assert sum(row['amount'] for row in by_type) == CARD_AMOUNT
    assert sum(row['cell_count'] for row in by_type) == CARD_ROWS
    assert sum(row['outlier_count'] for row in by_type) == OUTLIER_CELLS
    assert all(type(row['amount']) is int for row in by_type)   # Decimal 이 아니라 int 로 받는다


def test_sum_card_exclude_outlier(session):
    with_outlier = repo.sum_card(session, by=())[0]
    without = repo.sum_card(session, by=(), exclude_outlier=True)[0]
    assert without['cell_count'] == CARD_ROWS - OUTLIER_CELLS
    assert without['amount'] < with_outlier['amount']
    assert without['outlier_count'] == 0


def test_sum_card_rejects_unknown_group(session):
    with pytest.raises(ValueError):
        repo.sum_card(session, by=('amount',))


def test_sum_card_by_dong_joins_region(session):
    rows = repo.sum_card_by_dong(session, year_months=[f'2026{m:02d}' for m in range(1, 10)])
    assert len(rows) == DONGS
    assert rows[0]['amount'] >= rows[-1]['amount']               # 금액 큰 순
    assert {'emd_name', 'area_name', 'sigungu_name'} <= rows[0].keys()


def test_area_filter_matches_dong_sum(session):
    """권역 합계 = 그 권역 읍면동 합계 (지역 단계 이동이 맞게 동작하는지)."""
    codes = repo.find_dong_codes(session, area='서귀포시 서부지역')
    area_total = repo.sum_card(session, by=(), dong_codes=codes)[0]['amount']
    dong_rows = repo.sum_card_by_dong(session, dong_codes=codes)
    assert {row['emd_name'] for row in dong_rows} == {'대정읍', '안덕면'}
    assert sum(row['amount'] for row in dong_rows) == area_total


def test_outlier_cells_and_latest_month(session):
    cells = repo.list_outlier_cells(session)
    assert len(cells) == OUTLIER_CELLS
    assert all(cell.is_outlier for cell in cells)
    assert repo.latest_year_month(session) == LATEST_MONTH
    assert repo.count_outlier_cells(session) == OUTLIER_CELLS
    months = repo.list_year_months(session)
    assert months == sorted(months) and months[-1] == LATEST_MONTH


def test_sum_visitors(session):
    monthly = repo.sum_visitors(session)
    assert len(monthly) == VISITOR_ROWS // DONGS                 # 81개월
    assert all(row['total_visitors'] == row['domestic_visitors'] + row['foreign_visitors'] for row in monthly)
    by_dong = repo.sum_visitors(session, by=('adm_dong_code',))
    assert len(by_dong) == DONGS
