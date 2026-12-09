"""sub1 지역별 방문객 유형 소비 동향 API (담당자가 채운다).

흐름: router(요청·응답) → services/sub1.py(calc_summary, 인사이트) → repositories/sub1.py(SQL)

예시:
    from fastapi import Depends
    from app.core.database import get_conn
    from app.schemas.common import InsightResult
    from app.services import sub1 as service

    @router.get('/summary', summary='요약 조회', description='기간별 집계 데이터를 조회합니다.')
    def get_summary(ym_from: str, ym_to: str, conn=Depends(get_conn)):
        return service.get_summary(conn, ym_from, ym_to)

    @router.get('/insight', response_model=InsightResult, summary='AI 인사이트 생성')
    async def get_insight(ym_from: str, ym_to: str, conn=Depends(get_conn)):
        return await service.get_insight(conn, ym_from, ym_to)
"""

from fastapi import APIRouter

router = APIRouter(prefix='/api/sub1', tags=['sub1 지역별 방문객 유형 소비 동향'])
