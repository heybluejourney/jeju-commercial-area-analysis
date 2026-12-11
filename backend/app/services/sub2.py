"""sub2 도민 외식·유입 패턴 비즈니스 계층 (calc_summary, 인사이트, 질문하기). 1단계 단독판.

설계: docs/01_서비스기획_아키텍처설계서/sub2.md 4.0·4.3·4.4·4.5·5.1·6절, sub2_DB_ERD.md
- DB 조회는 repositories/sub2.py 가 한다. 여기서는 제외 규칙 적용과 비율·지수·순위 계산만 한다.
- 시·읍면동 조건은 유입 패턴(내비)에만 건다. 외식 소비·외식물가는 지역 구분이 없는 제주 전체 값이다.
- 전월 대비는 조회 기간 밖이라도 데이터에 전월이 있으면 그 값과 비교한다(첫 달만 null).
- 2단계(sub1 결합: 분석 1·2, 도민 음식점업 비중)는 아직 없다.
"""

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.common.chat import create_chat_answer
from app.common.insight import create_insight
from app.models.sub2 import JEJU_REGION_CODE
from app.repositories import sub2 as repo
from app.schemas.sub2 import (
    DiningSection, DongOption, DongShare, ExcludedItem, IndustryChange, IndustryShare, InflowSection, Kpi,
    MenuCompareItem, MenuOption, MenuPriceGap, MonthValue, NavDongItem, NavMonthItem, OptionsResult,
    PriceSection, PriceTrendItem, SeasonalityItem, SpendMonthItem, Sub2Condition, SummaryResult,
)

# ---------------------------------------------------------------- 분석 규칙 (상수)

# 내비 도착을 분모로 쓰는 지표에서 뺄 읍면동 (행정동 코드 → (읍면동명, 사유)).
# 추자면·우도면은 배로 들어가는 섬이라 차량 도착이 거의 없어 지수가 왜곡된다.
# 내비 도착 행은 DB 에 그대로 남아 있으므로, 도착 수 자체를 보여 줄 때는 빼지 않는다.
# sub2 분석에만 쓰는 규칙이라 공통 코드표(common_region)에 넣지 않는다.
EXCLUDED_DONGS = {
    '5011032000': ('추자면', '섬 지역: 차량 도착이 거의 없어 지수 왜곡'),
    '5011033000': ('우도면', '섬 지역: 차량 반입 제한으로 지수 왜곡'),
}

# 분석 4(외식물가 대비 소비)용 외식물가 메뉴 → 음식점 세부업종 연결 (메뉴 코드 → (업종 코드, 연결 근거)).
# 메뉴 코드·이름은 sub2_dining_price_monthly(menu_code, menu_name), 업종은 sub2_dining_spend_monthly(industry_code)와 같은 값.
# 한국표준산업분류(KSIC) 기준 제안안이며 팀 확정 전이다 (CLAUDE.md 확인 필요 3번). 바꿀 때는 여기만 고친다.
# 한 업종에 메뉴가 여러 개 연결되므로(56111·56112·56113) 업종 소비를 메뉴별로 합산하면 중복 집계된다.
# 코드가 DB 값과 맞는지는 tests/sub2/test_orm.py 가 확인한다.
MENU_INDUSTRY = {
    'BA': ('56112', ''),                                                         # 냉면 → 한식 면요리
    'BB': ('56111', ''),                                                         # 비빔밥 → 한식 일반
    'BC': ('56111', ''),                                                         # 김치찌개 백반 → 한식 일반
    'BD': ('56113', '판매 단위 그대로(100~250g)의 가격'),                         # 삼겹살 환산 전 → 한식 육류요리
    'BE': ('56113', '200g으로 환산한 가격. 메뉴끼리 비교할 때는 이 값을 쓴다'),     # 삼겹살 환산 후 → 한식 육류요리
    'BF': ('56121', ''),                                                         # 짜장면 → 중식
    'BG': ('56113', '삼계탕 전문점은 육류요리 전문점으로 분류'),                   # 삼계탕 → 한식 육류요리
    'BH': ('56112', ''),                                                         # 칼국수 → 한식 면요리
    'BI': ('56191', '김밥 전문점은 간이 음식점업으로 분류. 2016-12까지는 1인분, 2017-01부터 1줄'),  # 김밥 → 김밥 및 기타 간이
}

