"""sub2 도민 외식·유입 패턴 비즈니스 계층 (calc_summary, 인사이트, 질문하기).

설계: docs/01_서비스기획_아키텍처설계서/sub2.md 2.4·4장·5·6절, sub2_DB_ERD.md
- DB 조회는 repositories/sub2.py 가 한다. 여기서는 제외 규칙 적용과 비율·지수·순위 계산만 한다.
- 시·읍면동 조건은 내비·sub1 BC카드처럼 읍면동이 있는 자료에만 건다. 음식점 세부 소비·외식물가는 제주 전체 값이다.
- 전월 대비는 조회 기간 밖이라도 데이터에 전월이 있으면 그 값과 비교한다(첫 달만 null).
- 1단계(sub2 단독): 분석 5 유입 패턴, 분석 3 세부업종 구성, 분석 4 외식물가 대비 소비
- 2단계(sub1 결합, _calc_combined): 분석 1 유입 대비 소비, 분석 2 차량 의존도, 분석 3 도민 음식점업 비중
  sub1 규칙을 그대로 따른다(sub2.md 2.4): 자료 없는 칸은 0 이 아니라 null, 이상치 칸은 합계에 넣고 순위·비중에서 뺌,
  이용건수 30건 미만은 순위에서 뺌. sub1 자료가 2026-09까지라 결합 분석은 조회 끝 월을 그 달로 자른다.
"""

import statistics
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.common.chat import create_chat_answer
from app.common.insight import create_insight
from app.models.sub1 import INDUSTRIES as CARD_INDUSTRIES
from app.models.sub2 import JEJU_REGION_CODE
from app.repositories import sub2 as repo
from app.schemas.sub2 import (
    CombinedSection, DiningSection, DongOption, DongShare, DongSpend, ExcludedItem, IndustryChange, IndustryShare,
    IndustrySpend, InflowSection, InflowSpendItem, Kpi, MenuCompareItem, MenuPriceChange, MenuPriceGap, MonthShare,
    MonthValue, NavDongItem, NavMonthItem, OptionsResult, PriceSection, SeasonalityItem,
    SpendMonthItem, Sub2Condition, SummaryResult, SupplyDongItem, SupplyGroup, SupplyGroupDong, SupplySection,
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

# 분석 4에서 뺄 외식물가 메뉴 (메뉴 코드 → (메뉴명, 화면에 보여 줄 제외 사유)).
# 행은 DB 에 그대로 두고, 가격 변화·제주 vs 다른 시도 비교·순위·KPI 에서만 뺀다.
# 사유는 /options 와 /summary 응답(excludedMenus)으로 내려 화면(외식물가 영역 안내)에 그대로 표시한다.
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
    '202610': '도민 도착 급증(9월 대비 +40%)',   # 원인 미확인(연휴·집계 방식 변경 가능성)은 LIMITS(푸터·AI)에만 둔다
}

# 계절 변동폭 해설: 원본 내비 CSV(목적지·카테고리)로 최대 달에 몰린 이유를 확인한 읍면동만 적는다 (행정동 코드 → {최대 달: 해설}).
# 목적지 정보는 DB에 적재하지 않으므로(읍면동 합계만 적재) 여기 상수로 둔다. 2026-12-15 data/raw/sub2 내비 CSV로 확인.
# 최대 달이 바뀌면(데이터 갱신, 기간 변경) 해설은 나가지 않는다.
SEASON_NOTES = {
    '5013025300': {'202601': '제주동백수목원·동백포레스트 등 동백 명소 방문이 1월에 몰림(동백 관련 목적지만 9월보다 약 1.5만 건 많음)'},   # 남원읍
    '5013052000': {'202601': '서귀포 시내 호텔 도착이 1월(9,306건)과 8월(8,682건) 모두 많은 숙박 거점으로, 1월이 근소하게 최대'},           # 정방동
}

