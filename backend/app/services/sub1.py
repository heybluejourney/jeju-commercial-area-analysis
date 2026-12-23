"""sub1 지역별 방문객 소비: 집계(calc_summary)와 AI 인사이트·질문하기.

흐름: routers/sub1.py → 이 파일 → repositories/sub1.py(GROUP BY 합계만 가져온다)
설계: docs/01_서비스기획_아키텍처설계서/sub1.md (Q1~Q15, 5.7 API 계약)

계산 규칙 (화면 샘플 어댑터 frontend/js/sub1/sampleAdapter.js 와 같은 규칙이다. 한쪽을 고치면 다른 쪽도 고친다)
- 금액은 원, 인원은 명. 값이 없으면 None(자료 없음). 0 으로 채우지 않는다 (Q7)
- 합계는 있는 셀만 더한다. 이상치 셀도 합계에는 포함한다 (Q6)
- 순위·최고/최저: 이상치 셀을 빼고, 순위를 매기는 단위의 합산 이용건수가 30건 미만이면 뺀다 (Q6, Q15)
- 증감률: 있는 셀끼리 더한 합계로 비교하고, 비교하는 두 기간 중 한쪽이 없거나 건수가 10건 미만이면 None (Q14)
- 2026년처럼 12개월이 안 되는 해는 전년도 같은 달끼리 비교한다 (Q2)
- 방문 대비 소비 지수 = (읍면동 소비 ÷ 같은 달들의 방문객) ÷ (제주 전체 같은 값) × 100.
  이상치 셀 제외, 외국인은 숙박업 제외·2023년 이후, 도민은 계산하지 않는다 (Q3, Q4)
"""

from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.common import ai_client
from app.common.chat import build_chat_prompt, create_chat_answer
from app.common.insight import create_insight_cached
from app.common.prompt import build_prompt
from app.core.database import read_then_release
from app.models.sub1 import AREA_ORDER, INDUSTRIES, VISITOR_TYPES, ZONES
from app.repositories import sub1 as repo
from app.schemas.common import ChatMessage
from app.schemas.sub1 import (
    ALL,
    DongOption,
    IndexItem,
    IndexPair,
    IndexResult,
    Kpi,
    MapDong,
    MapResult,
    MapZone,
    MonthValue,
    OptionsResult,
    OverviewResult,
    OverviewScope,
    PeriodBlock,
    RankedName,
    RegionShare,
    Scope,
    ShareRow,
    SummaryResult,
    Sub1Condition,
    Sub1RegionCondition,
    TableCell,
    TableRow,
    Takeaways,
    TrendSeries,
    TypeValue,
    Visitors,
    VisitorTakeaways,
    YearAmount,
    ZoneOption,
)

DOWNLOADED_AT = '2026-12-08'   # 원본(제주관광빅데이터플랫폼 CSV)을 내려받은 날. 원본을 다시 받으면 바꾼다
COVID_FROM, COVID_TO = '202002', '202212'   # Q1
MIN_COUNT = 30           # Q8, Q15
VERY_SMALL_COUNT = 10    # Q8, Q14
INDEX_FOREIGN_FROM = '2023'   # Q4
TOP_N = 10
TOP_DONGS = 5   # overview 의 유형별 상위 읍면동 수
LODGING = '숙박업'
T_RESIDENT, T_DOMESTIC, T_FOREIGN = VISITOR_TYPES

ROLE = '제주 관광 소비 데이터 분석가'
TOPIC = '제주 지역별(읍/면/동) 도민·내국인 관광객·외국인 관광객 카드 소비 동향'
FOCUS = [
    '분석 기간 전체의 연도별 흐름(완결된 해는 1~12월 전체로, 12개월이 안 되는 마지막 해는 전년 같은 달과만 비교)',
    '방문객 유형별 소비 규모와 전년 대비 증감',
    '소비가 많은 읍면동과 방문 대비 소비 지수가 높은 읍면동',
    '해안·중산간·부속 섬 구역별 소비 차이(구역은 읍면동을 생활권 위치로 묶은 것이라 한 읍면동 안의 해안·산간은 나누지 않는다)',
    '해석 주의: 외국인 숙박업에는 카지노·리조트 결제가 섞일 수 있다',
    '해석 주의: 2020-02~2022-12 는 코로나 기간이라 외국인 증감률이 크게 흔들린다',
    '해석 주의: 방문객 수는 SKT 방문 추정치(연인원)라 1인당 소비가 아니다. 상관을 원인으로 단정하지 않는다',
    # AI 서버는 긴 답을 중간에 자른다(잘리면 JSON 이 깨져 parsed=false). 분량을 정해 준다
    '답변 분량: summary 는 3문장 이내, risks·actions 는 각 3개 이내로 항목마다 한 문장(80자 안팎)으로 쓴다. 답변 전체는 3800자를 넘기지 않는다',
]


# ---------------------------------------------------------------- 계산 규칙 (테스트 대상)

def sum_present(values) -> int | None:
    """있는 값만 더한다. 하나도 없으면 None(자료 없음, Q7)."""
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def growth(now: float | None, before: float | None, now_count: int | None = None, before_count: int | None = None) -> float | None:
    """전년 대비 증감률(%). 한쪽이 없거나 0 이거나, 한쪽 건수가 10건 미만이면 None (Q7, Q14)."""
    if now is None or before is None or before == 0:
        return None
    for count in (now_count, before_count):
        if count is not None and count < VERY_SMALL_COUNT:
            return None
    return (now / before - 1) * 100


def sample_level(count: int) -> str:
    """표본 크기 표시 (Q8): 10건 미만 very_small, 30건 미만 small."""
    if count < VERY_SMALL_COUNT:
        return 'very_small'
    if count < MIN_COUNT:
        return 'small'
    return 'ok'


def _same_name(key: str) -> str:
    return key


