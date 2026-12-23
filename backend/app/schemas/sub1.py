"""sub1 지역별 방문객 소비 요청·응답 모델.

응답 JSON 은 카멜케이스로 나간다(CamelModel). 설계: docs/01_서비스기획_아키텍처설계서/sub1.md 5.7 API 계약.

단위
- 금액은 원(정수), 인원은 명(정수)이다. 억 원·만 명 같은 표시 변환은 화면이 한다.
- 증감률·비중은 % 단위 숫자다(예: 2.0 은 +2.0%). 지수는 제주 평균 = 100 이다.
- 값이 없으면 null 이다. 0 으로 채우지 않는다(자료 없음, Q7).

월별 배열(trend.amounts, visitors.domestic 등)은 options.months 와 같은 순서·길이다.
"""

from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import CamelModel, ChatRequest, ConditionModel

ALL = '전체'


# ---------------------------------------------------------------- 요청

class Sub1RegionCondition(ConditionModel):
    """지역·업종 조회 조건(연도 없음). overview 가 쓰고, 연도가 있는 Sub1Condition 이 이어받는다.

    지역은 아래 단계(읍면동 → 권역 → 시)를 우선한다. 예) dong=안덕면 이면 area·sigungu 는 안덕면이 속한 값으로 맞춘다.
    값의 앞뒤 공백은 지우고, 빈 값은 기본값(지역·업종은 전체)으로 본다.
    """

    sigungu: str = Field(default=ALL, description='시: 전체 / 제주시 / 서귀포시')
    area: str = Field(default=ALL, description='권역(제공처 구분) 이름. 예) 서귀포시 서부지역. 전체면 시 전체')
    dong: str = Field(default=ALL, description='읍면동 이름. 예) 안덕면. 전체면 권역 전체')
    industry: str = Field(default=ALL, description='업종 대분류 이름(예: 음식점업). 전체면 5개 업종 모두')

    @field_validator('sigungu', 'area', 'dong', 'industry', mode='before')
    @classmethod
    def _blank_is_all(cls, value):
        """'  안덕면 ' → '안덕면', '' 또는 None → '전체'. 주소창·외부 호출에서 흔한 공백·빈 값을 404 로 만들지 않는다."""
        if value is None:
            return ALL
        if isinstance(value, str):
            return value.strip() or ALL
        return value


