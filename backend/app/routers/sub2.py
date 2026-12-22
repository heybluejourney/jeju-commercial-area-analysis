"""sub2 도민 외식·유입 패턴 API (1단계 단독판).

흐름: router(요청·응답) → services/sub2.py(calc_summary, 인사이트) → repositories/sub2.py(ORM 쿼리)
조회 조건(ymFrom, ymTo, sigungu, dong)은 summary·insight 의 쿼리 파라미터이자 chat 요청 본문의 필드다.
차트(summary)와 인사이트(insight)는 따로 부른다: 인사이트가 느리거나 실패해도 차트는 표시해야 하기 때문이다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.common import ChatResult, InsightResult
from app.schemas.sub2 import OptionsResult, Sub2ChatRequest, Sub2Condition, SummaryResult
from app.services import sub2 as service

router = APIRouter(prefix='/api/sub2', tags=['sub2 도민 외식·유입 패턴'])

ERRORS_COMMON = {
    404: {'description': '없는 시·읍면동이거나, 고른 읍면동이 고른 시에 속하지 않음'},
    422: {'description': '형식이 틀린 조건, 데이터 범위 밖 기간, 시작 월이 끝 월보다 늦음'},
}
ERRORS_AI = {**ERRORS_COMMON, 502: {'description': 'AI 서버 호출 실패(원인은 detail 에 한국어로 담김)'}}


@router.get('/options', response_model=OptionsResult, summary='조회 조건 선택 목록',
            description='고를 수 있는 월, 시, 읍면동을 돌려줍니다. '
                        '분석에서 뺀 메뉴(삼겹살 환산 전)와 읍면동(추자면·우도면)은 사유와 함께 따로 돌려주므로, '
                        '화면에 그 사유를 그대로 표시합니다.')
def get_options(session: Session = Depends(get_session)):
    return service.get_options(session)


@router.get('/summary', response_model=SummaryResult, responses=ERRORS_COMMON, summary='유입 패턴·도민 외식·외식물가 요약',
            description='조건에 맞는 KPI 4개, 유입 패턴(읍면동별 관광객 비중·월 추이·계절 변동폭), '
                        '도민 외식 세부업종 구성과 증감, 외식물가(메뉴별 제주 가격 변화, 제주 vs 다른 시도)를 한 번에 돌려줍니다. '
                        '시·읍면동 조건은 유입 패턴(내비 도착)에만 적용되고, 외식 소비·외식물가는 제주 전체 값입니다. '
                        '기간을 비우면 데이터 전체 기간(2026-01 ~ 2026-10)을 씁니다. '
                        '비중·증감률은 0~1 비율입니다.')
def get_summary(cond: Annotated[Sub2Condition, Query()], session: Session = Depends(get_session)):
    return service.calc_summary(session, cond)


@router.get('/insight', response_model=InsightResult, responses=ERRORS_AI, summary='AI 인사이트 생성',
            description='같은 조건으로 집계한 값(원본 행 없이 합계·상위·하위)과 데이터 한계를 AI 서버에 보내 '
                        'summary·risks·actions 를 만듭니다. 화면이 열리거나 조건이 바뀌면 자동으로 부릅니다. '
                        '같은 조건·같은 집계값(같은 프롬프트)의 결과는 서버 메모리에 30분 보관해 AI 를 다시 부르지 않고, '
                        'refresh=true 면 새로 만듭니다. DB 에는 저장하지 않습니다.')
async def get_insight(cond: Annotated[Sub2Condition, Query()], refresh: Annotated[bool, Query(description='true 면 서버에 보관한 결과를 쓰지 않고 새로 만듭니다(화면의 「다시 만들기」). 기본은 false')] = False,
                      session: Session = Depends(get_session)):
    return await service.get_insight(session, cond, refresh)


@router.post('/chat', response_model=ChatResult, responses=ERRORS_AI, summary='AI에게 질문하기',
             description='조회 조건의 집계값과 지금까지의 대화 전체를 AI 서버에 보내 답변을 받습니다. '
                         'AI 서버는 대화를 기억하지 못하므로 매번 대화 전체를 보내야 하며, 마지막 메시지는 새 질문(user)이어야 합니다.')
async def post_chat(request: Sub2ChatRequest, session: Session = Depends(get_session)):
    return ChatResult(answer=await service.get_chat(session, request))