# 분석 4에서 뺄 외식물가 메뉴 (메뉴 코드 → (메뉴명, 화면에 보여 줄 제외 사유)).
# 행은 DB 에 그대로 두고, 가격 지수·제주 vs 다른 시도 비교·순위·KPI 에서만 뺀다.
# 사유는 /options 와 /summary 응답(excludedMenus)으로 내려 화면(메뉴 선택 옆 안내, 푸터)에 그대로 표시한다.
EXCLUDED_MENUS = {
    'BD': (
        '삼겹살 환산 전',
        '1인분 판매 단위가 시도·업소마다 100~250g으로 달라 가격을 그대로 비교할 수 없습니다. '
        '200g으로 환산한 "삼겹살 환산 후"로 비교합니다 '
        '(2026-10 제주 가격이 다른 시도 평균의 120.5%로 보이지만, 환산 후는 99.5%).',
    ),
}

# 해석 주의가 필요한 달 (내비 월 추이의 note). 확인 필요 13번, sub2.md 3.1절.
NAV_MONTH_NOTES = {
    '202610': '도민 도착 급증(9월 대비 +40%). 연휴 영향과 집계 방식 변경 가능성이 있으며 원인은 확인되지 않음',
}

# 순위에서 작은 표본을 빼는 기준 (제안, sub2.md 10절 7번)
SEASONALITY_MIN_ARRIVALS = 50_000   # 계절 변동폭: 기간 관광객 도착이 이보다 적은 읍면동은 제외
MIN_SHARE_FOR_RANK = 0.01           # 외식 증감: 기간 구성비가 1% 미만인 업종은 제외(증감률이 튐)

SEASONALITY_TOP = 5
CHANGE_TOP = 5

ALL = '전체'
SIGUNGUS = [ALL, '제주시', '서귀포시']
TOURIST, RESIDENT = '관광객', '도민'

ROLE = '제주 관광·외식 소비 데이터 분석가'
TOPIC = '제주 읍면동별 관광객·도민 유입 패턴(내비 도착), 도민 외식 세부업종 구성, 외식물가와 외식 소비의 관계'
LIMITS = [
    '내비 도착은 내비 이용자 표본이라 실제 방문자 수가 아니며, 지역끼리·월끼리 비교하는 상대 지표임',
    '도민은 생활권 안에서 내비를 덜 써서 도착이 적게 잡히므로 관광객 비중이 실제보다 높게 나옴',
    '2026-10 도민 도착 급증은 원인이 확인되지 않음(연휴 영향 + 집계 방식 변경 가능성)',
    '외식 소비는 BC카드 도민·개인 결제 기준이며 지역 구분이 없는 제주 전체 값임',
    '외식물가 메뉴와 음식점 세부업종의 연결은 팀 확정 전 제안안임',
    '삼겹살은 판매 단위가 시도마다 달라 200g 환산 가격으로만 비교함',
    '기간이 10개월뿐이라 증감에 계절 영향이 섞임',
    '상관은 인과가 아님',
    '이 화면은 유입(내비)과 소비 금액을 연결하지 않으므로, 관광객이 많은 곳에서 돈을 많이 쓴다는 식의 해석은 할 수 없음',
]
SCOPE_DINING = '제주 전체 기준(시·읍면동 조건 미적용). BC카드 도민·개인 외식 결제, 음식점 세부업종 19개'
SCOPE_PRICE = '제주 전체 기준(시·읍면동 조건 미적용). 행정안전부 지방물가정보 외식비, 메뉴-업종 연결은 제안안'


# ---------------------------------------------------------------- options

