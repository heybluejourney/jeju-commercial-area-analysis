"""sub3 점포·경쟁 강도 비즈니스 계층 (calc_summary, 인사이트, 질문하기).

설계: docs/01_서비스기획_아키텍처설계서/sub3.md 3~5절
- 분석 구분(segment)마다 따로 계산한다. 비중과 쏠림 지수의 분모는 **선택한 구분 안의 점포 수**다.
- 쏠림 지수(입지계수) = (동네 안 업종 비중) ÷ (제주 전체 업종 비중). 제주 전체도 같은 구분 안에서 센다.
- 점포가 너무 적은 읍면동 × 업종 칸은 쏠림 지수에서 뺀다. 기준값은 core/config.py 설정(SUB3_MIN_STORES_*).
- DB 조회는 repositories/sub3.py 가 한다. 여기서는 계산만 한다.
"""

from collections import defaultdict

from sqlalchemy.orm import Session

from app.common.chat import build_chat_prompt, create_chat_answer
from app.common.errors import no_data, not_found
from app.common.insight import create_insight_cached
from app.core.config import settings
from app.core.database import read_then_release
from app.repositories import sub3 as repo
from app.schemas.sub3 import (
    ConcentrationItem, CountItem, DongOption, Heatmap, HeatmapCell, Kpi, MinStores,
    OptionsResult, SegmentOption, Sub3Condition, SummaryResult,
)

ALL = '전체'
REGIONS = [ALL, '제주시', '서귀포시']
SEGMENT_NAMES = {'general': '일반 상권형', 'specialized': '전문·사무서비스형'}

DONG_CHART_TOP = 10        # 읍면동별 점포 수 막대 개수
HEATMAP_TOP = 10           # 히트맵에 보여 줄 읍면동 수
DETAIL_TOP = 8             # 업종을 골랐을 때 세부 업종 막대 개수
CONCENTRATION_TOP = 10     # 쏠림 지수 목록 개수

# AI 서버는 프롬프트를 4000자까지만 받는다(넘으면 400). 팀 공통으로 여유를 두어 입력·출력 모두 3800자 이내로 맞춘다(2026-12-17, sub1·sub2·sub5 와 같음).
PROMPT_MAX_CHARS = 3800   # 입력(프롬프트) 상한
OUTPUT_MAX_CHARS = 3800   # 출력(인사이트 summary + risks + actions 합계, 질문 답변) 상한
# AI 서버가 긴 답을 중간에 자르면 JSON 이 깨져 parsed=False 가 되므로 분량을 정한다(sub4 와 같은 방식)
INSIGHT_LENGTH_RULE = '답변 분량: summary 는 3문장 이내, risks·actions 는 각 2~3개로 항목마다 한 문장(80자 안팎)으로 쓴다.'

ROLE = '제주 상권 데이터 분석가'
TOPIC = '제주 지역·업종별 점포 수와 경쟁 강도(업종 쏠림 지수)'
LIMITS = [
    '데이터는 기준월 하나의 스냅샷이라 월별 추이는 알 수 없음',
    '등록된 점포 수 기준이며 영업 중이라고 가정함(폐업 반영 지연 가능)',
    '같은 점포의 중복 등록은 제외함',
    '매출·유동인구·인구는 반영하지 않아 점포 수가 곧 경쟁 강도나 수익성은 아님',
    '쏠림 지수는 같은 분석 구분 안의 제주 평균을 1.0으로 한 비율이며, 다른 구분의 지수와 비교하면 안 됨',
]


# ---------------------------------------------------------------- options

def get_options(session: Session) -> OptionsResult:
    snapshot = _require_snapshot(session)
    ym = snapshot.year_month
    segments = [
        SegmentOption(code=code, name=name, industries=[row.view_name for row in repo.list_view_groups(session, ym, code)])
        for code, name in SEGMENT_NAMES.items()
    ]
    dongs = [DongOption(name=row.emd_name, sigungu=row.sigungu_name) for row in repo.list_dongs(session, ym)]
    return OptionsResult(year_month=ym, segments=segments, regions=REGIONS, dongs=dongs)