# 순위에서 작은 표본을 빼는 기준 (제안, sub2.md 10절 7번)
# 상권 분석 업종 칩: sub3 음식 중분류(mcls_code) 묶음. 소분류 42개는 읍면동별로 너무 잘게 흩어져 중분류 수준에서 나눈다.
# sub1 카드는 업종이 5개뿐이라 '1곳당 관광객 소비'는 업종을 나눌 수 없다(전체만).
STORE_GROUPS = [
    ('korean', '한식', ['I201']),
    ('snack', '간이(분식·빵·치킨 등)', ['I210']),
    ('cafe', '카페', ['I212']),
    ('pub', '주점', ['I211']),
    ('western', '서양식', ['I204']),
    ('chinese', '중식', ['I202']),
    ('japanese', '일식', ['I203']),
    ('other', '그 밖(동남아·구내식당·뷔페)', ['I205', 'I207']),
]
MCLS_NAMES = {'I201': '한식', 'I202': '중식', 'I203': '일식', 'I204': '서양식', 'I205': '동남아시아',
              'I207': '구내식당·뷔페', 'I210': '기타 간이', 'I211': '주점', 'I212': '비알코올 음료점업'}

SEASONALITY_MIN_ARRIVALS = 50_000   # 계절 변동폭: 기간 관광객 도착이 이보다 적은 읍면동은 제외
MIN_SHARE_FOR_RANK = 0.01           # 외식 증감: 기간 구성비가 1% 미만인 업종은 제외(증감률이 튐)

SEASONALITY_TOP = 7                 # 계절 변동폭 표시 개수: 왼쪽 관광객 비중 차트(높은 곳·낮은 곳 각 5개)와 카드 높이를 맞춤
CHANGE_TOP = 5

# 2단계 sub1 결합 규칙
NAV_TO_CARD_VISITOR = {'관광객': '내국인 관광객', '도민': '도민'}   # 내비 관광객은 국내 내비 기록이라 내국인 관광객과 짝지음
MIN_USE_COUNT = 30              # 1건당 소비 순위에 넣는 최소 카드 이용건수 (sub1 Q8 MIN_COUNT 와 같음)
LOW_VEHICLE_QUANTILE = 0.25     # 차량 의존도 하위 25% 를 "차량 의존도 낮음"으로 표시 (제안, 제주 전체 기준)
RESTAURANT = '음식점업'

ALL = '전체'
SIGUNGUS = [ALL, '제주시', '서귀포시']
TOURIST, RESIDENT = '관광객', '도민'

ROLE = '제주 관광·외식 소비 데이터 분석가'
TOPIC = ('제주 읍면동별 관광객·도민 유입 패턴(내비 도착)과 유입 대비 카드 소비, 도민 외식 세부업종 구성, '
         '외식물가와 외식 소비의 관계')
LIMITS = [
    '내비 도착은 내비 이용자 표본이라 실제 방문자 수가 아니며, 지역끼리·월끼리 비교하는 상대 지표임',
    '도민은 생활권 안에서 내비를 덜 써서 도착이 적게 잡히므로 관광객 비중이 실제보다 높게 나옴',
    '2026-10 도민 도착 급증은 원인이 확인되지 않음(연휴 영향 + 집계 방식 변경 가능성)',
    '외식 소비는 BC카드 도민·개인 결제 기준이며 세부업종 자료는 지역 구분이 없는 제주 전체 값임',
    '외식물가는 조사 업소 평균이라 10개월 동안 가격이 그대로인 메뉴가 많고, 메뉴 가격과 업종 소비의 관계는 분석하지 않음',
    '삼겹살은 판매 단위가 시도마다 달라 200g 환산 가격으로만 비교함',
    '기간이 10개월뿐이라 증감에 계절 영향이 섞임',
    '상관은 인과가 아님',
    '유입 대비 소비·차량 의존도는 sub1 카드·방문객 자료가 2026-09까지라 결합 기간이 그 달까지임',
    '도착 1건당 소비는 BC카드 한 카드사, 가맹점 소재 읍면동 기준이며, 차 없이 오는 방문객의 소비도 분자에 들어가 '
    '차량 의존도가 낮은 곳(구도심·시내)에서 부풀려짐',
    'SKT 방문객은 연인원·읍면동 간 중복 포함 추정치라 차량 의존도는 상대 지표로만 봄',
    '내비 관광객은 내·외국인 구분이 없어 내국인 관광객으로 간주함(유입 대비 소비·차량 의존도의 분자·분모 짝)',
    '카드 자료가 없는 칸은 0이 아니라 자료 없음으로 두고, 단발성 고액 결제 의심 칸과 이용건수 30건 미만은 순위에서 뺌',
]
SCOPE_DINING = '제주 전체 기준(시·읍면동 조건 미적용). BC카드 도민·개인 외식 결제, 음식점 세부업종 19개'
SCOPE_PRICE = '제주 전체 기준(시·읍면동 조건 미적용). 행정안전부 지방물가정보 외식비'


