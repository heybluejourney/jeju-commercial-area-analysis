"""${message}

리비전 ID: ${up_revision}
직전 리비전: ${down_revision | comma,n}
작성: ${create_date}
"""

from sql_runner import no_downgrade, run_sql

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}

# 이 리비전에서 실행할 SQL (여러 문장 가능, 리비전 전체가 트랜잭션 하나).
# 공용 DB 에 적용한 뒤에는 이 파일을 고치지 않는다. 바꿀 일이 있으면 새 리비전을 추가한다.
# 규칙: 테이블은 subN_ 접두사, PK·CHECK·COMMENT 포함, 읍면동은 common_region 참조.
#       CREATE INDEX CONCURRENTLY 처럼 트랜잭션 밖에서만 되는 문장은 쓰지 않는다.
SQL = '''
'''


def upgrade():
    run_sql(SQL)


def downgrade():
    no_downgrade()
