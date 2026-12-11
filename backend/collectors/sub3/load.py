"""sub3 가공 데이터를 PostgreSQL 에 적재한다.

입력: data/processed/sub3/ 의 industry.csv, store_count.csv, stores_quality.csv, data/raw/sub3/meta.json (collect·preprocess 결과)
선행: python database/migrate.py up (테이블은 마이그레이션이 만든다. 이 스크립트는 만들지 않는다)
순서: sub3 테이블 비우기(TRUNCATE) → sub3_snapshot → sub3_industry → sub3_store_count → 행 수·합계 검증
      모든 단계가 트랜잭션 하나로 묶여 있어 중간에 실패하면 아무것도 바뀌지 않는다. 몇 번 실행해도 결과가 같다.
      stores_quality.csv 는 적재하지 않고, 원본 행 수와 중복 행 수를 세어 sub3_snapshot 에 기록하고 검증하는 데만 쓴다.

검증: SUM(store_count) + duplicate_count = total_count (원본 건수)

접속 정보: 환경변수 또는 프로젝트 루트 .env 의 DATABASE_URL
실행: 저장소 루트에서 python backend/collectors/sub3/load.py
      (먼저 collect.py, preprocess.py 를 실행해 CSV 를 만든다)
"""

import csv
import json
import os
from pathlib import Path

import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub3'
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub3'

# 비우는 순서가 아니라 적재 순서다 (외래키: store_count → industry, snapshot)
TABLES = ['sub3_snapshot', 'sub3_industry', 'sub3_store_count']

# (테이블, CSV 파일, CSV 열 → DB 열). CSV 헤더가 아래와 같은지 확인한 뒤 열 이름만 바꿔 COPY 한다.
COPY_SPECS = [
    ('sub3_industry', 'industry.csv', {
        'industry_code': 'scls_code', 'industry_name': 'scls_name',
        'middle_code': 'mcls_code', 'middle_name': 'mcls_name',
        'large_code': 'lcls_code', 'large_name': 'lcls_name',
        'view_code': 'view_code', 'view_name': 'view_name', 'segment': 'segment',
    }),
    ('sub3_store_count', 'store_count.csv', {
        'year_month': 'year_month', 'adm_dong_code': 'adm_dong_code',
        'industry_code': 'scls_code', 'store_count': 'store_count',
    }),
]

SNAPSHOT_SOURCE = 'storeListInDong'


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


def read_csv_info(path, sum_column=None):
    """CSV 의 헤더, 행 수, 정수 합계를 읽는다."""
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


def read_quality_counts(path):
    """stores_quality.csv 의 전체 행 수(원본 건수)와 중복(is_duplicate=true) 행 수를 센다."""
    total = duplicate = 0
    with open(path, encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            total += 1
            if row['is_duplicate'] == 'true':
                duplicate += 1
    return total, duplicate


def copy_csv(cur, table, path, column_map, csv_columns):
    if list(csv_columns) != list(column_map):
        raise SystemExit(f'{path.name} 열이 예상과 다릅니다: {csv_columns}')
    column_sql = ', '.join(column_map.values())
    with cur.copy(f'COPY {table} ({column_sql}) FROM STDIN WITH (FORMAT csv, HEADER true)') as copy:
        with open(path, 'rb') as f:
            while chunk := f.read(1024 * 1024):
                copy.write(chunk)


def main():
    meta_path = RAW_DIR / 'meta.json'
    needed = [PROCESSED_DIR / name for _, name, _ in COPY_SPECS] + [PROCESSED_DIR / 'stores_quality.csv', meta_path]
    missing = [p.name for p in needed if not p.exists()]
    if missing:
        raise SystemExit(f'입력 파일이 없습니다: {missing}. 먼저 collect.py, preprocess.py 를 실행하세요.')

    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    year_month = meta['stdrYm']
    quality_total, quality_dup = read_quality_counts(PROCESSED_DIR / 'stores_quality.csv')
    if quality_total != meta['totalCount']:
        raise SystemExit(f'원본 건수 불일치: meta {meta["totalCount"]:,} / stores_quality {quality_total:,}')

    with psycopg.connect(load_database_url()) as conn:
        with conn.cursor() as cur:
            for table in TABLES:
                cur.execute('SELECT to_regclass(%s)', (table,))
                if cur.fetchone()[0] is None:
                    raise SystemExit(f'{table} 테이블이 없습니다. 먼저 python database/migrate.py up 을 실행하세요.')
            cur.execute(f'TRUNCATE {", ".join(TABLES)}')
            print(f'초기화: {len(TABLES)}개 테이블 비움')

            cur.execute(
                'INSERT INTO sub3_snapshot (year_month, collected_at, total_count, duplicate_count, source_endpoint) '
                'VALUES (%s, %s, %s, %s, %s)',
                (year_month, meta['collectedAt'], quality_total, quality_dup, meta.get('endpoint', SNAPSHOT_SOURCE)),
            )
            print(f'  적재: sub3_snapshot 1행 (기준월 {year_month}, 원본 {quality_total:,}, 중복 {quality_dup:,})')

            store_sum = 0
            for table, file_name, column_map in COPY_SPECS:
                path = PROCESSED_DIR / file_name
                sum_column = 'store_count' if table == 'sub3_store_count' else None
                columns, csv_rows, csv_total = read_csv_info(path, sum_column)
                copy_csv(cur, table, path, column_map, columns)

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
                    store_sum = db_total
                    message += f', {sum_column} 합계 {db_total:,}'
                print(message)

            # 점포 수 합계 + 중복 제외분 = 원본 건수
            if store_sum + quality_dup != quality_total:
                raise RuntimeError(
                    f'점포 수 합계 {store_sum:,} + 중복 {quality_dup:,} 이 원본 {quality_total:,} 과 다릅니다.')
            print(f'  검증: 점포 수 {store_sum:,} + 중복 {quality_dup:,} = 원본 {quality_total:,}')

            # 업종 연결: store_count 의 업종이 모두 sub3_industry 에 있는지(외래키가 보장하지만 요약을 보여준다)
            cur.execute('SELECT segment, COUNT(*) FROM sub3_industry GROUP BY segment ORDER BY segment')
            print('  업종 분류: ' + ', '.join(f'{seg} {n}개' for seg, n in cur.fetchall()))
            cur.execute(
                'SELECT i.segment, SUM(c.store_count) FROM sub3_store_count c '
                'JOIN sub3_industry i ON i.scls_code = c.scls_code GROUP BY i.segment ORDER BY i.segment')
            print('  분석 구분별 점포 수: ' + ', '.join(f'{seg} {n:,}' for seg, n in cur.fetchall()))
    print('완료')


if __name__ == '__main__':
    main()
