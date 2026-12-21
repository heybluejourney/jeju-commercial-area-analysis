import pytest
from pydantic import ValidationError

from app.schemas.sub5 import Sub5Condition
from app.services import sub5 as service


def test_pct_change():
    assert service.pct_change(110, 100) == pytest.approx(10)
    assert service.pct_change(None, 100) is None
    assert service.pct_change(100, 0) is None


def test_pearson():
    xs = list(range(12))
    assert service.pearson(xs, [x * 2 for x in xs]) == pytest.approx(1)
    assert service.pearson(xs[:5], xs[:5]) is None
    assert service.pearson(xs, [1] * 12) is None


def test_build_year_rows_real_change():
    rows = service.build_year_rows({'2020': 100.0, '2021': 110.0}, {'2020': 100.0, '2021': 105.0}, {'2020', '2021'}, [2021])
    assert rows[0]['nominal_pct'] == pytest.approx(10)
    assert rows[0]['price_pct'] == pytest.approx(5)
    assert rows[0]['real_pct'] == pytest.approx((110 / 1.05) / 100 * 100 - 100)


def test_build_year_rows_prev_incomplete():
    rows = service.build_year_rows({'2025': 100.0, '2026': 90.0}, {}, set(), [2026])
    assert rows[0]['nominal_pct'] is None and rows[0]['real_pct'] is None


def test_condition_validation():
    cond = Sub5Condition(from_year=2024, to_year=2021)      # 거꾸로 주면 오류 대신 서로 바꾼다
    assert (cond.from_year, cond.to_year) == (2021, 2024)
    with pytest.raises(ValidationError):
        Sub5Condition(from_year=2019, to_year=2021)         # 2020 미만은 여전히 422


def test_sentiment_yearly_needs_six_months():
    values = {f'2022{m:02d}': 100.0 + m for m in range(1, 7)}          # 2022: 6개월
    values.update({'202301': 88.0, '202302': 89.0, '202309': 95.0})    # 2023: 3개월
    rows = service.sentiment_yearly(values, ['2022', '2023', '2024'])
    assert rows[0]['평균'] == pytest.approx(103.5) and rows[0]['비고'] == ''
    assert rows[1]['값이 있는 달 수'] == 3 and rows[1]['평균'] is None and '평균을 내지 않음' in rows[1]['비고']
    assert rows[2]['값이 있는 달 수'] == 0 and rows[2]['평균'] is None


# ───────── 이용건수 기준(30건 미만 순위 제외, 10건 미만 증감률 생략) ─────────

def _items():
    groups = {
        'a': {'2023': (100.0, 500), '2024': (130.0, 500)},     # 건수 충분, +30%
        'b': {'2023': (100.0, 400), '2024': (110.0, 400)},     # 건수 충분, +10%
        'c': {'2023': (10.0, 20), '2024': (90.0, 20)},         # 20건: 30건 미만이라 순위에서 빠짐(증감률 +800%는 보여 줌)
        'd': {'2023': (1.0, 5), '2024': (9.0, 5)},             # 5건: 10건 미만이라 증감률 생략
    }
    describe = lambda key: (key, None)
    return service.build_group_items(groups, {}, {'2023', '2024'}, 2024, describe)


def test_group_items_count_thresholds():
    by_name = {item.name: item for item in _items()}
    assert not by_name['a'].low_count and by_name['a'].nominal_pct == pytest.approx(30)
    assert by_name['c'].low_count and by_name['c'].nominal_pct == pytest.approx(800)   # 10건 이상이면 증감률은 보여 준다
    assert by_name['d'].low_count and by_name['d'].nominal_pct is None and by_name['d'].real_pct is None


def test_group_items_low_count_sorted_last():
    names = [item.name for item in _items()]
    assert names[:2] == ['a', 'b']            # 건수 충분한 그룹이 먼저(증감률 큰 순)
    assert names[2:] == ['c', 'd']            # 800% 인 c 도 건수가 적어 뒤로 간다. 증감률이 없는 d 가 맨 뒤


