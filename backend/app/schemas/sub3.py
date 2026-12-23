"""sub3 점포·경쟁 강도 요청·응답 모델.

응답 JSON 은 카멜케이스로 나간다(CamelModel). 설계: docs/01_서비스기획_아키텍처설계서/sub3.md 5절.
비중(share)은 0~1 비율이고, 화면에서 %로 바꿔 보여 준다.
"""

from typing import Literal

from pydantic import Field

from app.schemas.common import CamelModel, ChatRequest, ConditionModel

# 분석 구분: general(일반 상권형), specialized(전문·사무서비스형)
Segment = Literal['general', 'specialized']


# ---------------------------------------------------------------- 요청

class Sub3Condition(ConditionModel):
    """조회 조건. summary·insight 의 쿼리 파라미터와 chat 요청 본문이 같은 이름을 쓴다.

    ConditionModel(공통)이 깨진 유니코드를 '?' 로 바꿔 받는다. 앞뒤 공백도 지우고 받는다(팀 결정 C3, SPEC_common.md C10).
    그 밖에는 이름이 목록과 정확히 같아야 한다(가운데 공백은 그대로라 없는 이름).
    """

    segment: Segment = Field(default='general', description='분석 구분: general(일반 상권형) / specialized(전문·사무서비스형)')
    region: str = Field(default='전체', description='시·군: 전체 / 제주시 / 서귀포시')
    industry: str = Field(default='전체', description='업종 묶음 이름(예: 음식). 전체면 모든 업종')
    dong: str = Field(default='전체', description='읍면동 이름. 전체면 시·군 전체')


class Sub3ChatRequest(ChatRequest, Sub3Condition):
    """「AI에게 질문하기」 요청: 공통 대화 필드(messages) + 조회 조건."""


# ---------------------------------------------------------------- options

class SegmentOption(CamelModel):
    code: Segment = Field(description='구분 코드')
    name: str = Field(description='구분 이름(예: 일반 상권형)')
    industries: list[str] = Field(description='이 구분에 속한 업종 묶음 이름(점포 수 많은 순)')


class DongOption(CamelModel):
    name: str = Field(description='읍면동 이름')
    sigungu: str = Field(description='소속 시·군(제주시 / 서귀포시)')


class OptionsResult(CamelModel):
    year_month: str = Field(description='데이터 기준월(YYYYMM). 최신 스냅샷 하나뿐이라 월별 추이는 없음')
    segments: list[SegmentOption] = Field(description='분석 구분과 구분별 업종 묶음')
    regions: list[str] = Field(description='시·군 선택지(전체 포함)')
    dongs: list[DongOption] = Field(description='읍면동 선택지. 점포가 있는 읍면동만')


# ---------------------------------------------------------------- summary

class CountItem(CamelModel):
    name: str = Field(description='항목 이름(업종 묶음, 세부 업종 또는 읍면동)')
    value: int = Field(description='점포 수')


class MinStores(CamelModel):
    """쏠림 지수에서 점포가 너무 적은 칸을 빼는 기준(설정 값). 화면 캡션에 그대로 쓴다."""

    applied: int = Field(description='이번 조건에 적용한 기준. 이 값보다 점포가 적은 읍면동 × 업종 칸은 쏠림 지수에서 제외')
    all_industries: int = Field(description='업종을 고르지 않았을 때의 기준')
    selected_industry: int = Field(description='업종을 골랐을 때의 기준')


class Kpi(CamelModel):
    total_count: int = Field(description='조건에 맞는 점포 수(중복 제외)')
    top_item: CountItem | None = Field(description='최다 업종(업종을 골랐으면 최다 세부 업종). 점포가 없으면 null')
    top_dong: CountItem | None = Field(description='점포가 가장 많은 읍면동. 점포가 없으면 null')
    dong_rank: int | None = Field(description='읍면동을 골랐을 때 제주 전체 읍면동 중 점포 수 순위. 안 골랐으면 null')
    dong_rank_total: int | None = Field(description='순위를 매긴 읍면동 수. dong_rank 가 null 이면 null')


class HeatmapCell(CamelModel):
    dong: str = Field(description='읍면동 이름')
    industry: str = Field(description='업종 묶음 이름')
    count: int = Field(description='점포 수')
    share: float = Field(description='동네 전체 점포 중 이 업종의 비중(0~1). 선택한 구분 안에서 계산')
    index: float = Field(description='쏠림 지수: 이 비중 ÷ 제주 전체에서 이 업종의 비중. 1.0이 제주 평균')
    reliable: bool = Field(description='점포 수가 최소 기준(minStores.applied) 이상이라 쏠림 지수를 믿고 볼 수 있으면 true')


class Heatmap(CamelModel):
    dongs: list[str] = Field(description='행: 점포가 많은 상위 10개 읍면동(많은 순)')
    industries: list[str] = Field(description='열: 업종 묶음')
    cells: list[HeatmapCell] = Field(description='동 × 업종 값. 점포가 없는 칸은 포함하지 않음')


class ConcentrationItem(CamelModel):
    dong: str = Field(description='읍면동 이름')
    industry: str = Field(description='업종 묶음 이름(업종을 골랐으면 그 업종)')
    index: float = Field(description='쏠림 지수(입지계수) = 동네 안 업종 비중 ÷ 제주 전체 업종 비중. 1.0 이 제주 평균')
    share: float = Field(description='동네 안 업종 비중(0~1)')
    base_share: float = Field(description='제주 전체 업종 비중(0~1). 선택한 구분 안에서 계산')
    count: int = Field(description='점포 수')


class SummaryResult(CamelModel):
    year_month: str = Field(description='데이터 기준월(YYYYMM)')
    segment: Segment = Field(description='적용한 분석 구분')
    segment_name: str = Field(description='분석 구분 이름')
    region: str = Field(description='적용한 시·군')
    industry: str = Field(description='적용한 업종 묶음')
    dong: str = Field(description='적용한 읍면동')
    min_stores: MinStores = Field(description='쏠림 지수에서 작은 표본을 빼는 기준')
    kpi: Kpi = Field(description='KPI 카드 값')
    industry_chart: list[CountItem] = Field(description='업종별 점포 수. 업종을 골랐으면 세부 업종(상위 8개)')
    dong_chart: list[CountItem] = Field(description='읍면동별 점포 수 상위 10')
    heatmap: Heatmap = Field(description='동 × 업종 비중 히트맵')
    concentration: list[ConcentrationItem] = Field(description='쏠림 지수 상위(기준 미만 칸 제외, 지수 큰 순)')
