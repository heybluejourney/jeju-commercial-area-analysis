"""sub2 service(calc_summary, get_options) 검증 (실제 DB 사용, 읽기만 한다). 1단계 단독판 + 2단계 sub1 결합.

기대값은 sub2.md 4.3·4.4·4.5·9절 1단계 참고 값(2026-01 ~ 10)과 2단계 결합 참고 값(2026-01 ~ 09)이다. 데이터를 다시 받아 값이 바뀌면 여기도 고친다.
실행 (저장소 루트): python -m pytest backend/tests/sub2 -v
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.sub2 import Sub2Condition
from app.repositories import sub2 as repo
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
    assert [e.name for e in options.excluded_menus] == ['삼겹살 환산 전']
    assert '100~250g' in options.excluded_menus[0].reason
    assert {e.name for e in options.excluded_dongs} == {'추자면', '우도면'}


def test_summary_default_period_and_kpi(session):
    s = service.calc_summary(session, Sub2Condition())
    assert (s.ym_from, s.ym_to) == ('202601', '202610')
    assert s.kpi.tourist_arrivals.value == 736_797 and s.kpi.tourist_arrivals.prev_value == 726_708
    assert s.kpi.resident_arrivals.value == 972_492 and s.kpi.resident_arrivals.prev_value == 692_243
    # 관광객 외식 소비: sub1 카드가 2026-09까지라 끝 월(10월)이 아니라 9월 값
    assert s.kpi.tourist_dining_spend.year_month == '202609' and s.kpi.tourist_dining_spend.value == 62_770_718_239
    assert s.kpi.dining_spend.year_month == '202610'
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
    changes = {c.code: c for c in s.price.changes}
    assert 'BD' not in changes and len(changes) == 8
    assert s.price.changes[0].code == 'BG' and round(changes['BG'].change_rate * 100, 1) == 6.2   # 삼계탕 16,000 → 17,000원
    assert changes['BG'].changed_months == ['202602', '202605', '202607']
    assert changes['BF'].changed_months == ['202604'] and s.price.changes[-1].code == 'BB'      # 짜장면 4월 인상, 비빔밥 인하
    assert sum(1 for c in s.price.changes if not c.changed_months) == 5                         # 기간 내내 같은 가격
    assert [e.code for e in s.price.excluded_menus] == ['BD']


def test_region_filter_applies_to_inflow_only(session):
    all_ = service.calc_summary(session, Sub2Condition())
    seogwipo = service.calc_summary(session, Sub2Condition(sigungu='서귀포시'))
    assert len(seogwipo.inflow.by_dong) == 17
    assert seogwipo.kpi.tourist_arrivals.value < all_.kpi.tourist_arrivals.value
    assert seogwipo.kpi.dining_spend == all_.kpi.dining_spend                # 외식은 제주 전체 그대로


@pytest.mark.parametrize('cond, status', [
    ({'ym_from': '202511'}, 422),                           # 데이터 범위 밖
    ({'dong': '없는동'}, 404),
    ({'sigungu': '서귀포시', 'dong': '애월읍'}, 404),        # 시와 읍면동이 어긋남
    ({'sigungu': '부산'}, 404),
])
def test_invalid_conditions(session, cond, status):
    with pytest.raises(HTTPException) as err:
        service.calc_summary(session, Sub2Condition(**cond))
    assert err.value.status_code == status


# ---------------------------------------------------------------- 2단계: sub1 결합

def test_combined_period_cut_to_sub1(session):
    c = service.calc_summary(session, Sub2Condition()).combined
    assert c.available and (c.ym_from, c.ym_to) == ('202601', '202609')
    assert '2026-09' in c.period_note
    only_oct = service.calc_summary(session, Sub2Condition(ymFrom='202610', ymTo='202610')).combined
    assert not only_oct.available and only_oct.dongs == []


def test_spend_per_arrival_reference_values(session):
    s = service.calc_summary(session, Sub2Condition())
    c = s.combined
    ranked = [d for d in c.dongs if d.ranked]
    assert [d.dong for d in ranked[:3]] == ['화북동', '이도1동', '용담2동']
    assert ranked[0].spend_per_arrival == pytest.approx(738_439, abs=1)
    assert ranked[-1].dong == '이호동'
    assert s.kpi.top_spend_per_arrival_dong.dong == '화북동' and s.kpi.top_spend_per_arrival_dong.low_vehicle
    # 섬 지역은 순위·1건당 소비에서 빠지고 사유를 남긴다
    islands = {d.dong: d for d in c.dongs if not d.ranked}
    assert set(islands) == {'추자면', '우도면'}
    assert all(d.spend_per_arrival is None and d.rank_note for d in islands.values())
    # 업종 소비 합 = 읍면동 소비
    d = ranked[0]
    assert sum(i.amount for i in d.industries if i.amount is not None) == d.tourist_spend


def test_vehicle_dependency_reference_values(session):
    c = service.calc_summary(session, Sub2Condition()).combined
    dep = {d.dong: d.vehicle_dependency for d in c.dongs if d.vehicle_dependency is not None}
    assert max(dep, key=dep.get) == '일도1동' and dep['일도1동'] == pytest.approx(109.9, abs=0.1)
    assert min(dep, key=dep.get) == '삼도1동' and dep['삼도1동'] == pytest.approx(32.4, abs=0.1)
    low = {d.dong for d in c.dongs if d.low_vehicle}
    assert {'화북동', '삼도1동', '대천동'} <= low
    assert all(dep[n] <= c.low_vehicle_threshold for n in low)


def test_vehicle_threshold_ignores_region_filter(session):
    whole = service.calc_summary(session, Sub2Condition()).combined
    part = service.calc_summary(session, Sub2Condition(sigungu='서귀포시')).combined
    assert part.low_vehicle_threshold == whole.low_vehicle_threshold
    assert {d.sigungu for d in part.dongs} == {'서귀포시'}


def test_restaurant_share_reference_values(session):
    s = service.calc_summary(session, Sub2Condition())
    trend = {m.year_month: m.share for m in s.combined.restaurant_share_trend}
    assert trend['202101'] == pytest.approx(0.283, abs=0.001)
    assert trend['202601'] == pytest.approx(0.362, abs=0.001)
    assert trend['202609'] == pytest.approx(0.349, abs=0.001)
    assert s.dining.resident_total_amount > 0
    total_share = sum(i.share_of_resident_total for i in s.dining.composition)
    assert total_share == pytest.approx(s.combined.restaurant_share_period, abs=0.01)


def test_sub2_dining_matches_sub1_restaurant(session):
    """sub2 음식점 세부 합계와 sub1 도민 음식점업(제주 전체)은 같은 BC카드 자료라 월별로 거의 같아야 한다."""
    months = repo.list_card_months(session)[-9:]
    sub2: dict[str, int] = {}
    for r in repo.sum_dining_spend(session, year_months=months):
        sub2[r['year_month']] = sub2.get(r['year_month'], 0) + r['spend_amount']
    sub1 = {r['year_month']: r['amount'] for r in repo.sum_card(session, by=('year_month', 'industry_name'),
                                                               visitor_type='도민', year_months=months)
            if r['industry_name'] == service.RESTAURANT}
    assert set(sub2) == set(sub1)
    for ym in sub2:
        assert abs(sub2[ym] - sub1[ym]) <= 23, ym


# ---------------------------------------------------------------- 기준선 대비 차이 차트용 값

def test_baselines_for_diverging_charts(session):
    s = service.calc_summary(session, Sub2Condition())
    # 관광객 비중 기준선: 제주 전체(섬 제외), 읍면동 비중 사이에 있어야 하고 지역 조건과 상관없이 같다
    shares = [d.tourist_share for d in s.inflow.by_dong if d.tourist_share is not None]
    assert min(shares) < s.inflow.tourist_share_jeju < max(shares)
    part = service.calc_summary(session, Sub2Condition(sigungu='서귀포시'))
    assert part.inflow.tourist_share_jeju == s.inflow.tourist_share_jeju
    # 외식 소비 월평균 기준선과 월별 차이
    amounts = [m.amount for m in s.dining.monthly]
    assert s.dining.monthly_avg == round(sum(amounts) / len(amounts))
    may = next(m for m in s.dining.monthly if m.year_month == '202605')   # 5월이 최고(861.1억)
    assert may.vs_avg_rate == max(m.vs_avg_rate for m in s.dining.monthly) > 0


# ---------------------------------------------------------------- 3단계: sub3 결합 (상권 공급, 2026-09 스냅샷)

def test_supply_snapshot_reference_values(session):
    """상권 공급: 조회 조건과 상관없이 2026-09 한 달, 제주 전체 43곳. 참고 값은 2026-12-15 공용 DB 기준."""
    s = service.calc_summary(session, Sub2Condition()).supply
    assert s.available and s.year_month == '202609'
    assert len(s.dongs) == 43
    assert s.tourist_share_jeju == pytest.approx(0.5114, abs=1e-4)
    assert s.store_density_jeju == pytest.approx(134.31, abs=0.01)
    types = {}
    for d in s.dongs:
        types[d.type] = types.get(d.type, 0) + 1
    assert types == {'tourist_short': 14, 'tourist_dense': 7, 'local_short': 7, 'local_dense': 13, 'excluded': 2}
    by_name = {d.dong: d for d in s.dongs}
    assert by_name['우도면'].type == by_name['추자면'].type == 'excluded'
    assert by_name['용담2동'].type == 'tourist_short'   # 공항이 있어 도착이 많아 가장 적게 나옴
    assert s.dongs[0].dong == '용담2동'                  # 도착 1만 건당 음식점 적은 순
    # 음식점 수 합계 = sub3 대분류 '음식' 점포 수 합계
    assert sum(d.food_stores or 0 for d in s.dongs) == sum(repo.sum_food_stores_by_dong(session, '202609').values())


def test_ai_marks_airport_dong(session):
    """AI 프롬프트에서만 용담2동에 '(공항)'을 붙여 입지 후보로 추천하지 않게 한다. 화면 응답 이름은 그대로다."""
    s = service.calc_summary(session, Sub2Condition())
    supply = service._ai_supply(s)
    assert supply['도착 1만 건당 음식점 수 적은 5곳'].startswith('용담2동(공항) ')
    assert '입지 후보가 아님' in supply['주의']
    combined = service._ai_combined(s)
    assert '용담2동(공항)' in combined['관광객 도착 1건당 내국인 관광객 카드 소비 상위 5(*=차량 의존도 낮음)']
    assert s.supply.dongs[0].dong == '용담2동'   # 응답은 바꾸지 않음


def test_supply_ignores_conditions(session):
    """기간·지역을 바꿔도 상권 공급은 같은 스냅샷이다(화면은 고른 읍면동만 강조)."""
    a = service.calc_summary(session, Sub2Condition()).supply
    b = service.calc_summary(session, Sub2Condition(ymFrom='202603', ymTo='202605', sigungu='서귀포시')).supply
    assert a.model_dump() == b.model_dump()


def test_supply_type_rule(session):
    """유형 = 관광객 비중 × 도착 대비 음식점 수를 제주 전체 기준선과 비교한 결과."""
    s = service.calc_summary(session, Sub2Condition()).supply
    for d in s.dongs:
        if d.type == 'excluded':
            assert d.tourist_share is None and d.store_density is None
            continue
        side = 'tourist' if d.tourist_share > s.tourist_share_jeju else 'local'
        supply = 'dense' if d.store_density > s.store_density_jeju else 'short'
        assert d.type == f'{side}_{supply}', d.dong
        if d.spend_per_store is not None:
            assert d.tourist_food_spend is not None and d.food_stores > 0


def test_supply_store_groups(session):
    """업종 칩: 첫 번째 '전체'는 기존 값과 같고, 칩별 점포 수 합계는 전체와 같다(중분류를 빠짐없이 한 번씩 묶음)."""
    s = service.calc_summary(session, Sub2Condition()).supply
    assert [g.code for g in s.groups] == ['all', *[code for code, _, _ in service.STORE_GROUPS]]
    whole = s.groups[0]
    assert whole.store_density_jeju == s.store_density_jeju
    assert [(d.dong, d.type) for d in whole.dongs] == [(d.dong, d.type) for d in s.dongs]
    assert sum(g.stores_jeju for g in s.groups[1:]) == whole.stores_jeju == 19232
    cafe = next(g for g in s.groups if g.code == 'cafe')
    assert cafe.stores_jeju == 2958 and cafe.store_density_jeju == pytest.approx(20.56, abs=0.01)


# ---------------------------------------------------------------- AI 프롬프트·출력 길이 (AI 서버 제한 4,000자, 팀 공통 상한 3,800자)

def _insight_prompt(session, cond):
    from app.common.prompt import build_prompt
    s = service.calc_summary(session, cond)
    return build_prompt(service.INSIGHT_ROLE, service.INSIGHT_TOPIC, service._ai_summary(s), service._conditions(s),
                        service.INSIGHT_FOCUS)


def test_insight_prompt_fits_ai_limit(session):
    """시 전체·시별·읍면동 43개 모두 프롬프트 상한(3,800자) 안에 들어간다."""
    options = service.get_options(session)
    conds = [Sub2Condition(), Sub2Condition(sigungu='제주시'), Sub2Condition(sigungu='서귀포시')]
    conds += [Sub2Condition(sigungu=d.sigungu, dong=d.name) for d in options.dongs]
    longest = max(len(_insight_prompt(session, c)) for c in conds)
    assert longest <= service.PROMPT_MAX_CHARS, longest


def test_chat_prompt_drops_old_history_to_fit(session, monkeypatch):
    """긴 대화(약 500자 × 11개, 요청 한 메시지 최대 500자)를 보내도 오래된 대화부터 빼서 3,800자 안으로 보내고, 마지막 질문은 남긴다."""
    from app.schemas.sub2 import Sub2ChatRequest
    sent = []

    async def fake_generate(prompt):
        sent.append(prompt)
        return '답변'

    monkeypatch.setattr('app.common.ai_client.generate', fake_generate)
    messages = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'{i}번' + '가' * 490} for i in range(11)]
    asyncio.run(service.get_chat(session, Sub2ChatRequest(messages=messages)))
    assert len(sent[0]) <= service.PROMPT_MAX_CHARS
    assert '10번' in sent[0]


def test_chat_answer_cut_to_output_limit(session, monkeypatch):
    """AI 답변이 출력 상한보다 길면 3,800자로 자르고 끝에 '…' 를 붙인다."""
    from app.schemas.sub2 import Sub2ChatRequest

    async def fake_generate(prompt):
        return '가' * 5000

    monkeypatch.setattr('app.common.ai_client.generate', fake_generate)
    answer = asyncio.run(service.get_chat(session, Sub2ChatRequest(messages=[{'role': 'user', 'content': '질문'}])))
    assert len(answer) == service.OUTPUT_MAX_CHARS and answer.endswith('…')


def test_fit_insight_output_keeps_short_result():
    """상한 안의 인사이트는 그대로 돌려준다."""
    result = {'summary': '요약', 'risks': ['위험1', '위험2'], 'actions': ['할 일'], 'parsed': True}
    assert service.fit_insight_output(result) == result


def test_fit_insight_output_cuts_long_result():
    """parsed=false 로 원문이 summary 에 통째로 들어와도 summary + risks + actions 합계가 상한 이내가 된다."""
    result = {'summary': '가' * 3000, 'risks': ['나' * 600, '다' * 600], 'actions': ['라' * 100], 'parsed': False}
    fitted = service.fit_insight_output(result)
    total = len(fitted['summary']) + sum(map(len, fitted['risks'])) + sum(map(len, fitted['actions']))
    assert total <= service.OUTPUT_MAX_CHARS
    assert fitted['summary'] == '가' * 3000 and fitted['risks'][1].endswith('…') and fitted['actions'] == []
    assert fitted['parsed'] is False


# ---------------------------------------------------------------- AI 서버가 약 10초에서 끊은 답 다듬기 (S2-12)

TRUNCATED_INSIGHT = ('{"summary": "예래동·이호동은 도착 대비 음식점이 적어 보인다. 제주 칼국수는 가장 비싸 보인다.", '
                     '"risks": ["남원읍은 비수기 공백이 커 보인다.", "육류요리(-4.5%)는 줄어 진입 부담이 커 보인다."], '
                     '"actions": ["예래동·이호동·도두동처')   # 2026-12-17 실제로 333자·9.8초에서 끊긴 답의 모양


def test_salvage_truncated_insight_keeps_complete_parts():
    """끊긴 JSON 에서 온전한 summary 와 닫힌 항목만 살리고, 끊긴 마지막 항목은 버린다."""
    result = service.salvage_truncated_insight({'summary': TRUNCATED_INSIGHT, 'risks': [], 'actions': [], 'parsed': False})
    assert result['parsed'] is True
    assert result['summary'].startswith('예래동·이호동은') and result['summary'].endswith('비싸 보인다.')
    assert result['risks'] == ['남원읍은 비수기 공백이 커 보인다.', '육류요리(-4.5%)는 줄어 진입 부담이 커 보인다.']
    assert result['actions'] == []


def test_salvage_truncated_insight_leaves_unusable_text():
    """summary 가 끊겼거나 JSON 이 아니면 그대로, 이미 parsed 면 손대지 않는다."""
    for raw in ('{"summary": "요약이 중간에 끊', '그냥 문장입니다.'):
        original = {'summary': raw, 'risks': [], 'actions': [], 'parsed': False}
        assert service.salvage_truncated_insight(original) == original
    done = {'summary': 'a', 'risks': ['b'], 'actions': [], 'parsed': True}
    assert service.salvage_truncated_insight(done) is done


def test_get_insight_salvages_truncated_ai_answer(session, monkeypatch):
    """인사이트 API 경로에서 끊긴 답이 살아나 parsed=true 로 나간다."""
    async def fake_generate(prompt):
        return TRUNCATED_INSIGHT

    monkeypatch.setattr('app.common.ai_client.generate', fake_generate)
    result = asyncio.run(service.get_insight(session, Sub2Condition()))
    assert result['parsed'] is True and len(result['risks']) == 2


def test_trim_truncated_answer():
    """질문 답이 문장 중간에서 끝나면 마지막 완결 문장까지만 남기고 안내를 붙인다. 소수점에서는 자르지 않는다."""
    cut = '눈여겨볼 점은 유형이 14곳으로 가장 많다는 것입니다. 육류요리는 -4.5% 줄고 일식(+13.7%), 치킨(+'
    assert service.trim_truncated_answer(cut) == f'눈여겨볼 점은 유형이 14곳으로 가장 많다는 것입니다. {service.TRUNCATED_NOTE}'
    for whole in ('끝까지 쓴 답입니다.', '끝까지 쓴 답이다', ''):
        assert service.trim_truncated_answer(whole) == whole
    assert service.trim_truncated_answer('마침표가 하나도 없는 답 13.7') == '마침표가 하나도 없는 답 13.7'
