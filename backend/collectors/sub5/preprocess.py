"""sub5 가공 스크립트: 물가지수·소비자동향조사를 DB 테이블 모양의 CSV로 만든다.

입력: data/raw/sub5/
  - price_index_api.json                  제주지역 물가지수 동향 (collect.py 결과, 연 단위 2014~2024)
  - 소비자 동향 조사.csv                   소비자동향조사(한국은행, 지역별)(월). 원본은 xlsx 를 .csv 로 받은 파일이라
                                           xlsx 내용을 CSV 로 변환해 둔 것이다(UTF-8 BOM). 월이 열로 펼쳐진 가로형
출력: data/processed/sub5/*.csv  (DB 테이블과 컬럼 이름·순서가 같다)

카드 이용금액은 sub5 에서 가공·적재하지 않는다. 실질 소비 분석에는 sub1 이 적재한
BC카드 개인 소비 테이블(sub1_card_consumption_monthly)을 조회만 해서 쓴다.

가공 규칙
1. 연월은 'YYYYMM' 6자리 문자열, 연도는 'YYYY' 4자리 문자열로 둔다.
   분석 기간은 2020년 1월부터다(START_YEAR_MONTH). 그 이전 월·연도는 가공하지 않는다.
2. 물가지수: API 의 문자열 숫자(예: '93.54975000')를 숫자로 바꾼다. 기준은 2020년=100, 연 평균이다.
3. 소비자동향조사: 월 열('2020년 1월')을 세로형(월 × 지표 × 통계종류)으로 바꾼다.
   - 값이 비었거나 '-' 같은 숫자가 아닌 값은 행을 만들지 않는다(결측은 행 없음으로 표현한다).
   - 지표 이름이 비어 있는 행(원본 맨 끝의 빈 행)은 버린다.
   - 통계종류는 원자료 / 전기대비증감 / 전기대비증감률 그대로 둔다.
4. 이 가공은 다시 실행해도 같은 결과가 나온다.

실행: 저장소 루트에서 python backend/collectors/sub5/preprocess.py
"""
import csv
import json
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub5'
OUT_DIR = ROOT_DIR / 'data' / 'processed' / 'sub5'

PRICE_FILE = RAW_DIR / 'price_index_api.json'
SURVEY_FILE = RAW_DIR / '소비자 동향 조사.csv'

# sub5 분석 시작 시점: 이 연월보다 앞의 자료는 가공하지 않는다.
START_YEAR_MONTH = '202001'
START_YEAR = START_YEAR_MONTH[:4]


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
        if str(item['해당연도']) < START_YEAR:
            continue  # 2020년 이전 연도는 쓰지 않는다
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
            if year_month < START_YEAR_MONTH:
                continue  # 2020년 1월 이전 월은 쓰지 않는다
            number = to_number(value)
            if number is None:
                continue  # 결측('-' 또는 빈 칸)은 행을 만들지 않는다
            rows.append([year_month, category, indicator, region, stat_type, number])
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[4]))
    write_csv(OUT_DIR / 'consumer_survey_monthly.csv',
              ['year_month', 'category', 'indicator', 'region', 'stat_type', 'value'], rows)
    report_missing_months(months, {row[0] for row in rows})


def month_ranges(year_months):
    """정렬된 연월 목록을 이어진 구간으로 묶는다. 예: ['202303', '202304', '202310'] → ['202303~202304', '202310']"""
    ranges = []
    start = prev = None
    for ym in year_months:
        index = int(ym[:4]) * 12 + int(ym[4:]) - 1
        if prev is not None and index == prev + 1:
            prev = index
            end = ym
            continue
        if start is not None:
            ranges.append(start if start == end else f'{start}~{end}')
        start, end, prev = ym, ym, index
    if start is not None:
        ranges.append(start if start == end else f'{start}~{end}')
    return ranges


def report_missing_months(all_months, data_months):
    """원본의 월 열 중 값이 하나도 없는 달을 구간으로 출력한다(행을 만들지 않은 달)."""
    present = sorted(data_months)
    empty = [ym for ym in all_months if ym not in data_months]
    inner = [ym for ym in empty if present[0] <= ym <= present[-1]]
    trailing = [ym for ym in empty if ym > present[-1]]
    print(f'  값이 있는 달: {len(present)}개 ({present[0]}~{present[-1]})')
    print(f'  중간에 빈 달: {len(inner)}개 → 행 없음')
    for text in month_ranges(inner):
        print(f'    {text}')
    if trailing:
        print(f'  마지막 값 이후 빈 달: {", ".join(month_ranges(trailing))}')


def main():
    for path in (PRICE_FILE, SURVEY_FILE):
        if not path.exists():
            raise SystemExit(f'원본이 없습니다: {path}. 먼저 collect.py 를 실행하거나 파일을 data/raw/sub5 에 넣으세요.')
    print('sub5 가공:')
    price_index_yearly()
    consumer_survey_monthly()
    print('완료')


if __name__ == '__main__':
    main()
