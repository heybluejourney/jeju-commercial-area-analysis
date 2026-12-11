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

from app.common.chat import create_chat_answer
from app.common.insight import create_insight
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
    RankedName,
    RegionShare,
    Scope,
    ShareRow,
    SummaryResult,
    Sub1Condition,
    TableCell,
    TableRow,
    Takeaways,
    TrendSeries,
    TypeValue,
    Visitors,
    VisitorTakeaways,
    ZoneOption,
)

DOWNLOADED_AT = '2026-12-08'   # 원본(제주관광빅데이터플랫폼 CSV)을 내려받은 날. 원본을 다시 받으면 바꾼다
COVID_FROM, COVID_TO = '202002', '202212'   # Q1
MIN_COUNT = 30           # Q8, Q15
VERY_SMALL_COUNT = 10    # Q8, Q14
INDEX_FOREIGN_FROM = '2023'   # Q4
TOP_N = 10
LODGING = '숙박업'
T_RESIDENT, T_DOMESTIC, T_FOREIGN = VISITOR_TYPES

ROLE = '제주 관광 소비 데이터 분석가'
TOPIC = '제주 지역별(읍/면/동) 도민·내국인 관광객·외국인 관광객 카드 소비 동향'
FOCUS = [
    '방문객 유형별 소비 규모와 전년 대비 증감',
    '소비가 많은 읍면동과 방문 대비 소비 지수가 높은 읍면동',
    '해안·중산간·부속 섬 구역별 소비 차이(구역은 읍면동을 생활권 위치로 묶은 것이라 한 읍면동 안의 해안·산간은 나누지 않는다)',
    '해석 주의: 외국인 숙박업에는 카지노·리조트 결제가 섞일 수 있다',
    '해석 주의: 2020-02~2022-12 는 코로나 기간이라 외국인 증감률이 크게 흔들린다',
    '해석 주의: 방문객 수는 SKT 방문 추정치(연인원)라 1인당 소비가 아니다. 상관을 원인으로 단정하지 않는다',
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


def rank_items(items: list[tuple[str, int | None, int]]) -> list[tuple[str, int]]:
    """(이름, 이상치를 뺀 금액, 합산 이용건수) → 순위 대상만 금액이 큰 순서로 (Q6, Q15)."""
    ranked = [(name, amount) for name, amount, count in items if amount is not None and count >= MIN_COUNT]
    return sorted(ranked, key=lambda item: item[1], reverse=True)


def calc_index(amounts: dict[str, dict[str, int]], visitors: dict[str, dict[str, int]], counts: dict[str, int],
               candidates: list[str]) -> list[tuple[str, float]]:
    """방문 대비 소비 지수(제주 평균 = 100)를 큰 순서로 돌려준다.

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
    return sorted(result, key=lambda item: item[1], reverse=True)


# ---------------------------------------------------------------- 조건 정리

@dataclass
class Context:
    months: list[str]
    years: list[str]
    regions: list            # CommonRegion, 권역 → 코드 순서
    by_code: dict
    by_name: dict


@dataclass
class Resolved:
    scope: Scope
    scope_codes: list[str]
    compare_codes: list[str]
    year_months: list[str]
    prev_months: list[str]
    industries: list[str] | None


def _not_found(message: str):
    return HTTPException(status_code=404, detail=message)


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


def _resolve(ctx: Context, cond: Sub1Condition) -> Resolved:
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
    year = cond.year or ctx.years[-1]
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
        ranked = rank_items([(code, ex.get(code), dong_count[code]) for code in rank_pool])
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
    takeaways = Takeaways(
        latest=latest,
        peak=MonthValue(year_month=month_ranked[0][0], amount=month_ranked[0][1]) if month_ranked else None,
        low=MonthValue(year_month=month_ranked[-1][0], amount=month_ranked[-1][1]) if month_ranked else None,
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
        rows.sort(key=lambda row: row.total, reverse=True)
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
    table.sort(key=lambda row: row.cells[-1].amount or 0, reverse=True)

    # 8-1) 지도: 해안·중산간·부속 섬 구역(지역 조건 무시, 고른 지역은 in_scope)
    in_scope = set(r.scope_codes)
    code_of = {x.emd_name: x.adm_dong_code for x in ctx.regions}
    zone_of = {dong: name for name, _, dongs in ZONES for dong in dongs}

    def dong_parts(code):
        return [dt[(code, t)]['amount'] if (code, t) in dt else None for t in VISITOR_TYPES]

    map_dongs = []
    for x in ctx.regions:
        parts = dong_parts(x.adm_dong_code)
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

    # 9) 방문 대비 소비 지수
    index = _calc_index_pair(session, ctx, r)

    # 10) 방문객
    visitors = _calc_visitors(session, ctx, r)

    outlier_in_scope = sum(cell[(m, t)]['outlier_count'] for m in ym for t in VISITOR_TYPES if (m, t) in cell)
    return SummaryResult(scope=r.scope, kpi=kpi, trend=trend, takeaways=takeaways, type_share=type_share,
                         region_share=region_share, index=index, table=table,
                         map=MapResult(zones=map_zones, dongs=map_dongs), visitors=visitors,
                         outlier_in_scope=outlier_in_scope)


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
        ranked = calc_index(amounts, people[kind], counts, r.compare_codes)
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


def build_insight_summary(s: SummaryResult) -> dict:
    """프롬프트에 넣을 집계값 (원본 행 금지, 팀 공통 규칙 2). 금액은 억 원으로 줄여 AI 가 단위를 헷갈리지 않게 한다."""
    data = {
        '소비금액_억원': _eok(s.kpi.total),
        '전년_같은_기간_대비_증감률_퍼센트': _pct(s.kpi.growth),
        '방문객_유형별': [{'유형': t.visitor_type, '소비금액_억원': _eok(t.amount), '증감률_퍼센트': _pct(t.growth)} for t in s.kpi.by_type],
        '관광객_소비_비중_퍼센트': _pct(s.kpi.tourist_share),
        '기준월_전체_소비': {'월': s.takeaways.latest.year_month, '억원': _eok(s.takeaways.latest.amount),
                        '전년_같은_달_대비_퍼센트': _pct(s.takeaways.latest.growth)},
        '가장_많이_쓴_달': s.takeaways.peak and {'월': s.takeaways.peak.year_month, '억원': _eok(s.takeaways.peak.amount)},
        '가장_적게_쓴_달': s.takeaways.low and {'월': s.takeaways.low.year_month, '억원': _eok(s.takeaways.low.amount)},
        '소비_상위_읍면동': [{'읍면동': row.dong, '억원': _eok(row.cells[-1].amount)} for row in s.table[:5]],
        '제주_구역별_소비_억원': [{'구역': zone.name, '억원': _eok(zone.total)} for zone in s.map.zones],
        '방문_대비_소비_지수_상위_내국인': [{'읍면동': item.name, '지수': round(item.value)} for item in s.index.domestic.items[:3]],
        '단발성_고액_결제_의심_셀_수': s.outlier_in_scope,
    }
    if s.kpi.top_industry:
        data['최다_업종'] = {'업종': s.kpi.top_industry.name, '비중_퍼센트': _pct(s.kpi.top_industry.share)}
    if not s.index.foreign.blocked:
        data['방문_대비_소비_지수_상위_외국인'] = [{'읍면동': item.name, '지수': round(item.value)} for item in s.index.foreign.items[:3]]
    return data


def _conditions(s: SummaryResult) -> dict:
    return {'지역': s.scope.label, '기간': s.scope.year_label, '전년_비교_기간': s.scope.prev_year_label, '업종': s.scope.industry_label}


async def get_insight(session: Session, cond: Sub1Condition) -> dict:
    summary = calc_summary(session, cond)
    return await create_insight(ROLE, TOPIC, build_insight_summary(summary), _conditions(summary), FOCUS)


async def get_chat(session: Session, cond: Sub1Condition, messages: list[ChatMessage]) -> str:
    summary = calc_summary(session, cond)
    return await create_chat_answer(ROLE, TOPIC, build_insight_summary(summary),
                                    [message.model_dump() for message in messages], _conditions(summary))