# ---------------------------------------------------------------- options

def get_options(session: Session) -> OptionsResult:
    months = _require_months(session)
    return OptionsResult(
        year_months=months,
        sigungus=SIGUNGUS,
        dongs=[DongOption(name=row['emd_name'], sigungu=row['sigungu_name']) for row in repo.list_dongs(session)],
        excluded_menus=_excluded_menus(),
        excluded_dongs=[ExcludedItem(code=code, name=name, reason=reason) for code, (name, reason) in EXCLUDED_DONGS.items()],
    )


# ---------------------------------------------------------------- summary

def calc_summary(session: Session, cond: Sub2Condition) -> SummaryResult:
    """KPI, 유입 패턴(분석 5), 도민 외식 구성(분석 3), 외식물가 대비 소비(분석 4)를 한 번에 계산한다.

    없는 시·읍면동은 404, 데이터 범위 밖 기간은 422.
    """
    months = _require_months(session)
    ym_from, ym_to = _resolve_period(cond, months)
    period = [m for m in months if ym_from <= m <= ym_to]
    dong_codes = _resolve_dongs(session, cond.sigungu, cond.dong)

    inflow, tourist_kpi, top_dong = _calc_inflow(session, months, period, dong_codes)
    dining, spend_kpi, spend_rows = _calc_dining(session, months, period)
    price, priciest = _calc_price(session, period)
    combined, top_spend = _calc_combined(session, period, dong_codes)
    supply = _calc_supply(session)
    if combined.available:
        _add_resident_share(session, dining, combined, spend_rows)

    return SummaryResult(
        ym_from=ym_from, ym_to=ym_to, sigungu=cond.sigungu, dong=cond.dong,
        kpi=Kpi(tourist_arrivals=tourist_kpi, top_tourist_share_dong=top_dong,
                dining_spend=spend_kpi, priciest_menu=priciest, top_spend_per_arrival_dong=top_spend),
        inflow=inflow, dining=dining, price=price, combined=combined, supply=supply, notes=LIMITS,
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
                ratio=round(counts[max_month] / counts[min_month], 4),
                note=SEASON_NOTES.get(code, {}).get(max_month)))
        seasonality.sort(key=lambda s: (-s.ratio, s.dong))

    # 비중 기준선: 지역 조건과 상관없이 제주 전체(섬 제외). 시·읍면동을 골라도 같은 기준으로 비교한다
    jeju = {TOURIST: 0, RESIDENT: 0}
    for row in repo.sum_nav(session, by=('adm_dong_code', 'visitor_type'), year_months=period):
        if row['adm_dong_code'] not in EXCLUDED_DONGS:
            jeju[row['visitor_type']] += row['arrival_count']
    share_jeju = _ratio(jeju[TOURIST], jeju[TOURIST] + jeju[RESIDENT])

    inflow = InflowSection(monthly=monthly, by_dong=by_dong, seasonality=seasonality[:SEASONALITY_TOP],
                           seasonality_min_arrivals=SEASONALITY_MIN_ARRIVALS, tourist_share_jeju=share_jeju)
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
    # 월평균 기준선: 0부터 그리면 월 차이(약 16%)가 안 보여 평균 대비 차이로 그린다
    monthly_avg = round(sum(m.amount for m in monthly) / len(monthly)) if monthly else None
    for m in monthly:
        m.vs_avg_rate = _round4(_change(monthly_avg, m.amount)) if monthly_avg else None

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
                           min_share_for_rank=MIN_SHARE_FOR_RANK, monthly_avg=monthly_avg)
    return dining, spend_kpi, (amount, names)


