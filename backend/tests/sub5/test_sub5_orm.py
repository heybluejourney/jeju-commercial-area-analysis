"""sub5 ORM 매핑·repository 검증 (실제 DB 사용, 읽기 전용).

루트 .env 의 DATABASE_URL 로 접속한다. 값이 없거나 DB 에 연결할 수 없으면 건너뛴다.
sub5 테이블의 기대값은 적재 원본인 data/processed/sub5/*.csv 에서 계산한다. 데이터를 다시 받아도 테스트를 고칠 필요가 없다.
CSV 가 없는 PC(data/ 는 git 제외)에서는 2026-12-10 적재 기준 고정값(sub5_DB_ERD.md)을 쓴다.
카드 자료는 sub1 이 적재한 테이블이라 값 자체가 아니라 "이상치 제외, 그룹 합계가 전체와 같다" 같은 성질을 검사한다.
실행 (저장소 루트): python -m pytest backend/tests/sub5/test_sub5_orm.py -v
"""

import csv
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sub5 import Sub5ConsumerSurveyMonthly as Survey, Sub5PriceIndexYearly as Price
from app.repositories import sub5 as repo
from app.repositories.sub5 import CARD

PROCESSED = Path(__file__).resolve().parents[3] / 'data' / 'processed' / 'sub5'
PRICE_YEARS = ['2020', '2021', '2022', '2023', '2024']
VISITOR_TYPES = {'도민', '내국인 관광객', '외국인 관광객'}
INDUSTRIES = {'소매업', '음식점업', '숙박업', '기타서비스업', '예술스포츠여가업'}
DONGS = 43
INDICATOR = '소비자심리지수'


def _expected() -> tuple[int, int, int, int]:
    """(물가 행 수, 소비자동향 행 수, 소비자동향 월 수, 소비자심리지수 원자료 월 수)."""
    price_csv, survey_csv = PROCESSED / 'price_index_yearly.csv', PROCESSED / 'consumer_survey_monthly.csv'
    if not (price_csv.exists() and survey_csv.exists()):
        return 5, 2_160, 45, 45
    with price_csv.open(encoding='utf-8-sig', newline='') as f:
        price_rows = sum(1 for _ in csv.DictReader(f))
    with survey_csv.open(encoding='utf-8-sig', newline='') as f:
        survey = list(csv.DictReader(f))
    sentiment_months = {r['year_month'] for r in survey if r['indicator'] == INDICATOR and r['stat_type'] == '원자료'}
    return price_rows, len(survey), len({r['year_month'] for r in survey}), len(sentiment_months)


PRICE_ROWS, SURVEY_ROWS, SURVEY_MONTHS, SENTIMENT_MONTHS = _expected()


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


def _card_total(session, years, exclude_outlier):
    stmt = select(func.sum(CARD.c.amount)).where(func.left(CARD.c.year_month, 4).in_(years))
    if exclude_outlier:
        stmt = stmt.where(CARD.c.quality_flag.is_distinct_from('outlier'))
    return int(session.scalar(stmt))


# ---------------------------------------------------------------- 매핑이 실제 테이블과 맞는가

@pytest.mark.parametrize('model', [Price, Survey])
def test_model_columns_match_db(engine, model):
    """모델의 컬럼·기본 키가 마이그레이션으로 만든 테이블과 같아야 한다."""
    insp = inspect(engine)
    db_columns = {col['name'] for col in insp.get_columns(model.__tablename__)}
    assert {col.name for col in model.__table__.columns} == db_columns
    db_pk = set(insp.get_pk_constraint(model.__tablename__)['constrained_columns'])
    assert {col.name for col in model.__table__.primary_key} == db_pk


def test_card_table_definition_matches_db(engine):
    """repository 가 쓰는 sub1 카드 테이블 정의(CARD)의 컬럼이 실제 테이블에 있어야 한다."""
    db_columns = {col['name'] for col in inspect(engine).get_columns(CARD.name)}
    assert {col.name for col in CARD.columns} <= db_columns


def test_row_counts(session):
    assert session.scalar(select(func.count()).select_from(Price)) == PRICE_ROWS
    assert session.scalar(select(func.count()).select_from(Survey)) == SURVEY_ROWS


def test_survey_structure(session):
    assert session.scalar(select(func.count(func.distinct(Survey.year_month)))) == SURVEY_MONTHS
    assert set(session.scalars(select(Survey.region).distinct())) == {'제주'}
    assert set(session.scalars(select(Survey.stat_type).distinct())) == {'원자료', '전기대비증감', '전기대비증감률'}


