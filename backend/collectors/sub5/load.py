"""sub5 가공 데이터를 PostgreSQL 에 적재한다.

입력: data/processed/sub5/*.csv (preprocess.py 결과)
선행: python database/migrate.py up (테이블은 마이그레이션이 만든다. 이 스크립트는 만들지 않는다)
순서: sub5 테이블 비우기(TRUNCATE) → CSV COPY → 행 수·합계 검증
      모든 단계가 트랜잭션 하나로 묶여 있어 중간에 실패하면 아무것도 바뀌지 않는다. 몇 번 실행해도 결과가 같다.

접속 정보: 환경변수 또는 프로젝트 루트 .env 의 DATABASE_URL
실행: 저장소 루트에서 python backend/collectors/sub5/load.py
      (먼저 python backend/collectors/sub5/preprocess.py 를 실행해 CSV 를 만든다)
"""

import csv
import os
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub5'

TABLES = [
    ('sub5_price_index_yearly', 'price_index_yearly.csv'),
    ('sub5_consumer_survey_monthly', 'consumer_survey_monthly.csv'),
]

# 적재 후 CSV 와 DB 의 합계를 비교할 컬럼과 그 컬럼의 소수 자릿수(NUMERIC 의 scale)
# DB 컬럼이 값을 소수 자릿수에서 반올림해 저장하므로, CSV 값도 같은 자릿수로 반올림한 뒤 더해서 비교한다.
SUM_CHECKS = {
    'sub5_price_index_yearly': ('consumer_price', 5),
    'sub5_consumer_survey_monthly': ('value', 2),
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


def read_csv_info(path, sum_column=None, scale=0):
    """CSV 의 헤더, 행 수, 합계를 읽는다. 합계는 값을 scale 자리까지 반올림해서 더한다."""
    unit = Decimal(1).scaleb(-scale)
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        row_count = 0
        total = Decimal(0)
        for row in reader:
            row_count += 1
            if sum_column:
                total += Decimal(row[sum_column]).quantize(unit, rounding=ROUND_HALF_UP)
    return columns, row_count, total


def copy_csv(cur, table, path, columns):
    column_sql = ', '.join(columns)
    with cur.copy(f'COPY {table} ({column_sql}) FROM STDIN WITH (FORMAT csv, HEADER true)') as copy:
        with open(path, 'rb') as f:
            while chunk := f.read(1024 * 1024):
                copy.write(chunk)


def main():
    missing = [name for _, name in TABLES if not (PROCESSED_DIR / name).exists()]
    if missing:
        raise SystemExit(f'가공 파일이 없습니다: {missing}. 먼저 preprocess.py 를 실행하세요.')

    with psycopg.connect(load_database_url()) as conn:
        with conn.cursor() as cur:
            table_names = [table for table, _ in TABLES]
            for table in table_names:
                cur.execute('SELECT to_regclass(%s)', (table,))
                if cur.fetchone()[0] is None:
                    raise SystemExit(f'{table} 테이블이 없습니다. 먼저 python database/migrate.py up 을 실행하세요.')
            cur.execute(f'TRUNCATE {", ".join(table_names)}')
            print(f'초기화: {len(table_names)}개 테이블 비움')

            for table, file_name in TABLES:
                path = PROCESSED_DIR / file_name
                sum_column, scale = SUM_CHECKS.get(table, (None, 0))
                columns, csv_rows, csv_total = read_csv_info(path, sum_column, scale)
                copy_csv(cur, table, path, columns)

                cur.execute(f'SELECT COUNT(*) FROM {table}')
                db_rows = cur.fetchone()[0]
                if db_rows != csv_rows:
                    raise RuntimeError(f'{table} 행 수 불일치: CSV {csv_rows:,} → DB {db_rows:,}')
                message = f'  적재: {table} {db_rows:,}행'
                if sum_column:
                    cur.execute(f'SELECT COALESCE(SUM({sum_column}), 0) FROM {table}')
                    db_total = cur.fetchone()[0]
                    if db_total != csv_total:
                        raise RuntimeError(f'{table}.{sum_column} 합계 불일치: CSV {csv_total:,} → DB {db_total:,}')
                    message += f', {sum_column} 합계 {db_total:,}'
                print(message)
    print('완료')


if __name__ == '__main__':
    main()