def _calc_price(session, period):
    """분석 4. 외식물가: 메뉴별 제주 가격 변화 + 제주 vs 다른 시도 + KPI(제주가 가장 비싼 메뉴). 제외 메뉴(EXCLUDED_MENUS)는 뺀다.

    처음에는 메뉴 가격 지수와 연결 업종 소비 지수를 나란히 그렸으나, 8개 메뉴 중 5개는 기간 내내 가격이 같고
    소비 지수는 달력·계절 효과로 출렁여 관계를 설명하지 못해 소비 지수를 뺐다(2026-12-15).
    """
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

    compare = []
    for code in codes:
        jeju, others_avg, regions = jeju_and_others(last, code)
        if jeju is None or not others_avg:
            continue
        compare.append(MenuCompareItem(
            code=code, name=menu_names[code], jeju_price=jeju, others_avg=round(others_avg, 1),
            price_ratio=round(jeju / others_avg, 4),
            rank=1 + sum(1 for p in regions.values() if p > jeju), rank_total=len(regions)))
    compare.sort(key=lambda c: (-c.price_ratio, c.code))

    # 메뉴별 제주 가격 변화: 시작 월 → 끝 월, 가격이 바뀐 달(전월과 다른 달)
    changes = []
    for code in codes:
        series = [(ym, price.get((ym, code), {}).get(JEJU_REGION_CODE)) for ym in period]
        series = [(ym, p) for ym, p in series if p is not None]
        if not series:
            continue
        (_, p_first), (_, p_last) = series[0], series[-1]
        changed = [ym for (_, before), (ym, after) in zip(series, series[1:]) if after != before]
        changes.append(MenuPriceChange(
            code=code, name=menu_names[code], price_first=p_first, price_last=p_last,
            change_rate=_change(p_first, p_last), changed_months=changed))
    changes.sort(key=lambda c: (-(c.change_rate or 0), c.code))

    priciest = (MenuPriceGap(code=compare[0].code, name=compare[0].name, jeju_price=compare[0].jeju_price,
                             others_avg=compare[0].others_avg, price_ratio=compare[0].price_ratio)
                if compare else None)
    section = PriceSection(scope_note=SCOPE_PRICE, changes=changes, compare=compare, excluded_menus=_excluded_menus())
    return section, priciest


# ---------------------------------------------------------------- 2단계: sub1 결합