# ---------------------------------------------------------------- summary

def min_stores_for(segment: str) -> MinStores | None:
    """구분별 최소 점포 기준(설정 값). applied 는 호출하는 쪽이 업종 선택 여부에 맞춰 채운다."""
    if segment == 'general':
        return MinStores(applied=0, all_industries=settings.sub3_min_stores_all_general,
                         selected_industry=settings.sub3_min_stores_industry_general)
    return MinStores(applied=0, all_industries=settings.sub3_min_stores_all_specialized,
                     selected_industry=settings.sub3_min_stores_industry_specialized)


def calc_summary(session: Session, cond: Sub3Condition) -> SummaryResult:
    """조건에 맞는 KPI, 차트, 히트맵, 쏠림 지수를 한 번에 계산한다. 없는 지역·업종·읍면동은 404."""
    snapshot = _require_snapshot(session)
    ym = snapshot.year_month
    segment, region, industry, dong = cond.segment, cond.region, cond.industry, cond.dong

    rows = repo.count_by_dong_view(session, ym, segment)
    # counts[읍면동][업종 묶음] = 점포 수, sigungu[읍면동] = 시·군
    counts: dict[str, dict[str, int]] = defaultdict(dict)
    sigungu: dict[str, str] = {}
    view_total: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[row.emd_name][row.view_name] = row.store_count
        sigungu[row.emd_name] = row.sigungu_name
        view_total[row.view_name] += row.store_count
    seg_total = sum(view_total.values())

    _validate(session, ym, region, industry, dong, sigungu, view_total)

    all_dongs = [row.emd_name for row in repo.list_dongs(session, ym)]
    dong_total = {name: sum(by_view.values()) for name, by_view in counts.items()}
    # 업종을 골랐으면 그 업종의 점포 수만, 아니면 전체 업종 합계
    dong_value = {name: (dong_total[name] if industry == ALL else counts[name].get(industry, 0)) for name in counts}

    in_region = [name for name in counts if region == ALL or sigungu[name] == region]
    scope = in_region if dong == ALL else [dong]

    min_stores = min_stores_for(segment)
    min_stores.applied = min_stores.all_industries if industry == ALL else min_stores.selected_industry

    # --- KPI
    total = sum(dong_value.get(name, 0) for name in scope)
    ranked = sorted(in_region, key=lambda n: (-dong_value[n], n))
    top_dong = CountItem(name=ranked[0], value=dong_value[ranked[0]]) if ranked and dong_value[ranked[0]] > 0 else None

    if industry == ALL:
        industry_chart = _top_items(_sum_by(scope, counts), None)
    else:
        detail = _detail_counts(session, ym, segment, industry, scope)
        industry_chart = _top_items(detail, DETAIL_TOP)
    top_item = industry_chart[0] if industry_chart else None

    dong_rank = dong_rank_total = None
    if dong != ALL:
        # 순위는 제주 전체 읍면동 기준(해당 업종 점포가 없는 동네는 0개로 뒤에 둔다)
        ordered = sorted(all_dongs, key=lambda n: (-dong_value.get(n, 0), n))
        dong_rank, dong_rank_total = ordered.index(dong) + 1, len(ordered)

    # --- 히트맵: 선택한 시·군에서 점포가 많은 상위 읍면동 × 업종 묶음 (비중은 동네 전체 점포 기준)
    heat_dongs = sorted(in_region, key=lambda n: (-dong_total[n], n))[:HEATMAP_TOP]
    heat_industries = [name for name, _ in sorted(view_total.items(), key=lambda kv: (-kv[1], kv[0]))]
    cells = [
        HeatmapCell(
            dong=name, industry=view, count=count, share=count / dong_total[name],
            index=(count / dong_total[name]) / (view_total[view] / seg_total),
            reliable=count >= min_stores.applied)
        for name in heat_dongs for view, count in counts[name].items()
    ]

    # --- 쏠림 지수
    concentration = []
    views = list(view_total) if industry == ALL else [industry]
    for name in scope:
        for view in views:
            count = counts[name].get(view, 0)
            if count == 0 or count < min_stores.applied:
                continue
            share = count / dong_total[name]
            base = view_total[view] / seg_total
            concentration.append(ConcentrationItem(
                dong=name, industry=view, index=share / base, share=share, base_share=base, count=count))
    concentration.sort(key=lambda item: (-item.index, item.dong, item.industry))

    return SummaryResult(
        year_month=ym, segment=segment, segment_name=SEGMENT_NAMES[segment],
        region=region, industry=industry, dong=dong,
        min_stores=min_stores,
        kpi=Kpi(total_count=total, top_item=top_item, top_dong=top_dong, dong_rank=dong_rank, dong_rank_total=dong_rank_total),
        industry_chart=industry_chart,
        dong_chart=[CountItem(name=n, value=dong_value[n]) for n in ranked[:DONG_CHART_TOP] if dong_value[n] > 0],
        heatmap=Heatmap(dongs=heat_dongs, industries=heat_industries, cells=cells),
        concentration=concentration[:CONCENTRATION_TOP],
    )