def rank_items(items: list[tuple[str, int | None, int]], name_of=_same_name) -> list[tuple[str, int]]:
    """(키, 이상치를 뺀 금액, 합산 이용건수) → 순위 대상만 금액이 큰 순서로 (Q6, Q15).

    금액이 같으면 이름 오름차순(가나다순, 달은 이른 달)이다(2026-12-22 팀 결정). name_of 는 키(읍면동 코드 등)를 이름으로 바꾼다.
    """
    ranked = [(key, amount) for key, amount, count in items if amount is not None and count >= MIN_COUNT]
    return sorted(ranked, key=lambda item: (-item[1], name_of(item[0])))


def calc_index(amounts: dict[str, dict[str, int]], visitors: dict[str, dict[str, int]], counts: dict[str, int],
               candidates: list[str], name_of=_same_name) -> list[tuple[str, float]]:
    """방문 대비 소비 지수(제주 평균 = 100)를 큰 순서로 돌려준다. 지수가 같으면 이름 오름차순(name_of 로 코드 → 이름).

    amounts: 읍면동 → 월 → 소비금액(이상치 제외). 자료가 없는 달은 키가 없다.
    visitors: 읍면동 → 월 → 방문객. 분모에는 소비금액이 있는 달의 방문객만 넣어 분자와 기간을 맞춘다.
    counts: 읍면동 → 합산 이용건수. 30건 미만은 순위에서 뺀다.
    candidates: 순위를 매길 읍면동 코드.
    """
    totals = {}
    for code, by_month in amounts.items():
        people = sum(visitors.get(code, {}).get(month) or 0 for month in by_month)
        totals[code] = (sum(by_month.values()), people)
    all_amount = sum(amount for amount, people in totals.values() if people)
    all_people = sum(people for _, people in totals.values())
    if not all_amount or not all_people:
        return []
    base = all_amount / all_people
    result = []
    for code in candidates:
        if code not in totals or counts.get(code, 0) < MIN_COUNT:
            continue
        amount, people = totals[code]
        if people:
            result.append((code, amount / people / base * 100))
    return sorted(result, key=lambda item: (-item[1], name_of(item[0])))


# ---------------------------------------------------------------- 조건 정리

@dataclass
class Context:
    months: list[str]
    years: list[str]
    regions: list            # CommonRegion, 권역 → 코드 순서
    by_code: dict
    by_name: dict

    def name_of(self, code: str) -> str:
        """읍면동 코드 → 이름. 순위에서 값이 같을 때 이름 오름차순으로 정렬하는 데 쓴다."""
        return self.by_code[code].emd_name


@dataclass
class Resolved:
    scope: Scope
    scope_codes: list[str]
    compare_codes: list[str]
    year_months: list[str]
    prev_months: list[str]
    industries: list[str] | None


def _not_found(message: str):
    # 안내에 사용자가 보낸 값을 넣으므로, 짝이 맞지 않는 유니코드는 '?' 로 바꾼다(그대로 두면 응답을 만들 때 500)
    return HTTPException(status_code=404, detail=ai_client.clean_text(message))


def _context(session: Session) -> Context:
    months = repo.list_year_months(session)
    regions = sorted(repo.list_regions(session), key=lambda r: (AREA_ORDER.index(r.area_name), r.adm_dong_code))
    return Context(
        months=months,
        years=sorted({month[:4] for month in months}),
        regions=regions,
        by_code={r.adm_dong_code: r for r in regions},
        by_name={r.emd_name: r for r in regions},
    )


def _months_label(year: str, months: list[str]) -> str:
    if len(months) == 12:
        return f'{year}년'
    return f'{year}년 {int(months[0][4:])}~{int(months[-1][4:])}월'


def _resolve(ctx: Context, cond: Sub1RegionCondition) -> Resolved:
    sigungu, area, dong = cond.sigungu, cond.area, cond.dong
    # 아래 단계를 고르면 위 단계를 맞춰 채운다 (읍면동 → 권역 → 시)
    if dong != ALL:
        region = ctx.by_name.get(dong)
        if region is None:
            raise _not_found(f'없는 읍면동입니다: {dong}')
        area, sigungu = region.area_name, region.sigungu_name
    elif area != ALL:
        if area not in AREA_ORDER:
            raise _not_found(f'없는 권역입니다: {area}')
        sigungu = area.split(' ')[0]
    elif sigungu != ALL and sigungu not in {r.sigungu_name for r in ctx.regions}:
        raise _not_found(f'없는 시입니다: {sigungu}')
    if cond.industry != ALL and cond.industry not in INDUSTRIES:
        raise _not_found(f'없는 업종입니다: {cond.industry}')
    year = getattr(cond, 'year', None) or ctx.years[-1]   # overview 조건(Sub1RegionCondition)에는 연도가 없다
    if year not in ctx.years:
        raise _not_found(f'자료가 없는 연도입니다: {year}')

    def matches(r):
        return ((sigungu == ALL or r.sigungu_name == sigungu) and (area == ALL or r.area_name == area)
                and (dong == ALL or r.emd_name == dong))

    scope_codes = [r.adm_dong_code for r in ctx.regions if matches(r)]
    compare_codes = scope_codes if dong == ALL else [r.adm_dong_code for r in ctx.regions if r.area_name == area]
    year_months = [m for m in ctx.months if m.startswith(year)]
    prev_year = str(int(year) - 1)
    prev_months = [f'{prev_year}{m[4:]}' for m in year_months if f'{prev_year}{m[4:]}' in ctx.months]

    level = 'dong' if dong != ALL else 'area' if area != ALL else 'sigungu' if sigungu != ALL else 'jeju'
    label = dong if dong != ALL else area if area != ALL else sigungu if sigungu != ALL else '제주 전체'
    scope = Scope(
        sigungu=sigungu, area=area, dong=dong, level=level, label=label,
        compare_area=area if dong != ALL else None,
        year=year, year_label=_months_label(year, year_months), months_in_year=len(year_months),
        prev_year_label=_months_label(prev_year, prev_months) if prev_months else None,
        industry=cond.industry, industry_label='모든 업종' if cond.industry == ALL else cond.industry,
    )
    return Resolved(scope, scope_codes, compare_codes, year_months, prev_months,
                    None if cond.industry == ALL else [cond.industry])