def _calc_combined(session, period, dong_codes):
    """분석 1(유입 대비 소비), 분석 2(차량 의존도), 분석 3 지표 1(도민 음식점업 비중) + KPI(1건당 소비 1위)."""
    card_months = repo.list_card_months(session)
    visitor_months = set(repo.list_visitor_months(session))
    months = [m for m in period if m in card_months and m in visitor_months]
    trend, _ = _restaurant_share(session, card_months, dong_codes)

    if not months:
        last = _fmt_ym(card_months[-1]) if card_months else '-'
        return CombinedSection(
            available=False, ym_from=None, ym_to=None,
            period_note=f'sub1 카드·방문객 자료가 {last}까지라 이 기간에는 결합 분석을 할 수 없습니다.',
            dongs=[], min_use_count=MIN_USE_COUNT, low_vehicle_threshold=None,
            restaurant_share_trend=trend, restaurant_share_period=None), None
    period_note = None
    if months != period:
        period_note = (f'sub1 카드·방문객 자료가 {_fmt_ym(card_months[-1])}까지라 결합 분석은 '
                       f'{_fmt_ym(months[0])}~{_fmt_ym(months[-1])} 기준입니다.')

    # 차량 의존도 기준값: 지역 조건과 상관없이 제주 전체(제외 읍면동 빼고) 하위 25%
    all_nav = {row['adm_dong_code']: row['arrival_count'] for row in
               repo.sum_nav(session, by=('adm_dong_code',), year_months=months, visitor_types=[TOURIST])}
    all_visitors = {row['adm_dong_code']: row['domestic_visitors'] for row in
                    repo.sum_visitors_by_dong(session, year_months=months)}
    dependency = {code: all_nav.get(code, 0) / v * 1000
                  for code, v in all_visitors.items() if v and code not in EXCLUDED_DONGS}
    threshold = (statistics.quantiles(dependency.values(), n=int(1 / LOW_VEHICLE_QUANTILE))[0]
                 if len(dependency) >= 4 else None)

    # 조건 안 읍면동: 관광객 도착 + 내국인 관광객 카드(업종별)
    nav = {row['adm_dong_code']: row for row in
           repo.sum_nav(session, by=('adm_dong_code',), year_months=months, dong_codes=dong_codes, visitor_types=[TOURIST])}
    card: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in repo.sum_card(session, by=('adm_dong_code', 'industry_name'), visitor_type=NAV_TO_CARD_VISITOR[TOURIST],
                             year_months=months, dong_codes=dong_codes):
        card[row['adm_dong_code']][row['industry_name']] = row

    items, rank_values = [], {}
    for code, row in nav.items():
        arrivals = row['arrival_count']
        cells = card.get(code, {})
        total = sum(c['amount'] for c in cells.values()) if cells else None
        clean = sum(c['amount_clean'] for c in cells.values()) if cells else None
        use_count = sum(c['use_count'] for c in cells.values()) if cells else None
        outliers = sum(c['outlier_count'] for c in cells.values()) if cells else 0
        excluded = EXCLUDED_DONGS.get(code)
        dep = None if excluded else dependency.get(code)

        if excluded:
            note = excluded[1]
        elif total is None or not arrivals:
            note = '카드 자료 또는 도착이 없음'
        elif use_count < MIN_USE_COUNT:
            note = f'카드 이용건수 {MIN_USE_COUNT}건 미만'
        else:
            note = None
            rank_values[code] = clean / arrivals   # 순위는 이상치 칸을 뺀 금액으로
        items.append(InflowSpendItem(
            dong=row['emd_name'], sigungu=row['sigungu_name'], tourist_arrivals=arrivals,
            tourist_spend=total, use_count=use_count,
            spend_per_arrival=None if excluded or total is None or not arrivals else round(total / arrivals, 1),
            domestic_visitors=all_visitors.get(code),
            vehicle_dependency=None if dep is None else round(dep, 2),
            low_vehicle=bool(dep is not None and threshold is not None and dep <= threshold),
            industries=[IndustrySpend(
                name=name,
                amount=cells[name]['amount'] if name in cells else None,
                share=_ratio(cells[name]['amount'], total) if name in cells and total else None,
            ) for name in CARD_INDUSTRIES],
            ranked=note is None,
            rank_note=note if note else (f'단발성 고액 결제 의심 칸 {outliers}개는 순위 계산에서 뺌' if outliers else None),
        ))
    codes = list(nav)
    order = {code: i for i, code in enumerate(sorted(rank_values, key=lambda c: -rank_values[c]))}
    items = [item for _, item in sorted(zip(codes, items), key=lambda pair: (
        pair[0] not in order, order.get(pair[0], 0), pair[1].dong))]

    top = next((i for i in items if i.ranked), None)
    top_spend = (DongSpend(dong=top.dong, sigungu=top.sigungu, spend_per_arrival=top.spend_per_arrival,
                           low_vehicle=top.low_vehicle) if top else None)

    _, period_share = _restaurant_share(session, months, dong_codes)
    combined = CombinedSection(
        available=True, ym_from=months[0], ym_to=months[-1], period_note=period_note,
        dongs=items, min_use_count=MIN_USE_COUNT,
        low_vehicle_threshold=None if threshold is None else round(threshold, 2),
        restaurant_share_trend=trend, restaurant_share_period=period_share)
    return combined, top_spend


def _restaurant_share(session, months, dong_codes):
    """도민 음식점업 비중(분석 3 지표 1): 월별 추이와 기간 전체 값. 이상치 칸은 뺀 금액으로 계산한다."""
    if not months:
        return [], None
    by_month: dict[str, dict[str, int]] = defaultdict(dict)
    for row in repo.sum_card(session, by=('year_month', 'industry_name'), visitor_type=RESIDENT,
                             year_months=months, dong_codes=dong_codes):
        by_month[row['year_month']][row['industry_name']] = row['amount_clean']
    trend = [MonthShare(year_month=m, share=_ratio(by_month[m].get(RESTAURANT, 0), sum(by_month[m].values()))
                        if m in by_month else None) for m in months]
    total = sum(sum(v.values()) for v in by_month.values())
    restaurant = sum(v.get(RESTAURANT, 0) for v in by_month.values())
    return trend, _ratio(restaurant, total)


def _add_resident_share(session, dining: DiningSection, combined: CombinedSection, spend_rows):
    """분석 3 지표 3: 세부업종 소비 ÷ 도민 전체 카드 소비(sub1, 제주 전체, 결합 기간). 구성비 항목에 채운다."""
    amount, _ = spend_rows
    months = [m for m in repo.list_card_months(session) if combined.ym_from <= m <= combined.ym_to]
    total = sum(row['amount_clean'] for row in repo.sum_card(session, by=(), visitor_type=RESIDENT, year_months=months))
    dining.resident_total_amount = total or None
    for item in dining.composition:
        spend = sum(amount.get((m, item.code), 0) for m in months)
        item.share_of_resident_total = _ratio(spend, total)


