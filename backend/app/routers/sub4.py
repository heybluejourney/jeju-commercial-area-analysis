"""sub4 시간대·연령대별 소비 패턴 API.

흐름: 이 파일(요청·응답) → services/sub4.py(계산) → repositories/sub4.py(SQL) → models/sub4.py
라우터는 요청 값을 검사하고 service 를 부르기만 한다. 계산은 하지 않는다.
조회 조건(year, visitorType)은 summary·insight 의 쿼리 파라미터이자 chat 요청 본문의 필드다(Sub4Condition).
차트(summary)와 인사이트(insight)는 따로 부른다: 인사이트가 느리거나 실패해도 차트는 표시해야 하기 때문이다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.common import ai_client
from app.core.database import get_session
from app.schemas.common import ChatResult, InsightResult
from app.schemas.sub4 import Sub4ChatRequest, Sub4Condition, Sub4Summary
from app.services import sub4 as service

router = APIRouter(prefix='/api/sub4', tags=['sub4 시간대·연령대별 소비 패턴'])

ERRORS_COMMON = {
    404: {'description': '해당 연도 데이터가 없거나 없는 방문객 유형'},
    422: {'description': '요청 형식 오류(연도는 4자리 숫자, chat 은 마지막 메시지가 사용자 질문이어야 함)'},
    503: {'description': 'DB 연결 실패'},
}
ERRORS_AI = {**ERRORS_COMMON, 502: {'description': 'AI 서버 호출 실패(원인은 detail 에 한국어로 담김)'}}


def _not_found(exc: Exception) -> HTTPException:
    # 안내에 사용자가 보낸 값(방문객 유형)이 들어가므로, 짝이 맞지 않는 유니코드는 '?' 로 바꿔 응답을 만들 때 500 이 나지 않게 한다.
    return HTTPException(status_code=404, detail=ai_client.clean_text(str(exc)))


@router.get(
    '/summary',
    response_model=Sub4Summary,
    summary='시간대·연령대 소비 요약 조회',
    description=(
        '제주 카드 이용금액(백만원)을 시간대별, 이용자 구분 × 연령대별, 이용자 구분 × 시간대별, 연령대 × 시간대별, 월별(공휴일 수 포함)로 집계하고 '
        '핵심 지표(KPI)를 함께 돌려줍니다. 비율(ratio)은 선택한 기간 전체 이용금액(법인 제외) 대비 0~100(%)입니다.\n\n'
        '- year 를 비우면 전체 기간(2017-01~최근 월)입니다.\n'
        '- visitorType(방문객 유형, sub5 와 같은 이름)으로 도민·내국인 관광객·외국인 관광객 중 하나를 고르면 '
        '모든 값이 그 구분 기준이 되고 ratio 의 분모도 그 구분 합계입니다. 전체에서 차지하는 비중은 kpi.visitorShare 입니다. '
        '외국인 관광객은 연령 정보가 없어 ageTime 이 비고 kpi.topAge 가 null 입니다.\n'
        '- 이용자 구분은 도민(제주도민)·내국인 관광객(내국인)·외국인 관광객(일본·중국·동남아·기타외국) 3개입니다.\n'
        '- 법인 카드 사용분은 시간대·연령대·월별 추이·KPI 모든 값에서 제외합니다.\n'
        '- userTime 은 이용자 구분 × 시간대이며, ratio 는 그 구분 합계 대비 비율입니다(구분마다 합 100%).\n'
        "- ageTime 은 연령대 × 시간대이며, ratio 는 그 연령대 합계 대비 비율입니다(연령대마다 합 100%, '알수없음' 제외).\n"
        '- 원본에 없는 (이용자 구분 × 연령대) 조합은 행을 빼고 보냅니다 '
        "(외국인 관광객은 연령 정보가 없어 '알수없음' 한 행뿐입니다).\n"
        '- 해당 연도 데이터가 없으면 404 를 돌려줍니다.'
    ),
    responses=ERRORS_COMMON,
)
def get_summary(cond: Annotated[Sub4Condition, Query()], session: Session = Depends(get_session)) -> Sub4Summary:
    try:
        return service.get_summary(session, cond.year or None, cond.visitor_type)
    except service.NoDataError as exc:
        raise _not_found(exc) from exc


@router.get(
    '/insight',
    response_model=InsightResult,
    summary='AI 인사이트 생성',
    description=(
        'summary 와 같은 조건(year, visitorType)으로 집계한 값만 AI 서버에 보내 '
        '요약(summary)·위험 요인(risks)·실행 제안(actions)을 만듭니다.\n\n'
        '- 같은 조건(같은 집계값)의 결과는 서버 메모리에 30분 보관해 AI 를 다시 부르지 않고 돌려줍니다. refresh=true 면 새로 만듭니다. DB 에는 저장하지 않습니다.\n'
        '- AI 서버 한도(프롬프트 4000자)에 맞춰 집계값을 한 줄 문자열로 줄여 보냅니다.\n'
        '- AI 응답이 JSON 이 아니면(목업 응답 등) 받은 원문을 summary 에 넣고 parsed=false 로 돌려줍니다.\n'
        '- AI 서버 연결 실패·시간 초과·토큰 오류(401)·사용 범위 오류(400) 등은 502 이며, 원인은 detail 에 한국어로 담습니다.\n'
        '- 해당 연도 데이터가 없거나 없는 방문객 유형이면 404 입니다.'
    ),
    responses=ERRORS_AI,
)
async def get_insight(
    cond: Annotated[Sub4Condition, Query()],
    refresh: Annotated[bool, Query(description='true 면 서버에 보관한 결과를 쓰지 않고 새로 만듭니다(같은 조건으로 「다시 만들기」). 기본은 false')] = False,
    session: Session = Depends(get_session),
) -> InsightResult:
    try:
        return await service.get_insight(session, cond.year or None, cond.visitor_type, refresh)
    except service.NoDataError as exc:
        raise _not_found(exc) from exc


@router.post(
    '/chat',
    response_model=ChatResult,
    summary='AI에게 질문하기',
    description=(
        '같은 조건(year, visitorType)의 집계값과 지금까지의 대화를 AI 서버에 보내 답변을 받습니다.\n\n'
        '- AI 서버는 대화를 기억하지 못하므로 매번 대화 전체(messages)를 보냅니다. 마지막은 사용자 질문이어야 합니다(아니면 422).\n'
        '- 프롬프트가 AI 서버 한도(4000자)를 넘으면 오래된 대화부터 덜어내고, 마지막 질문은 항상 남깁니다.\n'
        '- 대화는 저장하지 않습니다.\n'
        '- AI 서버 호출에 실패하면 502, 해당 연도 데이터가 없거나 없는 방문객 유형이면 404 입니다.'
    ),
    responses=ERRORS_AI,
)
async def post_chat(body: Sub4ChatRequest, session: Session = Depends(get_session)) -> ChatResult:
    try:
        answer = await service.get_chat(session, body.year or None, body.visitor_type, body.messages)
    except service.NoDataError as exc:
        raise _not_found(exc) from exc
    return ChatResult(answer=answer)
