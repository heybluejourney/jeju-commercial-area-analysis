"""PostgreSQL 연결: 요청별 ORM 세션(기본)과 psycopg 커넥션.

- ORM(SQLAlchemy): 라우터에서 `session = Depends(get_session)` 으로 받아 repository 함수에 넘긴다.
  모델은 `app/models/` 에 있다. 테이블은 마이그레이션이 만들고, 모델은 매핑만 한다.
- psycopg 직접 SQL: `conn = Depends(get_conn)`. 조회 결과는 dict 로 받는다(기존 코드용).
- 둘 다 같은 DATABASE_URL 을 쓰며, 앱 시작·종료 때 open_pool()/close_pool() 이 함께 열고 닫는다.
- DATABASE_URL 이 비어 있어도 서버는 뜨고, DB 를 쓰는 API 만 503 을 돌려준다.
"""

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

pool: ConnectionPool | None = None
engine: Engine | None = None
SessionLocal: sessionmaker[Session] | None = None


def _psycopg_url():
    """psycopg 가 읽는 형식(postgresql://). .env 의 SQLAlchemy 표기(postgresql+psycopg://)에서 드라이버를 뺀다."""
    return settings.database_url.replace('postgresql+psycopg://', 'postgresql://', 1)


def _sqlalchemy_url():
    """SQLAlchemy 가 psycopg 3 을 쓰도록 postgresql+psycopg:// 형식으로 맞춘다."""
    url = settings.database_url
    if url.startswith('postgresql://'):
        url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
    return url


def open_pool():
    global pool, engine, SessionLocal
    if not settings.database_url or pool is not None:
        return
    # 엔진은 연결을 처음 쓸 때 맺으므로 DB 가 꺼져 있어도 여기서 실패하지 않는다.
    engine = create_engine(_sqlalchemy_url(), pool_size=5, max_overflow=5, pool_pre_ping=True, pool_timeout=5)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    pool = ConnectionPool(
        _psycopg_url(),
        min_size=1,
        max_size=10,
        kwargs={'row_factory': dict_row},
        open=False,
    )
    # wait=False: DB 가 꺼져 있어도 서버 시작을 막지 않는다.
    pool.open(wait=False)


def close_pool():
    global pool, engine, SessionLocal
    if pool is not None:
        pool.close(timeout=1)
        pool = None
    if engine is not None:
        engine.dispose()
        engine = None
        SessionLocal = None


def get_session():
    """FastAPI 의존성: 요청 하나에 ORM 세션 하나를 빌려주고, 정상 종료면 커밋·예외면 롤백한 뒤 닫는다."""
    if SessionLocal is None:
        raise HTTPException(status_code=503, detail='DATABASE_URL 이 설정되지 않았습니다. 프로젝트 루트의 .env 를 확인하세요.')
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except OperationalError as exc:
        session.rollback()
        raise HTTPException(status_code=503, detail='DB 에 연결할 수 없습니다. PostgreSQL 실행 여부와 DATABASE_URL 을 확인하세요.') from exc
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


async def read_then_release(session: Session | None, fn, *args, **kwargs):
    """DB 집계 fn(session, ...)을 스레드에서 돌리고, 세션의 DB 연결을 풀에 돌려준 뒤 결과를 준다.

    인사이트·질문하기처럼 집계 뒤 AI 를 10초 안팎 기다리는 async 함수에서 쓴다(2026-12-23 코드 피드백 ③).
    - async 함수 안에서 동기 DB 조회를 바로 부르면 그동안 서버 전체(다른 요청)가 멈추므로 스레드에서 돌린다.
    - 세션을 닫지 않으면 AI 를 기다리는 동안 연결을 잡고 있어, 동시에 여럿이 부르면 풀(5+5개)이 바닥나 다른 조회가 503 이 된다.
    닫은 세션은 다시 쓰면 새 연결을 받으므로 get_session 의 마무리(commit·close)는 그대로 동작한다.
    """
    try:
        return await run_in_threadpool(fn, session, *args, **kwargs)
    finally:
        if session is not None:   # 테스트는 가짜 세션(None)을 넘기기도 한다
            await run_in_threadpool(session.close)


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
    """헬스 체크용: 'ok' / 'not_configured' / 'error' 중 하나를 돌려준다.

    화면은 /api/health 를 3초까지만 기다리므로(화면 조회 3초 규칙) DB 커넥션은 1초까지만 기다린다.
    AI 서버 확인(2초)과 동시에 돌리므로(main.py) DB 가 꺼져도 AI 상태를 3초 안에 돌려준다.
    """
    if pool is None or engine is None:
        return 'not_configured'
    try:
        with pool.connection(timeout=1) as conn:
            conn.execute('SELECT 1')
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
        return 'ok'
    except Exception:
        return 'error'
