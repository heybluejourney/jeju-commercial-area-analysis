"""PostgreSQL 스키마 마이그레이션 실행기.

database/migrations/*.sql 을 파일명 순서대로 적용하고, 적용 기록을 schema_migrations 테이블에 남긴다.
로컬 DB 와 운영 서버 DB 모두 같은 명령으로 같은 스키마를 만든다. DATABASE_URL 만 다르다.

파일명 규칙: {YYYYMMDDHHMM}__{scope}__{설명}.sql   예) 202612090001__sub2__create_tables.sql
  - scope: common 또는 sub1~sub5 (담당 주제). 버전(앞의 12자리)은 전체에서 유일해야 한다.
  - 이미 적용된 파일은 수정하지 않는다(체크섬이 달라지면 오류). 바꿀 일이 있으면 새 파일을 추가한다.
  - 파일 하나는 트랜잭션 하나로 실행된다. 실패하면 그 파일은 반영되지 않는다.
    (CREATE INDEX CONCURRENTLY 처럼 트랜잭션 밖에서만 되는 문장은 쓰지 않는다.)
  - 팀원이 각자 만든 파일이 합쳐져 버전이 이미 적용된 것보다 앞서도, 적용 안 된 파일은 모두 실행한다.

사용법 (저장소 루트에서):
  python database/migrate.py up                # 적용 안 된 마이그레이션을 모두 적용
  python database/migrate.py status            # 적용 현황과 체크섬 이상 여부
  python database/migrate.py new sub3 add_x    # 새 마이그레이션 파일 틀 만들기
  python database/migrate.py mark 202612090001 # 실행 없이 '적용됨'으로 기록 (이미 수동으로 만든 DB 편입용)
"""

import hashlib
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import psycopg

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / 'backend'
MIGRATIONS_DIR = ROOT_DIR / 'database' / 'migrations'
FILE_PATTERN = re.compile(r'^(\d{12})__(common|sub[1-5])__([a-z0-9_]+)\.sql$')
LOCK_ID = 727001  # 마이그레이션 동시 실행 방지용 advisory lock 번호