def test_group_text_excludes_low_count_from_ranking():
    from app.schemas.sub5 import GroupComparison
    comparison = GroupComparison(dimension='dong', year='2024', items=_items())
    ranked = service._group_text(comparison, limit=3)
    assert 'c ' not in ranked.split('(이용건수가')[0] and 'd ' not in ranked.split('(이용건수가')[0]
    assert '순위에서 뺀 곳 2곳' in ranked
    full = service._group_text(comparison)      # 순위가 아닌 전체 나열(방문객 유형·업종)은 빼지 않고 표시만 붙인다
    assert '[이용건수 적음]' in full and '[이용건수가 적어 증감률 생략]' in full


# ---------------------------------------------------------------- calc_summary (실제 DB 읽기 전용)

def _cond(**kwargs):
    return Sub5Condition(**kwargs)


def test_calc_summary_default(session):
    summary = service.calc_summary(session, _cond())
    assert [row.year for row in summary.years] == ['2021', '2022', '2023', '2024']
    assert summary.kpi.year == '2024' and summary.kpi.real_pct == summary.years[-1].real_pct
    assert summary.outlier_excluded is True


def test_calc_summary_visitor_types_add_up_to_all(session):
    total = service.calc_summary(session, _cond())
    types = service.get_options(session).visitor_types
    parts = [service.calc_summary(session, _cond(visitor_type=name)) for name in types]
    for index, row in enumerate(total.years):
        assert sum(part.years[index].nominal_amount for part in parts) == pytest.approx(row.nominal_amount, abs=len(types))


def test_calc_summary_regions_add_up_to_all(session):
    total = service.calc_summary(session, _cond())
    parts = [service.calc_summary(session, _cond(region=name)) for name in service.SIGUNGU]
    for index, row in enumerate(total.years):
        assert sum(part.years[index].nominal_amount for part in parts) == pytest.approx(row.nominal_amount, abs=len(parts))


def test_group_comparison_ignores_its_own_condition(session):
    """그룹 비교는 자기 기준의 조건은 적용하지 않는다(도민을 골라도 방문객 유형 비교는 세 유형 모두, 읍면동 조건을 줘도 읍면동 비교는 전체 읍면동)."""
    summary = service.calc_summary(session, _cond(visitor_type='도민', region='제주시', dong='애월읍', industry='음식점업'))
    assert {item.name for item in summary.by_visitor_type.items} == {'도민', '내국인 관광객', '외국인 관광객'}
    dong_names = {item.name for item in summary.by_dong.items}
    assert '애월읍' in dong_names and len(dong_names) > 1
    assert {item.sigungu for item in summary.by_dong.items} == {'제주시', '서귀포시'}


def test_group_items_follow_count_thresholds(session):
    """어떤 조건이든 이용건수 30건 미만이면 low_count, 10건 미만이면 증감률이 없다."""
    for cond in [_cond(), _cond(visitor_type='외국인 관광객'), _cond(industry='숙박업'), _cond(visitor_type='도민', industry='예술스포츠여가업')]:
        summary = service.calc_summary(session, cond)
        for comparison in (summary.by_visitor_type, summary.by_industry, summary.by_dong):
            for item in comparison.items:
                assert item.low_count == (item.use_count < service.MIN_COUNT_RANK), (cond, item)
                if item.use_count < service.MIN_COUNT_RATE:
                    assert item.nominal_pct is None and item.real_pct is None, (cond, item)


def test_group_items_put_low_count_last(session):
    items = service.calc_summary(session, _cond(visitor_type='외국인 관광객')).by_dong.items
    flags = [item.low_count for item in items]
    assert flags == sorted(flags)   # 이용건수가 충분한 그룹이 먼저, 적은 그룹은 맨 뒤


def test_calc_summary_period_edges(session):
    one_year = service.calc_summary(session, _cond(from_year=2024, to_year=2024))
    assert [row.year for row in one_year.years] == ['2024']
    reversed_years = service.calc_summary(session, _cond(from_year=2024, to_year=2021))
    assert [row.year for row in reversed_years.years] == ['2021', '2022', '2023', '2024']