# ---------------------------------------------------------------- insight, chat

async def get_insight(session: Session, cond: Sub3Condition, refresh: bool = False) -> dict:
    """같은 프롬프트의 결과는 서버 메모리에 30분 보관해 다시 쓴다(common/insight.py, 2026-12-22 팀 결정 C4). refresh=True 면 새로 만든다."""
    summary = await read_then_release(session, calc_summary, cond)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    result = await create_insight_cached(
        role=ROLE, topic=TOPIC, summary=_ai_summary(summary), conditions=_conditions(summary), refresh=refresh,
        focus=[
            '점포가 많은 업종과 지역의 특징',
            '쏠림 지수가 높은 곳(그 업종이 제주 평균보다 몰려 있는 곳)',
            '점포 수만으로 경쟁 강도를 단정할 수 없는 이유(매출·유동인구 미반영)',
            'actions 는 창업·입지 검토나 현장 점검처럼 사용자가 실제로 할 행동으로만 써. 차트·그래프·히트맵·지도 같은 시각화 제안은 쓰지 마(이 화면에 이미 차트가 있고 지도는 없어)',
            '집계 데이터에 없는 값(예: 쏠림 지수가 낮은 곳)은 "데이터에 없다"고 쓰지 말고 아예 언급하지 마',
            INSIGHT_LENGTH_RULE,
        ],
    )
    return fit_insight_output(result)


async def get_chat(session: Session, request) -> str:
    cond = Sub3Condition(segment=request.segment, region=request.region, industry=request.industry, dong=request.dong)
    summary = await read_then_release(session, calc_summary, cond)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    data, conditions = _ai_summary(summary), _conditions(summary)
    messages = fit_chat_messages(data, conditions, [{'role': m.role, 'content': m.content} for m in request.messages])
    answer = await create_chat_answer(role=ROLE, topic=TOPIC, summary=data, messages=messages, conditions=conditions)
    return _cut(answer, OUTPUT_MAX_CHARS)


def fit_chat_messages(data: dict, conditions: dict, messages: list[dict]) -> list[dict]:
    """질문하기 프롬프트가 PROMPT_MAX_CHARS 를 넘으면 오래된 대화부터 덜어낸다. 마지막 질문은 늘 남긴다."""
    messages = list(messages)
    while len(messages) > 1 and len(build_chat_prompt(ROLE, TOPIC, data, messages, conditions)) > PROMPT_MAX_CHARS:
        messages.pop(0)
    return messages


def _cut(text: str, limit: int) -> str:
    """limit 자를 넘으면 잘라 끝에 '…' 를 붙인다(결과도 limit 자 이내)."""
    text = text or ''
    if len(text) <= limit:
        return text
    return text[:limit - 1] + '…' if limit > 0 else ''


