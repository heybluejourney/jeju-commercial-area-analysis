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
