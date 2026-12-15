"""sub5 가공(preprocess.py) 테스트: 임시 원본 파일로 가공 규칙을 확인한다(DB·실제 원본 불필요)."""
import csv
import json

import pytest

from collectors.sub5 import preprocess


@pytest.fixture
def paths(tmp_path, monkeypatch):
    price_file = tmp_path / 'price.json'
    survey_file = tmp_path / 'survey.csv'
    out_dir = tmp_path / 'out'
    monkeypatch.setattr(preprocess, 'PRICE_FILE', price_file)
    monkeypatch.setattr(preprocess, 'SURVEY_FILE', survey_file)
    monkeypatch.setattr(preprocess, 'OUT_DIR', out_dir)
    return price_file, survey_file, out_dir


def read_rows(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def test_to_number():
    assert preprocess.to_number('93.54975000') == pytest.approx(93.54975)
    assert preprocess.to_number('1,234') == 1234
    assert preprocess.to_number('-') is None
    assert preprocess.to_number('') is None


def test_price_index_drops_years_before_2020_and_sorts(paths):
    price_file, _, out_dir = paths
    items = [
        {'해당연도': 2021, '소비자물가': '102.6', '생활물가': '101.0', '신선식품': '110.0', '비고': '2020년=100%', '데이터기준일자': '2025-01-01'},
        {'해당연도': 2019, '소비자물가': '99.5', '생활물가': '99.0', '신선식품': '98.0', '비고': '2020년=100%', '데이터기준일자': '2025-01-01'},
        {'해당연도': 2020, '소비자물가': '100.0', '생활물가': '100.0', '신선식품': '100.0', '비고': '2020년=100%', '데이터기준일자': '2025-01-01'},
    ]
    price_file.write_text(json.dumps(items, ensure_ascii=False), encoding='utf-8')
    preprocess.price_index_yearly()
    rows = read_rows(out_dir / 'price_index_yearly.csv')
    assert [r['year'] for r in rows] == ['2020', '2021']
    assert float(rows[1]['consumer_price']) == pytest.approx(102.6)
    assert list(rows[0].keys()) == ['year', 'consumer_price', 'living_price', 'fresh_food_price', 'base_note', 'data_date']


def test_survey_wide_to_long_skips_missing_and_old_months(paths):
    _, survey_file, out_dir = paths
    header = ['No', '분류', '분류', '항목', '통계자료', '2019년 12월', '2020년 1월', '2020년 2월', '2020년 3월']
    table = [
        header,
        ['1', '경제인식조사', '소비자심리지수', '제주', '원자료', '90', '88', '', '-'],
        ['2', '경제인식조사', '소비자심리지수', '제주', '전기대비증감', '1', '0', '', ''],
        ['3', '', '', '', '', '', '', '', ''],  # 지표 이름이 없는 빈 행
    ]
    with open(survey_file, 'w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows(table)
    preprocess.consumer_survey_monthly()
    rows = read_rows(out_dir / 'consumer_survey_monthly.csv')
    # 2019-12(분석 기간 이전), 빈 칸, '-' 결측, 빈 행은 모두 행이 되지 않는다.
    assert [(r['year_month'], r['stat_type'], float(r['value'])) for r in rows] == [
        ('202001', '원자료', 88.0),
        ('202001', '전기대비증감', 0.0),
    ]
    assert rows[0]['indicator'] == '소비자심리지수' and rows[0]['region'] == '제주'


def test_survey_bad_month_header_stops(paths):
    _, survey_file, _ = paths
    with open(survey_file, 'w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows([['No', '분류', '분류', '항목', '통계자료', '2020-01']])
    with pytest.raises(SystemExit):
        preprocess.consumer_survey_monthly()


def test_month_ranges():
    assert preprocess.month_ranges(['202303', '202304', '202310']) == ['202303~202304', '202310']
    assert preprocess.month_ranges(['202312', '202401']) == ['202312~202401']
    assert preprocess.month_ranges([]) == []


def test_main_stops_when_raw_files_missing(paths):
    with pytest.raises(SystemExit):
        preprocess.main()


def test_preprocess_is_repeatable(paths):
    price_file, survey_file, out_dir = paths
    price_file.write_text(json.dumps([
        {'해당연도': 2020, '소비자물가': '100', '생활물가': '100', '신선식품': '100', '비고': '', '데이터기준일자': '2025-01-01'},
    ]), encoding='utf-8')
    preprocess.price_index_yearly()
    first = (out_dir / 'price_index_yearly.csv').read_bytes()
    preprocess.price_index_yearly()
    assert (out_dir / 'price_index_yearly.csv').read_bytes() == first
