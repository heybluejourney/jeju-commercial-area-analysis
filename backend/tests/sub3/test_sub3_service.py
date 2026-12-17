"""sub3 calc_summary·검증·AI 입력 단위 테스트 (DB 없이 가짜 조회 결과로 계산만 검증).

repositories/sub3.py 의 조회 함수를 가짜로 바꾸므로 DB 도 AI 서버도 필요 없다.
실행 (저장소 루트): python -m pytest backend/tests/sub3/test_sub3_service.py -v

가짜 데이터(일반 상권형), 시·군: A·B=제주시, C=서귀포시, D=서귀포시(이 구분에 점포 없음)
        음식  소매  합계
    A    60    40   100
    B    20    80   100
    C    30    10    40
  합계  110   130   240
"""

from types import SimpleNamespace as NS

import pytest
from fastapi import HTTPException

from app.schemas.sub3 import MinStores, Sub3Condition
from app.services import sub3 as service

ALL = service.ALL

DONGS = [NS(emd_name='A', sigungu_name='제주시'), NS(emd_name='B', sigungu_name='제주시'),
         NS(emd_name='C', sigungu_name='서귀포시'), NS(emd_name='D', sigungu_name='서귀포시')]
COUNTS = [
    NS(emd_name='A', sigungu_name='제주시', view_name='음식', store_count=60),
    NS(emd_name='A', sigungu_name='제주시', view_name='소매', store_count=40),
    NS(emd_name='B', sigungu_name='제주시', view_name='음식', store_count=20),
    NS(emd_name='B', sigungu_name='제주시', view_name='소매', store_count=80),
    NS(emd_name='C', sigungu_name='서귀포시', view_name='음식', store_count=30),
    NS(emd_name='C', sigungu_name='서귀포시', view_name='소매', store_count=10),
]
MCLS = [
    NS(emd_name='A', sigungu_name='제주시', mcls_name='한식', store_count=40),
    NS(emd_name='A', sigungu_name='제주시', mcls_name='양식', store_count=20),
    NS(emd_name='B', sigungu_name='제주시', mcls_name='한식', store_count=10),
    NS(emd_name='B', sigungu_name='제주시', mcls_name='양식', store_count=10),
    NS(emd_name='C', sigungu_name='서귀포시', mcls_name='한식', store_count=20),
    NS(emd_name='C', sigungu_name='서귀포시', mcls_name='양식', store_count=10),
]


@pytest.fixture(autouse=True)
def fake_repo(monkeypatch):
    monkeypatch.setattr(service.repo, 'get_latest_snapshot', lambda s: NS(year_month='202609'))
    monkeypatch.setattr(service.repo, 'list_dongs', lambda s, ym: DONGS)
    monkeypatch.setattr(service.repo, 'count_by_dong_view', lambda s, ym, seg: COUNTS)
    monkeypatch.setattr(service.repo, 'count_by_dong_mcls', lambda s, ym, seg, view: MCLS)
    monkeypatch.setattr(service.repo, 'list_view_groups',
                        lambda s, ym, seg: [NS(view_name='소매', store_count=130), NS(view_name='음식', store_count=110)])
    # 최소 점포 기준: 업종 전체 50, 업종 선택 15
    monkeypatch.setattr(service, 'min_stores_for', lambda seg: MinStores(applied=0, all_industries=50, selected_industry=15))


def summary(**kwargs):
    return service.calc_summary(None, Sub3Condition(**kwargs))


# ---------------------------------------------------------------- 전체 조건

def test_default_totals_and_kpi():
    s = summary()
    assert s.year_month == '202609' and s.segment_name == '일반 상권형'
    assert s.kpi.total_count == 240
    assert s.kpi.top_item.model_dump() == {'name': '소매', 'value': 130}
    assert s.kpi.top_dong.model_dump() == {'name': 'A', 'value': 100}   # 동점(A·B)이면 이름순
    assert s.kpi.dong_rank is None and s.kpi.dong_rank_total is None


def test_charts_sorted_descending():
    s = summary()
    assert [(i.name, i.value) for i in s.industry_chart] == [('소매', 130), ('음식', 110)]
    assert [(i.name, i.value) for i in s.dong_chart] == [('A', 100), ('B', 100), ('C', 40)]