class Sub1Condition(Sub1RegionCondition):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름을 쓴다.

    지역·업종 규칙은 Sub1RegionCondition 과 같고, 연도는 비우면 가장 최근 연도다.
    """

    year: str | None = Field(default=None, pattern=r'^\d{4}$', description='연도(YYYY). 비우면 가장 최근 연도. 마지막 해는 자료가 있는 달까지만(예: 2026년 1~9월)')

    @field_validator('year', mode='before')
    @classmethod
    def _blank_year_is_latest(cls, value):
        """'' → None(가장 최근 연도). 형식 검사(YYYY)는 공백을 지운 값으로 한다."""
        if isinstance(value, str):
            return value.strip() or None
        return value


class Sub1OverviewCondition(Sub1RegionCondition):
    """overview 조회 조건. 지역·업종 규칙은 Sub1RegionCondition 과 같고, 기간은 비우면 분석 기간 전체, 연도를 주면 그 해만 본다."""

    year: str | None = Field(default=None, pattern=r'^\d{4}$', description='기간. 비우면 분석 기간 전체(예: 2020.01~2026.09), 연도(YYYY)를 주면 그 해(마지막 해는 자료가 있는 달까지, 예: 2026년 1~9월)')

    @field_validator('year', mode='before')
    @classmethod
    def _blank_year_is_all(cls, value):
        """'' → None(분석 기간 전체)."""
        if isinstance(value, str):
            return value.strip() or None
        return value


class Sub1ChatRequest(ChatRequest, Sub1Condition):
    """「AI에게 질문하기」 요청: 공통 대화 필드(messages) + 조회 조건."""


# ---------------------------------------------------------------- options

class DongOption(CamelModel):
    code: str = Field(description='행정동 코드 10자리(adm_dong_code)')
    name: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='시(제주시 / 서귀포시)')
    area: str = Field(description='권역(제공처 구분)')


class ZoneOption(CamelModel):
    name: str = Field(description='지도 구역 이름. 예) 제주 시내, 제주 중산간')
    kind: Literal['coast', 'mountain', 'island'] = Field(description='구역 종류: coast(해안) / mountain(중산간) / island(부속 섬)')
    dongs: list[str] = Field(description='구역에 속한 읍면동 이름')


class OptionsResult(CamelModel):
    base_ym: str = Field(description='데이터 기준월(YYYYMM). 카드 자료의 마지막 월')
    downloaded_at: str = Field(description='원본을 내려받은 날(YYYY-MM-DD)')
    months: list[str] = Field(description='월 목록(YYYYMM). summary 의 월별 배열과 같은 순서')
    years: list[str] = Field(description='연도 선택지(YYYY)')
    visitor_types: list[str] = Field(description='방문객 유형 3개(도민, 내국인 관광객, 외국인 관광객)')
    industries: list[str] = Field(description='업종 5개')
    areas: list[str] = Field(description='권역(제공처 구분) 6개, 화면 순서')
    dongs: list[DongOption] = Field(description='읍면동 43개, 권역 → 행정동 코드 순서')
    zones: list[ZoneOption] = Field(description='지도 구역 8개(해안 6, 중산간 1, 부속 섬 1). 읍면동을 생활권 위치로 묶은 것(Q16)')
    outlier_cells: int = Field(description='단발성 고액 결제 의심(quality_flag = outlier) 셀 수, 전체 기간')
    covid_from: str = Field(description='코로나 기간 시작 월(YYYYMM)')
    covid_to: str = Field(description='코로나 기간 끝 월(YYYYMM)')
    min_count: int = Field(description='순위·최고/최저 계산에 넣는 최소 이용건수(Q8, Q15)')
    very_small_count: int = Field(description='이 건수 미만은 "표본 매우 적음", 증감률 null(Q8, Q14)')
    index_foreign_from: str = Field(description='외국인 방문 대비 소비 지수를 계산하는 첫 연도(Q4)')


# ---------------------------------------------------------------- summary

Level = Literal['jeju', 'sigungu', 'area', 'dong']


class Scope(CamelModel):
    sigungu: str = Field(description='정리된 시 조건')
    area: str = Field(description='정리된 권역 조건')
    dong: str = Field(description='정리된 읍면동 조건')
    level: Level = Field(description='지역 단계: jeju(제주 전체) / sigungu / area / dong')
    label: str = Field(description='지역 이름. 예) 제주 전체, 서귀포시 서부지역, 안덕면')
    compare_area: str | None = Field(description='읍면동을 골랐을 때 비교 대상이 되는 권역. 그 밖에는 null')
    year: str = Field(description='연도(YYYY)')
    year_label: str = Field(description='연도 표시. 예) 2025년, 2026년 1~9월')
    months_in_year: int = Field(description='그 연도에 자료가 있는 달 수')
    prev_year_label: str | None = Field(description='비교하는 전년 표시. 예) 2025년 1~9월. 전년 자료가 없으면 null')
    industry: str = Field(description='업종 조건')
    industry_label: str = Field(description='업종 표시. 예) 모든 업종, 음식점업')


class TypeValue(CamelModel):
    visitor_type: str = Field(description='방문객 유형')
    amount: int | None = Field(description='소비금액(원). 자료가 없으면 null')
    growth: float | None = Field(description='전년 같은 기간 대비 증감률(%). 비교할 수 없으면 null(Q14)')


class RankedName(CamelModel):
    name: str = Field(description='이름(업종 또는 읍면동)')
    amount: int = Field(description='소비금액(원). 이상치 셀 제외')
    share: float | None = Field(default=None, description='비중(%). 이상치를 뺀 합계 대비')
    rank: int | None = Field(default=None, description='순위(1부터)')
    rank_of: int | None = Field(default=None, description='순위를 매긴 대상 수')


class Kpi(CamelModel):
    total: int | None = Field(description='소비금액(원). 이상치 포함')
    prev: int | None = Field(description='전년 같은 달들의 소비금액(원)')
    growth: float | None = Field(description='전년 대비 증감률(%)')
    by_type: list[TypeValue] = Field(description='방문객 유형별 금액과 증감률')
    tourist_share: float | None = Field(description='관광객(내국인 + 외국인) 소비 비중(%)')
    top_industry: RankedName | None = Field(description='소비가 가장 많은 업종(이상치 제외, 30건 미만 제외). 업종이 전체일 때만')
    top_dong: RankedName | None = Field(description='업종을 골랐을 때: 읍면동 전체면 소비 최다 읍면동, 읍면동을 골랐으면 그 읍면동의 권역 내 순위')


class MonthValue(CamelModel):
    year_month: str = Field(description='월(YYYYMM)')
    amount: int | None = Field(description='금액(원)')
    growth: float | None = Field(default=None, description='전년 같은 달 대비 증감률(%)')


class TrendSeries(CamelModel):
    visitor_type: str = Field(description='방문객 유형')
    amounts: list[int | None] = Field(description='월별 소비금액(원). 자료가 없는 달은 null')
    outliers: list[bool] = Field(description='그 달에 단발성 고액 결제 의심 셀이 포함됐는지')
    latest: MonthValue | None = Field(description='자료가 있는 마지막 달과 전년 같은 달 대비 증감률')


class Takeaways(CamelModel):
    latest: MonthValue = Field(description='기준월의 전체 소비(이상치 포함)와 전년 같은 달 대비 증감률')
    peak: MonthValue | None = Field(description='고른 연도에서 소비가 가장 많은 달(이상치 제외, 30건 미만 제외)')
    low: MonthValue | None = Field(description='고른 연도에서 소비가 가장 적은 달(이상치 제외, 30건 미만 제외)')


class ShareRow(CamelModel):
    label: str = Field(description='행 이름(방문객 유형, 권역 또는 읍면동)')
    path: dict[str, str] | None = Field(default=None, description='누르면 이동할 지역 조건. 예) {"area": "제주시 동지역"}')
    parts: list[int | None] = Field(description='구성 금액(원). type_share 는 업종 5개 순서, region_share 는 방문객 유형 3개 순서')
    total: int = Field(description='parts 합계(원)')
    active: bool = Field(default=False, description='지금 고른 지역이면 true')


class RegionShare(CamelModel):
    title: str = Field(description='비교 제목. 예) 제주 전체 권역(제공처 구분), 서귀포시 서부지역 읍면동')
    rows: list[ShareRow] = Field(description='비교 행')


class IndexItem(CamelModel):
    name: str = Field(description='읍면동 이름')
    value: float = Field(description='방문 대비 소비 지수(제주 평균 = 100)')
    rank: int = Field(description='순위(1부터)')


class IndexResult(CamelModel):
    blocked: bool = Field(description='계산하지 않는 조건이면 true(외국인은 2023년 이전)')
    items: list[IndexItem] = Field(description='상위 10곳. 고른 읍면동이 10위 밖이면 끝에 붙인다')
    count: int = Field(description='지수를 계산한 읍면동 수')


class IndexPair(CamelModel):
    domestic: IndexResult = Field(description='내국인 관광객 기준')
    foreign: IndexResult = Field(description='외국인 관광객 기준(숙박업 제외)')


class TableCell(CamelModel):
    amount: int | None = Field(description='소비금액(원). 원본에 없으면 null')
    use_count: int = Field(description='이용건수')
    sample: Literal['ok', 'small', 'very_small'] = Field(description='표본: ok(30건 이상) / small(10~29건) / very_small(10건 미만)')
    outlier: bool = Field(description='단발성 고액 결제 의심 셀 포함 여부')


class TableRow(CamelModel):
    dong: str = Field(description='읍면동 이름')
    active: bool = Field(description='지금 고른 읍면동이면 true')
    cells: list[TableCell] = Field(description='도민, 내국인 관광객, 외국인 관광객, 합계 순서')


class MapZone(CamelModel):
    name: str = Field(description='구역 이름(options.zones 순서)')
    parts: list[int | None] = Field(description='방문객 유형 3개 순서의 소비금액(원)')
    total: int | None = Field(description='parts 합계(원). 자료가 없으면 null')
    use_count: int = Field(description='이용건수')
    outlier: bool = Field(description='단발성 고액 결제 의심 셀 포함 여부')


class MapDong(CamelModel):
    name: str = Field(description='읍면동 이름')
    zone: str = Field(description='속한 구역 이름')
    parts: list[int | None] = Field(description='방문객 유형 3개 순서의 소비금액(원)')
    total: int | None = Field(description='parts 합계(원). 자료가 없으면 null')
    in_scope: bool = Field(description='지금 고른 지역(시·권역·읍면동)에 들어가면 true')


class MapResult(CamelModel):
    zones: list[MapZone] = Field(description='구역 8개. 지역 조건과 상관없이 제주 전체(연도·업종 조건은 적용)')
    dongs: list[MapDong] = Field(description='읍면동 43개(options.dongs 순서)')


class VisitorTakeaways(CamelModel):
    year_month: str | None = Field(description='두 방문객 자료가 모두 있는 마지막 달')
    domestic: MonthValue | None = Field(description='내국인 방문객(명)과 전년 같은 달 대비 증감률')
    foreign: MonthValue | None = Field(description='외국인 방문객(명)과 전년 같은 달 대비 증감률')
    foreign_share: float | None = Field(description='방문객 중 외국인 비중(%)')
    foreign_share_diff: float | None = Field(description='전년 같은 달 대비 외국인 비중 차이(%p)')


class Visitors(CamelModel):
    domestic: list[int | None] = Field(description='월별 내국인 방문객(명, SKT 방문 추정치·연인원)')
    foreign: list[int | None] = Field(description='월별 외국인 방문객(명)')
    foreign_share: list[float | None] = Field(description='월별 외국인 비중(%)')
    takeaways: VisitorTakeaways = Field(description='방문객 핵심 숫자')


class SummaryResult(CamelModel):
    scope: Scope = Field(description='정리된 조회 조건과 표시 이름')
    kpi: Kpi = Field(description='핵심 지표 4개')
    trend: list[TrendSeries] = Field(description='방문객 유형별 월별 소비(업종 조건 적용)')
    takeaways: Takeaways = Field(description='소비 추이 핵심 숫자 3개')
    type_share: list[ShareRow] = Field(description='방문객 유형별 업종 구성(업종 조건과 상관없이 5개 업종)')
    region_share: RegionShare = Field(description='하위 지역 비교(합계 + 방문객 유형 구성)')
    index: IndexPair = Field(description='방문 대비 소비 지수(제주 평균 = 100)')
    table: list[TableRow] = Field(description='읍면동 × 방문객 유형 소비금액 표, 합계가 큰 순서')
    map: MapResult = Field(description='제주 지도: 해안·중산간·부속 섬 구역별 소비금액(지역 조건 무시, 고른 지역은 inScope 로 표시)')
    visitors: Visitors = Field(description='월별 방문객 추이(SKT 방문 추정치)')
    outlier_in_scope: int = Field(description='조건(지역·연도·업종) 안의 이상치 의심 셀 수')


# ---------------------------------------------------------------- overview (분석 기간 전체)

class OverviewScope(CamelModel):
    sigungu: str = Field(description='정리된 시 조건')
    area: str = Field(description='정리된 권역 조건')
    dong: str = Field(description='정리된 읍면동 조건')
    level: Level = Field(description='지역 단계: jeju / sigungu / area / dong')
    label: str = Field(description='지역 이름. 예) 제주 전체, 안덕면')
    compare_area: str | None = Field(description='읍면동을 골랐을 때 상위 읍면동 순위를 매기는 권역. 그 밖에는 null')
    industry: str = Field(description='업종 조건')
    industry_label: str = Field(description='업종 표시. 예) 모든 업종, 음식점업')
    period_label: str = Field(description='기간 표시. 분석 기간 전체면 예) 2020.01~2026.09, 연도를 고르면 예) 2023년, 2026년 1~9월')
    year: str | None = Field(description='고른 연도(YYYY). 분석 기간 전체면 null')


class YearAmount(CamelModel):
    year: str = Field(description='연도(YYYY). monthly 에서는 연월(YYYYMM)')
    label: str = Field(description='표시. 예) 2025년, 2026년 1~9월. monthly 에서는 예) 1월')
    months: int = Field(description='자료가 있는 달 수(monthly 는 1)')
    by_type: list[int | None] = Field(description='방문객 유형 3개 순서의 소비금액(원). 이상치 포함')
    total: int | None = Field(description='by_type 합계(원)')


class PeriodBlock(CamelModel):
    label: str = Field(description='기간 표시. 예) 2020~2025년, 2026년 1~9월')
    years: list[str] = Field(description='이 기간에 든 연도(YYYY)')
    total: int | None = Field(description='소비금액(원). 이상치 포함')
    by_type: list[TypeValue] = Field(description='방문객 유형별 금액. growth 는 partial·selected 만 전년 같은 달 대비, 완결된 해 묶음(full)은 null')
    prev_label: str | None = Field(default=None, description='비교한 전년 같은 기간. 예) 2025년 1~9월. partial·selected 만(첫 해는 null)')
    prev_total: int | None = Field(default=None, description='전년 같은 기간 소비금액(원). partial·selected 만')
    growth: float | None = Field(default=None, description='전년 같은 기간 대비 증감률(%). partial·selected 만')
    type_share: list[ShareRow] = Field(description='방문객 유형별 업종 구성(업종 조건과 상관없이 5개 업종)')
    top_dongs: list[list[RankedName]] = Field(description='방문객 유형 3개 순서로, 소비가 많은 읍면동 상위 5곳(이상치 제외, 이용건수 30건 미만 제외). '
                                                         '읍면동을 골랐으면 그 권역 안 순위이고, 고른 읍면동이 5위 밖이면 끝에 붙인다')


class OverviewResult(CamelModel):
    scope: OverviewScope = Field(description='정리된 조회 조건과 표시 이름')
    total: int | None = Field(description='기간(분석 기간 전체 또는 고른 연도) 소비금액(원)')
    by_type: list[int | None] = Field(description='기간 안 방문객 유형 3개 순서의 소비금액(원)')
    years: list[YearAmount] = Field(description='연도별 방문객 유형 소비금액(연도를 골라도 모든 연도). 마지막 해는 자료가 있는 달까지만')
    full: PeriodBlock | None = Field(description='분석 기간 전체일 때: 12개월이 모두 있는 해들의 묶음(예: 2020~2025년). 연도를 고르면 null')
    partial: PeriodBlock | None = Field(description='분석 기간 전체일 때: 12개월이 안 되는 마지막 해(예: 2026년 1~9월). 모든 해가 12개월이거나 연도를 고르면 null')
    selected: PeriodBlock | None = Field(default=None, description='연도를 골랐을 때 그 해(전년 같은 달 대비 포함). 분석 기간 전체면 null')
    monthly: list[YearAmount] | None = Field(default=None, description='연도를 골랐을 때 그 해의 월별 방문객 유형 소비금액. 분석 기간 전체면 null')
    map: MapResult = Field(description='기간 합계의 제주 지도(지역 조건과 상관없이 제주 전체, 업종 조건은 적용, 고른 지역은 inScope)')
