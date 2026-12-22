"""리비전 파일이 SQL 을 실행할 때 쓰는 도우미.

op.execute(문자열) 은 SQLAlchemy text() 를 거쳐 ':이름' 을 바인드 변수로 읽으므로,
SQL 을 손대지 않고 그대로 실행하도록 드라이버(psycopg) 커서를 쓴다. 같은 연결·같은 트랜잭션이다.
"""

from pathlib import Path

from alembic import op

ROOT_DIR = Path(__file__).resolve().parents[2]
LEGACY_SQL_DIR = ROOT_DIR / 'database' / 'migrations'


def run_sql(sql):
    """SQL 문자열(여러 문장 가능)을 그대로 실행한다. 빈 문자열이면 아무것도 하지 않는다."""
    if not sql.strip():
        return
    if op.get_context().as_sql:
        op.execute(sql)
        return
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute(sql)
    finally:
        cursor.close()


def run_sql_file(file_name):
    """Alembic 도입 전 database/migrations/ 의 SQL 파일을 실행한다 (기존 리비전 전용)."""
    run_sql((LEGACY_SQL_DIR / file_name).read_text(encoding='utf-8'))


def no_downgrade():
    raise NotImplementedError(
        '이 프로젝트는 되돌리기(downgrade)를 쓰지 않습니다. 되돌리는 내용을 새 리비전으로 추가하세요.'
    )