def get_options(session: Session) -> OptionsResult:
    months = _require_months(session)
    industry_names = _industry_names(session)
    menu_names = {row['menu_code']: row['menu_name'] for row in repo.list_menus(session)}
    return OptionsResult(
        year_months=months,
        sigungus=SIGUNGUS,
        dongs=[DongOption(name=row['emd_name'], sigungu=row['sigungu_name']) for row in repo.list_dongs(session)],
        menus=[_menu_option(code, menu_names, industry_names) for code in _compare_menu_codes(menu_names)],
        excluded_menus=_excluded_menus(),
        excluded_dongs=[ExcludedItem(code=code, name=name, reason=reason) for code, (name, reason) in EXCLUDED_DONGS.items()],
    )


# ---------------------------------------------------------------- summary

def calc_summary(session: Session, cond: Sub2Condition) -> SummaryResult:
    """KPI, 유입 패턴(분석 5), 도민 외식 구성(분석 3), 외식물가 대비 소비(분석 4)를 한 번에 계산한다.

    없는 시·읍면동·메뉴는 404, 데이터 범위 밖 기간·제외 메뉴는 422.
    """
    months = _require_months(session)
    ym_from, ym_to = _resolve_period(cond, months)
    period = [m for m in months if ym_from <= m <= ym_to]
    dong_codes = _resolve_dongs(session, cond.sigungu, cond.dong)
    _check_menu(cond.menu)

    inflow, tourist_kpi, top_dong = _calc_inflow(session, months, period, dong_codes)
    dining, spend_kpi, spend_rows = _calc_dining(session, months, period)
    price, priciest = _calc_price(session, period, cond.menu, spend_rows)

    return SummaryResult(
        ym_from=ym_from, ym_to=ym_to, sigungu=cond.sigungu, dong=cond.dong,
        kpi=Kpi(tourist_arrivals=tourist_kpi, top_tourist_share_dong=top_dong,
                dining_spend=spend_kpi, priciest_menu=priciest),
        inflow=inflow, dining=dining, price=price, notes=LIMITS,
    )


def _calc_inflow(session, months, period, dong_codes):
    """분석 5. 유입 패턴 + KPI(관광객 도착 수, 관광객 비중 1위 읍면동)."""
    # 월 추이: 전월 대비를 위해 전체 월을 가져와 기간만 보여 준다 (20행)
    by_month: dict[str, dict[str, int]] = defaultdict(lambda: {TOURIST: 0, RESIDENT: 0})
    for row in repo.sum_nav(session, by=('year_month', 'visitor_type'), dong_codes=dong_codes):
        by_month[row['year_month']][row['visitor_type']] = row['arrival_count']
    monthly = []
    for ym in period:
        tourist, resident = by_month[ym][TOURIST], by_month[ym][RESIDENT]
        monthly.append(NavMonthItem(
            year_month=ym, tourist=tourist, resident=resident,
            resident_share=_ratio(resident, tourist + resident), note=NAV_MONTH_NOTES.get(ym)))
    tourist_kpi = _month_value(months, period[-1], {ym: v[TOURIST] for ym, v in by_month.items()})

    # 읍면동별 관광객 비중 (기간 합계)
    dongs: dict[str, dict] = {}
    for row in repo.sum_nav(session, by=('adm_dong_code', 'visitor_type'), year_months=period, dong_codes=dong_codes):
        item = dongs.setdefault(row['adm_dong_code'], {'dong': row['emd_name'], 'sigungu': row['sigungu_name'],
                                                       TOURIST: 0, RESIDENT: 0})
        item[row['visitor_type']] = row['arrival_count']
    by_dong = []
    for code, item in dongs.items():
        excluded = EXCLUDED_DONGS.get(code)
        by_dong.append(NavDongItem(
            dong=item['dong'], sigungu=item['sigungu'], tourist=item[TOURIST], resident=item[RESIDENT],
            tourist_share=None if excluded else _ratio(item[TOURIST], item[TOURIST] + item[RESIDENT]),
            excluded_reason=excluded[1] if excluded else None))
    # 비중 큰 순, 계산 못 한 곳(제외 읍면동, 도착 0건)은 맨 뒤
    by_dong.sort(key=lambda d: (d.tourist_share is None, -(d.tourist_share or 0), d.dong))
    ranked = [d for d in by_dong if d.tourist_share is not None]
    top_dong = (DongShare(dong=ranked[0].dong, sigungu=ranked[0].sigungu, tourist_share=ranked[0].tourist_share)
                if ranked else None)

    # 계절 변동폭: 관광객 도착 최대 월 ÷ 최소 월 (기간이 2개월 이상일 때만)
    seasonality = []
    if len(period) >= 2:
        per_dong: dict[str, dict] = {}
        for row in repo.sum_nav(session, by=('adm_dong_code', 'year_month'), year_months=period,
                                dong_codes=dong_codes, visitor_types=[TOURIST]):
            item = per_dong.setdefault(row['adm_dong_code'], {'dong': row['emd_name'], 'sigungu': row['sigungu_name'],
                                                              'counts': {}})
            item['counts'][row['year_month']] = row['arrival_count']
        for code, item in per_dong.items():
            counts = item['counts']
            if code in EXCLUDED_DONGS or sum(counts.values()) < SEASONALITY_MIN_ARRIVALS:
                continue
            max_month = max(counts, key=lambda ym: (counts[ym], ym))
            min_month = min(counts, key=lambda ym: (counts[ym], ym))
            if counts[min_month] == 0:
                continue
            seasonality.append(SeasonalityItem(
                dong=item['dong'], sigungu=item['sigungu'],
                max_month=max_month, max_count=counts[max_month], min_month=min_month, min_count=counts[min_month],
                ratio=round(counts[max_month] / counts[min_month], 4)))
        seasonality.sort(key=lambda s: (-s.ratio, s.dong))

    inflow = InflowSection(monthly=monthly, by_dong=by_dong, seasonality=seasonality[:SEASONALITY_TOP],
                           seasonality_min_arrivals=SEASONALITY_MIN_ARRIVALS)
    return inflow, tourist_kpi, top_dong


