"""sub4 적재(load.py)의 공휴일 달 확인 테스트 (DB 불필요). 2026-12-22 팀 결정 Q4, SPEC_sub4.md 규칙 18."""

import importlib.util
from pathlib import Path

import pytest

LOAD_PY = Path(__file__).resolve().parents[2] / 'collectors' / 'sub4' / 'load.py'


@pytest.fixture(scope='module')
def load():
    spec = importlib.util.spec_from_file_location('sub4_load', LOAD_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_no_missing_month_passes(load):
    load.check_holiday_months([])


def test_missing_month_stops_loading(load):
    with pytest.raises(RuntimeError, match='빠진 달 2개: 202503, 202604'):
        load.check_holiday_months(['202503', '202604'])


def test_sql_finds_card_months_without_holiday_row(load):
    sql = ' '.join(load.MISSING_HOLIDAY_MONTHS_SQL.split())
    assert 'FROM sub4_card_time_monthly c LEFT JOIN sub4_holiday_monthly h ON h.year_month = c.year_month' in sql
    assert 'WHERE h.year_month IS NULL' in sql
