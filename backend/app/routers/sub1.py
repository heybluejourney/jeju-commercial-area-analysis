"""sub1 지역별 방문객 유형 소비 동향 API.

흐름: router(요청·응답) → services/sub1.py(calc_summary, 인사이트) → repositories/sub1.py(GROUP BY 조회)
계약: docs/01_서비스기획_아키텍처설계서/sub1.md 5.7. 금액은 원, 인원은 명, 값이 없으면 null.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.common import ChatResult, InsightResult
from app.schemas.sub1 import OptionsResult, Sub1ChatRequest, Sub1Condition, SummaryResult
from app.services import sub1 as service

router = APIRouter(prefix='/api/sub1', tags=['sub1 지역별 방문객 유형 소비 동향'])


@router.get('/options', response_model=OptionsResult, summary='조회 조건 선택지와 기준 정보',
            description='월·연도 목록, 방문객 유형, 업종, 권역, 읍면동 43개, 데이터 기준월, 이상치 셀 수, '
                        '코로나 기간과 표본 기준(30건·10건)을 돌려줍니다. 화면은 처음 한 번 호출합니다.')
def get_options(session: Session = Depends(get_session)):
    return service.get_options(session)


@router.get('/summary', response_model=SummaryResult, summary='지역·연도·업종 조건의 화면 데이터',
            description='핵심 지표, 방문객 유형별 월별 추이, 업종 구성, 하위 지역 비교, 방문 대비 소비 지수, '
                        '읍면동 표, 월별 방문객을 한 번에 돌려줍니다. 금액은 원, 증감률은 %, 자료가 없으면 null 입니다. '
                        '읍면동을 고르면 권역·시는 그 읍면동에 맞춰 정리됩니다. 없는 지역·업종·연도는 404 입니다.')
def get_summary(cond: Annotated[Sub1Condition, Query()], session: Session = Depends(get_session)):
    return service.calc_summary(session, cond)


@router.get('/insight', response_model=InsightResult, summary='AI 인사이트 생성',
            description='summary 와 같은 조건으로 집계한 값(억 원 단위로 줄인 값)을 AI 에게 보내 요약·위험 요인·실행 제안을 받습니다. '
                        '요청마다 새로 생성하고 저장하지 않습니다. AI 서버 호출에 실패하면 502 입니다.')
async def get_insight(cond: Annotated[Sub1Condition, Query()], session: Session = Depends(get_session)):
    return await service.get_insight(session, cond)


@router.post('/chat', response_model=ChatResult, summary='AI에게 질문하기',
             description='같은 조건의 집계값과 지금까지의 대화 전체를 AI 에게 보내 답변을 받습니다. 대화는 저장하지 않습니다.')
async def post_chat(body: Sub1ChatRequest, session: Session = Depends(get_session)):
    answer = await service.get_chat(session, body, body.messages)
    return ChatResult(answer=answer)