def _calc_dining(session, months, period):
    """분석 3 지표 2. 도민 외식 구성 + KPI(도민 외식 소비). 월 × 업종 행은 분석 4 에서도 쓰므로 함께 돌려준다."""
    rows = repo.sum_dining_spend(session)          # 전체 월 × 19개 업종 (190행)
    month_total: dict[str, int] = defaultdict(int)
    amount: dict[tuple[str, str], int] = {}        # (월, 업종 코드) → 소비
    names: dict[str, str] = {}
    for row in rows:
        month_total[row['year_month']] += row['spend_amount']
        amount[(row['year_month'], row['industry_code'])] = row['spend_amount']
        names[row['industry_code']] = row['industry_name']

    monthly = []
    for ym in period:
        prev = _prev_month(months, ym)
        monthly.append(SpendMonthItem(
            year_month=ym, amount=month_total[ym],
            change_rate=_round4(_change(month_total[prev], month_total[ym])) if prev else None))
    spend_kpi = _month_value(months, period[-1], month_total)

    # 기간 구성비
    period_amount: dict[str, int] = defaultdict(int)
    for (ym, code), value in amount.items():
        if ym in period:
            period_amount[code] += value
    period_total = sum(period_amount.values())
    composition = sorted(
        (IndustryShare(code=code, name=names[code], amount=value, share=round(_ratio(value, period_total) or 0, 4))
         for code, value in period_amount.items()),
        key=lambda i: (-i.amount, i.code))

    # 시작 월 대비 증감 (구성비 기준 이상 업종만)
    increases, decreases = [], []
    first, last = period[0], period[-1]
    if first != last:
        first_total, last_total = month_total[first], month_total[last]
        for item in composition:
            from_amount, to_amount = amount.get((first, item.code), 0), amount.get((last, item.code), 0)
            if item.share < MIN_SHARE_FOR_RANK or from_amount == 0:
                continue
            change = IndustryChange(
                code=item.code, name=item.name, from_amount=from_amount, to_amount=to_amount,
                change_rate=round(_change(from_amount, to_amount), 4),
                share_from=round(from_amount / first_total, 4), share_to=round(to_amount / last_total, 4))
            (increases if change.change_rate > 0 else decreases if change.change_rate < 0 else []).append(change)
        increases.sort(key=lambda c: (-c.change_rate, c.code))
        decreases.sort(key=lambda c: (c.change_rate, c.code))

    dining = DiningSection(scope_note=SCOPE_DINING, monthly=monthly, composition=composition,
                           increases=increases[:CHANGE_TOP], decreases=decreases[:CHANGE_TOP],
                           min_share_for_rank=MIN_SHARE_FOR_RANK)
    return dining, spend_kpi, (amount, names)


