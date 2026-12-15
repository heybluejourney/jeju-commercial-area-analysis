"""sub4 시간대·연령대별 소비 패턴 API.

흐름: 이 파일(요청·응답) → services/sub4.py(계산) → repositories/sub4.py(SQL) → models/sub4.py
라우터는 요청 값을 검사하고 service 를 부르기만 한다. 계산은 하지 않는다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_session
from app.schemas.sub4 import Sub4Summary
from app.services import sub4 as service

router = APIRouter(prefix='/api/sub4', tags=['sub4 시간대·연령대별 소비 패턴'])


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
    responses={404: {'description': '해당 연도 데이터가 없거나 없는 방문객 유형'}, 503: {'description': 'DB 연결 실패'}},
)
def get_summary(
    year: Annotated[str | None, Query(pattern=r'^(\d{4})?$', description='조회 연도 (예: 2025). 비우면 전체 기간')] = None,
    visitor_type: Annotated[str, Query(
        alias='visitorType', description='방문객 유형: 전체 / 도민 / 내국인 관광객 / 외국인 관광객 (sub5 와 같은 이름·값)',
    )] = service.ALL_VISITORS,
    session: Session = Depends(get_session),
) -> Sub4Summary:
    try:
        return service.get_summary(session, year or None, visitor_type)
    except service.NoDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
