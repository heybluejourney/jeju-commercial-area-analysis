"""sub2 도민 외식·유입 패턴 요청·응답 모델 (1단계 단독판).

응답 JSON 은 카멜케이스로 나간다(CamelModel). 쿼리 파라미터도 카멜케이스다(예: ymFrom, ymTo).
설계: docs/01_서비스기획_아키텍처설계서/sub2.md 4.3·4.4·4.5·5.1·6.1절

값 표기 규칙 (화면에서 %로 바꿔 보여 준다)
- 비중(share), 증감률(change_rate): 0~1 비율. 예) 0.146 = 14.6%, -0.045 = -4.5%
- 지수(index): 시작 월 = 100
- 가격 비율(price_ratio): 제주 ÷ 다른 시도 평균. 예) 1.150 = 다른 시도 평균의 115.0%
- 계산할 수 없는 값(제외 지역, 비교할 이전 달 없음 등)은 null 이고, 이유가 있으면 note·excluded_reason 에 담는다.

2단계(sub1 결합)에서는 SummaryResult 에 필드를 더하고, 아래 1단계 필드는 바꾸지 않는다.
"""

from pydantic import Field, model_validator

from app.schemas.common import CamelModel, ChatRequest

YEAR_MONTH_PATTERN = r'^20[0-9]{2}(0[1-9]|1[0-2])$'
MENU_CODE_PATTERN = r'^B[A-I]$'


# ---------------------------------------------------------------- 요청