# ---------------------------------------------------------------- options

def get_options(session: Session) -> OptionsResult:
    ctx = _context(session)
    return OptionsResult(
        base_ym=ctx.months[-1],
        downloaded_at=DOWNLOADED_AT,
        months=ctx.months,
        years=ctx.years,
        visitor_types=list(VISITOR_TYPES),
        industries=list(INDUSTRIES),
        areas=list(AREA_ORDER),
        dongs=[DongOption(code=r.adm_dong_code, name=r.emd_name, sigungu=r.sigungu_name, area=r.area_name) for r in ctx.regions],
        zones=[ZoneOption(name=name, kind=kind, dongs=list(dongs)) for name, kind, dongs in ZONES],
        outlier_cells=repo.count_outlier_cells(session),
        covid_from=COVID_FROM,
        covid_to=COVID_TO,
        min_count=MIN_COUNT,
        very_small_count=VERY_SMALL_COUNT,
        index_foreign_from=INDEX_FOREIGN_FROM,
    )


# ---------------------------------------------------------------- summary

def calc_summary(session: Session, cond: Sub1Condition) -> SummaryResult:
    """조건에 맞는 화면 데이터 전체를 계산한다. 같은 결과로 AI 인사이트 프롬프트도 만든다."""
    ctx = _context(session)
    r = _resolve(ctx, cond)
    months, ym, pm = ctx.months, r.year_months, r.prev_months

    # 1) 유형 × 월 합계 (업종 조건 적용, 이상치 포함)
    cell = {(row['year_month'], row['visitor_type']): row
            for row in repo.sum_card(session, by=('year_month', 'visitor_type'), dong_codes=r.scope_codes, industries=r.industries)}

    def amount_at(month, types=VISITOR_TYPES):
        return sum_present(cell[(month, t)]['amount'] if (month, t) in cell else None for t in types)

    def count_at(month, types=VISITOR_TYPES):
        return sum(cell[(month, t)]['use_count'] for t in types if (month, t) in cell)

    def period(month_list, types=VISITOR_TYPES):
        return sum_present(amount_at(m, types) for m in month_list), sum(count_at(m, types) for m in month_list)

    # 2) 추이
    trend = []
    for t in VISITOR_TYPES:
        amounts = [amount_at(m, (t,)) for m in months]
        last = max((i for i, value in enumerate(amounts) if value is not None), default=None)
        latest = None
        if last is not None:
            before = amounts[last - 12] if last >= 12 else None
            g = growth(amounts[last], before, count_at(months[last], (t,)), count_at(months[last - 12], (t,)) if last >= 12 else None)
            latest = MonthValue(year_month=months[last], amount=amounts[last], growth=g)
        trend.append(TrendSeries(
            visitor_type=t, amounts=amounts, latest=latest,
            outliers=[(m, t) in cell and cell[(m, t)]['outlier_count'] > 0 for m in months],
        ))

    # 3) KPI
    total, total_count = period(ym)
    prev, prev_count = period(pm) if pm else (None, None)
    by_type = []
    for t in VISITOR_TYPES:
        now, now_count = period(ym, (t,))
        before, before_count = period(pm, (t,)) if pm else (None, None)
        by_type.append(TypeValue(visitor_type=t, amount=now, growth=growth(now, before, now_count, before_count)))
    tourist = (by_type[1].amount or 0) + (by_type[2].amount or 0)

    top_industry = None
    if cond.industry == ALL:
        ex = {row['industry_name']: row['amount'] for row in repo.sum_card(
            session, by=('industry_name',), year_months=ym, dong_codes=r.scope_codes, exclude_outlier=True)}
        counts = {row['industry_name']: row['use_count'] for row in repo.sum_card(
            session, by=('industry_name',), year_months=ym, dong_codes=r.scope_codes)}
        ranked = rank_items([(name, ex.get(name), counts.get(name, 0)) for name in INDUSTRIES])
        ex_total = sum_present(ex.values())
        if ranked:
            name, amount = ranked[0]
            top_industry = RankedName(name=name, amount=amount, share=amount / ex_total * 100 if ex_total else None,
                                      rank=1, rank_of=len(ranked))

    # 4) 읍면동 × 유형 (표·지역 비교·읍면동 순위·지도에 함께 쓴다). 지도는 지역 조건과 상관없이 43곳 전체가 필요하다.
    dt = {(row['adm_dong_code'], row['visitor_type']): row for row in repo.sum_card(
        session, by=('adm_dong_code', 'visitor_type'), year_months=ym, industries=r.industries)}
    dong_count = defaultdict(int)
    for (code, _), row in dt.items():
        dong_count[code] += row['use_count']

    top_dong = None
    if cond.industry != ALL:
        rank_pool = r.scope_codes if cond.dong == ALL else r.compare_codes
        ex = {row['adm_dong_code']: row['amount'] for row in repo.sum_card(
            session, by=('adm_dong_code',), year_months=ym, dong_codes=rank_pool, industries=r.industries, exclude_outlier=True)}
        ranked = rank_items([(code, ex.get(code), dong_count[code]) for code in rank_pool], ctx.name_of)
        if cond.dong == ALL and ranked:
            code, amount = ranked[0]
            top_dong = RankedName(name=ctx.by_code[code].emd_name, amount=amount, rank=1, rank_of=len(ranked))
        elif cond.dong != ALL:
            selected = ctx.by_name[cond.dong].adm_dong_code
            for position, (code, amount) in enumerate(ranked, start=1):
                if code == selected:
                    top_dong = RankedName(name=cond.dong, amount=amount, rank=position, rank_of=len(ranked))

    kpi = Kpi(
        total=total, prev=prev, growth=growth(total, prev, total_count, prev_count), by_type=by_type,
        tourist_share=tourist / total * 100 if total else None, top_industry=top_industry, top_dong=top_dong,
    )

    # 5) 핵심 숫자: 기준월 전체 소비, 고른 연도의 최고·최저 달
    base_index = len(months) - 1
    before_index = base_index - 12
    latest = MonthValue(
        year_month=months[base_index], amount=amount_at(months[base_index]),
        growth=growth(amount_at(months[base_index]), amount_at(months[before_index]) if before_index >= 0 else None,
                      count_at(months[base_index]), count_at(months[before_index]) if before_index >= 0 else None),
    )
    month_ex = {row['year_month']: row['amount'] for row in repo.sum_card(
        session, by=('year_month',), year_months=ym, dong_codes=r.scope_codes, industries=r.industries, exclude_outlier=True)}
    month_ranked = rank_items([(m, month_ex.get(m), count_at(m)) for m in ym])
    # 최고·최저 달 모두 금액이 같으면 이른 달이다(동률 규칙: 이름·달 오름차순)
    low_month = min(month_ranked, key=lambda item: (item[1], item[0]), default=None)
    takeaways = Takeaways(
        latest=latest,
        peak=MonthValue(year_month=month_ranked[0][0], amount=month_ranked[0][1]) if month_ranked else None,
        low=MonthValue(year_month=low_month[0], amount=low_month[1]) if low_month else None,
    )

    # 6) 방문객 유형별 업종 구성 (업종 조건과 상관없이 5개 업종)
    ti = {(row['visitor_type'], row['industry_name']): row['amount'] for row in repo.sum_card(
        session, by=('visitor_type', 'industry_name'), year_months=ym, dong_codes=r.scope_codes)}
    type_share = []
    for t in VISITOR_TYPES:
        parts = [ti.get((t, name)) for name in INDUSTRIES]
        type_share.append(ShareRow(label=t, parts=parts, total=sum(value or 0 for value in parts)))

    # 7) 지역 비교
    def type_parts(codes):
        parts = [sum_present(dt[(code, t)]['amount'] if (code, t) in dt else None for code in codes) for t in VISITOR_TYPES]
        return parts, sum(value or 0 for value in parts)

    level = r.scope.level
    rows = []
    if level in ('jeju', 'sigungu'):
        for area in AREA_ORDER:
            if level == 'sigungu' and not area.startswith(r.scope.sigungu):
                continue
            parts, sub_total = type_parts([x.adm_dong_code for x in ctx.regions if x.area_name == area])
            rows.append(ShareRow(label=area, path={'area': area}, parts=parts, total=sub_total))
        title = f'{r.scope.label} 권역(제공처 구분)'
    else:
        for code in r.compare_codes:
            name = ctx.by_code[code].emd_name
            parts, sub_total = type_parts([code])
            rows.append(ShareRow(label=name, path={'dong': name}, parts=parts, total=sub_total, active=name == cond.dong))
        rows.sort(key=lambda row: (-row.total, row.label))   # 합계가 같으면 이름 오름차순
        title = f'{r.scope.area} 읍면동'
    region_share = RegionShare(title=title, rows=rows)

    # 8) 읍면동 표
    def table_cell(codes, types):
        present = [dt[(c, t)] for c in codes for t in types if (c, t) in dt]
        count = sum(row['use_count'] for row in present)
        return TableCell(amount=sum_present(row['amount'] for row in present), use_count=count,
                         sample=sample_level(count), outlier=any(row['outlier_count'] > 0 for row in present))

    table = []
    for code in r.compare_codes:
        name = ctx.by_code[code].emd_name
        cells = [table_cell([code], (t,)) for t in VISITOR_TYPES] + [table_cell([code], VISITOR_TYPES)]
        table.append(TableRow(dong=name, active=name == cond.dong, cells=cells))
    table.sort(key=lambda row: (-(row.cells[-1].amount or 0), row.dong))   # 합계가 같으면 이름 오름차순

    # 8-1) 지도: 해안·중산간·부속 섬 구역(지역 조건 무시, 고른 지역은 in_scope)
    map_result = _build_map(ctx, dt, r.scope_codes)

    # 9) 방문 대비 소비 지수
    index = _calc_index_pair(session, ctx, r)

    # 10) 방문객
    visitors = _calc_visitors(session, ctx, r)

    outlier_in_scope = sum(cell[(m, t)]['outlier_count'] for m in ym for t in VISITOR_TYPES if (m, t) in cell)
    return SummaryResult(scope=r.scope, kpi=kpi, trend=trend, takeaways=takeaways, type_share=type_share,
                         region_share=region_share, index=index, table=table,
                         map=map_result, visitors=visitors,
                         outlier_in_scope=outlier_in_scope)


