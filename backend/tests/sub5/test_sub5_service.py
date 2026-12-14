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
    with pytest.raises(ValidationError):
        Sub5Condition(from_year=2024, to_year=2021)


def test_sentiment_yearly_needs_six_months():
    values = {f'2022{m:02d}': 100.0 + m for m in range(1, 7)}          # 2022: 6개월
    values.update({'202301': 88.0, '202302': 89.0, '202309': 95.0})    # 2023: 3개월
    rows = service.sentiment_yearly(values, ['2022', '2023', '2024'])
    assert rows[0]['평균'] == pytest.approx(103.5) and rows[0]['비고'] == ''
    assert rows[1]['값이 있는 달 수'] == 3 and rows[1]['평균'] is None and '평균을 내지 않음' in rows[1]['비고']
    assert rows[2]['값이 있는 달 수'] == 0 and rows[2]['평균'] is None
