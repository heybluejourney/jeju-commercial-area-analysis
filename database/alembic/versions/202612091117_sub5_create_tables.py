"""sub5 create_tables (Alembic 도입 전 SQL 마이그레이션)

2026-12-22 Alembic 으로 옮기기 전에 database/migrate.py 로 적용하던 파일을 그대로 실행한다.
SQL: database/migrations/202612091117__sub5__create_tables.sql (내용은 그 파일이 기준이며, 이미 적용되었으므로 수정하지 않는다)
"""

from sql_runner import no_downgrade, run_sql_file

revision = '202612091117'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    run_sql_file('202612091117__sub5__create_tables.sql')


def downgrade():
    no_downgrade()