def _calc_supply(session) -> SupplySection:
    """3단계 sub3 결합: 상권 공급(스냅샷 한 달). 조회 기간·지역 조건과 상관없이 제주 전체를 계산한다.

    sub3 상가정보는 기준월 한 시점(지금 202609)뿐이라, 내비 도착·sub1 카드도 같은 달 한 달만 쓴다.
    유형 = 관광객 비중(제주 전체보다 높음/낮음) × 도착 1만 건당 음식점 수(제주 전체보다 많음/적음). 기준선은 섬 제외 제주 전체.
    """
    ym = repo.latest_store_snapshot(session)
    missing = None
    if ym is None:
        missing = 'sub3 상가정보 점포 수가 없습니다.'
    elif ym not in repo.list_year_months(session):
        missing = f'내비 도착 자료에 상가정보 기준월({_fmt_ym(ym)})이 없습니다.'
    elif ym not in repo.list_card_months(session):
        missing = f'sub1 카드 자료에 상가정보 기준월({_fmt_ym(ym)})이 없습니다.'
    if missing:
        return SupplySection(available=False, year_month=ym, note=missing, tourist_share_jeju=None,
                             store_density_jeju=None, dongs=[])

    stores = repo.sum_food_stores_by_dong(session, ym)
    nav: dict[str, dict[str, int]] = defaultdict(lambda: {TOURIST: 0, RESIDENT: 0})
    for row in repo.sum_nav(session, by=('adm_dong_code', 'visitor_type'), year_months=[ym]):
        nav[row['adm_dong_code']][row['visitor_type']] = row['arrival_count']
    food = {row['adm_dong_code']: row for row in
            repo.sum_card(session, by=('adm_dong_code', 'industry_name'), visitor_type=NAV_TO_CARD_VISITOR[TOURIST],
                          year_months=[ym]) if row['industry_name'] == RESTAURANT}

    # 기준선: 섬 제외 제주 전체
    kept = [code for code in nav if code not in EXCLUDED_DONGS]
    tourist_all = sum(nav[c][TOURIST] for c in kept)
    arrivals_all = sum(nav[c][TOURIST] + nav[c][RESIDENT] for c in kept)
    share_jeju = _ratio(tourist_all, arrivals_all)
    per10k_jeju = (sum(stores.get(c, 0) for c in kept) / arrivals_all * 10_000) if arrivals_all else None

    items = []
    for dong in repo.list_dongs(session):
        code = dong['adm_dong_code']
        counts = nav.get(code, {TOURIST: 0, RESIDENT: 0})
        arrivals = counts[TOURIST] + counts[RESIDENT]
        n_stores = stores.get(code)
        excluded = EXCLUDED_DONGS.get(code)
        card = food.get(code)
        share = per10k = per_store = None
        note = None
        if excluded:
            note = excluded[1]
        elif not arrivals or not n_stores:
            note = '도착 또는 음식점 자료가 없음'
        else:
            share = _ratio(counts[TOURIST], arrivals)
            per10k = round(n_stores / arrivals * 10_000, 2)
            if card and card['use_count'] >= MIN_USE_COUNT:
                per_store = round(card['amount_clean'] / n_stores, 1)
        if share is None or share_jeju is None or per10k_jeju is None:
            kind = 'excluded'
        else:
            kind = f"{'tourist' if share > share_jeju else 'local'}_{'dense' if per10k > per10k_jeju else 'short'}"
        items.append(SupplyDongItem(
            dong=dong['emd_name'], sigungu=dong['sigungu_name'], food_stores=n_stores, arrivals=arrivals,
            tourist_share=share, store_density=per10k,
            tourist_food_spend=card['amount'] if card else None, spend_per_store=per_store,
            type=kind, note=note))
    items.sort(key=lambda d: (d.store_density is None, d.store_density or 0, d.dong))

    # 업종 칩별: 관광객 비중 축은 그대로, 음식점 축만 그 업종 점포 수로 다시 계산한다
    by_mcls = repo.sum_food_stores_by_dong_mcls(session, ym)
    codes = {d['emd_name']: d['adm_dong_code'] for d in repo.list_dongs(session)}
    all_mcls = sorted({m for _, m in by_mcls})
    groups = [_supply_group('all', '전체', all_mcls, by_mcls, nav, kept, arrivals_all, items, codes, share_jeju)]
    groups += [_supply_group(code, name, mcls, by_mcls, nav, kept, arrivals_all, items, codes, share_jeju)
               for code, name, mcls in STORE_GROUPS]
    return SupplySection(
        available=True, year_month=ym, note=None, tourist_share_jeju=share_jeju,
        store_density_jeju=None if per10k_jeju is None else round(per10k_jeju, 2), dongs=items, groups=groups)


