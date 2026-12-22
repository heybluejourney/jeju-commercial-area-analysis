"""FastAPI 앱 진입점.

실행 (backend 폴더에서): uvicorn app.main:app --reload
Swagger: http://localhost:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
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


@app.get('/api/health', response_model=HealthResult, tags=['공통'], summary='서버 상태 확인',
         description='백엔드, DB, AI 서버 연결 상태를 확인합니다. DB·AI 서버가 실패해도 200 으로 응답합니다.')
async def health():
    return HealthResult(status='ok', database=check_db(), ai_server=await ai_client.health())


# 프론트엔드(정적 파일)를 같은 서버에서 서빙한다. 화면과 API 가 같은 출처라 CORS 설정이 필요 없다.
# API 라우트가 모두 등록된 뒤 맨 끝에 마운트해야 /api/... 요청을 가리지 않는다.
# 접속: http://localhost:8000/ (메인), http://localhost:8000/pages/sub3.html (주제별)
class FrontendFiles(StaticFiles):
    """화면 파일(HTML·CSS·JS)을 브라우저가 옛 것으로 오래 쓰지 않게 한다.

    Cache-Control 이 없으면 브라우저가 수정 시각으로 보관 기간을 짐작해 옛 JS 를 그대로 쓸 수 있다.
    no-cache 는 "쓰기 전에 서버에 바뀌었는지 물어보라"는 뜻이라 바뀌지 않았으면 304 로 가볍게 끝난다.
    """

    async def __call__(self, scope, receive, send):
        # 화면 마운트('/')가 모든 주소를 받으므로, 있는 API 주소에 다른 방식(예: chat 에 GET)으로 오면 404 대신 405 를 돌려준다
        if scope['type'] == 'http' and scope['path'].startswith('/api/'):
            routes = [route for route in app.router.routes if not isinstance(route, Mount)]
            allowed = [method for method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
                       if any(route.matches({**scope, 'root_path': '', 'method': method})[0] == Match.FULL for route in routes)]
            if allowed:
                response = JSONResponse(status_code=405, content={'detail': 'Method Not Allowed'}, headers={'Allow': ', '.join(allowed)})
                await response(scope, receive, send)
                return
        await super().__call__(scope, receive, send)

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers['Cache-Control'] = 'no-cache'
        return response


app.mount('/', FrontendFiles(directory=ROOT_DIR / 'frontend', html=True), name='frontend')
