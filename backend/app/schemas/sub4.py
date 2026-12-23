"""sub4 시간대·연령대별 소비 패턴 API 응답 모델.

CamelModel 을 상속해 파이썬에서는 snake_case, 응답 JSON 에서는 camelCase 로 내보낸다.
응답 모양은 frontend/js/sub4/sampleData.js 의 한 응답({hourly, userAge, userTime, ageTime, trend, kpi})과 같다.
금액은 백만원(원본 단위 그대로), ratio 는 0~100(%).
이용자 구분은 3개(도민·내국인 관광객·외국인 관광객)이고 법인 카드 사용분은 모든 값에서 뺀다.
방문객 유형(visitorType)으로 한 구분만 고르면 모든 값이 그 구분 기준이고, ratio 의 분모도 그 구분 합계다.
"""

from pydantic import Field

from app.schemas.common import CamelModel, ChatRequest, ConditionModel


# ───────── 요청 ─────────

class Sub4Condition(ConditionModel):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름(year, visitorType)을 쓴다.

    ConditionModel(공통)이 글자 칸의 앞뒤 공백을 지우고 깨진 유니코드를 '?' 로 바꿔 받는다(2026-12-22 팀 결정 C3).
    year 는 보통 숫자(0~9)만 받는다. \\d 는 전각·아랍 숫자도 통과시켜 404 가 되므로 [0-9] 로 막아 422 로 거절한다(팀 결정 Q2).
    visitorType 이 빈 값이면 「전체」로 본다(팀 결정 Q3).
    """

    year: str | None = Field(default=None, pattern=r'^([0-9]{4})?$', description='조회 연도 (예: 2025, 보통 숫자 0~9 네 자리). 비우면 전체 기간')
    visitor_type: str = Field(
        default='전체', description='방문객 유형: 전체 / 도민 / 내국인 관광객 / 외국인 관광객 (sub5 와 같은 이름·값). 비우면 전체',
    )


class Sub4ChatRequest(ChatRequest, Sub4Condition):
    """「AI에게 질문하기」 요청: 공통 대화 필드(messages) + 조회 조건(year, visitorType)."""


# ───────── 응답 ─────────


class HourlyItem(CamelModel):
    time_type: str = Field(description='시간대: 오전·점심·오후·저녁·밤')
    amount_million: int = Field(description='이용금액 합계 (백만원)')
    ratio: float | None = Field(description='전체 이용금액(법인 제외) 대비 비율 (0~100, %). 전체가 0 이면 null')


class UserAgeItem(CamelModel):
    user_type: str = Field(description='이용자 구분 (3개): 도민·내국인 관광객·외국인 관광객 (외국인 관광객 = 일본·중국·동남아·기타외국, 법인 제외)')
    age_range: str = Field(description='연령대: 10대~70대 이상, 알수없음')
    amount_million: int = Field(description='이용금액 합계 (백만원)')
    ratio: float | None = Field(description='전체 이용금액(법인 제외) 대비 비율 (0~100, %)')


class UserTimeItem(CamelModel):
    user_type: str = Field(description='이용자 구분 (3개): 도민·내국인 관광객·외국인 관광객 (법인 제외)')
    time_type: str = Field(description='시간대: 오전·점심·오후·저녁·밤')
    amount_million: int = Field(description='이용금액 합계 (백만원)')
    ratio: float | None = Field(
        description='그 이용자 구분 합계 대비 시간대 비율 (0~100, %). 구분마다 5개 시간대 합이 100 이다. 구분 합계가 0 이면 null',
    )


class AgeTimeItem(CamelModel):
    age_range: str = Field(description="연령대: 10대~70대 이상 ('알수없음' 제외)")
    time_type: str = Field(description='시간대: 오전·점심·오후·저녁·밤')
    amount_million: int = Field(description='이용금액 합계 (백만원)')
    ratio: float | None = Field(
        description='그 연령대 합계 대비 시간대 비율 (0~100, %). 연령대마다 5개 시간대 합이 100 이다. 연령대 합계가 0 이면 null',
    )


class TrendItem(CamelModel):
    year_month: str = Field(description='연월 (YYYYMM)')
    amount_million: int = Field(description='그 달 이용금액 합계 (백만원, 법인 제외)')
    holiday_count: int = Field(description='그 달 공휴일 수 (주말과 겹친 날 포함)')
    weekday_holiday_count: int = Field(description='그 달 평일 공휴일 수')


class TopTime(CamelModel):
    time_type: str = Field(description='가장 많이 쓰는 시간대')
    ratio: float | None = Field(description='그 시간대 비율 (0~100, %)')


class TopAge(CamelModel):
    age_range: str = Field(description="가장 많이 쓰는 연령대 ('알수없음' 제외)")
    ratio: float | None = Field(description='그 연령대 비율 (0~100, %)')


class HolidayGap(CamelModel):
    """각 달 금액을 그 해 월평균 = 100 인 지수로 바꿔, 공휴일 많은 달과 적은 달을 비교한다."""

    many_index: float | None = Field(description='평일 공휴일 2일 이상인 달의 소비 지수 평균 (그 해 월평균 = 100)')
    few_index: float | None = Field(description='평일 공휴일 0일인 달의 소비 지수 평균 (그 해 월평균 = 100)')
    gap: float | None = Field(description='manyIndex - fewIndex (%p). 한쪽이라도 달이 없으면 null')
    many_months: int = Field(description='평일 공휴일 2일 이상인 달 수')
    few_months: int = Field(description='평일 공휴일 0일인 달 수')


class Sub4Kpi(CamelModel):
    top_time: TopTime | None = Field(description='최다 시간대')
    second_time: TopTime | None = Field(description='두 번째로 많이 쓰는 시간대 (1위와 비교해 "거의 비슷" 여부를 화면에서 표시)')
    top_age: TopAge | None = Field(description="최다 연령대 ('알수없음' 제외)")
    unknown_age_ratio: float | None = Field(description="연령 '알수없음' 비율 (0~100, %). 외국인 관광객은 연령 정보가 없어 모두 여기에 들어간다")
    resident_ratio: float | None = Field(
        description='도민 결제 비율 (0~100, %, 법인 제외 합계 기준). 방문객 유형을 한 구분으로 고르면 null',
    )
    visitor_type: str | None = Field(
        description='조회한 방문객 유형 (도민·내국인 관광객·외국인 관광객). 전체면 null',
    )
    visitor_share: float | None = Field(
        description='고른 방문객 유형이 그 기간 법인 제외 전체 이용금액에서 차지하는 비중 (0~100, %). 전체면 null',
    )
    holiday_gap: HolidayGap = Field(description='공휴일 많은 달과 적은 달의 소비 지수 차이')


class Sub4Summary(CamelModel):
    hourly: list[HourlyItem] = Field(description='시간대별 이용금액과 비율 (오전 → 밤 순서)')
    user_age: list[UserAgeItem] = Field(
        description='이용자 구분(3개) × 연령대별 이용금액과 비율. 원본에 없는 조합(연령 미제공)은 행을 빼고 보낸다',
    )
    user_time: list[UserTimeItem] = Field(
        description='이용자 구분 × 시간대별 이용금액과 구분 안에서의 비율 (구분 → 오전~밤 순서). 원본에 없는 조합은 행을 빼고 보낸다',
    )
    age_time: list[AgeTimeItem] = Field(
        description=(
            "연령대 × 시간대별 이용금액과 연령대 안에서의 비율 (10대 → 70대 이상, 오전~밤 순서). "
            "'알수없음'은 빼므로 연령 정보가 있는 도민·내국인 관광객 기준이다. 원본에 없는 조합은 행을 빼고 보낸다"
        ),
    )
    trend: list[TrendItem] = Field(description='월별 이용금액과 공휴일 수 (연월 순서)')
    kpi: Sub4Kpi = Field(description='핵심 지표')
