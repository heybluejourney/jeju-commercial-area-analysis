"""FastAPI 앱 진입점.

실행 (backend 폴더에서): uvicorn app.main:app --reload
Swagger: http://localhost:8000/docs
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match, Mount

from app.common import ai_client
from app.core.config import ROOT_DIR, settings
from app.core.database import check_db, close_pool, open_pool
from app.schemas.common import HealthResult

# 주제별 라우터: 담당자는 자기 줄만 고친다. 주제 폴더 이름을 바꾸면 여기와 import 만 바꾼다.
from app.routers import sub1, sub2, sub3, sub4, sub5

TOPIC_ROUTERS = [
    sub1.router,
    sub2.router,
    sub3.router,
    sub4.router,
    sub5.router,
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    open_pool()
    yield
    close_pool()


app = FastAPI(
    title='제주 소비 인사이트 대시보드 API',
    description='제주 카드 소비 데이터를 주제별로 집계하고, AI 인사이트를 생성합니다.',
    version='0.1.0',
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=['GET', 'POST'],
    allow_headers=['*'],
)

for router in TOPIC_ROUTERS:
    app.include_router(router)


def _clean(value):
    if isinstance(value, str):
        return ai_client.clean_text(value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    """422 응답. 오류에 되돌려 주는 입력값에 짝이 맞지 않는 유니코드가 있으면 응답을 만들 때 500 이 나므로 먼저 바꾼다."""
    return JSONResponse(status_code=422, content={'detail': _clean(jsonable_encoder(exc.errors()))})


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    """404·422·502 등 HTTPException 응답. 안내(detail)에 깨진 유니코드가 남아 있으면 '?' 로 바꾼다(안전망, 00_공통설계서.md 4.6).

    응답 형태({"detail": ...})와 헤더(405 의 Allow 등)는 FastAPI 기본 처리와 같다.
    """
    exc.detail = _clean(exc.detail)
    return await http_exception_handler(request, exc)


@app.get('/api/health', response_model=HealthResult, tags=['공통'], summary='서버 상태 확인',
         description='백엔드, DB, AI 서버 연결 상태를 확인합니다. DB·AI 서버가 실패해도 200 으로 응답합니다.')
async def health():
    # 화면은 3초까지만 기다리므로 DB(최대 1초)와 AI 서버(최대 2초)를 동시에 확인한다.
    # check_db 는 동기 함수라 스레드에서 돌려, DB 를 기다리는 동안 다른 요청이 멈추지 않게 한다.
    database, ai_server = await asyncio.gather(run_in_threadpool(check_db), ai_client.health())
    return HealthResult(status='ok', database=database, ai_server=ai_server)


# 프론트엔드(정적 파일)를 같은 서버에서 서빙한다. 화면과 API 가 같은 출처라 CORS 설정이 필요 없다.
# API 라우트가 모두 등록된 뒤 맨 끝에 마운트해야 /api/... 요청을 가리지 않는다.
# 접속: http://localhost:8000/ (메인), http://localhost:8000/pages/sub3.html (주제별)
def _api_fallback(scope):
    """API 라우트가 받지 못한 /api/... 요청: 같은 경로에 다른 방식의 API 가 있으면 405(Allow 헤더 포함), 없으면 404."""
    # include_router 로 붙인 라우트는 FastAPI 가 감싸 두므로(methods 속성이 없다) 방식마다 매칭을 물어 허용 방식을 찾는다.
    routes = [route for route in app.router.routes if not isinstance(route, Mount)]
    allowed = [
        method for method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
        if any(route.matches({'type': 'http', 'path': scope['path'], 'root_path': '', 'method': method})[0] == Match.FULL for route in routes)
    ]
    if allowed:
        return JSONResponse(status_code=405, content={'detail': 'Method Not Allowed'}, headers={'Allow': ', '.join(allowed)})
    return JSONResponse(status_code=404, content={'detail': 'Not Found'})


class FrontendFiles(StaticFiles):
    """화면 파일(HTML·CSS·JS)을 브라우저가 옛 것으로 오래 쓰지 않게 한다.

    Cache-Control 이 없으면 브라우저가 수정 시각으로 보관 기간을 짐작해 옛 JS 를 그대로 쓸 수 있다.
    no-cache 는 "쓰기 전에 서버에 바뀌었는지 물어보라"는 뜻이라 바뀌지 않았으면 304 로 가볍게 끝난다.
    """

    async def get_response(self, path, scope):
        # /api/... 는 화면 파일이 아니다. 경로는 있는데 방식이 틀린 요청(예: POST 전용 API 에 GET)은 404 대신 405 로 알린다.
        if scope['path'].startswith('/api/'):
            return _api_fallback(scope)
        response = await super().get_response(path, scope)
        response.headers['Cache-Control'] = 'no-cache'
        return response


app.mount('/', FrontendFiles(directory=ROOT_DIR / 'frontend', html=True), name='frontend')
