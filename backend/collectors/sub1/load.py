"""sub1 가공 데이터를 PostgreSQL 에 적재한다.

입력: data/processed/sub1/*.csv (preprocess.py 결과)
선행: python database/migrate.py up (테이블은 마이그레이션이 만든다. 이 스크립트는 만들지 않는다)
순서: 공통 읍면동 코드표(common_region) 확인 → sub1 테이블 2개 비우기(TRUNCATE) → CSV COPY
      → 테이블마다 행 수·합계 검증, 카드 테이블은 이상치 표시(outlier) 셀 수도 검증
      읍면동 코드표는 팀 공통 테이블(common_region, 마이그레이션이 채움)을 외래 키로 참조하므로 여기서 적재하지 않는다.
      모든 단계가 트랜잭션 하나로 묶여 있어 중간에 실패하면 아무것도 바뀌지 않는다. 몇 번 실행해도 결과가 같다.
      다른 주제 테이블은 건드리지 않는다.

접속 정보: 환경변수 또는 프로젝트 루트 .env 의 DATABASE_URL
실행: 저장소 루트에서 python backend/collectors/sub1/load.py
      (먼저 python backend/collectors/sub1/preprocess.py 를 실행해 CSV 를 만든다)
"""

import csv
import os
from pathlib import Path

import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub1'

# 외래 키로 참조하는 팀 공통 읍면동 코드표 (database/migrations/*__common__create_region.sql)
REGION_TABLE = 'common_region'
REGION_COUNT = 43

TABLES = [
    ('sub1_card_consumption_monthly', 'card_consumption_monthly.csv'),
    ('sub1_visitors_monthly', 'visitors_monthly.csv'),
]

# 적재 후 CSV 와 DB 의 합계를 비교할 컬럼 (모두 정수)
SUM_CHECKS = {
    'sub1_card_consumption_monthly': ['use_count', 'amount', 'source_row_count'],
    'sub1_visitors_monthly': ['domestic_visitors', 'foreign_visitors', 'total_visitors'],
}

# 값이 채워진 행 수를 비교할 컬럼 (빈 값은 NULL 로 들어간다)
NON_NULL_CHECKS = {
    'sub1_card_consumption_monthly': ['quality_flag'],
}


def load_database_url():
    url = os.environ.get('DATABASE_URL')
    env_path = ROOT_DIR / '.env'
    if not url and env_path.exists():
        for line in env_path.read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('DATABASE_URL='):
                url = line.split('=', 1)[1].split('#', 1)[0].strip()
    if not url:
        raise SystemExit('DATABASE_URL 이 환경변수나 프로젝트 루트 .env 에 없습니다.')
    # SQLAlchemy 용 'postgresql+psycopg://' 형식이면 psycopg.connect 가 읽도록 드라이버 표기를 뺀다.
    return url.replace('postgresql+psycopg://', 'postgresql://', 1)


def read_csv_info(path, sum_columns, non_null_columns):
    """CSV 의 헤더, 행 수, 컬럼별 합계, 컬럼별 값이 있는 행 수를 읽는다."""
    totals = dict.fromkeys(sum_columns, 0)
    filled = dict.fromkeys(non_null_columns, 0)
    row_count = 0
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        for row in reader:
            row_count += 1
            for column in sum_columns:
                totals[column] += int(row[column])
            for column in non_null_columns:
                if row[column] != '':
                    filled[column] += 1
    return columns, row_count, totals, filled


def copy_csv(cur, table, path, columns):
    column_sql = ', '.join(columns)
    # CSV 형식에서 따옴표 없는 빈 값은 NULL 로 들어간다 (quality_flag 가 비어 있으면 NULL).
    with cur.copy(f'COPY {table} ({column_sql}) FROM STDIN WITH (FORMAT csv, HEADER true)') as copy:
        with open(path, 'rb') as f:
            while chunk := f.read(1024 * 1024):
                copy.write(chunk)


def verify(cur, table, csv_rows, csv_totals, csv_filled):
    cur.execute(f'SELECT COUNT(*) FROM {table}')
    db_rows = cur.fetchone()[0]
    if db_rows != csv_rows:
        raise RuntimeError(f'{table} 행 수 불일치: CSV {csv_rows:,} → DB {db_rows:,}')
    message = f'  적재: {table} {db_rows:,}행'

    for column, csv_total in csv_totals.items():
        cur.execute(f'SELECT COALESCE(SUM({column}), 0) FROM {table}')
        db_total = cur.fetchone()[0]
        if db_total != csv_total:
            raise RuntimeError(f'{table}.{column} 합계 불일치: CSV {csv_total:,} → DB {db_total:,}')
        message += f', {column} 합계 {db_total:,}'

    for column, csv_count in csv_filled.items():
        cur.execute(f'SELECT COUNT({column}) FROM {table}')
        db_count = cur.fetchone()[0]
        if db_count != csv_count:
            raise RuntimeError(f'{table}.{column} 값 있는 행 수 불일치: CSV {csv_count:,} → DB {db_count:,}')
        message += f', {column} 표시 {db_count:,}행'
    print(message)


def main():
    missing = [name for _, name in TABLES if not (PROCESSED_DIR / name).exists()]
    if missing:
        raise SystemExit(f'가공 파일이 없습니다: {missing}. 먼저 preprocess.py 를 실행하세요.')

    with psycopg.connect(load_database_url()) as conn:
        with conn.cursor() as cur:
            table_names = [table for table, _ in TABLES]
            for table in [REGION_TABLE, *table_names]:
                cur.execute('SELECT to_regclass(%s)', (table,))
                if cur.fetchone()[0] is None:
                    raise SystemExit(f'{table} 테이블이 없습니다. 먼저 python database/migrate.py up 을 실행하세요.')
            cur.execute(f'SELECT COUNT(*) FROM {REGION_TABLE}')
            region_count = cur.fetchone()[0]
            if region_count != REGION_COUNT:
                raise SystemExit(f'{REGION_TABLE} 이 {region_count}행입니다 (예상 {REGION_COUNT}행). 마이그레이션 적용 상태를 확인하세요.')
            print(f'확인: {REGION_TABLE} {region_count}행')
            cur.execute(f'TRUNCATE {", ".join(table_names)}')
            print(f'초기화: {len(table_names)}개 테이블 비움')

            for table, file_name in TABLES:
                path = PROCESSED_DIR / file_name
                columns, csv_rows, csv_totals, csv_filled = read_csv_info(
                    path, SUM_CHECKS.get(table, []), NON_NULL_CHECKS.get(table, []))
                copy_csv(cur, table, path, columns)
                verify(cur, table, csv_rows, csv_totals, csv_filled)
    print('완료')


if __name__ == '__main__':
    main()