def test_concentration_index_formula_and_min_stores():
    s = summary()
    assert s.min_stores.applied == 50   # 업종 전체 기준
    # 점포 50개 미만 칸(A 소매 40, B 음식 20, C 둘 다)은 빠지고 지수 큰 순
    assert [(c.dong, c.industry) for c in s.concentration] == [('B', '소매'), ('A', '음식')]
    b = s.concentration[0]
    assert b.share == pytest.approx(0.8) and b.base_share == pytest.approx(130 / 240)
    assert b.index == pytest.approx(0.8 / (130 / 240))
    assert s.concentration[1].index == pytest.approx(0.6 / (110 / 240))


def test_heatmap_marks_unreliable_cells():
    s = summary()
    assert s.heatmap.dongs == ['A', 'B', 'C']
    assert s.heatmap.industries == ['소매', '음식']
    assert len(s.heatmap.cells) == 6
    cells = {(c.dong, c.industry): c for c in s.heatmap.cells}
    assert cells[('A', '음식')].reliable is True
    assert cells[('A', '소매')].reliable is False     # 40 < 50
    assert cells[('C', '음식')].count == 30 and cells[('C', '음식')].share == pytest.approx(0.75)


def test_index_is_one_when_dong_matches_jeju_average():
    # 동네 비중과 제주 비중이 같으면 지수 1.0
    s = summary(dong='A')
    cell = next(c for c in s.heatmap.cells if c.dong == 'A' and c.industry == '음식')
    assert cell.index == pytest.approx((60 / 100) / (110 / 240))
    assert sum(c.share for c in s.heatmap.cells if c.dong == 'A') == pytest.approx(1.0)


# ---------------------------------------------------------------- 시·군·읍면동·업종 조건

def test_region_filter():
    s = summary(region='서귀포시')
    assert s.kpi.total_count == 40
    assert [i.name for i in s.dong_chart] == ['C']
    assert s.kpi.top_dong.name == 'C'
    assert s.heatmap.dongs == ['C']
    assert s.concentration == []          # C 칸은 모두 50개 미만


def test_dong_filter_and_rank_uses_all_dongs():
    s = summary(dong='C')
    assert s.kpi.total_count == 40
    assert s.kpi.dong_rank == 3 and s.kpi.dong_rank_total == 4   # 점포 없는 D 도 순위 대상
    assert [(i.name, i.value) for i in s.industry_chart] == [('음식', 30), ('소매', 10)]


def test_industry_filter_uses_detail_chart_and_lower_min_stores():
    s = summary(industry='음식')
    assert s.min_stores.applied == 15     # 업종 선택 기준
    assert s.kpi.total_count == 110
    assert [(i.name, i.value) for i in s.industry_chart] == [('한식', 70), ('양식', 40)]
    assert s.kpi.top_item.name == '한식'
    assert [(i.name, i.value) for i in s.dong_chart] == [('A', 60), ('C', 30), ('B', 20)]
    assert {c.industry for c in s.concentration} == {'음식'}
    assert len(s.concentration) == 3      # 60·30·20 모두 15 이상


def test_industry_and_dong_detail_limited_to_scope():
    s = summary(industry='음식', dong='B')
    assert s.kpi.total_count == 20
    assert [(i.name, i.value) for i in s.industry_chart] == [('양식', 10), ('한식', 10)]   # 동점이면 이름순
    assert s.kpi.dong_rank == 3           # 음식 점포 수 60(A)·30(C)·20(B)·0(D)


def test_region_and_industry_combined():
    s = summary(industry='음식', region='제주시')
    assert s.kpi.total_count == 80
    assert [(i.name, i.value) for i in s.dong_chart] == [('A', 60), ('B', 20)]


def test_concentration_limited_to_top_n(monkeypatch):
    monkeypatch.setattr(service, 'CONCENTRATION_TOP', 1)
    assert len(summary().concentration) == 1


def test_empty_scope_gives_null_top_items(monkeypatch):
    # 선택한 시·군에 점포가 하나도 없는 구분이면 최다 항목은 null, 차트는 빈 목록
    monkeypatch.setattr(service.repo, 'count_by_dong_view',
                        lambda s, ym, seg: [c for c in COUNTS if c.sigungu_name == '제주시'])
    s = summary(region='서귀포시')
    assert s.kpi.total_count == 0 and s.kpi.top_dong is None and s.kpi.top_item is None
    assert s.industry_chart == [] and s.dong_chart == []


# ---------------------------------------------------------------- 404 검증