def _build_map(ctx: Context, dt: dict, scope_codes: list[str]) -> MapResult:
    """읍면동 × 유형 합계(dt: (코드, 유형) → sum_card 행)로 제주 지도(구역 8개 + 읍면동 43곳)를 만든다. summary·overview 가 함께 쓴다."""
    in_scope = set(scope_codes)
    code_of = {x.emd_name: x.adm_dong_code for x in ctx.regions}
    zone_of = {dong: name for name, _, dongs in ZONES for dong in dongs}

    map_dongs = []
    for x in ctx.regions:
        parts = [dt[(x.adm_dong_code, t)]['amount'] if (x.adm_dong_code, t) in dt else None for t in VISITOR_TYPES]
        map_dongs.append(MapDong(name=x.emd_name, zone=zone_of[x.emd_name], parts=parts, total=sum_present(parts),
                                 in_scope=x.adm_dong_code in in_scope))
    map_zones = []
    for name, _, dongs in ZONES:
        codes = [code_of[dong] for dong in dongs]
        rows = [dt[(c, t)] for c in codes for t in VISITOR_TYPES if (c, t) in dt]
        parts = [sum_present(dt[(c, t)]['amount'] if (c, t) in dt else None for c in codes) for t in VISITOR_TYPES]
        map_zones.append(MapZone(name=name, parts=parts, total=sum_present(parts),
                                 use_count=sum(row['use_count'] for row in rows),
                                 outlier=any(row['outlier_count'] > 0 for row in rows)))
    return MapResult(zones=map_zones, dongs=map_dongs)