CREATE_HISTORY_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     CHAR(12)     PRIMARY KEY,
    scope       VARCHAR(10)  NOT NULL,
    name        VARCHAR(100) NOT NULL,
    checksum    CHAR(64)     NOT NULL,
    applied_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
)
"""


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


def checksum_of(path):
    # 줄바꿈(CRLF/LF) 차이로 체크섬이 달라지지 않도록 정규화한다.
    text = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def find_migrations():
    """(version, scope, name, path) 목록을 버전 순으로 돌려준다. 이름 규칙 위반과 버전 중복은 오류."""
    items = []
    for path in sorted(MIGRATIONS_DIR.glob('*.sql')):
        match = FILE_PATTERN.match(path.name)
        if not match:
            raise SystemExit(f'파일명 규칙 위반: {path.name} ({{YYYYMMDDHHMM}}__{{scope}}__{{name}}.sql)')
        items.append((match.group(1), match.group(2), match.group(3), path))
    versions = [item[0] for item in items]
    duplicated = {v for v in versions if versions.count(v) > 1}
    if duplicated:
        raise SystemExit(f'버전이 중복되었습니다: {sorted(duplicated)}. 한쪽 파일의 버전을 바꾸세요.')
    return items


def fetch_applied(cur):
    cur.execute('SELECT version, checksum FROM schema_migrations')
    return {version: checksum for version, checksum in cur.fetchall()}


def connect():
    conn = psycopg.connect(load_database_url())
    conn.execute(CREATE_HISTORY_SQL)
    conn.commit()
    return conn


def check_checksums(migrations, applied):
    broken = [(v, p.name) for v, _, _, p in migrations if v in applied and applied[v] != checksum_of(p)]
    if broken:
        lines = '\n'.join(f'  {version} {name}' for version, name in broken)
        raise SystemExit(
            f'이미 적용된 마이그레이션 파일이 수정되었습니다:\n{lines}\n'
            '적용된 파일은 되돌리고, 변경은 새 마이그레이션 파일로 추가하세요.'
        )


def cmd_up():
    migrations = find_migrations()
    with connect() as conn:
        # 두 사람이 동시에 실행해도 한 번에 하나만 적용한다. 연결이 끊기면 락은 자동 해제된다.
        conn.execute('SELECT pg_advisory_lock(%s)', (LOCK_ID,))
        applied = fetch_applied(conn.cursor())
        check_checksums(migrations, applied)
        pending = [m for m in migrations if m[0] not in applied]
        if not pending:
            print('적용할 마이그레이션이 없습니다. (최신 상태)')
            return
        latest = max(applied) if applied else ''
        for version, scope, name, path in pending:
            if version < latest:
                print(f'  참고: {path.name} 은 이미 적용된 최신 버전({latest})보다 앞서지만 적용합니다.')
            print(f'적용: {path.name}')
            try:
                with conn.transaction():
                    conn.execute(path.read_text(encoding='utf-8'))
                    conn.execute(
                        'INSERT INTO schema_migrations (version, scope, name, checksum) VALUES (%s, %s, %s, %s)',
                        (version, scope, name, checksum_of(path)),
                    )
            except psycopg.Error as exc:
                raise SystemExit(f'실패: {path.name}\n  {exc}\n이 파일은 반영되지 않았습니다. 수정 후 다시 실행하세요.')
        print(f'완료: {len(pending)}개 적용')


def cmd_status():
    migrations = find_migrations()
    with connect() as conn:
        cur = conn.cursor()
        cur.execute('SELECT version, applied_at, checksum FROM schema_migrations')
        rows = {version: (applied_at, checksum) for version, applied_at, checksum in cur.fetchall()}
    files = {m[0]: m for m in migrations}
    for version, scope, name, path in migrations:
        if version in rows:
            applied_at, checksum = rows[version]
            flag = '적용됨' if checksum == checksum_of(path) else '적용됨 (파일 수정됨!)'
            print(f'[{flag}] {path.name}  {applied_at:%Y-%m-%d %H:%M}')
        else:
            print(f'[대기]   {path.name}')
    for version in sorted(set(rows) - set(files)):
        print(f'[파일 없음] {version} (DB 에는 기록이 있으나 파일이 없음 - 브랜치를 최신으로 맞추세요)')


def cmd_new(scope, name):
    if scope not in ('common', 'sub1', 'sub2', 'sub3', 'sub4', 'sub5'):
        raise SystemExit('scope 는 common, sub1~sub5 중 하나여야 합니다.')
    if not re.fullmatch(r'[a-z0-9_]+', name):
        raise SystemExit('name 은 영문 소문자, 숫자, 밑줄만 쓸 수 있습니다. 예: create_tables')
    path = MIGRATIONS_DIR / f'{datetime.now():%Y%m%d%H%M}__{scope}__{name}.sql'
    if path.exists():
        raise SystemExit(f'이미 있습니다: {path.name}')
    path.write_text(
        f'-- {scope}: {name}\n'
        '-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.\n\n',
        encoding='utf-8',
        newline='\n',
    )
    print(f'생성: {path.relative_to(ROOT_DIR)}')


def cmd_mark(version):
    migrations = {m[0]: m for m in find_migrations()}
    if version not in migrations:
        raise SystemExit(f'해당 버전의 파일이 없습니다: {version}')
    _, scope, name, path = migrations[version]
    with connect() as conn:
        conn.execute(
            'INSERT INTO schema_migrations (version, scope, name, checksum) VALUES (%s, %s, %s, %s) '
            'ON CONFLICT (version) DO NOTHING',
            (version, scope, name, checksum_of(path)),
        )
    print(f'적용됨으로 기록: {path.name} (SQL 은 실행하지 않았습니다)')


def main(argv):
    if not argv or argv[0] not in ('up', 'status', 'new', 'mark'):
        raise SystemExit(__doc__)
    command, args = argv[0], argv[1:]
    if command == 'up':
        cmd_up()
    elif command == 'status':
        cmd_status()
    elif command == 'new' and len(args) == 2:
        cmd_new(*args)
    elif command == 'mark' and len(args) == 1:
        cmd_mark(args[0])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
