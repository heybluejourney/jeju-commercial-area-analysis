"""sub5 가공 스크립트: 물가지수·소비자동향조사·카드 이용금액을 DB 테이블 모양의 CSV로 만든다.

입력: data/raw/sub5/
  - price_index_api.json                  제주지역 물가지수 동향 (collect.py 결과, 연 단위 2014~2024)
  - 소비자 동향 조사.csv                   소비자동향조사(한국은행, 지역별)(월). 원본은 xlsx 를 .csv 로 받은 파일이라
                                           xlsx 내용을 CSV 로 변환해 둔 것이다(UTF-8 BOM). 월이 열로 펼쳐진 가로형
  - 시간대별카드이용금액현황 (1).csv       제주데이터허브 시간대별 카드 이용금액 (2017.01~, 월 단위, 백만원)
출력: data/processed/sub5/*.csv  (DB 테이블과 컬럼 이름·순서가 같다)

가공 규칙
1. 연월은 'YYYYMM' 6자리 문자열, 연도는 'YYYY' 4자리 문자열로 둔다.
2. 물가지수: API 의 문자열 숫자(예: '93.54975000')를 숫자로 바꾼다. 기준은 2020년=100, 연 평균이다.
3. 소비자동향조사: 월 열('2020년 1월')을 세로형(월 × 지표 × 통계종류)으로 바꾼다.
   - 값이 비었거나 '-' 같은 숫자가 아닌 값은 행을 만들지 않는다(결측은 행 없음으로 표현한다).
   - 지표 이름이 비어 있는 행(원본 맨 끝의 빈 행)은 버린다.
   - 통계종류는 원자료 / 전기대비증감 / 전기대비증감률 그대로 둔다.
4. 카드 이용금액: 같은 키(연월·시간대·이용자유형·연령대)의 행이 여러 개면 금액을 합산한다. 금액 단위는 백만원이다.
   - 연령대 '알수없음'은 외국인·법인처럼 연령을 모르는 이용자이므로 지우지 않고 그대로 둔다.
5. 이 가공은 다시 실행해도 같은 결과가 나온다.

실행: 저장소 루트에서 python backend/collectors/sub5/preprocess.py
"""
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub5'
OUT_DIR = ROOT_DIR / 'data' / 'processed' / 'sub5'

PRICE_FILE = RAW_DIR / 'price_index_api.json'
SURVEY_FILE = RAW_DIR / '소비자 동향 조사.csv'
CARD_FILE = RAW_DIR / '시간대별카드이용금액현황 (1).csv'


def to_number(value):
    """숫자로 읽을 수 있으면 float, 아니면 None."""
    try:
        return float(str(value).replace(',', ''))
    except ValueError:
        return None


def write_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    print(f'  {path.name}: {len(rows):,}행')


def price_index_yearly():
    items = json.loads(PRICE_FILE.read_text(encoding='utf-8'))
    rows = []
    for item in items:
        rows.append([
            str(item['해당연도']),
            to_number(item['소비자물가']),
            to_number(item['생활물가']),
            to_number(item['신선식품']),
            item['비고'],
            item['데이터기준일자'],
        ])
    rows.sort(key=lambda r: r[0])
    write_csv(OUT_DIR / 'price_index_yearly.csv',
              ['year', 'consumer_price', 'living_price', 'fresh_food_price', 'base_note', 'data_date'], rows)


def consumer_survey_monthly():
    with open(SURVEY_FILE, encoding='utf-8-sig', newline='') as f:
        table = list(csv.reader(f))
    header = table[0]
    months = []
    for name in header[5:]:
        match = re.match(r'(\d{4})년 (\d{1,2})월', name)
        if not match:
            raise SystemExit(f'월 열 이름을 읽을 수 없습니다: {name!r}')
        months.append(f'{match.group(1)}{int(match.group(2)):02d}')

    rows = []
    for line in table[1:]:
        if len(line) < 6 or not line[2].strip():
            continue  # 빈 행
        category, indicator, region, stat_type = line[1].strip(), line[2].strip(), line[3].strip(), line[4].strip()
        for year_month, value in zip(months, line[5:]):
            number = to_number(value)
            if number is None:
                continue  # 결측('-' 또는 빈 칸)은 행을 만들지 않는다
            rows.append([year_month, category, indicator, region, stat_type, number])
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[4]))
    write_csv(OUT_DIR / 'consumer_survey_monthly.csv',
              ['year_month', 'category', 'indicator', 'region', 'stat_type', 'value'], rows)


def card_amount_monthly():
    totals = defaultdict(int)
    with open(CARD_FILE, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            key = (row['base_year_month'], row['time_type'], row['user_type'], row['age_range'])
            totals[key] += int(float(row['use_amount_by_million']))
    rows = [list(key) + [amount] for key, amount in sorted(totals.items())]
    write_csv(OUT_DIR / 'card_amount_monthly.csv',
              ['year_month', 'time_type', 'user_type', 'age_range', 'amount_million'], rows)


def main():
    for path in (PRICE_FILE, SURVEY_FILE, CARD_FILE):
        if not path.exists():
            raise SystemExit(f'원본이 없습니다: {path}. 먼저 collect.py 를 실행하거나 파일을 data/raw/sub5 에 넣으세요.')
    print('sub5 가공:')
    price_index_yearly()
    consumer_survey_monthly()
    card_amount_monthly()
    print('완료')


if __name__ == '__main__':
    main()