def fit_insight_output(result: dict, limit: int = OUTPUT_MAX_CHARS) -> dict:
    """인사이트 출력(summary + risks + actions 글자 수 합계)을 limit 자 이내로 맞춘다.

    분량 지시(INSIGHT_LENGTH_RULE)로 보통은 수백 자라 그대로 돌려준다. JSON 이 아니어서 원문이 summary 에 들어온 경우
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


def _conditions(s: SummaryResult) -> dict:
    return {'분석 구분': s.segment_name, '시·군': s.region, '업종': s.industry, '읍면동': s.dong, '기준월': s.year_month}


def _ai_summary(s: SummaryResult) -> dict:
    """AI 에 보낼 집계값. 원본 행 없이 상위 항목만 넣고 비중은 %로 바꾼다."""
    pct = lambda v: round(v * 100, 1)
    return {
        '총 점포 수': s.kpi.total_count,
        '점포가 가장 많은 항목': s.kpi.top_item.model_dump() if s.kpi.top_item else None,
        '업종별 점포 수(또는 세부 업종)': [{'이름': i.name, '점포 수': i.value} for i in s.industry_chart],
        '읍면동별 점포 수 상위': [{'이름': i.name, '점포 수': i.value} for i in s.dong_chart],
        '선택한 읍면동의 제주 내 순위': (f'{s.kpi.dong_rank}위 / {s.kpi.dong_rank_total}개' if s.kpi.dong_rank else None),
        '쏠림 지수 상위': [
            {'읍면동': i.dong, '업종': i.industry, '쏠림 지수': round(i.index, 2), '동네 안 비중(%)': pct(i.share),
             '제주 전체 비중(%)': pct(i.base_share), '점포 수': i.count}
            for i in s.concentration[:5]
        ],
        '쏠림 지수 설명': f'같은 구분({s.segment_name}) 안의 제주 평균이 1.0. 점포 {s.min_stores.applied}개 미만인 칸은 제외',
        '데이터 한계': LIMITS,
    }


# ---------------------------------------------------------------- 내부 도우미

def _require_snapshot(session: Session):
    snapshot = repo.get_latest_snapshot(session)
    if snapshot is None:
        raise no_data('sub3')
    return snapshot


def _validate(session, ym, region, industry, dong, sigungu, view_total):
    if region not in REGIONS:
        raise not_found(f'없는 시·군입니다: {region}')
    if industry != ALL and industry not in view_total:
        raise not_found(f'선택한 분석 구분에 없는 업종입니다: {industry}')
    if dong != ALL:
        if dong not in sigungu:
            # 점포가 하나도 없는 동네이거나 없는 읍면동
            if dong not in [row.emd_name for row in repo.list_dongs(session, ym)]:
                raise not_found(f'없는 읍면동입니다: {dong}')
            raise not_found(f'선택한 분석 구분에 점포가 없는 읍면동입니다: {dong}')
        if region != ALL and sigungu[dong] != region:
            raise not_found(f'{dong}은(는) {region}에 속하지 않습니다.')


def _sum_by(dongs, counts) -> dict[str, int]:
    """읍면동 목록의 업종 묶음별 점포 수 합계."""
    total: dict[str, int] = defaultdict(int)
    for name in dongs:
        for view, count in counts[name].items():
            total[view] += count
    return total


def _detail_counts(session, ym, segment, view_name, dongs) -> dict[str, int]:
    """업종 묶음 하나의 세부 업종(중분류)별 점포 수 합계 (선택한 읍면동 범위 안)."""
    wanted = set(dongs)
    total: dict[str, int] = defaultdict(int)
    for row in repo.count_by_dong_mcls(session, ym, segment, view_name):
        if row.emd_name in wanted:
            total[row.mcls_name] += row.store_count
    return total


def _top_items(totals: dict[str, int], limit: int | None) -> list[CountItem]:
    items = sorted(((name, value) for name, value in totals.items() if value > 0), key=lambda kv: (-kv[1], kv[0]))
    return [CountItem(name=name, value=value) for name, value in items[:limit]]
