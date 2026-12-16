"""sub5 제주지역 물가지수 동향 요청·응답 모델.

응답 JSON 은 카멜케이스로 나간다(CamelModel). 설계: docs/01_서비스기획_아키텍처설계서/sub5.md 5절.
증감률은 % 단위 숫자(예: 5.4 는 +5.4%)이고, 금액은 원 단위다.
"""

from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import CamelModel, ChatRequest, InsightResult

# 그룹 비교 기준: 방문객 유형 / 업종 / 읍면동
Dimension = Literal['visitorType', 'industry', 'dong']


# ---------------------------------------------------------------- 요청

class Sub5Condition(CamelModel):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름을 쓴다."""

    from_year: int = Field(default=2021, ge=2020, le=2100, description='시작 연도. 전년 대비 증감을 내려면 전년 자료가 필요하므로 2021 부터 증감률이 나온다. 끝 연도보다 크면 두 값을 바꿔서 조회한다')
    to_year: int = Field(default=2024, ge=2020, le=2100, description='끝 연도. 12개월 자료가 모두 있는 연도만 쓸 수 있다')
    visitor_type: str = Field(default='전체', description='방문객 유형: 전체 / 도민 / 내국인 관광객 / 외국인 관광객')
    industry: str = Field(default='전체', description='업종 대분류 이름(예: 음식점업). 전체면 모든 업종')
    region: str = Field(default='전체', description='시·군: 전체 / 제주시 / 서귀포시')
    dong: str = Field(default='전체', description='읍면동 이름. 전체면 시·군 전체')

    @model_validator(mode='after')
    def swap_reversed_years(self):
        # 시작 연도가 끝 연도보다 크면 오류로 막지 않고 두 값을 서로 바꿔 처리한다(화면은 거꾸로 고르지 못하게 막아 두지만 API 를 직접 부를 때를 대비).
        if self.from_year > self.to_year:
            self.from_year, self.to_year = self.to_year, self.from_year
        return self


class Sub5InsightResult(InsightResult):
    """인사이트 응답. AI 서버를 쓸 수 없을 때 규칙으로 만든 요약이면 fallback 이 true 다."""

    fallback: bool = Field(default=False, description='AI 서버 호출에 실패해 집계값으로 규칙에 따라 만든 요약이면 true. AI 분석이 아니므로 화면에 그렇게 표시한다')


class Sub5ChatRequest(ChatRequest, Sub5Condition):
    """「AI에게 질문하기」 요청: 공통 대화 필드(messages) + 조회 조건."""


# ---------------------------------------------------------------- options

class DongOption(CamelModel):
    name: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시·군(제주시 / 서귀포시)')


class OptionsResult(CamelModel):
    years: list[int] = Field(description='선택할 수 있는 연도. 카드 자료가 12개월 모두 있는 연도')
    price_years: list[int] = Field(description='물가지수가 있는 연도. 이 연도에만 실질 증감을 계산한다')
    default_from_year: int = Field(description='기본 시작 연도')
    default_to_year: int = Field(description='기본 끝 연도')
    visitor_types: list[str] = Field(description='방문객 유형 선택지(전체 제외)')
    industries: list[str] = Field(description='업종 대분류 선택지(전체 제외)')
    regions: list[str] = Field(description='시·군 선택지(전체 포함)')
    dongs: list[DongOption] = Field(description='읍면동 선택지')
    latest_card_month: str = Field(description='카드 자료의 마지막 월(YYYYMM). 마지막 해는 12개월이 안 차면 연도 선택지에서 빠진다')
    outlier_excluded: bool = Field(description='이상치(outlier) 행을 계산에서 제외하는지 여부. 항상 true')


# ---------------------------------------------------------------- summary

class YearIndicator(CamelModel):
    year: str = Field(description='연도(YYYY)')
    nominal_amount: float = Field(description='카드 이용금액 연 합계(원, 명목)')
    nominal_pct: float | None = Field(description='명목 증감률(%). 전년 자료가 없으면 null')
    price_index: float | None = Field(description='소비자물가지수(2020년=100). 물가 자료가 없는 연도는 null')
    price_pct: float | None = Field(description='물가 상승률(%). 전년 물가가 없으면 null')
    real_amount: float | None = Field(description='물가를 제거한 실질 금액(2020년 가격 기준 원). 물가가 없으면 null')
    real_pct: float | None = Field(description='실질 증감률(%). 물가나 전년 자료가 없으면 null')


class Kpi(CamelModel):
    year: str = Field(description='KPI 기준 연도(끝 연도)')
    nominal_pct: float | None = Field(description='명목 증감률(%)')
    price_pct: float | None = Field(description='물가 상승률(%)')
    real_pct: float | None = Field(description='실질 증감률(%)')


class GroupItem(CamelModel):
    name: str = Field(description='그룹 이름(방문객 유형, 업종, 읍면동)')
    sigungu: str | None = Field(default=None, description='읍면동일 때 소속 시·군')
    nominal_amount: float = Field(description='끝 연도 카드 이용금액(원, 명목)')
    use_count: int = Field(description='끝 연도 이용건수. 적을수록 증감률이 불안정하다')
    low_count: bool = Field(default=False, description='이용건수가 30건 미만이라 증감률이 불안정한 그룹이면 true. 순위·AI 프롬프트에서 빼고 화면에 "건수 적음"으로 표시한다')
    nominal_pct: float | None = Field(description='명목 증감률(%). 이용건수가 10건 미만이면 null')
    real_pct: float | None = Field(description='실질 증감률(%). 읍면동·업종 간 차이는 물가가 아니라 명목 차이에서 나온다. 이용건수가 10건 미만이면 null')


class GroupComparison(CamelModel):
    dimension: Dimension = Field(description='비교 기준: visitorType(방문객 유형) / industry(업종) / dong(읍면동)')
    year: str = Field(description='비교 연도(끝 연도)')
    items: list[GroupItem] = Field(description='실질 증감률이 큰 순서. 이용건수가 적은(low_count) 그룹과 증감률이 없는 그룹은 맨 뒤')


class SummaryResult(CamelModel):
    outlier_excluded: bool = Field(description='이상치(outlier) 행 제외 기준으로 계산했는지 여부. 항상 true이며 화면에 표시한다')
    source: str = Field(description='카드 자료 출처')
    years: list[YearIndicator] = Field(description='연도별 명목·물가·실질 지표(조건에 맞는 카드 소비 기준)')
    kpi: Kpi = Field(description='끝 연도 기준 핵심 지표')
    by_visitor_type: GroupComparison = Field(description='방문객 유형별 비교(방문객 유형 조건은 적용하지 않음)')
    by_industry: GroupComparison = Field(description='업종별 비교(업종 조건은 적용하지 않음)')
    by_dong: GroupComparison = Field(description='읍면동별 비교(시·군·읍면동 조건은 적용하지 않음)')
    notes: list[str] = Field(description='화면에 함께 보여 줄 해석 시 유의사항')


# ---------------------------------------------------------------- survey

class SurveyPoint(CamelModel):
    year_month: str = Field(description='기준연월(YYYYMM)')
    consumer_sentiment: float | None = Field(description='소비자심리지수(원자료). 값이 없는 달은 null')
    spending_outlook: float | None = Field(description='소비지출전망CSI(원자료). 값이 없는 달은 null')
    resident_card_yoy_pct: float | None = Field(description='도민 카드 소비 전년 동월 대비 증감률(%). 전년 동월 자료가 없으면 null')


class Correlation(CamelModel):
    indicator: str = Field(description='비교한 소비자동향 지표 이름')
    scope: str = Field(description='계산 범위: 전체 기간 / 코로나(2020~2021) 제외')
    n: int = Field(description='두 값이 모두 있는 달 수')
    r: float | None = Field(description='상관계수. 달 수가 적거나 값이 일정하면 null. 인과가 아니라 참고값')


class SurveyResult(CamelModel):
    outlier_excluded: bool = Field(description='이상치 제외 기준 여부. 항상 true')
    points: list[SurveyPoint] = Field(description='월별 값. 소비자동향이 없는 달은 null(차트에서 끊김)')
    correlations: list[Correlation] = Field(description='도민 카드 소비 증감률과 소비자동향 지표의 상관 참고값')
    notes: list[str] = Field(description='해석 시 유의사항')
