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

from app.schemas.common import CamelModel, ChatRequest, ConditionModel

YEAR_MONTH_PATTERN = r'^20[0-9]{2}(0[1-9]|1[0-2])$'


# ---------------------------------------------------------------- 요청

class Sub2Condition(ConditionModel):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름을 쓴다.

    ConditionModel(공통)이 글자 칸의 앞뒤 공백을 지우고 깨진 유니코드를 '?' 로 바꿔 받는다(2026-12-22 팀 결정 C3).
    """

    ym_from: str | None = Field(default=None, pattern=YEAR_MONTH_PATTERN,
                                description='시작 월(YYYYMM). 비우면 데이터 첫 달')
    ym_to: str | None = Field(default=None, pattern=YEAR_MONTH_PATTERN,
                              description='끝 월(YYYYMM). 비우면 데이터 마지막 달. KPI 의 "이번 달"이 이 달')
    sigungu: str = Field(default='전체', description='시: 전체 / 제주시 / 서귀포시. 유입 패턴(내비)에만 적용')
    dong: str = Field(default='전체', description='읍면동 이름. 전체면 시 전체. 유입 패턴(내비)에만 적용')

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


class ExcludedItem(CamelModel):
    """분석에서 뺀 항목과 그 사유. 화면에 사유를 그대로 보여 준다."""

    code: str = Field(description='코드(메뉴 코드 또는 행정동 코드)')
    name: str = Field(description='이름(메뉴 이름 또는 읍면동 이름)')
    reason: str = Field(description='뺀 사유(화면 표시용 문장)')


class OptionsResult(CamelModel):
    year_months: list[str] = Field(description='고를 수 있는 월(YYYYMM, 오름차순). 내비·외식 소비·외식물가에 모두 있는 달')
    sigungus: list[str] = Field(description='시 선택지(전체 포함)')
    dongs: list[DongOption] = Field(description='읍면동 선택지 43개')
    excluded_menus: list[ExcludedItem] = Field(description='비교에서 뺀 메뉴와 사유(삼겹살 환산 전). 외식물가 영역 안내에 표시')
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
    tourist_arrivals: MonthValue = Field(description='KPI 1. 관광객 도착 수(끝 월, 지역 조건 적용)')
    resident_arrivals: MonthValue = Field(description='KPI 2. 도민 도착 수(끝 월, 지역 조건 적용)')
    tourist_dining_spend: MonthValue | None = Field(
        default=None, description='KPI 3. 관광객 외식 소비 = sub1 내국인 관광객 음식점업 카드 소비(원). '
                                  'sub1 자료 끝 월(지금 2026-09)까지라 조회 끝 월과 다를 수 있음. 지역 조건 적용. 기간에 sub1 자료가 없으면 null')
    top_tourist_share_dong: DongShare | None = Field(
        description='기간 중 관광객 비중 1위 읍면동(지역 조건 안에서, 제외 읍면동 빼고). 대상이 없으면 null')
    dining_spend: MonthValue = Field(description='KPI 4. 도민 외식 소비(끝 월, 제주 전체: 음식점 세부 원본에 지역 구분 없음)')
    priciest_menu: MenuPriceGap | None = Field(
        description='끝 월 기준 다른 시도 평균 대비 제주가 가장 비싼 메뉴(제외 메뉴 빼고)')
    top_spend_per_arrival_dong: 'DongSpend | None' = Field(
        default=None, description='[2단계] 관광객 도착 1건당 소비 1위 읍면동(순위 제외 규칙 적용). 2단계 화면은 KPI 2번에 이 값을 보여 줌')


class DongSpend(CamelModel):
    dong: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시')
    spend_per_arrival: float = Field(description='관광객 도착 1건당 내국인 관광객 카드 소비(원)')
    low_vehicle: bool = Field(description='차량 의존도 하위 지역이면 true: 차 없이 오는 방문객의 소비가 섞여 값이 부풀려졌을 수 있음')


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
    note: str | None = Field(default=None, description='최대 달에 몰린 이유(원본 목적지로 확인한 해설). 확인한 읍면동·달만 있고 나머지는 null')


class InflowSection(CamelModel):
    """분석 5. 유입 패턴 (내비 도착). 시·읍면동 조건이 적용된다."""

    monthly: list[NavMonthItem] = Field(description='월별 관광객·도민 도착 추이')
    by_dong: list[NavDongItem] = Field(description='읍면동별 도착과 관광객 비중(비중 큰 순, 제외 읍면동은 맨 뒤)')
    seasonality: list[SeasonalityItem] = Field(description='계절 변동폭 상위(큰 순). 기준 미만·제외 읍면동은 빠짐')
    seasonality_min_arrivals: int = Field(description='계절 변동폭 순위에 넣는 최소 기간 관광객 도착 수(제안 기준)')
    tourist_share_jeju: float | None = Field(
        default=None,
        description='제주 전체(섬 제외) 관광객 비중(0~1). 지역 조건과 상관없는 기준선으로, 읍면동 비중을 이 값과의 차이로 그린다')


# ---------------------------------------------------------------- summary: 분석 3 도민 외식 구성

class SpendMonthItem(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    amount: int = Field(description='도민 외식 소비 총액(원, 세부업종 19개 합)')
    change_rate: float | None = Field(description='전월 대비 증감률(0~1 비율). 첫 달은 null')
    vs_avg_rate: float | None = Field(default=None, description='기간 월평균 대비 차이(0~1 비율). 양수면 평균보다 많음')


class IndustryShare(CamelModel):
    code: str = Field(description='세부업종 코드(KSIC)')
    name: str = Field(description='세부업종 이름')
    amount: int = Field(description='기간 소비(원)')
    share: float = Field(description='구성비(0~1)')
    share_of_resident_total: float | None = Field(
        default=None,
        description='[2단계] 도민 전체 카드 소비(sub1 BC카드 업종 5개 합) 대비 비중(0~1). 결합 기간(~sub1 마지막 달) 기준. 계산 못 하면 null')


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
    monthly_avg: int | None = Field(default=None, description='기간 월평균 외식 소비(원). vsAvgRate 의 기준')
    composition: list[IndustryShare] = Field(description='기간 세부업종 구성비(큰 순, 19개)')
    increases: list[IndustryChange] = Field(description='시작 월 대비 증가 상위(구성비 기준 이상 업종만)')
    decreases: list[IndustryChange] = Field(description='시작 월 대비 감소 상위(구성비 기준 이상 업종만)')
    min_share_for_rank: float = Field(description='증감 순위에 넣는 최소 기간 구성비(0~1, 제안 기준 0.01). 작은 업종은 증감률이 튐')
    resident_total_amount: int | None = Field(
        default=None, description='[2단계] 결합 기간 도민 전체 카드 소비(원, sub1 BC카드 업종 5개 합, 제주 전체). shareOfResidentTotal 의 분모')


# ---------------------------------------------------------------- summary: 분석 4 외식물가 대비 소비

class MenuPriceChange(CamelModel):
    code: str = Field(description='메뉴 코드')
    name: str = Field(description='메뉴 이름')
    price_first: int = Field(description='기간 첫 달 제주 평균 가격(원)')
    price_last: int = Field(description='기간 끝 달 제주 평균 가격(원)')
    change_rate: float | None = Field(description='시작 월 대비 끝 월 증감률(0~1 비율). 0 이면 변동 없음')
    changed_months: list[str] = Field(description='제주 가격이 전월과 달라진 달(YYYYMM). 비어 있으면 기간 내내 같은 가격')


class MenuCompareItem(MenuPriceGap):
    rank: int = Field(description='16개 시도 중 제주 가격 순위(비싼 순, 1 = 가장 비쌈)')
    rank_total: int = Field(description='순위를 매긴 시도 수(16)')


class PriceSection(CamelModel):
    """분석 4. 외식물가: 메뉴별 제주 가격 변화와 제주 vs 다른 시도 (제주 전체, 시·읍면동 조건 미적용)."""

    scope_note: str = Field(description='적용 범위 안내(예: 제주 전체 기준)')
    changes: list[MenuPriceChange] = Field(description='메뉴별 제주 가격 변화(증감률 큰 순, 제외 메뉴 빼고 8개)')
    compare: list[MenuCompareItem] = Field(description='끝 월 기준 메뉴별 제주 vs 다른 시도(가격 비율 큰 순, 제외 메뉴 빼고 8개)')
    excluded_menus: list[ExcludedItem] = Field(description='비교에서 뺀 메뉴와 사유(삼겹살 환산 전). 영역 안내 문구로 표시')


# ---------------------------------------------------------------- summary: 2단계 sub1 결합 (분석 1·2, 분석 3 지표 1)

class IndustrySpend(CamelModel):
    name: str = Field(description='sub1 BC카드 업종(소매업·음식점업·숙박업·예술스포츠여가업·기타서비스업)')
    amount: int | None = Field(description='내국인 관광객 카드 소비(원). 원본에 행이 없으면 null(자료 없음, 0 으로 채우지 않음)')
    share: float | None = Field(description='그 읍면동 내국인 관광객 소비 중 비중(0~1). 자료 없으면 null')


class InflowSpendItem(CamelModel):
    """분석 1(유입 대비 소비)과 분석 2(차량 의존도)를 읍면동 한 줄에 함께 담는다(둘을 같이 봐야 해석이 맞음)."""

    dong: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시')
    tourist_arrivals: int = Field(description='결합 기간 내비 관광객 도착 수')
    tourist_spend: int | None = Field(description='결합 기간 내국인 관광객 BC카드 소비(원, 이상치 포함). 자료 없으면 null')
    use_count: int | None = Field(description='내국인 관광객 카드 이용건수')
    spend_per_arrival: float | None = Field(description='관광객 도착 1건당 소비(원) = 소비 ÷ 도착. 제외 읍면동이거나 계산 못 하면 null')
    domestic_visitors: int | None = Field(description='결합 기간 SKT 내국인 방문객 추정치(연인원)')
    vehicle_dependency: float | None = Field(description='차량 의존도 = 방문객 1,000명당 내비 관광객 도착 수. 제외 읍면동이면 null')
    low_vehicle: bool = Field(description='차량 의존도 하위 지역(제주 전체 기준 하위 25%)이면 true. 1건당 소비가 부풀려졌을 수 있음')
    industries: list[IndustrySpend] = Field(description='업종 5개별 내국인 관광객 소비와 비중(숙박형·음식형 구분)')
    ranked: bool = Field(description='1건당 소비 순위에 넣었으면 true')
    rank_note: str | None = Field(default=None, description='순위에서 뺀 사유(섬 지역, 이용건수 기준 미만, 이상치 포함). 넣었으면 null')


class MonthShare(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    share: float | None = Field(description='도민 음식점업 비중(0~1) = 도민 음식점업 ÷ 도민 전체(업종 5개). 자료 없으면 null')


class CombinedSection(CamelModel):
    """[2단계] sub1 결합 분석. 카드·방문객 자료가 sub1 기간(~2026-09)까지라 조회 기간과 다를 수 있다."""

    available: bool = Field(description='조회 기간과 sub1 기간이 겹치면 true. false 면 아래 값은 비어 있음')
    ym_from: str | None = Field(description='결합 분석에 쓴 시작 월(YYYYMM)')
    ym_to: str | None = Field(description='결합 분석에 쓴 끝 월(YYYYMM). sub1 마지막 달을 넘지 않음')
    period_note: str | None = Field(description='조회 기간을 잘랐을 때 안내 문장(예: sub1 자료가 2026-09까지라 결합 분석은 2026-09까지). 안 잘랐으면 null')
    dongs: list[InflowSpendItem] = Field(
        description='읍면동별 유입 대비 소비·차량 의존도(시·읍면동 조건 적용). 순위에 넣은 곳을 1건당 소비 큰 순으로 먼저, 뺀 곳은 뒤에')
    min_use_count: int = Field(description='1건당 소비 순위에 넣는 최소 카드 이용건수(sub1 Q8, 30건)')
    low_vehicle_threshold: float | None = Field(description='차량 의존도 하위 25% 기준값(방문객 1,000명당 도착 수, 제주 전체 기준)')
    restaurant_share_trend: list[MonthShare] = Field(
        description='도민 음식점업 비중 월별 추이(sub1 전체 기간 2020-01~, 시·읍면동 조건 적용, 이상치 칸은 뺌)')
    restaurant_share_period: float | None = Field(description='결합 기간 도민 음식점업 비중(0~1, 시·읍면동 조건 적용)')


class SupplyDongItem(CamelModel):
    """[3단계] 읍면동 한 곳의 유입·음식점 공급·관광객 음식점 소비 (스냅샷 기준월 한 달)."""

    dong: str = Field(description='읍면동 이름(sub1 지도 jejuMap.js 의 키와 같음)')
    sigungu: str = Field(description='소속 시')
    food_stores: int | None = Field(description='음식점 수(sub3 상가정보 대분류 음식). 행이 없으면 null')
    arrivals: int = Field(description='기준월 내비 도착 수(관광객 + 도민)')
    tourist_share: float | None = Field(description='기준월 관광객 비중(0~1) = 관광객 ÷ (관광객 + 도민) 도착. 섬 지역은 null')
    store_density: float | None = Field(description='도착 1만 건당 음식점 수 = 음식점 수 ÷ 도착 × 10,000. 섬 지역·도착 0 이면 null')
    tourist_food_spend: int | None = Field(description='기준월 내국인 관광객 음식점업 카드 소비(원, sub1, 이상치 포함). 자료 없으면 null')
    spend_per_store: float | None = Field(
        description='음식점 1곳당 관광객 음식점업 소비(원) = 이상치 뺀 소비 ÷ 음식점 수. 이용건수 30건 미만·자료 없음·섬 지역이면 null')
    type: str = Field(description="유형: tourist_short(관광객 많음·음식점 적음), tourist_dense(관광객 많음·음식점 많음), "
                                  "local_short(도민 많음·음식점 적음), local_dense(도민 많음·음식점 많음), excluded(섬 지역·계산 불가)")
    note: str | None = Field(default=None, description='유형을 정하지 못한 사유(섬 지역 등)')


class SupplyGroupDong(CamelModel):
    dong: str = Field(description='읍면동 이름')
    stores: int = Field(description='그 업종 묶음의 점포 수(없으면 0)')
    store_density: float | None = Field(description='도착 1만 건당 점포 수. 섬 지역·도착 0 이면 null')
    type: str = Field(description='유형(SupplyDongItem.type 과 같은 코드). 관광객 비중 축은 같고, 음식점 축만 이 업종 기준')


class SupplyGroup(CamelModel):
    """[3단계] 음식점 업종 칩 하나(sub3 음식 중분류 묶음). '전체'도 포함한다."""

    code: str = Field(description="칩 코드: all, korean, snack, cafe, pub, western, chinese, japanese, other")
    name: str = Field(description='칩 이름(예: 한식, 카페)')
    mcls_names: list[str] = Field(description='묶은 sub3 중분류 이름')
    stores_jeju: int = Field(description='제주 전체(섬 포함) 점포 수')
    store_density_jeju: float | None = Field(description='기준선: 섬 제외 제주 전체 도착 1만 건당 점포 수')
    dongs: list[SupplyGroupDong] = Field(description='읍면동 43개(SupplySection.dongs 와 같은 순서)')


class SupplySection(CamelModel):
    """[3단계] sub3 결합: 상권 공급. 세 자료(내비 도착, sub1 카드, sub3 점포)가 모두 있는 한 달(스냅샷)로 묶는다.

    조회 기간·지역 조건과 상관없이 제주 전체 43개 읍면동을 계산한다(화면은 고른 읍면동만 강조).
    """

    available: bool = Field(description='세 자료가 모두 있는 기준월이 있으면 true')
    year_month: str | None = Field(description='기준월(YYYYMM) = sub3 상가정보 스냅샷 월')
    note: str | None = Field(description='계산하지 못했을 때 사유')
    tourist_share_jeju: float | None = Field(description='유형 기준선 1: 제주 전체(섬 제외) 기준월 관광객 비중(0~1)')
    store_density_jeju: float | None = Field(description='유형 기준선 2: 제주 전체(섬 제외) 도착 1만 건당 음식점 수')
    dongs: list[SupplyDongItem] = Field(description='읍면동 43개(도착 1만 건당 음식점 수 적은 순, 계산 못 한 곳은 뒤)')
    groups: list[SupplyGroup] = Field(default_factory=list,
                                      description='음식점 업종 칩별 점포 수·도착 1만 건당 점포 수·유형(첫 번째가 전체). 1곳당 관광객 소비는 업종을 나눌 수 없어 전체에만 있음')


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
    combined: CombinedSection = Field(description='[2단계] sub1 결합: 분석 1 유입 대비 소비, 분석 2 차량 의존도, 분석 3 도민 음식점업 비중')
    supply: SupplySection = Field(description='[3단계] sub3 결합: 상권 공급(음식점 수 대비 유입·관광객 소비, 읍면동 유형)')
    notes: list[str] = Field(description='데이터 한계(푸터 표시용 문장)')


Kpi.model_rebuild()