def _supply_group(code, name, mcls_codes, by_mcls, nav, kept, arrivals_all, items, codes, share_jeju) -> SupplyGroup:
    """업종 칩 하나의 읍면동별 도착 1만 건당 점포 수와 유형. 점포가 0 인 읍면동도 0 으로 계산한다(음식점 적음)."""
    def stores_of(dong_code):
        return sum(by_mcls.get((dong_code, m), 0) for m in mcls_codes)

    density_jeju = (sum(stores_of(c) for c in kept) / arrivals_all * 10_000) if arrivals_all else None
    dongs = []
    for item in items:   # 전체와 같은 순서
        dong_code = codes[item.dong]
        n = stores_of(dong_code)
        counts = nav.get(dong_code, {TOURIST: 0, RESIDENT: 0})
        arrivals = counts[TOURIST] + counts[RESIDENT]
        density = None if dong_code in EXCLUDED_DONGS or not arrivals else round(n / arrivals * 10_000, 2)
        if density is None or item.tourist_share is None or share_jeju is None or density_jeju is None:
            kind = 'excluded'
        else:
            kind = f"{'tourist' if item.tourist_share > share_jeju else 'local'}_{'dense' if density > density_jeju else 'short'}"
        dongs.append(SupplyGroupDong(dong=item.dong, stores=n, store_density=density, type=kind))
    return SupplyGroup(
        code=code, name=name, mcls_names=[MCLS_NAMES.get(m, m) for m in mcls_codes],
        stores_jeju=sum(stores_of(c) for c in codes.values()),
        store_density_jeju=None if density_jeju is None else round(density_jeju, 2), dongs=dongs)


def _fmt_ym(ym: str) -> str:
    return f'{ym[:4]}-{ym[4:]}'


# ---------------------------------------------------------------- insight, chat

async def get_insight(session: Session, cond: Sub2Condition) -> dict:
    summary = calc_summary(session, cond)
    return await create_insight(
        role=ROLE, topic=TOPIC, summary=_ai_summary(summary), conditions=_conditions(summary),
        focus=[
            '관광객이 몰리는 읍면동(관광지형)과 도민 생활권, 성수기에 집중되는 지역의 특징',
            '도민 외식에서 비중이 큰 업종과 기간 중 늘거나 줄어든 업종',
            '제주 외식물가가 다른 시도보다 비싼 메뉴와 기간 중 제주 가격이 바뀐 메뉴(가격이 그대로인 메뉴가 많다는 점도 함께)',
            '관광객 도착 1건당 소비가 높은 읍면동과 낮은 읍면동. 차량 의존도가 낮은 곳(도보·대중교통 방문)은 1건당 소비가 부풀려지므로 함께 해석',
            '관광객이 많은데 도착 대비 음식점이 적은 읍면동과 음식점이 몰린 읍면동(한 달 스냅샷, 원인으로 단정하지 말 것)',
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
            '외식 소비·외식물가 범위': '제주 전체(지역 조건 미적용)',
            'sub1 결합 분석 기간': f'{s.combined.ym_from}~{s.combined.ym_to}' if s.combined.available else '없음'}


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
                 '제주/평균(%)': pct(c.price_ratio), '16개 시도 중 순위': c.rank}
                for c in price.compare],
            '메뉴별 제주 가격 변화(시작 월 → 끝 월)': [
                {'메뉴': c.name, '시작 월 가격(원)': c.price_first, '끝 월 가격(원)': c.price_last,
                 '증감(%)': pct(c.change_rate), '가격이 바뀐 달': c.changed_months}
                for c in price.changes],
            '비교에서 뺀 메뉴': [{'메뉴': e.name, '사유': e.reason} for e in price.excluded_menus],
        },
        '유입 대비 소비(sub1 결합)': _ai_combined(s, pct),
        '상권 공급(sub3 결합, 한 달 스냅샷)': _ai_supply(s, pct),
        '데이터 한계': LIMITS,
    }


