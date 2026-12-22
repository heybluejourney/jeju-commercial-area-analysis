"""sub2 move_menu_industry_to_service (Alembic 도입 전 SQL 마이그레이션)

2026-12-22 Alembic 으로 옮기기 전에 database/migrate.py 로 적용하던 파일을 그대로 실행한다.
SQL: database/migrations/202612101541__sub2__move_menu_industry_to_service.sql (내용은 그 파일이 기준이며, 이미 적용되었으므로 수정하지 않는다)
"""

from sql_runner import no_downgrade, run_sql_file

revision = '202612101541'
down_revision = '202612101426'
branch_labels = None
depends_on = None


def upgrade():
    run_sql_file('202612101541__sub2__move_menu_industry_to_service.sql')


def downgrade():
    no_downgrade()
