"""PostgreSQL 연결 풀과 요청별 커넥션.

- ORM 없이 psycopg 로 SQL 을 직접 실행한다. 조회 결과는 dict 로 받는다.
- 라우터에서는 `conn = Depends(get_conn)` 으로 받아 repository 함수에 넘긴다.
- DATABASE_URL 이 비어 있어도 서버는 뜨고, DB 를 쓰는 API 만 503 을 돌려준다.
"""

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app.core.config import settings

pool: ConnectionPool | None = None


def open_pool():
    global pool
    if not settings.database_url or pool is not None:
        return
    pool = ConnectionPool(
        settings.database_url,
        min_size=1,
        max_size=10,
        kwargs={'row_factory': dict_row},
        open=False,
    )
    # wait=False: DB 가 꺼져 있어도 서버 시작을 막지 않는다.
    pool.open(wait=False)


def close_pool():
    global pool
    if pool is not None:
        pool.close(timeout=1)
        pool = None


def get_conn():
    """FastAPI 의존성: 요청 하나에 커넥션 하나를 빌려주고 끝나면 반납한다."""
    if pool is None:
        raise HTTPException(status_code=503, detail='DATABASE_URL 이 설정되지 않았습니다. 프로젝트 루트의 .env 를 확인하세요.')
    try:
        conn = pool.getconn(timeout=5)
    except PoolTimeout as exc:
        raise HTTPException(status_code=503, detail='DB 에 연결할 수 없습니다. PostgreSQL 실행 여부와 DATABASE_URL 을 확인하세요.') from exc
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def check_db():
    """헬스 체크용: 'ok' / 'not_configured' / 'error' 중 하나를 돌려준다."""
    if pool is None:
        return 'not_configured'
    try:
        with pool.connection(timeout=3) as conn:
            conn.execute('SELECT 1')
        return 'ok'
    except Exception:
        return 'error'