def _calc_price(session, period, menu, spend_rows):
    """분석 4. 외식물가 대비 외식 소비 + KPI(제주가 가장 비싼 메뉴). 제외 메뉴(EXCLUDED_MENUS)는 비교에서 뺀다."""
    amount, industry_names = spend_rows
    first, last = period[0], period[-1]

    # price[(월, 메뉴)] = {시도 코드: 가격}
    price: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)
    menu_names: dict[str, str] = {}
    for row in repo.list_dining_prices(session, year_months=period):
        price[(row['year_month'], row['menu_code'])][row['region_code']] = row['price']
        menu_names[row['menu_code']] = row['menu_name']
    codes = _compare_menu_codes(menu_names)

    def jeju_and_others(ym, code):
        regions = price.get((ym, code), {})
        jeju = regions.get(JEJU_REGION_CODE)
        others = [p for region, p in regions.items() if region != JEJU_REGION_CODE]
        return jeju, (sum(others) / len(others) if others else None), regions

    def spend_index(code, ym):
        industry = MENU_INDUSTRY[code][0]
        return _index(amount.get((first, industry)), amount.get((ym, industry)))

    compare = []
    for code in codes:
        jeju, others_avg, regions = jeju_and_others(last, code)
        jeju_first = price.get((first, code), {}).get(JEJU_REGION_CODE)
        if jeju is None or not others_avg or not jeju_first:
            continue
        compare.append(MenuCompareItem(
            code=code, name=menu_names[code], jeju_price=jeju, others_avg=round(others_avg, 1),
            price_ratio=round(jeju / others_avg, 4),
            rank=1 + sum(1 for p in regions.values() if p > jeju), rank_total=len(regions),
            price_index=_index(jeju_first, jeju), spend_index=spend_index(code, last)))
    compare.sort(key=lambda c: (-c.price_ratio, c.code))

    # 추이를 보여 줄 메뉴: 고른 메뉴, 없으면 기간 중 제주 가격 변동이 가장 큰 메뉴
    if menu is None:
        movable = sorted(compare, key=lambda c: (-abs(c.price_index - 100), c.code))
        menu = movable[0].code if movable else codes[0]
    trend = []
    jeju_first = price.get((first, menu), {}).get(JEJU_REGION_CODE)
    for ym in period:
        jeju, others_avg, _ = jeju_and_others(ym, menu)
        if jeju is None or others_avg is None:
            continue
        trend.append(PriceTrendItem(
            year_month=ym, jeju_price=jeju, others_avg=round(others_avg, 1),
            price_index=_index(jeju_first, jeju), spend_index=spend_index(menu, ym)))

    priciest = (MenuPriceGap(code=compare[0].code, name=compare[0].name, jeju_price=compare[0].jeju_price,
                             others_avg=compare[0].others_avg, price_ratio=compare[0].price_ratio)
                if compare else None)
    section = PriceSection(
        scope_note=SCOPE_PRICE, menu=_menu_option(menu, menu_names, industry_names),
        trend=trend, compare=compare, excluded_menus=_excluded_menus())
    return section, priciest


# ---------------------------------------------------------------- insight, chat

async def get_insight(session: Session, cond: Sub2Condition) -> dict:
    summary = calc_summary(session, cond)
    return await create_insight(
        role=ROLE, topic=TOPIC, summary=_ai_summary(summary), conditions=_conditions(summary),
        focus=[
            '관광객이 몰리는 읍면동(관광지형)과 도민 생활권, 성수기에 집중되는 지역의 특징',
            '도민 외식에서 비중이 큰 업종과 기간 중 늘거나 줄어든 업종',
            '제주 외식물가가 다른 시도보다 비싼 메뉴, 가격이 오른 메뉴의 업종 소비가 어떻게 움직였는지(인과로 단정하지 말 것)',
        ],
    )


