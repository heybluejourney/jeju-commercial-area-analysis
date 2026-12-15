"""sub5 적재(load.py) 테스트: DB 없이 CSV 읽기·합계 계산·접속 정보 처리만 확인한다."""
from decimal import Decimal

import pytest

from collectors.sub5 import load


def write(path, text):
    path.write_text(text, encoding='utf-8')


def test_read_csv_info_rounds_each_value_to_db_scale(tmp_path):
    path = tmp_path / 'a.csv'
    write(path, 'year,consumer_price\n2020,100.123456\n2021,102.000004\n')
    columns, rows, total = load.read_csv_info(path, 'consumer_price', 5)
    assert columns == ['year', 'consumer_price']
    assert rows == 2
    # NUMERIC(.,5) 로 저장되므로 값마다 5자리로 반올림해서 더한다.
    assert total == Decimal('100.12346') + Decimal('102.00000')


def test_read_csv_info_without_sum_column(tmp_path):
    path = tmp_path / 'b.csv'
    write(path, 'x,y\n1,2\n3,4\n')
    columns, rows, total = load.read_csv_info(path)
    assert rows == 2 and total == 0


def test_every_sum_check_table_is_a_load_target():
    tables = {table for table, _ in load.TABLES}
    assert set(load.SUM_CHECKS) <= tables
    assert tables == {'sub5_price_index_yearly', 'sub5_consumer_survey_monthly'}  # sub5 자기 테이블만 비운다


def test_load_database_url_from_env_strips_driver(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg://u:p@host:5432/db')
    assert load.load_database_url() == 'postgresql://u:p@host:5432/db'


def test_load_database_url_missing_stops(monkeypatch, tmp_path):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setattr(load, 'ROOT_DIR', tmp_path)  # .env 가 없는 폴더
    with pytest.raises(SystemExit):
        load.load_database_url()


def test_main_stops_when_processed_files_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(load, 'PROCESSED_DIR', tmp_path)
    with pytest.raises(SystemExit):
        load.main()