class Sub2Condition(CamelModel):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름을 쓴다."""

    ym_from: str | None = Field(default=None, pattern=YEAR_MONTH_PATTERN,
                                description='시작 월(YYYYMM). 비우면 데이터 첫 달')
    ym_to: str | None = Field(default=None, pattern=YEAR_MONTH_PATTERN,
                              description='끝 월(YYYYMM). 비우면 데이터 마지막 달. KPI 의 "이번 달"이 이 달')
    sigungu: str = Field(default='전체', description='시: 전체 / 제주시 / 서귀포시. 유입 패턴(내비)에만 적용')
    dong: str = Field(default='전체', description='읍면동 이름. 전체면 시 전체. 유입 패턴(내비)에만 적용')
    menu: str | None = Field(default=None, pattern=MENU_CODE_PATTERN,
                             description='외식물가 추이에 보여 줄 메뉴 코드(BA~BI). 비우면 기간 중 가격 변동이 가장 큰 메뉴. '
                                         '삼겹살 환산 전(BD)은 비교에서 제외한 메뉴라 고를 수 없음')

    @model_validator(mode='after')
    def from_before_to(self):
        if self.ym_from and self.ym_to and self.ym_from > self.ym_to:
            raise ValueError('시작 월(ymFrom)이 끝 월(ymTo)보다 늦습니다.')
        return self


class Sub2ChatRequest(ChatRequest, Sub2Condition):
    """「AI에게 질문하기」 요청: 공통 대화 필드(messages) + 조회 조건."""


# ---------------------------------------------------------------- options

class DongOption(CamelModel):
    name: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시(제주시 / 서귀포시)')


class MenuOption(CamelModel):
    code: str = Field(description='외식물가 메뉴 코드(BA~BI)')
    name: str = Field(description='메뉴 이름(예: 삼겹살 환산 후)')
    industry_code: str = Field(description='연결한 음식점 세부업종 코드(MENU_INDUSTRY, 팀 확정 전 제안안)')
    industry_name: str = Field(description='연결한 음식점 세부업종 이름')
    mapping_note: str = Field(default='', description='연결 근거·주의(판단이 갈리는 메뉴만, 없으면 빈 문자열)')


class ExcludedItem(CamelModel):
    """분석에서 뺀 항목과 그 사유. 화면에 사유를 그대로 보여 준다."""

    code: str = Field(description='코드(메뉴 코드 또는 행정동 코드)')
    name: str = Field(description='이름(메뉴 이름 또는 읍면동 이름)')
    reason: str = Field(description='뺀 사유(화면 표시용 문장)')


class OptionsResult(CamelModel):
    year_months: list[str] = Field(description='고를 수 있는 월(YYYYMM, 오름차순). 내비·외식 소비·외식물가에 모두 있는 달')
    sigungus: list[str] = Field(description='시 선택지(전체 포함)')
    dongs: list[DongOption] = Field(description='읍면동 선택지 43개')
    menus: list[MenuOption] = Field(description='비교할 외식물가 메뉴 8개(제외 메뉴 빼고)')
    excluded_menus: list[ExcludedItem] = Field(description='비교에서 뺀 메뉴와 사유(삼겹살 환산 전). 메뉴 선택 옆 안내와 푸터에 표시')
    excluded_dongs: list[ExcludedItem] = Field(description='관광객 비중·계절 변동폭 순위에서 뺀 읍면동과 사유(추자면·우도면)')


# ---------------------------------------------------------------- summary: 공통 조각

class MonthValue(CamelModel):
    """한 달 값과 전월 대비 증감 (KPI 카드)."""

    year_month: str = Field(description='기준 월(YYYYMM) = 조회 끝 월')
    value: int = Field(description='그 달 값(도착 수는 건, 소비는 원)')
    prev_value: int | None = Field(description='전월 값. 전월이 데이터 범위 밖이면 null')
    change_rate: float | None = Field(description='전월 대비 증감률(0~1 비율). 전월이 없으면 null')


class DongShare(CamelModel):
    dong: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시')
    tourist_share: float = Field(description='관광객 비중(0~1) = 관광객 도착 ÷ (관광객 + 도민 도착)')


class MenuPriceGap(CamelModel):
    code: str = Field(description='메뉴 코드')
    name: str = Field(description='메뉴 이름')
    jeju_price: int = Field(description='제주 평균 가격(원)')
    others_avg: float = Field(description='제주를 뺀 15개 시도 단순 평균 가격(원)')
    price_ratio: float = Field(description='제주 ÷ 다른 시도 평균. 1.0 이면 같음')


class Kpi(CamelModel):
    tourist_arrivals: MonthValue = Field(description='관광객 도착 수(끝 월, 지역 조건 적용)')
    top_tourist_share_dong: DongShare | None = Field(
        description='기간 중 관광객 비중 1위 읍면동(지역 조건 안에서, 제외 읍면동 빼고). 대상이 없으면 null')
    dining_spend: MonthValue = Field(description='도민 외식 소비(끝 월, 제주 전체)')
    priciest_menu: MenuPriceGap | None = Field(
        description='끝 월 기준 다른 시도 평균 대비 제주가 가장 비싼 메뉴(제외 메뉴 빼고)')


# ---------------------------------------------------------------- summary: 분석 5 유입 패턴

class NavMonthItem(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    tourist: int = Field(description='관광객 도착 수')
    resident: int = Field(description='도민 도착 수')
    resident_share: float | None = Field(description='도민 비중(0~1). 도착이 0건이면 null')
    note: str | None = Field(default=None, description='해석 주의(예: 2026-10 도민 도착 급증, 원인 미확인). 없으면 null')


class NavDongItem(CamelModel):
    dong: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시')
    tourist: int = Field(description='기간 관광객 도착 수')
    resident: int = Field(description='기간 도민 도착 수')
    tourist_share: float | None = Field(description='관광객 비중(0~1). 제외 읍면동이면 null')
    excluded_reason: str | None = Field(default=None, description='순위에서 뺀 사유(추자면·우도면). 아니면 null')


class SeasonalityItem(CamelModel):
    dong: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시')
    max_month: str = Field(description='관광객 도착이 가장 많은 달(YYYYMM)')
    max_count: int = Field(description='그 달 관광객 도착 수')
    min_month: str = Field(description='관광객 도착이 가장 적은 달(YYYYMM)')
    min_count: int = Field(description='그 달 관광객 도착 수')
    ratio: float = Field(description='계절 변동폭 = 최대 월 ÷ 최소 월. 클수록 성수기 집중형')


class InflowSection(CamelModel):
    """분석 5. 유입 패턴 (내비 도착). 시·읍면동 조건이 적용된다."""

    monthly: list[NavMonthItem] = Field(description='월별 관광객·도민 도착 추이')
    by_dong: list[NavDongItem] = Field(description='읍면동별 도착과 관광객 비중(비중 큰 순, 제외 읍면동은 맨 뒤)')
    seasonality: list[SeasonalityItem] = Field(description='계절 변동폭 상위(큰 순). 기준 미만·제외 읍면동은 빠짐')
    seasonality_min_arrivals: int = Field(description='계절 변동폭 순위에 넣는 최소 기간 관광객 도착 수(제안 기준)')


# ---------------------------------------------------------------- summary: 분석 3 도민 외식 구성

class SpendMonthItem(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    amount: int = Field(description='도민 외식 소비 총액(원, 세부업종 19개 합)')
    change_rate: float | None = Field(description='전월 대비 증감률(0~1 비율). 첫 달은 null')


class IndustryShare(CamelModel):
    code: str = Field(description='세부업종 코드(KSIC)')
    name: str = Field(description='세부업종 이름')
    amount: int = Field(description='기간 소비(원)')
    share: float = Field(description='구성비(0~1)')


class IndustryChange(CamelModel):
    code: str = Field(description='세부업종 코드')
    name: str = Field(description='세부업종 이름')
    from_amount: int = Field(description='시작 월 소비(원)')
    to_amount: int = Field(description='끝 월 소비(원)')
    change_rate: float = Field(description='시작 월 대비 증감률(0~1 비율)')
    share_from: float = Field(description='시작 월 구성비(0~1)')
    share_to: float = Field(description='끝 월 구성비(0~1)')


class DiningSection(CamelModel):
    """분석 3 지표 2. 도민 외식 구성 (제주 전체, 시·읍면동 조건 미적용)."""

    scope_note: str = Field(description='적용 범위 안내(예: 제주 전체 기준, BC카드 도민·개인)')
    monthly: list[SpendMonthItem] = Field(description='월 외식 소비 총액 추이')
    composition: list[IndustryShare] = Field(description='기간 세부업종 구성비(큰 순, 19개)')
    increases: list[IndustryChange] = Field(description='시작 월 대비 증가 상위(구성비 기준 이상 업종만)')
    decreases: list[IndustryChange] = Field(description='시작 월 대비 감소 상위(구성비 기준 이상 업종만)')
    min_share_for_rank: float = Field(description='증감 순위에 넣는 최소 기간 구성비(0~1, 제안 기준 0.01). 작은 업종은 증감률이 튐')


# ---------------------------------------------------------------- summary: 분석 4 외식물가 대비 소비

class PriceTrendItem(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    jeju_price: int = Field(description='제주 평균 가격(원)')
    others_avg: float = Field(description='다른 시도 15개 단순 평균 가격(원)')
    price_index: float | None = Field(description='제주 가격 지수(시작 월 = 100). 시작 월 가격이 없으면 null')
    spend_index: float | None = Field(description='연결 세부업종 소비 지수(시작 월 = 100). 시작 월 소비가 없으면 null')


class MenuCompareItem(MenuPriceGap):
    rank: int = Field(description='16개 시도 중 제주 가격 순위(비싼 순, 1 = 가장 비쌈)')
    rank_total: int = Field(description='순위를 매긴 시도 수(16)')
    price_index: float | None = Field(description='제주 가격 지수(시작 월 = 100)')
    spend_index: float | None = Field(
        description='연결 세부업종 소비 지수(시작 월 = 100). 같은 업종에 연결된 메뉴는 같은 값(합산하지 않음). 시작 월 소비가 없으면 null')


class PriceSection(CamelModel):
    """분석 4. 외식물가 대비 외식 소비 (제주 전체, 시·읍면동 조건 미적용)."""

    scope_note: str = Field(description='적용 범위 안내(예: 제주 전체 기준, 메뉴-업종 연결은 제안안)')
    menu: MenuOption = Field(description='추이를 보여 주는 메뉴')
    trend: list[PriceTrendItem] = Field(description='고른 메뉴의 월별 가격·소비 지수 추이')
    compare: list[MenuCompareItem] = Field(description='끝 월 기준 메뉴별 제주 vs 다른 시도(가격 비율 큰 순, 제외 메뉴 빼고 8개)')
    excluded_menus: list[ExcludedItem] = Field(description='비교에서 뺀 메뉴와 사유(삼겹살 환산 전). 영역 안내 문구로 표시')


# ---------------------------------------------------------------- summary

class SummaryResult(CamelModel):
    ym_from: str = Field(description='적용한 시작 월(YYYYMM)')
    ym_to: str = Field(description='적용한 끝 월(YYYYMM)')
    sigungu: str = Field(description='적용한 시')
    dong: str = Field(description='적용한 읍면동')
    kpi: Kpi = Field(description='KPI 카드 4개')
    inflow: InflowSection = Field(description='분석 5. 유입 패턴')
    dining: DiningSection = Field(description='분석 3. 도민 외식 구성')
    price: PriceSection = Field(description='분석 4. 외식물가 대비 외식 소비')
    notes: list[str] = Field(description='데이터 한계(푸터 표시용 문장)')
