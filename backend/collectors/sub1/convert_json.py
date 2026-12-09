"""sub1 원본 CSV 를 같은 이름의 JSON 으로 변환한다.

입력: data/raw/sub1/*.csv (UTF-8, BOM 있어도 됨)
출력: data/raw/sub1/<같은 이름>.json  (행 하나 = 객체 하나인 배열, 키는 원본 헤더 그대로)

변환 규칙
- 코드·연월 컬럼(이름에 '코드', '연월', 'month' 포함)은 앞자리 0 이 사라지지 않게 문자열로 둔다.
- 그 밖의 컬럼은 모든 값이 정수이면 정수로, 아니면 문자열로 둔다. 빈 값은 null.
- 헤더만 있는 CSV 는 빈 배열([])로 저장한다.
- 큰 파일(60만 행)도 메모리를 적게 쓰도록 한 줄에 한 행씩 스트리밍으로 쓴다.

실행: 저장소 루트에서
    python backend/collectors/sub1/convert_json.py              # data/raw/sub1 전체
    python backend/collectors/sub1/convert_json.py 파일.csv ...  # 일부만
"""

import csv
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'

TEXT_COLUMN_PATTERN = re.compile(r'코드|연월|month', re.IGNORECASE)
INT_PATTERN = re.compile(r'-?\d+')


def detect_int_columns(path):
    """1차로 파일을 훑어 정수로 바꿀 컬럼을 고른다."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        candidates = {name for name in columns if not TEXT_COLUMN_PATTERN.search(name)}
        has_rows = False
        for row in reader:
            has_rows = True
            for name in list(candidates):
                value = (row[name] or '').strip()
                if value and not INT_PATTERN.fullmatch(value):
                    candidates.discard(name)
            if not candidates:
                break
    # 데이터가 없으면 타입을 알 수 없으므로 모두 문자열로 본다.
    return columns, candidates if has_rows else set()


def convert_value(value, is_int):
    value = (value or '').strip()
    if value == '':
        return None
    return int(value) if is_int else value


def convert(csv_path):
    json_path = csv_path.with_suffix('.json')
    columns, int_columns = detect_int_columns(csv_path)

    row_count = 0
    with open(csv_path, encoding='utf-8-sig', newline='') as src, open(json_path, 'w', encoding='utf-8', newline='\n') as dst:
        reader = csv.DictReader(src)
        dst.write('[')
        for row in reader:
            record = {name: convert_value(row[name], name in int_columns) for name in columns}
            dst.write(',\n' if row_count else '\n')
            dst.write(json.dumps(record, ensure_ascii=False))
            row_count += 1
        dst.write('\n]\n' if row_count else ']\n')

    return json_path, row_count, sorted(int_columns, key=columns.index)


def main(args):
    paths = [Path(arg).resolve() for arg in args] if args else sorted(RAW_DIR.glob('*.csv'))
    if not paths:
        raise SystemExit(f'변환할 CSV 가 없습니다: {RAW_DIR}')

    for csv_path in paths:
        json_path, row_count, int_columns = convert(csv_path)
        size_mb = json_path.stat().st_size / 1024 / 1024
        print(f'{csv_path.name}\n  → {json_path.name} ({row_count:,}행, {size_mb:,.1f}MB)')
        print(f'  정수 컬럼: {", ".join(int_columns) or "없음"}')
        if row_count == 0:
            print('  ⚠️ 데이터 행이 없습니다 (헤더만 있음).')
    print('완료')


if __name__ == '__main__':
    main(sys.argv[1:])