# ---------------------------------------------------------------- repository: 물가·소비자동향

def test_price_index(session):
    price = repo.get_price_index(session)
    assert sorted(price) == PRICE_YEARS
    assert price['2020'] == pytest.approx(100.0)          # 기준 연도
    assert all(type(value) is float for value in price.values())
    assert price['2024'] > price['2020']


def test_survey_values(session):
    values = repo.survey_values(session, INDICATOR)
    assert len(values) == SENTIMENT_MONTHS
    assert all(len(ym) == 6 and ym.isdigit() for ym in values)
    assert all(type(value) is float for value in values.values())
    assert repo.survey_values(session, '없는지표') == {}     # 없는 지표는 빈 결과


# ---------------------------------------------------------------- repository: 카드(sub1 테이블 조회)

def test_complete_card_years(session):
    years = repo.get_complete_card_years(session)
    assert {'2020', '2021', '2022', '2023', '2024'} <= set(years)
    latest = repo.get_latest_card_month(session)
    if latest[4:] != '12':
        assert latest[:4] not in years                    # 12개월이 안 찬 마지막 해는 빠진다
    for year in years:
        months = session.scalar(select(func.count(func.distinct(CARD.c.year_month))).where(func.left(CARD.c.year_month, 4) == year))
        assert months == 12


def test_latest_card_month(session):
    latest = repo.get_latest_card_month(session)
    assert len(latest) == 6 and latest.isdigit() and latest >= '202609'


def test_lists(session):
    assert set(repo.list_visitor_types(session)) == VISITOR_TYPES
    assert set(repo.list_industries(session)) == INDUSTRIES
    regions = repo.list_regions(session)
    assert len(regions) == DONGS
    assert [r.adm_dong_code for r in regions] == sorted(r.adm_dong_code for r in regions)


def test_card_yearly_excludes_outliers(session):
    years = ['2021', '2022', '2023', '2024']
    total = sum(amount for amount, _ in repo.card_yearly(session, years)['전체'].values())
    assert int(total) == _card_total(session, years, exclude_outlier=True)
    assert int(total) < _card_total(session, years, exclude_outlier=False)   # 이상치 행이 실제로 빠졌다


@pytest.mark.parametrize('group', ['visitorType', 'industry', 'dong'])
def test_card_yearly_groups_add_up_to_total(session, group):
    years = ['2023', '2024']
    whole = repo.card_yearly(session, years)['전체']
    groups = repo.card_yearly(session, years, group)
    for year in years:
        assert sum(by_year[year][0] for by_year in groups.values()) == pytest.approx(whole[year][0])
        assert sum(by_year[year][1] for by_year in groups.values()) == whole[year][1]


def test_card_yearly_group_keys(session):
    years = ['2024']
    assert set(repo.card_yearly(session, years, 'visitorType')) == VISITOR_TYPES
    assert set(repo.card_yearly(session, years, 'industry')) == INDUSTRIES
    assert len(repo.card_yearly(session, years, 'dong')) == DONGS      # 키는 행정동 코드


def test_card_yearly_filters(session):
    years = ['2024']
    whole = repo.card_yearly(session, years)['전체']['2024'][0]
    resident = repo.card_yearly(session, years, visitor_type='도민')['전체']['2024'][0]
    food = repo.card_yearly(session, years, industry='음식점업')['전체']['2024'][0]
    assert 0 < resident < whole and 0 < food < whole
    code = repo.list_regions(session)[0].adm_dong_code
    one_dong = repo.card_yearly(session, years, dong_codes=[code])['전체']['2024'][0]
    assert 0 < one_dong < whole
    assert repo.card_yearly(session, years, visitor_type='없는유형') == {}     # 없는 조건은 빈 결과


def test_card_yearly_rejects_unknown_group(session):
    with pytest.raises(KeyError):
        repo.card_yearly(session, ['2024'], 'unknown')


def test_card_monthly_matches_yearly(session):
    monthly = repo.card_monthly(session, '도민')
    yearly = repo.card_yearly(session, ['2022'], visitor_type='도민')['전체']['2022'][0]
    assert sum(amount for ym, amount in monthly.items() if ym.startswith('2022')) == pytest.approx(yearly)
    assert repo.card_monthly(session, '없는유형') == {}