# ---------------------------------------------------------------- overview (분석 기간 전체)

def _period_text(months: list[str]) -> str:
    return f'{months[0][:4]}.{months[0][4:]}~{months[-1][:4]}.{months[-1][4:]}'


def calc_overview(session: Session, cond: Sub1RegionCondition) -> OverviewResult:   # cond 는 Sub1OverviewCondition(연도 선택) 도 받는다
    """분석 기간 전체(예: 2020.01~2026.09)를 연도별로 나눠 계산한다. 연도(cond.year)를 주면 그 해만 계산한다.

    - 12개월이 모두 있는 해들(full, 예: 2020~2025년)은 1~12월 전체로 묶고,
      12개월이 안 되는 마지막 해(partial, 예: 2026년 1~9월)는 따로 두고 전년 같은 달과만 비교한다(Q2).
    - 합계는 이상치 포함, 상위 읍면동 순위는 이상치·30건 미만 제외(Q6, Q15). 지도는 지역 조건과 상관없이 43곳 전체.
    """
    ctx = _context(session)
    r = _resolve(ctx, cond)
    months_of = {year: [m for m in ctx.months if m.startswith(year)] for year in ctx.years}
    full_years = [year for year in ctx.years if len(months_of[year]) == 12]
    partial_year = ctx.years[-1] if len(months_of[ctx.years[-1]]) < 12 else None

    cell = {(row['year_month'], row['visitor_type']): row
            for row in repo.sum_card(session, by=('year_month', 'visitor_type'), dong_codes=r.scope_codes, industries=r.industries)}

    def amount_of(month_list, t):
        return sum_present(cell[(m, t)]['amount'] if (m, t) in cell else None for m in month_list)

    def count_of(month_list, t):
        return sum(cell[(m, t)]['use_count'] for m in month_list if (m, t) in cell)

    years = []
    for year in ctx.years:
        by_type = [amount_of(months_of[year], t) for t in VISITOR_TYPES]
        years.append(YearAmount(year=year, label=_months_label(year, months_of[year]), months=len(months_of[year]),
                                by_type=by_type, total=sum_present(by_type)))

    rank_pool = r.scope_codes if cond.dong == ALL else r.compare_codes

    def block(label: str, block_years: list[str], prev_months: list[str] | None = None, prev_label: str | None = None) -> PeriodBlock:
        ym = [m for year in block_years for m in months_of[year]]
        by_type = []
        for t in VISITOR_TYPES:
            now = amount_of(ym, t)
            g = growth(now, amount_of(prev_months, t), count_of(ym, t), count_of(prev_months, t)) if prev_months else None
            by_type.append(TypeValue(visitor_type=t, amount=now, growth=g))
        total = sum_present(item.amount for item in by_type)
        prev_total = sum_present(amount_of(prev_months, t) for t in VISITOR_TYPES) if prev_months else None
        total_growth = (growth(total, prev_total, sum(count_of(ym, t) for t in VISITOR_TYPES),
                               sum(count_of(prev_months, t) for t in VISITOR_TYPES)) if prev_months else None)

        ti = {(row['visitor_type'], row['industry_name']): row['amount'] for row in repo.sum_card(
            session, by=('visitor_type', 'industry_name'), year_months=ym, dong_codes=r.scope_codes)}
        type_share = []
        for t in VISITOR_TYPES:
            parts = [ti.get((t, name)) for name in INDUSTRIES]
            type_share.append(ShareRow(label=t, parts=parts, total=sum(value or 0 for value in parts)))

        ex = {(row['adm_dong_code'], row['visitor_type']): row['amount'] for row in repo.sum_card(
            session, by=('adm_dong_code', 'visitor_type'), year_months=ym, dong_codes=rank_pool, industries=r.industries,
            exclude_outlier=True)}
        counts = {(row['adm_dong_code'], row['visitor_type']): row['use_count'] for row in repo.sum_card(
            session, by=('adm_dong_code', 'visitor_type'), year_months=ym, dong_codes=rank_pool, industries=r.industries)}
        top_dongs = []
        for t in VISITOR_TYPES:
            ranked = rank_items([(code, ex.get((code, t)), counts.get((code, t), 0)) for code in rank_pool], ctx.name_of)
            items = [RankedName(name=ctx.by_code[code].emd_name, amount=amount, rank=rank, rank_of=len(ranked))
                     for rank, (code, amount) in enumerate(ranked, start=1)]
            shown = items[:TOP_DONGS]
            selected = next((item for item in items if item.name == cond.dong), None)
            if selected and selected not in shown:
                shown.append(selected)   # 고른 읍면동이 상위에 없으면 끝에 붙여 위치를 보여 준다
            top_dongs.append(shown)

        return PeriodBlock(label=label, years=block_years, total=total, by_type=by_type, prev_label=prev_label,
                           prev_total=prev_total, growth=total_growth, type_share=type_share, top_dongs=top_dongs)

    pick = getattr(cond, 'year', None)   # None 이면 분석 기간 전체
    if pick:
        # 연도를 고르면: 그 해 한 묶음(전년 같은 달 대비) + 월별 금액, 지도도 그 해. 검증·전년 달 계산은 _resolve 와 같다.
        ym = r.year_months
        selected = block(_months_label(pick, ym), [pick], r.prev_months or None,
                         _months_label(str(int(pick) - 1), r.prev_months) if r.prev_months else None)
        monthly = []
        for m in ym:
            by_type = [amount_of([m], t) for t in VISITOR_TYPES]
            monthly.append(YearAmount(year=m, label=f'{int(m[4:])}월', months=1, by_type=by_type, total=sum_present(by_type)))
        dt = {(row['adm_dong_code'], row['visitor_type']): row for row in repo.sum_card(
            session, by=('adm_dong_code', 'visitor_type'), year_months=ym, industries=r.industries)}
        scope = OverviewScope(
            sigungu=r.scope.sigungu, area=r.scope.area, dong=r.scope.dong, level=r.scope.level, label=r.scope.label,
            compare_area=r.scope.compare_area, industry=r.scope.industry, industry_label=r.scope.industry_label,
            period_label=selected.label, year=pick,
        )
        return OverviewResult(scope=scope, total=selected.total, by_type=[item.amount for item in selected.by_type],
                              years=years, full=None, partial=None, selected=selected, monthly=monthly,
                              map=_build_map(ctx, dt, r.scope_codes))

    full = None
    if full_years:
        contiguous = int(full_years[-1]) - int(full_years[0]) + 1 == len(full_years)
        # 가운데 해가 12개월이 안 되면 묶음에서 빠지므로, 범위(2020~2025년)로 쓰지 않고 해를 나열해 빠진 해가 드러나게 한다
        full_label = (f'{full_years[0]}~{full_years[-1]}년' if len(full_years) > 1 and contiguous
                      else '·'.join(full_years) + '년')
        full = block(full_label, full_years)
    partial = None
    if partial_year:
        ym = months_of[partial_year]
        prev_year = str(int(partial_year) - 1)
        prev_months = [f'{prev_year}{m[4:]}' for m in ym if f'{prev_year}{m[4:]}' in ctx.months]
        partial = block(_months_label(partial_year, ym), [partial_year], prev_months or None,
                        _months_label(prev_year, prev_months) if prev_months else None)

    dt = {(row['adm_dong_code'], row['visitor_type']): row for row in repo.sum_card(
        session, by=('adm_dong_code', 'visitor_type'), industries=r.industries)}

    by_type_all = [sum_present(item.by_type[k] for item in years) for k in range(len(VISITOR_TYPES))]
    scope = OverviewScope(
        sigungu=r.scope.sigungu, area=r.scope.area, dong=r.scope.dong, level=r.scope.level, label=r.scope.label,
        compare_area=r.scope.compare_area, industry=r.scope.industry, industry_label=r.scope.industry_label,
        period_label=_period_text(ctx.months), year=None,
    )
    return OverviewResult(scope=scope, total=sum_present(by_type_all), by_type=by_type_all, years=years,
                          full=full, partial=partial, map=_build_map(ctx, dt, r.scope_codes))


