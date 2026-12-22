"""sub1 지역별 방문객 유형 소비 동향 API.

흐름: router(요청·응답) → services/sub1.py(calc_summary, 인사이트) → repositories/sub1.py(GROUP BY 조회)
계약: docs/01_서비스기획_아키텍처설계서/sub1.md 5.7. 금액은 원, 인원은 명, 값이 없으면 null.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.common import ChatResult, InsightResult
from app.schemas.sub1 import OptionsResult, OverviewResult, Sub1ChatRequest, Sub1Condition, Sub1OverviewCondition, SummaryResult
from app.services import sub1 as service

router = APIRouter(prefix='/api/sub1', tags=['sub1 지역별 방문객 유형 소비 동향'])


@router.get('/options', response_model=OptionsResult, summary='조회 조건 선택지와 기준 정보',
            description='월·연도 목록, 방문객 유형, 업종, 권역 6개, 읍면동 43개, 지도 구역 8개(해안·중산간·부속 섬), '
                        '데이터 기준월·원본 내려받은 날, 이상치 셀 수, 코로나 기간과 표본 기준(30건·10건)을 돌려줍니다. '
                        '화면은 처음 한 번 호출합니다.')
def get_options(session: Session = Depends(get_session)):
    return service.get_options(session)


@router.get('/summary', response_model=SummaryResult, summary='지역·연도·업종 조건의 화면 데이터',
            description='핵심 지표, 방문객 유형별 월별 추이, 업종 구성, 하위 지역 비교, 방문 대비 소비 지수, '
                        '읍면동 표, 제주 구역 지도(지역 조건과 상관없이 제주 전체), 월별 방문객을 한 번에 돌려줍니다. '
                        '금액은 원, 증감률은 %, 자료가 없으면 null 입니다. 조건을 모두 비우면 가장 최근 연도·제주 전체·모든 업종입니다. '
                        '읍면동을 고르면 권역·시는 그 읍면동에 맞춰 정리됩니다(지정한 시·권역과 달라도 읍면동이 우선). '
                        '값의 앞뒤 공백은 무시합니다. 없는 지역·업종·연도는 404, 연도 형식(YYYY)이 틀리면 422 입니다.')
def get_summary(cond: Annotated[Sub1Condition, Query()], session: Session = Depends(get_session)):
    return service.calc_summary(session, cond)


@router.get('/overview', response_model=OverviewResult, summary='기간별(분석 기간 전체 또는 한 해) 화면 데이터',
            description='year 를 비우면 분석 기간 전체(예: 2020.01~2026.09)를 돌려줍니다. 연도별 방문객 유형 소비금액, '
                        '12개월이 모두 있는 해들의 묶음(full, 예: 2020~2025년)과 12개월이 안 되는 마지막 해(partial, 예: 2026년 1~9월, '
                        '전년 같은 달 대비 증감률 포함)의 업종 구성·유형별 상위 읍면동 5곳, 분석 기간 전체 합계의 제주 지도를 담습니다. '
                        'year(YYYY)를 주면 그 해만: selected(그 해 합계·전년 같은 달 대비·업종 구성·상위 읍면동), monthly(월별 금액), 그 해 지도를 담고 full·partial 은 null 입니다. '
                        '지역·업종 조건은 summary 와 같은 규칙(읍면동 우선, 공백 무시, 없는 값은 404)이고, 자료가 없는 연도도 404 입니다.')
def get_overview(cond: Annotated[Sub1OverviewCondition, Query()], session: Session = Depends(get_session)):
    return service.calc_overview(session, cond)


@router.get('/insight', response_model=InsightResult, summary='AI 인사이트 생성',
            description='분석 기간 전체(overview)와 고른 연도 상세(summary)의 집계값(억 원 단위로 줄인 값)을 AI 에게 보내 요약·위험 요인·실행 제안을 받습니다. '
                        '화면이 열리거나 조건이 바뀌면 자동으로 부릅니다. 같은 조건·같은 집계값(같은 프롬프트)의 결과는 서버 메모리에 30분 보관해 AI 를 다시 부르지 않고, '
                        'refresh=true 면 새로 만듭니다. DB 에는 저장하지 않습니다. AI 가 JSON 형식으로 답하지 않으면 원문을 summary 에 넣고 parsed=false 입니다. '
                        '없는 조건은 AI 를 부르기 전에 404, AI 서버 호출 실패(토큰 없음·401·연결 실패·시간 초과)는 502 입니다.')
async def get_insight(cond: Annotated[Sub1Condition, Query()], refresh: Annotated[bool, Query(description='true 면 서버에 보관한 결과를 쓰지 않고 새로 만듭니다(화면의 「다시 만들기」). 기본은 false')] = False,
                      session: Session = Depends(get_session)):
    return await service.get_insight(session, cond, refresh)


@router.post('/chat', response_model=ChatResult, summary='AI에게 질문하기',
             description='인사이트와 같은 근거(분석 기간 전체 + 고른 연도 상세)의 집계값과 지금까지의 대화 전체를 AI 에게 보내 답변을 받습니다. 대화는 저장하지 않습니다. '
                         'messages 의 마지막은 사용자 질문이어야 하고, 메시지 수·글자 수가 공통 한도를 넘으면 422 입니다. '
                         '없는 조건은 404, AI 서버 호출 실패는 502 입니다.')
async def post_chat(body: Sub1ChatRequest, session: Session = Depends(get_session)):
    answer = await service.get_chat(session, body, body.messages)
    return ChatResult(answer=answer)
