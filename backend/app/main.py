"""FastAPI 앱 진입점.

실행 (backend 폴더에서): uvicorn app.main:app --reload
Swagger: http://localhost:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.common import ai_client
from app.core.config import settings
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


@app.get('/api/health', response_model=HealthResult, tags=['공통'], summary='서버 상태 확인',
         description='백엔드, DB, AI 서버 연결 상태를 확인합니다. DB·AI 서버가 실패해도 200 으로 응답합니다.')
async def health():
    return HealthResult(status='ok', database=check_db(), ai_server=await ai_client.health())
