"""sub2 가공 데이터를 PostgreSQL 에 적재한다.

입력: data/processed/sub2/*.csv (preprocess.py 결과)
선행: python database/migrate.py up (테이블은 마이그레이션이 만든다. 이 스크립트는 만들지 않는다)
순서: sub2 테이블 비우기(TRUNCATE) → CSV COPY → 행 수·합계 검증
      모든 단계가 트랜잭션 하나로 묶여 있어 중간에 실패하면 아무것도 바뀌지 않는다. 몇 번 실행해도 결과가 같다.

접속 정보: 환경변수 또는 프로젝트 루트 .env 의 DATABASE_URL
실행: 저장소 루트에서 python backend/collectors/sub2/load.py
      (먼저 python backend/collectors/sub2/preprocess.py 를 실행해 CSV 를 만든다)
"""

import csv
import os
from pathlib import Path

import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub2'

# 적재 순서: 외래 키가 가리키는 코드표를 먼저 넣는다.
# dong_visit_spend.csv 는 DB 에서 뷰(sub2_dong_visit_spend)로 계산하므로 적재하지 않는다.
# [sub1 담당] 표시 테이블은 BC카드 데이터로, sub1 병합 전 탐색용으로 남겨 둔다.
#   sub1과 병합할 때 sub1 쪽 적재와 비교한 뒤, 중복되면 정리하거나 sub1으로 옮긴다.
TABLES = [
    ('sub2_dong_code', 'dong_code.csv'),                      # [공통 후보] sub1·sub2 공용 코드표
    ('sub2_card_spend_monthly', 'card_spend_monthly.csv'),    # [sub1 담당]
    ('sub2_nav_arrival_monthly', 'nav_arrival_monthly.csv'),  # sub2 내비 도착
    ('sub2_survey_daily_goods', 'survey_daily_goods.csv'),    # sub2
    ('sub2_dining_industry', 'dining_industry.csv'),          # sub2 도민 외식
    ('sub2_dining_menu_industry', 'dining_menu_industry.csv'),
    ('sub2_dining_spend_monthly', 'dining_spend_monthly.csv'),
    ('sub2_dining_price_monthly', 'dining_price_monthly.csv'),
]

# 적재 후 CSV 와 DB 의 합계를 비교할 컬럼
SUM_CHECKS = {
    'sub2_card_spend_monthly': 'spend_amount',     # [sub1 담당]
    'sub2_nav_arrival_monthly': 'arrival_count',
    'sub2_dining_spend_monthly': 'spend_amount',
    'sub2_dining_price_monthly': 'price',
}


def load_database_url():
    url = os.environ.get('DATABASE_URL')
    env_path = ROOT_DIR / '.env'
    if not url and env_path.exists():
        for line in env_path.read_text(encoding='utf-8').splitlines():
            if line.startswith('DATABASE_URL='):
                url = line.split('=', 1)[1].split('#', 1)[0].strip()
    if not url:
        raise SystemExit('DATABASE_URL 이 환경변수나 프로젝트 루트 .env 에 없습니다.')
    # SQLAlchemy 용 'postgresql+psycopg://' 형식이면 psycopg.connect 가 읽도록 드라이버 표기를 뺀다.
    return url.replace('postgresql+psycopg://', 'postgresql://', 1)


def read_csv_info(path, sum_column=None):
    """CSV 의 헤더, 행 수, 합계를 읽는다."""
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        row_count = 0
        total = 0
        for row in reader:
            row_count += 1
            if sum_column:
                total += int(row[sum_column])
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
            cur.execute('SELECT to_regclass(%s)', (table_names[0],))
            if cur.fetchone()[0] is None:
                raise SystemExit('sub2 테이블이 없습니다. 먼저 python database/migrate.py up 을 실행하세요.')
            # 외래 키로 엮인 테이블을 한 문장으로 비운다. 다시 실행해도 중복 적재되지 않는다.
            cur.execute(f'TRUNCATE {", ".join(table_names)}')
            print(f'초기화: {len(table_names)}개 테이블 비움')

            for table, file_name in TABLES:
                path = PROCESSED_DIR / file_name
                sum_column = SUM_CHECKS.get(table)
                columns, csv_rows, csv_total = read_csv_info(path, sum_column)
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

            cur.execute('SELECT COUNT(*) FROM sub2_dong_visit_spend')
            print(f'  뷰: sub2_dong_visit_spend {cur.fetchone()[0]:,}행')
    print('완료')


if __name__ == '__main__':
    main()
