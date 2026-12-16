"""sub5 제주 물가지수 동향 API.

흐름: router(요청·응답) → services/sub5.py(calc_summary, 인사이트) → repositories/sub5.py(SQL)
카드 소비 증감을 물가지수로 나눠 명목 증감을 물가 효과와 실질 증감으로 보여 준다(주력 자료: sub1 BC카드).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.common import ChatResult
from app.schemas.sub5 import OptionsResult, Sub5ChatRequest, Sub5InsightResult, Sub5Condition, SummaryResult, SurveyResult
from app.services import sub5 as service

router = APIRouter(prefix='/api/sub5', tags=['sub5 제주 물가지수 동향'])


@router.get('/options', response_model=OptionsResult, summary='조회 조건 선택지',
            description='선택할 수 있는 연도, 방문객 유형, 업종, 시·군, 읍면동 목록과 기본 연도를 돌려줍니다.')
def get_options(session: Session = Depends(get_session)):
    return service.get_options(session)


@router.get('/summary', response_model=SummaryResult, summary='명목·물가·실질 증감 요약',
            description='조건에 맞는 카드 소비의 연도별 명목·물가·실질 증감률과 핵심 지표, 방문객 유형·업종·읍면동별 비교를 한 번에 돌려줍니다. '
                        '이상치(outlier) 행은 제외한 값입니다. 없는 조건값은 404 입니다.')
def get_summary(cond: Annotated[Sub5Condition, Query()], session: Session = Depends(get_session)):
    return service.calc_summary(session, cond)


@router.get('/survey', response_model=SurveyResult, summary='소비자동향과 도민 소비 비교',
            description='월별 소비자심리지수·소비지출전망과 도민 카드 소비 전년 동월 대비 증감률, 상관 참고값을 돌려줍니다. '
                        '값이 없는 달은 null 입니다. 상관은 인과가 아닙니다.')
def get_survey(session: Session = Depends(get_session)):
    return service.get_survey(session)


@router.get('/insight', response_model=Sub5InsightResult, summary='AI 인사이트 생성',
            description='summary 와 같은 조건으로 집계한 뒤 AI 가 요약·위험 요인·실행 제안을 만듭니다. '
                        '요청마다 새로 생성합니다. AI 서버 호출에 실패하면 502 대신 집계값으로 규칙에 따라 만든 요약을 돌려주고 fallback 이 true 입니다.')
async def get_insight(cond: Annotated[Sub5Condition, Query()], session: Session = Depends(get_session)):
    return await service.get_insight(session, cond)


@router.post('/chat', response_model=ChatResult, summary='AI에게 질문하기',
             description='같은 조건의 집계값과 지금까지의 대화를 AI 에게 보내 답변을 받습니다. 대화는 저장하지 않고 매번 전체를 보냅니다.')
async def post_chat(body: Sub5ChatRequest, session: Session = Depends(get_session)):
    answer = await service.get_chat(session, body, body.messages)
    return ChatResult(answer=answer)