def _calc_index_pair(session: Session, ctx: Context, r: Resolved) -> IndexPair:
    ym = r.year_months
    people = defaultdict(lambda: defaultdict(dict))   # 종류 → 읍면동 → 월 → 방문객
    for row in repo.sum_visitors(session, by=('adm_dong_code', 'year_month'), year_months=ym):
        people['domestic'][row['adm_dong_code']][row['year_month']] = row['domestic_visitors']
        people['foreign'][row['adm_dong_code']][row['year_month']] = row['foreign_visitors']

    results = {}
    for kind, visitor_type in (('domestic', T_DOMESTIC), ('foreign', T_FOREIGN)):
        if kind == 'foreign' and r.scope.year < INDEX_FOREIGN_FROM:
            results[kind] = IndexResult(blocked=True, items=[], count=0)
            continue
        industries = [name for name in INDUSTRIES if not (kind == 'foreign' and name == LODGING)]
        amounts = defaultdict(dict)
        for row in repo.sum_card(session, by=('adm_dong_code', 'year_month'), year_months=ym, visitor_types=[visitor_type],
                                 industries=industries, exclude_outlier=True):
            amounts[row['adm_dong_code']][row['year_month']] = row['amount']
        counts = {row['adm_dong_code']: row['use_count'] for row in repo.sum_card(
            session, by=('adm_dong_code',), year_months=ym, visitor_types=[visitor_type], industries=industries)}
        ranked = calc_index(amounts, people[kind], counts, r.compare_codes, ctx.name_of)
        items = [IndexItem(name=ctx.by_code[code].emd_name, value=value, rank=rank)
                 for rank, (code, value) in enumerate(ranked, start=1)]
        shown = items[:TOP_N]
        selected = next((item for item in items if item.name == r.scope.dong), None)
        if selected and selected not in shown:
            shown.append(selected)   # 고른 읍면동이 상위에 없으면 끝에 붙여 위치를 보여 준다
        results[kind] = IndexResult(blocked=False, items=shown, count=len(items))
    return IndexPair(**results)


def _calc_visitors(session: Session, ctx: Context, r: Resolved) -> Visitors:
    rows = {row['year_month']: row for row in repo.sum_visitors(session, by=('year_month',), dong_codes=r.scope_codes)}
    months = ctx.months
    domestic = [rows[m]['domestic_visitors'] if m in rows else None for m in months]
    foreign = [rows[m]['foreign_visitors'] if m in rows else None for m in months]

    def share(i):
        if domestic[i] is None or foreign[i] is None or domestic[i] + foreign[i] == 0:
            return None
        return foreign[i] / (domestic[i] + foreign[i]) * 100

    shares = [share(i) for i in range(len(months))]
    last = max((i for i in range(len(months)) if domestic[i] is not None and foreign[i] is not None), default=None)
    if last is None:
        takeaways = VisitorTakeaways(year_month=None, domestic=None, foreign=None, foreign_share=None, foreign_share_diff=None)
    else:
        before = last - 12 if last >= 12 else None

        def month_value(series):
            return MonthValue(year_month=months[last], amount=series[last],
                              growth=growth(series[last], series[before] if before is not None else None))

        diff = shares[last] - shares[before] if before is not None and shares[last] is not None and shares[before] is not None else None
        takeaways = VisitorTakeaways(year_month=months[last], domestic=month_value(domestic), foreign=month_value(foreign),
                                     foreign_share=shares[last], foreign_share_diff=diff)
    return Visitors(domestic=domestic, foreign=foreign, foreign_share=shares, takeaways=takeaways)


