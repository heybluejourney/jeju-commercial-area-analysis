"""sub4 가공 CSV 2개를 PostgreSQL 테이블에 적재한다.

실행: 저장소 루트에서 python backend/collectors/sub4/load.py
순서: ① DB 접속 → ② 테이블 비우기 → ③ CSV 넣기 → ④ 행 수·합계 확인 → ⑤ 결과 출력 → ⑥ 공휴일 표에 빠진 달 확인
모든 작업은 트랜잭션 하나로 묶여 있어서, 중간에 실패하면 DB는 실행 전 그대로 남는다.
테이블은 만들지 않는다. 먼저 alembic upgrade head 를 실행해 둔다.
"""

import csv  # CSV 파일을 읽는 표준 라이브러리
import os  # 환경변수를 읽는 표준 라이브러리
from pathlib import Path  # 파일 경로를 다루는 표준 라이브러리

import psycopg  # PostgreSQL 접속 라이브러리

# 폴더 위치
ROOT_DIR = Path(__file__).resolve().parents[3]  # 저장소 루트 (load.py에서 3단계 위)
DATA_DIR = ROOT_DIR / 'data' / 'processed' / 'sub4'  # 가공 CSV가 있는 폴더

# 적재할 목록: (테이블 이름, CSV 파일 이름, 합계를 확인할 컬럼)
TABLES = [
    ('sub4_card_time_monthly', 'card_time.csv', 'amount_million'),  # 시간대·연령대별 카드 이용금액
    ('sub4_holiday_monthly', 'holidays_monthly.csv', 'holiday_count'),  # 월별 공휴일 수
]


def get_database_url():
    """DATABASE_URL을 환경변수나 루트 .env 파일에서 읽는다. (다른 sub와 같은 방식)"""
    url = os.environ.get('DATABASE_URL')  # 1순위: 이미 설정된 환경변수
    env_path = ROOT_DIR / '.env'  # 2순위: 루트 .env 파일
    if not url and env_path.exists():  # 환경변수가 없고 .env가 있으면
        for line in env_path.read_text(encoding='utf-8').splitlines():  # 한 줄씩 보면서
            if line.startswith('DATABASE_URL='):  # DATABASE_URL 줄을 찾으면
                url = line.split('=', 1)[1].split('#', 1)[0].strip()  # '=' 뒤 값만 꺼낸다 (주석 제거)
    if not url:  # 끝까지 못 찾으면 멈춘다
        raise SystemExit('DATABASE_URL 이 환경변수나 프로젝트 루트 .env 에 없습니다.')
    # SQLAlchemy용 표기(postgresql+psycopg://)를 psycopg가 읽는 표기로 바꾼다
    return url.replace('postgresql+psycopg://', 'postgresql://', 1)


def read_csv(path, sum_column):
    """CSV의 컬럼 이름, 행 수, 합계를 구한다. (DB에 넣은 뒤 비교용)"""
    with open(path, encoding='utf-8', newline='') as f:  # CSV 파일 열기
        reader = csv.DictReader(f)  # 첫 줄을 컬럼 이름으로 읽는다
        rows = list(reader)  # 나머지 줄을 모두 읽는다
    columns = reader.fieldnames  # 컬럼 이름 목록
    total = 0  # 합계
    for row in rows:  # 한 행씩
        total += int(row[sum_column])  # 합계 컬럼 값을 더한다
    return columns, len(rows), total  # 컬럼 이름, 행 수, 합계


# 카드 자료에는 있는데 공휴일 표에는 없는 달. 월별 추이 API 가 두 표를 내부 조인하므로 이런 달은 화면에서 통째로 사라진다
# (시간대 합계와 월별 합계가 달라짐). 그래서 적재 단계에서 막는다(2026-12-22 팀 결정 Q4, SPEC_sub4.md 규칙 18).
MISSING_HOLIDAY_MONTHS_SQL = '''
    SELECT DISTINCT c.year_month
    FROM sub4_card_time_monthly c
    LEFT JOIN sub4_holiday_monthly h ON h.year_month = c.year_month
    WHERE h.year_month IS NULL
    ORDER BY c.year_month
'''