async def get_chat(session: Session, request) -> str:
    cond = Sub2Condition.model_validate(request.model_dump(include=set(Sub2Condition.model_fields)))
    summary = calc_summary(session, cond)
    messages = [{'role': m.role, 'content': m.content} for m in request.messages]
    return await create_chat_answer(
        role=ROLE, topic=TOPIC, summary=_ai_summary(summary), messages=messages, conditions=_conditions(summary))


def _conditions(s: SummaryResult) -> dict:
    return {'기간': f'{s.ym_from}~{s.ym_to}', '시': s.sigungu, '읍면동': s.dong,
            '외식물가 추이 메뉴': s.price.menu.name, '외식 소비·외식물가 범위': '제주 전체(지역 조건 미적용)'}


def _ai_summary(s: SummaryResult) -> dict:
    """AI 에 보낼 집계값 (sub2.md 6.3 1단계). 원본 행 없이 합계·상위·하위만 넣고 비율은 %로 바꾼다."""
    pct = lambda v: None if v is None else round(v * 100, 1)
    inflow, dining, price = s.inflow, s.dining, s.price
    ranked = [d for d in inflow.by_dong if d.tourist_share is not None]
    return {
        '유입(내비 도착)': {
            '기간 관광객 도착 합계': sum(m.tourist for m in inflow.monthly),
            '기간 도민 도착 합계': sum(m.resident for m in inflow.monthly),
            f'{s.kpi.tourist_arrivals.year_month} 관광객 도착': s.kpi.tourist_arrivals.value,
            '관광객 도착 전월 대비(%)': pct(s.kpi.tourist_arrivals.change_rate),
            '월별 도착': [{'월': m.year_month, '관광객': m.tourist, '도민': m.resident, '주의': m.note}
                       for m in inflow.monthly],
            '관광객 비중 상위 5개 읍면동(%)': [{'읍면동': d.dong, '관광객 비중': pct(d.tourist_share)} for d in ranked[:5]],
            '관광객 비중 하위 5개 읍면동(%)': [{'읍면동': d.dong, '관광객 비중': pct(d.tourist_share)} for d in ranked[-5:]],
            '계절 변동폭 상위 3개(최대 월 ÷ 최소 월)': [
                {'읍면동': x.dong, '배수': round(x.ratio, 2), '최대 월': x.max_month, '최소 월': x.min_month}
                for x in inflow.seasonality[:3]],
            '순위에서 뺀 읍면동': [d.dong for d in inflow.by_dong if d.excluded_reason],
        },
        '도민 외식 소비(제주 전체)': {
            f'{s.kpi.dining_spend.year_month} 외식 소비(원)': s.kpi.dining_spend.value,
            '전월 대비(%)': pct(s.kpi.dining_spend.change_rate),
            '세부업종 구성비 상위 5개(%)': [{'업종': i.name, '구성비': pct(i.share)} for i in dining.composition[:5]],
            '시작 월 대비 증가 상위 3개(%)': [{'업종': c.name, '증감률': pct(c.change_rate)} for c in dining.increases[:3]],
            '시작 월 대비 감소 상위 3개(%)': [{'업종': c.name, '증감률': pct(c.change_rate)} for c in dining.decreases[:3]],
            '증감 순위 기준': f'기간 구성비 {pct(dining.min_share_for_rank)}% 이상 업종만',
        },
        '외식물가(제주 vs 다른 시도 15개 평균)': {
            '메뉴별 비교(끝 월)': [
                {'메뉴': c.name, '제주 가격(원)': c.jeju_price, '다른 시도 평균(원)': round(c.others_avg),
                 '제주/평균(%)': pct(c.price_ratio), '16개 시도 중 순위': c.rank,
                 '제주 가격 지수(시작 월=100)': c.price_index, '연결 업종 소비 지수(시작 월=100)': c.spend_index}
                for c in price.compare],
            '비교에서 뺀 메뉴': [{'메뉴': e.name, '사유': e.reason} for e in price.excluded_menus],
        },
        '데이터 한계': LIMITS,
    }


