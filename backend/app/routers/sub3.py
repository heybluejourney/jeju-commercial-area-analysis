"""sub3 점포·경쟁 강도 API.

흐름: router(요청·응답) → services/sub3.py(calc_summary, 인사이트) → repositories/sub3.py(ORM 쿼리)
조회 조건(segment, region, industry, dong)은 summary·insight 의 쿼리 파라미터이자 chat 요청 본문의 필드다.
차트(summary)와 인사이트(insight)는 따로 부른다: 인사이트가 느리거나 실패해도 차트는 표시해야 하기 때문이다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.common import ChatResult, InsightResult
from app.schemas.sub3 import OptionsResult, Sub3ChatRequest, Sub3Condition, SummaryResult
from app.services import sub3 as service

router = APIRouter(prefix='/api/sub3', tags=['sub3 점포·경쟁 강도'])

ERRORS_COMMON = {404: {'description': '없는 시·군·업종·읍면동이거나, 선택한 분석 구분에 속하지 않는 업종'}}
ERRORS_AI = {**ERRORS_COMMON, 502: {'description': 'AI 서버 호출 실패(원인은 detail 에 한국어로 담김)'}}


@router.get('/options', response_model=OptionsResult, summary='조회 조건 선택 목록',
            description='분석 구분, 구분별 업종 묶음, 시·군, 읍면동 목록과 데이터 기준월을 돌려줍니다. '
                        '화면의 선택 상자를 채우는 데 씁니다.')
def get_options(session: Session = Depends(get_session)):
    return service.get_options(session)


@router.get('/summary', response_model=SummaryResult, responses=ERRORS_COMMON, summary='점포 수·경쟁 강도 요약',
            description='조건에 맞는 KPI, 업종별 점포 수, 읍면동별 점포 수 상위 10, 업종 지역별 비중(히트맵), '
                        '경쟁 쏠림 지수(입지계수) 상위를 한 번에 돌려줍니다. '
                        '비중과 쏠림 지수는 선택한 분석 구분 안에서 계산하며, 점포가 너무 적은 칸은 쏠림 지수에서 뺍니다(적용한 기준은 minStores).')
def get_summary(cond: Annotated[Sub3Condition, Query()], session: Session = Depends(get_session)):
    return service.calc_summary(session, cond)


@router.get('/insight', response_model=InsightResult, responses=ERRORS_AI, summary='AI 인사이트 생성',
            description='같은 조건으로 집계한 값을 AI 서버에 보내 summary·risks·actions 를 만듭니다. '
                        '같은 조건(같은 집계값)의 결과는 서버 메모리에 30분 보관해 AI 를 다시 부르지 않고 돌려주며, '
                        'refresh=true 면 새로 만듭니다. DB 에는 저장하지 않습니다. 새로 만들면 응답이 느리거나 문구가 달라질 수 있습니다.')
async def get_insight(cond: Annotated[Sub3Condition, Query()],
                      refresh: Annotated[bool, Query(description='true 면 서버에 보관한 결과를 쓰지 않고 새로 만듭니다(화면의 「다시 만들기」). 기본은 false')] = False,
                      session: Session = Depends(get_session)):
    return await service.get_insight(session, cond, refresh)


@router.post('/chat', response_model=ChatResult, responses=ERRORS_AI, summary='AI에게 질문하기',
             description='조회 조건의 집계값과 지금까지의 대화 전체를 AI 서버에 보내 답변을 받습니다. '
                         'AI 서버는 대화를 기억하지 못하므로 매번 대화 전체를 보내야 하며, 마지막 메시지는 새 질문(user)이어야 합니다.')
async def post_chat(request: Sub3ChatRequest, session: Session = Depends(get_session)):
    return ChatResult(answer=await service.get_chat(session, request))
