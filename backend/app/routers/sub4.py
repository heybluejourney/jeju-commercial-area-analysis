"""sub4 시간대·연령대별 소비 패턴 API (담당자가 채운다).

흐름: router(요청·응답) → services/sub4.py(calc_summary, 인사이트) → repositories/sub4.py(SQL)

예시:
    from fastapi import Depends
    from app.core.database import get_conn
    from app.schemas.common import InsightResult
    from app.services import sub4 as service

    @router.get('/summary', summary='요약 조회', description='기간별 집계 데이터를 조회합니다.')
    def get_summary(ym_from: str, ym_to: str, conn=Depends(get_conn)):
        return service.get_summary(conn, ym_from, ym_to)

    @router.get('/insight', response_model=InsightResult, summary='AI 인사이트 생성')
    async def get_insight(ym_from: str, ym_to: str, conn=Depends(get_conn)):
        return await service.get_insight(conn, ym_from, ym_to)
"""

from fastapi import APIRouter

router = APIRouter(prefix='/api/sub4', tags=['sub4 시간대·연령대별 소비 패턴'])