SUPPLY_TYPE_NAMES = {'tourist_short': '관광객 많음·음식점 적음', 'tourist_dense': '관광객 많음·음식점 많음',
                     'local_short': '도민 많음·음식점 적음', 'local_dense': '도민 많음·음식점 많음'}


def _ai_supply(s: SummaryResult, pct) -> dict:
    p = s.supply
    if not p.available:
        return {'안내': p.note}
    density = [d for d in p.dongs if d.store_density is not None]   # 이미 도착 1만 건당 음식점 적은 순
    per_store = sorted((d for d in p.dongs if d.spend_per_store is not None), key=lambda d: -d.spend_per_store)
    item = lambda d: {'읍면동': d.dong, '유형': SUPPLY_TYPE_NAMES.get(d.type), '음식점 수': d.food_stores,
                      '도착 1만 건당 음식점 수': d.store_density}
    return {
        '기준월': p.year_month,
        '기준선(섬 제외 제주 전체)': {'관광객 비중(%)': pct(p.tourist_share_jeju), '도착 1만 건당 음식점 수': p.store_density_jeju},
        '유형별 읍면동 수': {name: sum(d.type == code for d in p.dongs) for code, name in SUPPLY_TYPE_NAMES.items()},
        '도착 대비 음식점이 적은 5곳': [item(d) for d in density[:5]],
        '도착 대비 음식점이 많은 5곳': [item(d) for d in density[-5:]],
        '음식점 1곳당 관광객 음식점 소비 상위 5곳(원)': [{'읍면동': d.dong, '소비': round(d.spend_per_store)} for d in per_store[:5]],
        '주의': ['sub3 점포 수는 한 시점 스냅샷이고, 내비·카드도 같은 한 달 값이다',
                 '용담2동은 제주공항이 있어 도착이 많아 음식점 수가 적게 나온다',
                 '1곳당 소비는 내국인 관광객 BC카드만이라 실제 매출이 아니다'],
    }


def _ai_combined(s: SummaryResult, pct) -> dict:
    c = s.combined
    if not c.available:
        return {'안내': c.period_note}
    ranked = [d for d in c.dongs if d.ranked]
    item = lambda d: {'읍면동': d.dong, '1건당 소비(원)': round(d.spend_per_arrival),
                      '방문객 1,000명당 내비 도착': d.vehicle_dependency, '차량 의존도 낮음': d.low_vehicle}
    resident = [i for i in s.dining.composition if i.share_of_resident_total is not None][:5]
    return {
        '기간': f'{c.ym_from}~{c.ym_to}', '기간 안내': c.period_note,
        '관광객 도착 1건당 내국인 관광객 카드 소비 상위 5개': [item(d) for d in ranked[:5]],
        '하위 5개': [item(d) for d in ranked[-5:]],
        '차량 의존도 낮음 기준(제주 전체 하위 25%)': c.low_vehicle_threshold,
        '순위에서 뺀 읍면동': [{'읍면동': d.dong, '사유': d.rank_note} for d in c.dongs if not d.ranked],
        # 도민 음식점업 비중 추이는 2026-12-15 화면에서 빼면서 AI 근거에서도 뺐다(응답 필드는 유지)
        '세부업종 ÷ 도민 전체 카드 소비 상위 5개(%)': [
            {'업종': i.name, '비중': pct(i.share_of_resident_total)} for i in resident],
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


# ---------------------------------------------------------------- 내부 도우미

def _compare_menu_codes(menu_names) -> list[str]:
    """비교할 메뉴 코드(코드 순): DB 에 있고 제외 메뉴가 아닌 것."""
    return [code for code in sorted(menu_names) if code not in EXCLUDED_MENUS]


def _excluded_menus() -> list[ExcludedItem]:
    return [ExcludedItem(code=code, name=name, reason=reason) for code, (name, reason) in EXCLUDED_MENUS.items()]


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