# ---------------------------------------------------------------- 조건 확인

def _require_months(session) -> list[str]:
    months = repo.list_year_months(session)
    if not months:
        raise HTTPException(status_code=404, detail='sub2 데이터가 없습니다. backend/collectors/sub2/load.py 로 먼저 적재하세요.')
    return months


def _resolve_period(cond: Sub2Condition, months: list[str]) -> tuple[str, str]:
    ym_from, ym_to = cond.ym_from or months[0], cond.ym_to or months[-1]
    for ym in (ym_from, ym_to):
        if ym not in months:
            raise HTTPException(status_code=422, detail=f'조회 기간은 {months[0]}~{months[-1]} 안에서 고르세요: {ym}')
    if ym_from > ym_to:
        raise HTTPException(status_code=422, detail=f'시작 월({ym_from})이 끝 월({ym_to})보다 늦습니다.')
    return ym_from, ym_to


def _resolve_dongs(session, sigungu: str, dong: str) -> list[str]:
    if sigungu not in SIGUNGUS:
        raise HTTPException(status_code=404, detail=f'없는 시입니다: {sigungu}')
    codes = repo.find_dong_codes(session, sigungu=sigungu, dong=dong)
    if not codes:
        if not repo.find_dong_codes(session, dong=dong):
            raise HTTPException(status_code=404, detail=f'없는 읍면동입니다: {dong}')
        raise HTTPException(status_code=404, detail=f'{dong}은(는) {sigungu}에 속하지 않습니다.')
    return codes


def _check_menu(menu: str | None):
    if menu is None:
        return
    if menu in EXCLUDED_MENUS:
        name, reason = EXCLUDED_MENUS[menu]
        raise HTTPException(status_code=422, detail=f'{name}은(는) 비교에서 제외한 메뉴입니다. {reason}')
    if menu not in MENU_INDUSTRY:
        raise HTTPException(status_code=404, detail=f'없는 메뉴입니다: {menu}')


# ---------------------------------------------------------------- 내부 도우미

def _compare_menu_codes(menu_names) -> list[str]:
    """비교할 메뉴 코드(코드 순): 연결표에 있고, DB 에 있고, 제외 메뉴가 아닌 것."""
    return [code for code in sorted(MENU_INDUSTRY) if code in menu_names and code not in EXCLUDED_MENUS]


def _menu_option(code, menu_names, industry_names) -> MenuOption:
    industry_code, note = MENU_INDUSTRY[code]
    return MenuOption(code=code, name=menu_names.get(code, code), industry_code=industry_code,
                      industry_name=industry_names.get(industry_code, ''), mapping_note=note)


def _excluded_menus() -> list[ExcludedItem]:
    return [ExcludedItem(code=code, name=name, reason=reason) for code, (name, reason) in EXCLUDED_MENUS.items()]


def _industry_names(session) -> dict[str, str]:
    return {row['industry_code']: row['industry_name'] for row in repo.sum_dining_spend(session, by_month=False)}


def _prev_month(months: list[str], ym: str) -> str | None:
    i = months.index(ym)
    return months[i - 1] if i > 0 else None


def _month_value(months, ym, values: dict[str, int]) -> MonthValue:
    prev = _prev_month(months, ym)
    prev_value = values.get(prev) if prev else None
    value = values.get(ym, 0)
    return MonthValue(year_month=ym, value=value, prev_value=prev_value,
                      change_rate=round(_change(prev_value, value), 4) if prev_value else None)


def _ratio(part, whole) -> float | None:
    return round(part / whole, 4) if whole else None


def _round4(value) -> float | None:
    return None if value is None else round(value, 4)


def _change(before, after) -> float | None:
    return (after - before) / before if before else None


def _index(base, value) -> float | None:
    return round(value / base * 100, 2) if base and value is not None else None
