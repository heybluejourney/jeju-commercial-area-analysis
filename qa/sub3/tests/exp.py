"""기대값. 앱 코드를 쓰지 않고 명세(docs/SPEC_sub3.md) 4절의 공식으로 fakedb 표본에서 따로 계산한다.
핵심 합계는 손으로 더한 상수로도 적어 두고, 공식 계산과 같은지 test_D7 에서 함께 본다.
"""

from collections import defaultdict

from fakedb import INDUSTRIES, REGIONS, STORES

B = '/api/sub3'
ALL = '전체'
SIGUNGU = {name: sg for _, sg, name in REGIONS}
VIEW = {mcls: view for _, mcls, view, _ in INDUSTRIES}
SEG = {mcls: seg for _, mcls, _, seg in INDUSTRIES}
MIN = {'general': (100, 30), 'specialized': (30, 10)}   # (전체 업종, 업종 선택) 기본값
NAMES = {'general': '일반 상권형', 'specialized': '전문·사무서비스형'}

# 손으로 더한 값
GENERAL_TOTAL = 1458        # 330 + 400 + 400 + 100 + 200 + (7+5+5+4+3+3+1)
SPECIALIZED_TOTAL = 139     # 50 + 39 + 40 + 10
GENERAL_VIEWS = [('음식', 668), ('소매', 398), ('숙박', 392)]
SPECIALIZED_VIEWS = [('부동산', 109), ('보건의료', 30)]
GENERAL_DONG_TOP10 = [('노형동', 400), ('애월읍', 400), ('연동', 330), ('성산읍', 200), ('남원읍', 100),
                      ('한림읍', 7), ('구좌읍', 5), ('조천읍', 5), ('일도1동', 4), ('삼도1동', 3)]
FOOD_DETAIL_TOP8 = [('한식', 338), ('카페', 150), ('중식', 70), ('서양식', 30), ('일식', 30), ('분식', 22), ('주점', 14), ('제과', 9)]


def by_view(segment):
    """counts[읍면동][업종 묶음] = 점포 수 (그 구분 안)."""
    out = defaultdict(lambda: defaultdict(int))
    for dong, row in STORES.items():
        for mcls, n in row.items():
            if SEG[mcls] == segment and n > 0:
                out[dong][VIEW[mcls]] += n
    return out


def ordered(pairs):
    """수 큰 순, 같으면 이름 가나다순."""
    return sorted(pairs, key=lambda kv: (-kv[1], kv[0]))


def expected(segment='general', region=ALL, industry=ALL, dong=ALL, min_all=None, min_ind=None):
    """명세 규칙 11~19 로 summary 기대값을 만든다."""
    counts = by_view(segment)
    view_total = defaultdict(int)
    for row in counts.values():
        for v, n in row.items():
            view_total[v] += n
    seg_total = sum(view_total.values())
    dong_total = {d: sum(r.values()) for d, r in counts.items()}
    value = {d: (dong_total[d] if industry == ALL else counts[d].get(industry, 0)) for d in counts}
    in_region = [d for d in counts if region == ALL or SIGUNGU[d] == region]
    scope = in_region if dong == ALL else [dong]
    a, i = MIN[segment]
    applied = (min_all if min_all is not None else a) if industry == ALL else (min_ind if min_ind is not None else i)

    if industry == ALL:
        chart = defaultdict(int)
        for d in scope:
            for v, n in counts[d].items():
                chart[v] += n
        chart = ordered([kv for kv in chart.items() if kv[1] > 0])
    else:
        chart = defaultdict(int)
        for d in scope:
            for mcls, n in STORES[d].items():
                if SEG[mcls] == segment and VIEW[mcls] == industry:
                    chart[mcls] += n
        chart = ordered([kv for kv in chart.items() if kv[1] > 0])[:8]
    ranked = ordered([(d, value[d]) for d in in_region])
    dong_chart = [kv for kv in ranked if kv[1] > 0][:10]
    rank = total_rank = None
    if dong != ALL:
        all_dongs = list(counts)   # 이 구분에 점포가 있는 읍면동 + 다른 구분에만 점포가 있는 읍면동
        for d in STORES:
            if d not in all_dongs:
                all_dongs.append(d)
        order = ordered([(d, value.get(d, 0)) for d in all_dongs])
        rank, total_rank = [d for d, _ in order].index(dong) + 1, len(order)
    conc = []
    views = list(view_total) if industry == ALL else [industry]
    for d in scope:
        for v in views:
            n = counts[d].get(v, 0)
            if n == 0 or n < applied:
                continue
            share, base = n / dong_total[d], view_total[v] / seg_total
            conc.append((d, v, round(share / base, 6), n))
    conc.sort(key=lambda t: (-t[2], t[0], t[1]))
    heat_dongs = [d for d, _ in ordered([(d, dong_total[d]) for d in in_region])][:10]
    heat_views = [v for v, _ in ordered(list(view_total.items()))]
    cells = sorted((d, v, n, round(n / dong_total[d], 6), round(n / dong_total[d] / (view_total[v] / seg_total), 6), n >= applied)
                   for d in heat_dongs for v, n in counts[d].items())
    return dict(total=sum(value.get(d, 0) for d in scope), chart=chart, dong_chart=dong_chart, rank=rank, rank_total=total_rank,
                conc=conc[:10], heat_dongs=heat_dongs, heat_views=heat_views, cells=cells, applied=applied)


def got(body):
    """응답에서 기대값과 같은 모양을 뽑는다."""
    k = body['kpi']
    return dict(total=k['totalCount'], chart=[(i['name'], i['value']) for i in body['industryChart']],
                dong_chart=[(i['name'], i['value']) for i in body['dongChart']], rank=k['dongRank'], rank_total=k['dongRankTotal'],
                conc=[(c['dong'], c['industry'], round(c['index'], 6), c['count']) for c in body['concentration']],
                heat_dongs=body['heatmap']['dongs'], heat_views=body['heatmap']['industries'],
                cells=sorted((c['dong'], c['industry'], c['count'], round(c['share'], 6), round(c['index'], 6), c['reliable']) for c in body['heatmap']['cells']),
                applied=body['minStores']['applied'])


def messages(*texts):
    """질문 하나를 마지막에 둔 대화(사용자·AI 번갈아)."""
    n = len(texts)
    return [{'role': 'user' if (n - 1 - i) % 2 == 0 else 'assistant', 'content': t} for i, t in enumerate(texts)]


def phone_like(text):
    """글에서 전화번호처럼 보이는 것(하이픈·점·공백으로 끊은 것 포함)을 찾는다."""
    import re
    digits = re.sub(r'[-.\s]', '', text)
    return re.findall(r'(?<!\d)01[016789]\d{7,8}(?!\d)', digits)