def check_holiday_months(missing_months):
    """공휴일 표에 빠진 달이 있으면 오류를 낸다(→ 트랜잭션 전체 취소). 없으면 아무 일도 하지 않는다."""
    if missing_months:
        shown = ', '.join(missing_months[:12]) + (' …' if len(missing_months) > 12 else '')
        raise RuntimeError(
            f'공휴일 표(sub4_holiday_monthly)에 빠진 달 {len(missing_months)}개: {shown}. '
            'collect_holidays.py 와 preprocess.py 로 공휴일 자료를 다시 만든 뒤 적재하세요.'
        )


def main():
    # 시작 전 점검: CSV 파일이 모두 있는지 확인
    for table, file_name, sum_column in TABLES:
        if not (DATA_DIR / file_name).exists():  # 파일이 없으면 멈춘다
            raise SystemExit(f'가공 파일이 없습니다: {file_name}. 먼저 preprocess.py 를 실행하세요.')

    # ① DB 접속 (with 블록이 끝날 때 자동 커밋, 오류가 나면 자동 취소)
    with psycopg.connect(get_database_url()) as conn:
        cur = conn.cursor()  # SQL을 실행할 커서

        # 테이블이 있는지 확인 (없으면 마이그레이션부터)
        for table, file_name, sum_column in TABLES:
            cur.execute('SELECT to_regclass(%s)', (table,))  # 테이블이 없으면 NULL
            if cur.fetchone()[0] is None:
                raise SystemExit(f'{table} 테이블이 없습니다. 먼저 alembic upgrade head 를 실행하세요.')

        # ② 테이블 비우기 (다시 실행해도 중복으로 쌓이지 않게)
        cur.execute('TRUNCATE sub4_card_time_monthly, sub4_holiday_monthly')
        print('초기화: sub4 테이블 2개 비움')

        for table, file_name, sum_column in TABLES:
            path = DATA_DIR / file_name  # CSV 경로
            columns, csv_rows, csv_total = read_csv(path, sum_column)  # CSV 행 수·합계

            # ③ CSV 넣기 (COPY: 파일 내용을 한 번에 넣는 PostgreSQL 명령)
            column_text = ', '.join(columns)  # 예: 'year_month, holiday_count, ...'
            sql = f'COPY {table} ({column_text}) FROM STDIN WITH (FORMAT csv, HEADER true)'
            with open(path, 'rb') as f:  # CSV를 바이트로 연다
                with cur.copy(sql) as copy:  # COPY 시작
                    copy.write(f.read())  # 파일 내용을 그대로 보낸다

            # ④ 행 수·합계 확인 (CSV와 DB가 다르면 오류 → 전체 취소)
            cur.execute(f'SELECT COUNT(*), COALESCE(SUM({sum_column}), 0) FROM {table}')
            db_rows, db_total = cur.fetchone()  # DB의 행 수와 합계
            if db_rows != csv_rows:
                raise RuntimeError(f'{table} 행 수 불일치: CSV {csv_rows} → DB {db_rows}')
            if db_total != csv_total:
                raise RuntimeError(f'{table}.{sum_column} 합계 불일치: CSV {csv_total} → DB {db_total}')

            # ⑤ 결과 출력
            print(f'  적재: {table} {db_rows:,}행, {sum_column} 합계 {db_total:,}')

        # ⑥ 카드 자료의 모든 달에 공휴일 행이 있는지 확인 (빠지면 오류 → 전체 취소)
        cur.execute(MISSING_HOLIDAY_MONTHS_SQL)
        check_holiday_months([row[0] for row in cur.fetchall()])
        print('  확인: 카드 자료의 모든 달에 공휴일 행이 있음')

    print('완료')  # with 블록을 빠져나오면서 커밋됨


if __name__ == '__main__':
    main()
