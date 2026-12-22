"""기대값. fakedb.py 의 시드 규칙을 산술로 더해 구했다(앱 코드는 쓰지 않는다). 단위는 원, 증감률은 %.

명세(SPEC_sub1.md)의 계산 규칙(합계는 이상치 포함, 증감률은 전년 같은 달 대비)을 여기서 따로 적용한다.
"""

import re

from fakedb import DONGS, EXTRA_INDUSTRY, IND_W, MONTHS, OUTLIER, UNIT, VISITORS, base_amount, extra_amount

B = '/api/sub1'
TYPES = ['도민', '내국인 관광객', '외국인 관광객']
INDUSTRIES = ['소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업']
YEARS = ['2022', '2023', '2024', '2025']


def months_of(year):
    return [m for m in MONTHS if m.startswith(year)]


def amount(months, types=TYPES, dongs=tuple(DONGS), industries=tuple(INDUSTRIES), outlier=True):
    """시드 규칙으로 합계를 낸다. outlier=False 면 이상치 셀을 뺀다."""
    total = 0
    for ym in months:
        for t in types:
            for ind in industries:
                for dong in dongs:
                    if ind in IND_W:
                        total += base_amount(t, ym[:4], ind, dong)
                    if ind == EXTRA_INDUSTRY and t == '도민' and dong == '연동':
                        total += extra_amount(ym)
        o_ym, o_t, o_dong, o_ind, o_amount, _ = OUTLIER
        if outlier and ym == o_ym and o_t in types and o_dong in dongs and o_ind in industries:
            total += o_amount
    return total


def growth(now, before):
    return round((now / before - 1) * 100, 1)


def r1(x):
    return None if x is None else round(x, 1)


Y2024, Y2025 = months_of('2024'), months_of('2025')
PREV_2025 = ['202401', '202402', '202403']   # 2025년 1~3월과 비교하는 전년 같은 달

# 기본 조건(가장 최근 연도 2025년 1~3월, 제주 전체, 모든 업종)
TOTAL_2025 = amount(Y2025)                     # 720,960,000
PREV_TOTAL_2025 = amount(PREV_2025)            # 675,600,000
GROWTH_2025 = growth(TOTAL_2025, PREV_TOTAL_2025)   # 6.7
BY_TYPE_2025 = [(t, amount(Y2025, [t]), growth(amount(Y2025, [t]), amount(PREV_2025, [t]))) for t in TYPES]
TOURIST_SHARE_2025 = round((amount(Y2025, TYPES[1:])) / TOTAL_2025 * 100, 1)

# 2024년(12개월): 이상치(9억)가 합계에 들어 있다
TOTAL_2024 = amount(Y2024)                     # 3,656,400,000
TOTAL_2024_NO_OUTLIER = amount(Y2024, outlier=False)
GROWTH_2024 = growth(TOTAL_2024, amount(months_of('2023')))
YEAR_TOTALS = {y: amount(months_of(y)) for y in YEARS}

# 방문 대비 소비 지수(2024년): 지수 = 가중 × 방문객 합 × 100 ÷ (가중 합 × 그 읍면동 방문객). 도민 셀·이상치는 들어가지 않는다
W_SUM = sum(w for _, w in DONGS.values())
DOMESTIC_SUM = sum(v[0] for v in VISITORS.values())
FOREIGN_SUM = sum(v[1] for v in VISITORS.values())
INDEX_DOMESTIC_2024 = [('애월읍', 135.0), ('안덕면', 112.5), ('한림읍', 112.5), ('연동', 90.0), ('성산읍', 75.0)]   # 한림읍·안덕면 동점 → 이름 오름차순
INDEX_FOREIGN_2024 = [('연동', 250.0), ('한림읍', 250.0), ('애월읍', 93.75), ('안덕면', 62.5), ('성산읍', 41.67)]   # 연동·한림읍 동점 → 이름 오름차순


def index_value(dong, kind):
    w = DONGS[dong][1]
    if kind == 'domestic':
        return w * DOMESTIC_SUM * 100 / (W_SUM * VISITORS[dong][0])
    return w * FOREIGN_SUM * 100 / (W_SUM * VISITORS[dong][1])


def messages(*texts):
    """질문 하나를 마지막에 둔 대화."""
    return [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': t} for i, t in enumerate(texts)]


def phone_like(text):
    """글에서 전화번호처럼 보이는 것(010 등으로 시작하는 10~11자리, 하이픈·점·공백으로 끊은 것 포함)을 찾는다."""
    return re.findall(r'(?<!\d)01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)', text)