# ---------------------------------------------------------------- AI 인사이트·질문하기

def _eok(value: int | None) -> float | None:
    return None if value is None else round(value / 1e8, 1)


def _pct(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


# AI 서버는 프롬프트를 4000자까지만 받는다(넘으면 400). sub1 은 여유를 두고 입력·출력 모두 3800자 이내로 맞춘다(2026-12-16).
# 집계값은 '이름 값 / 이름 값' 한 줄 문자열로 줄여 공통 build_prompt 의 JSON 들여쓰기에 드는 글자를 아낀다. 숫자와 항목은 줄이지 않는다.
PROMPT_MAX_CHARS = 3800   # 입력(프롬프트) 상한
OUTPUT_MAX_CHARS = 3800   # 출력(인사이트 summary + risks + actions 합계, 질문 답변) 상한


def _signed(value: float | None) -> str:
    return '증감률 없음' if value is None else f'{value:+.1f}%'


def _pairs(items) -> str:
    """[(이름, 값), ...] → '이름 값 / 이름 값'. 값이 None 이면 '없음'."""
    return ' / '.join(f'{name} {"없음" if value is None else value}' for name, value in items)


def _types_with_growth(by_type) -> str:
    """방문객 유형별 '도민 19324.0억(+0.7%) / ...'."""
    return ' / '.join(f'{t.visitor_type} {_eok(t.amount)}억({_signed(_pct(t.growth))})' for t in by_type)


def _month(value) -> str | None:
    return value and f'{value.year_month} {_eok(value.amount)}억'


def build_insight_summary(s: SummaryResult) -> dict:
    """프롬프트에 넣을 집계값 (원본 행 금지, 팀 공통 규칙 2). 금액은 억 원으로 줄여 AI 가 단위를 헷갈리지 않게 한다."""
    latest = s.takeaways.latest
    data = {
        '소비금액_억원': _eok(s.kpi.total),
        '전년_같은_기간_대비_증감률_퍼센트': _pct(s.kpi.growth),
        '방문객_유형별_억원_증감률': _types_with_growth(s.kpi.by_type),
        '관광객_소비_비중_퍼센트': _pct(s.kpi.tourist_share),
        # 기준월은 고른 연도와 상관없이 자료의 마지막 달, 구역은 지역 조건과 상관없이 제주 전체다(키 이름에 밝혀 AI 가 헷갈리지 않게 한다)
        '자료_기준월_소비(고른_연도와_무관)': f'{latest.year_month} {_eok(latest.amount)}억, 전년 같은 달 대비 {_signed(_pct(latest.growth))}',
        '가장_많이_쓴_달': _month(s.takeaways.peak),
        '가장_적게_쓴_달': _month(s.takeaways.low),
        '소비_상위_읍면동_억원': _pairs((row.dong, _eok(row.cells[-1].amount)) for row in s.table[:5]),
        '제주_전체_구역별_소비_억원(지역_조건과_무관)': _pairs((zone.name, _eok(zone.total)) for zone in s.map.zones),
        '방문_대비_소비_지수_상위_내국인': _pairs((item.name, round(item.value)) for item in s.index.domestic.items[:3]),
        '단발성_고액_결제_의심_셀_수': s.outlier_in_scope,
    }
    if s.kpi.top_industry:
        data['최다_업종'] = f'{s.kpi.top_industry.name} {_pct(s.kpi.top_industry.share)}%'
    if not s.index.foreign.blocked:
        data['방문_대비_소비_지수_상위_외국인'] = _pairs((item.name, round(item.value)) for item in s.index.foreign.items[:3])
    return data


def build_overview_summary(o: OverviewResult, detail_year_label: str | None = None) -> dict:
    """분석 기간 전체의 집계값(연도별 합계, 완결된 해 묶음, 진행 중인 해와 전년 같은 기간 비교). 억 원 단위.

    detail_year_label: 상세 연도가 진행 중인 해와 같으면 같은 숫자를 두 번 넣지 않고 상세_연도를 가리킨다.
    """
    def by_type(values):
        return _pairs(zip(VISITOR_TYPES, (_eok(v) for v in values)))

    data = {
        '분석_기간': o.scope.period_label,
        '전체_소비금액_억원': _eok(o.total),
        '방문객_유형별_전체_억원': by_type(o.by_type),
        '연도별_소비_억원': {y.label: f'{by_type(y.by_type)} / 합계 {_eok(y.total)}' for y in o.years},
    }
    if o.full:
        data['완결된_해_상위_읍면동'] = {t: ', '.join(item.name for item in items[:3]) for t, items in zip(VISITOR_TYPES, o.full.top_dongs)}
        data['상위_읍면동_순위_범위'] = f'{o.scope.compare_area} 안' if o.scope.compare_area else f'{o.scope.label} 안'
    if o.partial:
        if o.partial.label == detail_year_label:
            data['진행_중인_해'] = f'{o.partial.label}(비교 {o.partial.prev_label}), 수치는 상세_연도와 같음'
        else:
            data['진행_중인_해'] = (
                f'{o.partial.label} {_eok(o.partial.total)}억, {o.partial.prev_label} 대비 {_signed(_pct(o.partial.growth))}'
                f' | 유형별 {_types_with_growth(o.partial.by_type)}'
            )
    return data


def _conditions(s: SummaryResult, o: OverviewResult) -> dict:
    return {'지역': s.scope.label, '업종': s.scope.industry_label, '분석_기간': o.scope.period_label,
            '상세_연도': s.scope.year_label, '상세_연도의_전년_비교_기간': s.scope.prev_year_label}


def _prompt_data(session: Session, cond: Sub1Condition) -> tuple[dict, dict]:
    """인사이트·질문하기 공통 근거: 분석 기간 전체(overview) + 고른 연도 상세(summary). 없는 조건은 AI 호출 전에 404."""
    summary = calc_summary(session, cond)
    # 분석 기간 전체는 연도를 빼고 부른다(Sub1Condition 의 year 를 넘기면 그 해만 계산된다)
    overview = calc_overview(session, Sub1RegionCondition(sigungu=cond.sigungu, area=cond.area, dong=cond.dong, industry=cond.industry))
    data = {'분석_기간_전체': build_overview_summary(overview, summary.scope.year_label), '상세_연도': build_insight_summary(summary)}
    return data, _conditions(summary, overview)


def fit_chat_messages(data: dict, conditions: dict, messages: list[dict]) -> list[dict]:
    """질문하기 프롬프트가 PROMPT_MAX_CHARS 를 넘으면 오래된 대화부터 덜어낸다. 마지막 질문은 늘 남긴다."""
    messages = list(messages)
    while len(messages) > 1 and len(build_chat_prompt(ROLE, TOPIC, data, messages, conditions)) > PROMPT_MAX_CHARS:
        messages.pop(0)
    return messages


# 인사이트 프롬프트가 PROMPT_MAX_CHARS 를 넘을 때 덜어낼 집계 항목. 덜 중요한 것부터 하나씩 뺀다.
# 실제 데이터로는 2,400~2,700자라 보통은 아무것도 빼지 않는다(2026-12-22 팀 결정: 넘을 때 강제로 맞추는 장치를 둔다).
INSIGHT_DROP_ORDER = (
    ('상세_연도', '제주_전체_구역별_소비_억원(지역_조건과_무관)'),
    ('상세_연도', '방문_대비_소비_지수_상위_외국인'),
    ('상세_연도', '방문_대비_소비_지수_상위_내국인'),
    ('분석_기간_전체', '완결된_해_상위_읍면동'),
    ('분석_기간_전체', '상위_읍면동_순위_범위'),
    ('상세_연도', '단발성_고액_결제_의심_셀_수'),
    ('상세_연도', '소비_상위_읍면동_억원'),
    ('분석_기간_전체', '연도별_소비_억원'),
)


def fit_insight_data(data: dict, conditions: dict) -> dict:
    """인사이트 프롬프트가 PROMPT_MAX_CHARS 를 넘으면 INSIGHT_DROP_ORDER 순서로 집계 항목을 덜어낸다.

    다 덜어내도 넘으면 AI 를 부르지 않고 502 로 알린다(AI 서버가 4000자를 넘으면 400 으로 거절하므로 미리 막는다).
    """
    fitted = {section: dict(values) for section, values in data.items()}
    for section, key in INSIGHT_DROP_ORDER:
        if len(build_prompt(ROLE, TOPIC, fitted, conditions, FOCUS)) <= PROMPT_MAX_CHARS:
            return fitted
        fitted.get(section, {}).pop(key, None)
    if len(build_prompt(ROLE, TOPIC, fitted, conditions, FOCUS)) <= PROMPT_MAX_CHARS:
        return fitted
    raise HTTPException(status_code=502, detail=f'AI 서버 호출 실패: 인사이트 프롬프트가 {PROMPT_MAX_CHARS}자를 넘어 보내지 않았습니다.')


def _cut(text: str, limit: int) -> str:
    """limit 자를 넘으면 잘라 끝에 '…' 를 붙인다(결과도 limit 자 이내)."""
    text = text or ''
    if len(text) <= limit:
        return text
    return text[:limit - 1] + '…' if limit > 0 else ''


def fit_insight_output(result: dict, limit: int = OUTPUT_MAX_CHARS) -> dict:
    """인사이트 출력(summary + risks + actions 글자 수 합계)을 limit 자 이내로 맞춘다.

    FOCUS 로 분량을 정해 두어 보통은 수백 자라 그대로 돌려준다. JSON 이 아니어서 원문이 summary 에 들어온 경우
    (parsed=false) 등 길게 온 답만 summary → risks → actions 순서로 남은 글자 안에서 자른다.
    """
    budget = limit
    summary = _cut(result.get('summary', ''), budget)
    budget -= len(summary)
    fitted = {}
    for key in ('risks', 'actions'):
        items = []
        for item in result.get(key, []):
            if budget <= 0:
                break
            item = _cut(item, budget)
            items.append(item)
            budget -= len(item)
        fitted[key] = items
    return {**result, 'summary': summary, **fitted}


async def get_insight(session: Session, cond: Sub1Condition, refresh: bool = False) -> dict:
    """화면이 열리거나 조건이 바뀌면 자동으로 부른다(2026-12-22 강사 피드백). 같은 프롬프트의 결과는 서버에 잠시 보관해 다시 쓰고,
    refresh=True(「다시 만들기」)면 새로 만든다. 보관 규칙은 common/insight.py 의 create_insight_cached."""
    data, conditions = await read_then_release(session, _prompt_data, cond)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    data = fit_insight_data(data, conditions)
    return fit_insight_output(await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=refresh))


async def get_chat(session: Session, cond: Sub1Condition, messages: list[ChatMessage]) -> str:
    data, conditions = await read_then_release(session, _prompt_data, cond)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    fitted = fit_chat_messages(data, conditions, [message.model_dump() for message in messages])
    return _cut(await create_chat_answer(ROLE, TOPIC, data, fitted, conditions), OUTPUT_MAX_CHARS)
