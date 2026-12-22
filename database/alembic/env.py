"""Alembic 실행 환경.

- 접속 정보: 환경변수 DATABASE_URL, 없으면 프로젝트 루트 .env 의 DATABASE_URL (alembic.ini 에는 쓰지 않는다).
- 스키마의 기준은 리비전 파일 안의 SQL 이다. ORM 모델(backend/app/models)은 매핑용이라 autogenerate 는 쓰지 않는다.
- upgrade 는 리비전 전체를 트랜잭션 하나로 실행한다. 중간에 실패하면 이번 실행분은 모두 반영되지 않는다.
- 공용 DB 에서 두 사람이 동시에 실행해도 advisory lock 으로 한 번에 하나만 진행한다.
"""

import os
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool, text

ROOT_DIR = Path(__file__).resolve().parents[2]
LOCK_ID = 727001  # 예전 migrate.py 와 같은 번호: 둘이 동시에 돌아도 겹치지 않게 한다


def load_database_url():
    url = os.environ.get('DATABASE_URL')
    env_path = ROOT_DIR / '.env'
    if not url and env_path.exists():
        for line in env_path.read_text(encoding='utf-8').splitlines():
            if line.startswith('DATABASE_URL='):
                url = line.split('=', 1)[1].split('#', 1)[0].strip()
    if not url:
        raise SystemExit('DATABASE_URL 이 환경변수나 프로젝트 루트 .env 에 없습니다.')
    # 'postgresql://' 로 적어 두어도 psycopg 3 드라이버를 쓰도록 맞춘다.
    if url.startswith('postgresql://'):
        url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
    return url


def run_migrations_offline():
    """alembic upgrade head --sql: DB 에 접속하지 않고 실행할 SQL 만 출력한다."""
    context.configure(url=load_database_url(), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    if getattr(context.config.cmd_opts, 'autogenerate', False):
        raise SystemExit(
            '이 프로젝트는 autogenerate 를 쓰지 않습니다. '
            'python database/new_migration.py <scope> <설명> 으로 만든 뒤 SQL 을 직접 적으세요.'
        )
    # 시험용: 코드에서 연결을 넘기면(config.attributes['connection']) 그 연결·트랜잭션 안에서 실행한다.
    external = context.config.attributes.get('connection')
    if external is not None:
        run_with_connection(external)
        return
    engine = create_engine(load_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        run_with_connection(connection)


def run_with_connection(connection):
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        # 트랜잭션이 끝나면(커밋·롤백·연결 끊김) 락은 자동으로 풀린다.
        connection.execute(text('SELECT pg_advisory_xact_lock(:lock_id)'), {'lock_id': LOCK_ID})
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