@pytest.mark.parametrize('kwargs, message', [
    ({'region': '울릉군'}, '없는 시·군'),
    ({'industry': '없는업종'}, '없는 업종'),
    ({'dong': 'Z'}, '없는 읍면동'),
    ({'dong': 'D'}, '점포가 없는 읍면동'),
    ({'region': '제주시', 'dong': 'C'}, '속하지 않습니다'),
])
def test_invalid_condition_is_404(kwargs, message):
    with pytest.raises(HTTPException) as exc:
        summary(**kwargs)
    assert exc.value.status_code == 404
    assert message in exc.value.detail


def test_no_snapshot_is_404(monkeypatch):
    monkeypatch.setattr(service.repo, 'get_latest_snapshot', lambda s: None)
    with pytest.raises(HTTPException) as exc:
        summary()
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException):
        service.get_options(None)


# ---------------------------------------------------------------- options, 설정 기준, AI 입력

def test_options():
    o = service.get_options(None)
    assert o.year_month == '202609' and o.regions == ['전체', '제주시', '서귀포시']
    assert [(s.code, s.industries) for s in o.segments][0] == ('general', ['소매', '음식'])
    assert [d.name for d in o.dongs] == ['A', 'B', 'C', 'D']


def test_min_stores_for_reads_settings(monkeypatch):
    monkeypatch.undo()   # 가짜 min_stores_for 를 되돌려 실제 함수를 검사
    g, sp = service.min_stores_for('general'), service.min_stores_for('specialized')
    assert (g.all_industries, g.selected_industry) == (service.settings.sub3_min_stores_all_general,
                                                       service.settings.sub3_min_stores_industry_general)
    assert (sp.all_industries, sp.selected_industry) == (service.settings.sub3_min_stores_all_specialized,
                                                         service.settings.sub3_min_stores_industry_specialized)


def test_ai_summary_has_aggregates_only():
    data = service._ai_summary(summary())
    assert data['총 점포 수'] == 240
    top = data['쏠림 지수 상위'][0]
    assert top['읍면동'] == 'B' and top['업종'] == '소매' and top['동네 안 비중(%)'] == 80.0
    assert top['제주 전체 비중(%)'] == 54.2 and top['쏠림 지수'] == 1.48
    assert data['선택한 읍면동의 제주 내 순위'] is None
    assert '50개 미만' in data['쏠림 지수 설명']
    assert data['데이터 한계'] == service.LIMITS
    assert service._ai_summary(summary(dong='C'))['선택한 읍면동의 제주 내 순위'] == '3위 / 4개'


def test_conditions_for_prompt():
    assert service._conditions(summary(region='제주시')) == {
        '분석 구분': '일반 상권형', '시·군': '제주시', '업종': '전체', '읍면동': '전체', '기준월': '202609'}


# ---------------------------------------------------------------- 쏠림 지수 가중 평균 = 1.0 (공식 검증)

def test_concentration_weighted_average_is_one(monkeypatch):
    """한 업종에서 동네별 쏠림 지수를 동네 점포 수 비중으로 가중 평균하면 정확히 1.0이다.

    Σ(지수 × 동네 점포 수 ÷ 구분 전체 점포 수) = Σ(동네의 업종 점포 수) ÷ 업종 전체 점포 수 = 1.
    분모(구분 안의 합계)나 분자를 잘못 잡으면 깨진다. 최소 점포 기준과 개수 제한은 모든 칸을 받으려고 푼다.
    """
    monkeypatch.setattr(service, 'min_stores_for', lambda seg: MinStores(applied=0, all_industries=0, selected_industry=0))
    monkeypatch.setattr(service, 'CONCENTRATION_TOP', 1000)
    dong_total, grand = {}, sum(c.store_count for c in COUNTS)
    for c in COUNTS:
        dong_total[c.emd_name] = dong_total.get(c.emd_name, 0) + c.store_count

    cells = summary().concentration
    assert len(cells) == len(COUNTS)   # 점포가 있는 칸이 모두 나온다
    for view in ('음식', '소매'):
        weighted = sum(c.index * dong_total[c.dong] / grand for c in cells if c.industry == view)
        assert weighted == pytest.approx(1.0)


def test_concentration_weighted_average_breaks_if_min_stores_excludes_cells():
    """반대 확인: 기준 미만 칸을 빼면(기본 기준 50) 가중 평균이 1.0 아래로 내려간다. 그래서 위 테스트는 기준을 푼다."""
    dong_total = {'A': 100, 'B': 100, 'C': 40}
    weighted = sum(c.index * dong_total[c.dong] / 240 for c in summary().concentration if c.industry == '소매')
    assert weighted < 1.0
