"""sub2 service(calc_summary, get_options) 검증 (실제 DB 사용, 읽기만 한다). 1단계 단독판.

기대값은 sub2.md 4.3·4.4·4.5·9절 1단계 참고 값(2026-01 ~ 10)이다. 데이터를 다시 받아 값이 바뀌면 여기도 고친다.
실행 (저장소 루트): python -m pytest backend/tests/sub2 -v
"""

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.sub2 import Sub2Condition
from app.services import sub2 as service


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
        s.rollback()


def test_options_exclude_menu_with_reason(session):
    options = service.get_options(session)
    assert len(options.year_months) == 10 and len(options.dongs) == 43
    assert len(options.menus) == 8
    assert 'BD' not in {m.code for m in options.menus}
    assert [e.name for e in options.excluded_menus] == ['삼겹살 환산 전']
    assert '100~250g' in options.excluded_menus[0].reason
    assert {e.name for e in options.excluded_dongs} == {'추자면', '우도면'}


def test_summary_default_period_and_kpi(session):
    s = service.calc_summary(session, Sub2Condition())
    assert (s.ym_from, s.ym_to) == ('202601', '202610')
    assert s.kpi.tourist_arrivals.value == 736_797 and s.kpi.tourist_arrivals.prev_value == 726_708
    assert s.kpi.top_tourist_share_dong.dong == '중앙동'
    assert s.kpi.priciest_menu.name == '칼국수'
    assert s.notes == service.LIMITS


def test_inflow_reference_values(session):
    s = service.calc_summary(session, Sub2Condition())
    by_dong = {d.dong: d for d in s.inflow.by_dong}
    assert by_dong['애월읍'].tourist == 723_958
    assert round(by_dong['화북동'].tourist_share * 100, 1) == 14.6
    assert by_dong['추자면'].tourist_share is None and by_dong['추자면'].excluded_reason   # 순위에서 빠지고 사유가 있음
    assert [d.dong for d in s.inflow.by_dong[-2:]] == ['우도면', '추자면']                   # 제외 읍면동은 맨 뒤
    assert s.inflow.seasonality[0].dong == '남원읍' and round(s.inflow.seasonality[0].ratio, 2) == 2.58
    assert {m.year_month for m in s.inflow.monthly if m.note} == {'202610'}


def test_dining_reference_values(session):
    s = service.calc_summary(session, Sub2Condition())
    assert max(m.amount for m in s.dining.monthly) == 86_106_749_737          # 5월
    assert s.dining.composition[0].name == '한식 일반 음식점업'
    assert round(s.dining.composition[0].share * 100, 1) == 30.1
    assert '무도 유흥주점업' not in {c.name for c in s.dining.increases}       # 구성비 1% 미만은 순위 제외
    assert round(next(c for c in s.dining.decreases if c.code == '56113').change_rate * 100, 1) == -4.5


def test_price_reference_values(session):
    s = service.calc_summary(session, Sub2Condition())
    compare = {c.code: c for c in s.price.compare}
    assert 'BD' not in compare and len(compare) == 8
    assert compare['BH'].rank == 1 and round(compare['BH'].price_ratio * 100, 1) == 115.0
    assert round(compare['BG'].price_index, 1) == 106.2
    assert compare['BG'].spend_index == compare['BE'].spend_index          # 같은 업종(한식 육류요리)은 같은 값
    assert s.price.menu.code == 'BG'                                         # 메뉴를 안 고르면 가격 변동이 가장 큰 메뉴
    assert [e.code for e in s.price.excluded_menus] == ['BD']


def test_region_filter_applies_to_inflow_only(session):
    all_ = service.calc_summary(session, Sub2Condition())
    seogwipo = service.calc_summary(session, Sub2Condition(sigungu='서귀포시'))
    assert len(seogwipo.inflow.by_dong) == 17
    assert seogwipo.kpi.tourist_arrivals.value < all_.kpi.tourist_arrivals.value
    assert seogwipo.kpi.dining_spend == all_.kpi.dining_spend                # 외식은 제주 전체 그대로


@pytest.mark.parametrize('cond, status', [
    ({'menu': 'BD'}, 422),                                  # 제외 메뉴: 사유를 담아 422
    ({'ym_from': '202511'}, 422),                           # 데이터 범위 밖
    ({'dong': '없는동'}, 404),
    ({'sigungu': '서귀포시', 'dong': '애월읍'}, 404),        # 시와 읍면동이 어긋남
    ({'sigungu': '부산'}, 404),
])
def test_invalid_conditions(session, cond, status):
    with pytest.raises(HTTPException) as err:
        service.calc_summary(session, Sub2Condition(**cond))
    assert err.value.status_code == status
