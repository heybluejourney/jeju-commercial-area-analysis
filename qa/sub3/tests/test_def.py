"""D(정렬·통계), F(한도·검사 순서), I(전체 흐름), J(DB) 항목. 명세: docs/SPEC_sub3.md"""

import pytest
from fastapi.testclient import TestClient
from qa_kit import record
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import fakedb
from exp import B, GENERAL_TOTAL, expected, got

SUM, INS, CHAT, OPT = f'{B}/summary', f'{B}/insight', f'{B}/chat', f'{B}/options'
Q = [{'role': 'user', 'content': '질문'}]


def pairs(items):
    return [(i['name'], i['value']) for i in items]


# ───────── D. 정렬과 동점 ─────────

def test_D4_dong_chart_ties_by_name(client):
    """읍면동 막대: 점포 수가 같으면 이름순(노형동<애월읍, 구좌읍<조천읍), 10위 경계 동점은 삼도1동이 남고 이도1동이 빠진다."""
    r = client.get(SUM)
    body = record.check(r, 200, sample='읍면동 동점 3쌍')
    names = [i['name'] for i in body['dongChart']]
    record.same((['노형동', '애월읍'], ['구좌읍', '조천읍'], '삼도1동', False), (names[:2], names[6:8], names[-1], '이도1동' in names), '동점 순서와 10위 경계', resp=r)


def test_D4_heatmap_rows_ties_by_name(client):
    """히트맵 행(점포 많은 상위 10개 동)도 같은 수면 이름순이다."""
    r = client.get(SUM)
    body = record.check(r, 200, sample='히트맵 행 동점')
    record.same(['노형동', '애월읍', '연동', '성산읍', '남원읍', '한림읍', '구좌읍', '조천읍', '일도1동', '삼도1동'], body['heatmap']['dongs'], '히트맵 행 10개', resp=r)


def test_D4_industry_chart_ties_by_name(client):
    """업종 막대: 애월읍의 소매 150·숙박 150 동점은 이름순(소매<숙박)이다."""
    r = client.get(SUM, params={'dong': '애월읍'})
    body = record.check(r, 200, sample='애월읍 업종 동점')
    record.same([('소매', 150), ('숙박', 150), ('음식', 100)], pairs(body['industryChart']), '소매·숙박 동점', resp=r)


def test_D4_detail_chart_ties_by_name(client):
    """세부 업종 막대: 서양식 30·일식 30 동점은 이름순이다."""
    r = client.get(SUM, params={'industry': '음식'})
    body = record.check(r, 200, sample='세부 업종 동점')
    names = [i['name'] for i in body['industryChart']]
    record.same(['서양식', '일식'], names[3:5], '서양식·일식', resp=r)


def test_D4_dong_rank_tie(client):
    """읍면동 순위: 노형동·애월읍 400 동점이면 이름순으로 노형동 1위, 애월읍 2위다."""
    a = client.get(SUM, params={'dong': '노형동'}).json()['kpi']
    r = client.get(SUM, params={'dong': '애월읍'})
    b = record.check(r, 200, sample='순위 동점')['kpi']
    record.same([(1, 12), (2, 12)], [(a['dongRank'], a['dongRankTotal']), (b['dongRank'], b['dongRankTotal'])], '노형동 1위, 애월읍 2위', resp=r)


TIE_STORES = {   # 연동·노형동이 같은 구성 → 쏠림 지수 동점. 같은 동 안에서도 음식·소매 동점. 넣는 순서는 연동이 먼저
    '연동': {'한식': 100, '슈퍼마켓': 100},
    '노형동': {'한식': 100, '슈퍼마켓': 100},
    '애월읍': {'한식': 50, '슈퍼마켓': 50, '호텔': 200},
}


def test_D4_concentration_ties_by_dong_then_industry(client_with):
    """쏠림 지수가 같으면 읍면동 이름 → 업종 이름순이다(넣은 순서와 다르게)."""
    c = client_with(stores=TIE_STORES, old=False)
    r = c.get(SUM)
    body = record.check(r, 200, sample='쏠림 지수 동점 4개')
    record.same([('애월읍', '숙박'), ('노형동', '소매'), ('노형동', '음식'), ('연동', '소매'), ('연동', '음식')],
                [(i['dong'], i['industry']) for i in body['concentration']], '애월읍 숙박 2.33, 나머지 1.4 동점', resp=r)


def test_D4_insert_order_does_not_matter(client_with):
    """데이터를 넣은 순서를 거꾸로 해도 응답이 같다(정렬이 넣은 순서에 기대지 않는다)."""
    rev = {d: dict(reversed(list(row.items()))) for d, row in reversed(list(fakedb.STORES.items()))}
    c = client_with(stores=rev)
    for params in ({}, {'industry': '음식'}, {'segment': 'specialized'}):
        r = c.get(SUM, params=params)
        body = record.check(r, 200, sample=f'거꾸로 넣은 데이터 {params}')
        record.same(expected(**params), got(body), f'거꾸로 넣어도 같음 {params}', resp=r)


def test_D4_same_result_every_call(client):
    """같은 조건을 여러 번 불러도 순서가 같다."""
    first = client.get(SUM).json()
    r = client.get(SUM)
    record.same(first, r.json(), '두 번 부른 결과가 같다', resp=r)


# ───────── D. 조건을 함께 쓰기 ─────────

COMBOS = [
    {'region': '서귀포시', 'industry': '숙박'},
    {'region': '제주시', 'industry': '음식'},
    {'segment': 'specialized', 'region': '제주시', 'industry': '부동산', 'dong': '노형동'},
    {'segment': 'specialized', 'region': '서귀포시'},
    {'region': '서귀포시', 'dong': '성산읍', 'industry': '숙박'},
]


@pytest.mark.parametrize('params', COMBOS, ids=[str(p) for p in COMBOS])
def test_D6_combined_conditions(client, params):
    """구분·시·군·업종·읍면동을 함께 걸어도 모든 칸이 명세 공식과 같다."""
    r = client.get(SUM, params=params)
    body = record.check(r, 200, sample=f'조건 {params}')
    record.same(expected(**params), got(body), '조건을 함께 건 결과', resp=r)


# ───────── D. 통계 계산 ─────────

def test_D7_region_totals_add_up(client):
    """제주시 + 서귀포시 = 전체 (1,158 + 300 = 1,458)."""
    a = client.get(SUM, params={'region': '제주시'}).json()['kpi']['totalCount']
    r = client.get(SUM, params={'region': '서귀포시'})
    b = record.check(r, 200, sample='시·군 합계')['kpi']['totalCount']
    record.same((1158, 300, GENERAL_TOTAL), (a, b, a + b), '시·군 합계', resp=r)


def test_D7_zero_stores(client):
    """점포가 0개인 조건(전문·사무서비스형, 서귀포시, 보건의료): 0, null, 빈 목록이다."""
    r = client.get(SUM, params={'segment': 'specialized', 'region': '서귀포시', 'industry': '보건의료'})
    body = record.check(r, 200, sample='점포 0개', kpi={'totalCount': 0, 'topItem': None, 'topDong': None, 'dongRank': None, 'dongRankTotal': None},
                        industryChart=[], dongChart=[], concentration=[])
    record.same(expected('specialized', '서귀포시', '보건의료'), got(body), '0개 조건 전부', resp=r)


def test_D7_zero_stores_selected_dong(client):
    """고른 읍면동에 그 업종 점포가 0개(성산읍 보건의료)면 0개이고, 순위는 0개인 동네끼리 이름순이다."""
    r = client.get(SUM, params={'segment': 'specialized', 'dong': '성산읍', 'industry': '보건의료'})
    body = record.check(r, 200, sample='고른 동네 0개')
    record.same(expected('specialized', dong='성산읍', industry='보건의료'), got(body), '성산읍 보건의료', resp=r)


def test_D7_one_dong(client):
    """읍면동 하나(남원읍)만 있는 범위."""
    r = client.get(SUM, params={'dong': '남원읍'})
    body = record.check(r, 200, sample='남원읍 하나', kpi={'totalCount': 100, 'topItem': {'name': '숙박', 'value': 41}, 'topDong': {'name': '노형동', 'value': 400},
                                                           'dongRank': 5, 'dongRankTotal': 12})
    record.same(expected(dong='남원읍'), got(body), '남원읍', resp=r)


@pytest.mark.parametrize('where', ['처음', '가운데', '마지막'])
def test_D7_max_position(client_with, where):
    """가장 큰 동네가 처음·가운데·마지막에 들어가 있어도 최다 지역·최다 업종을 맞게 고른다."""
    big = ('노형동', {'한식': 90, '슈퍼마켓': 10})
    others = [('연동', {'한식': 10, '호텔': 20}), ('애월읍', {'펜션': 50})]
    order = {'처음': [big, *others], '가운데': [others[0], big, others[1]], '마지막': [*others, big]}[where]
    c = client_with(stores=dict(order), old=False)
    r = c.get(SUM)
    record.check(r, 200, sample=f'최댓값이 {where}', kpi={'totalCount': 180, 'topItem': {'name': '음식', 'value': 100}, 'topDong': {'name': '노형동', 'value': 100},
                                                     'dongRank': None, 'dongRankTotal': None})


def test_D7_not_divisible_share(client):
    """나누어떨어지지 않는 비중·지수(연동 음식 200/330)를 반올림하지 않고 계산한다."""
    r = client.get(SUM)
    body = record.check(r, 200, sample='나누어떨어지지 않는 비중')
    cell = next(c for c in body['heatmap']['cells'] if c['dong'] == '연동' and c['industry'] == '음식')
    record.same((200 / 330, (200 / 330) / (668 / 1458)), (cell['share'], cell['index']), '연동 음식 비중·지수', resp=r)


def test_D7_index_weighted_average_is_one(client):
    """쏠림 지수를 동네 점포 비중으로 가중 평균하면 업종마다 1.0 이다(전문·사무서비스형, 읍면동 4개라 히트맵에 모두 있음)."""
    r = client.get(SUM, params={'segment': 'specialized'})
    body = record.check(r, 200, sample='가중 평균 1.0')
    cells = body['heatmap']['cells']
    tot = {}
    for c in cells:
        tot[c['dong']] = tot.get(c['dong'], 0) + c['count']
    seg = sum(tot.values())
    avg = {v: round(sum(tot[c['dong']] / seg * c['index'] for c in cells if c['industry'] == v), 9) for v in ('부동산', '보건의료')}
    record.same({'부동산': 1.0, '보건의료': 1.0}, avg, '업종별 가중 평균', resp=r)


def test_D7_latest_snapshot_only(client):
    """옛 기준월(202606)의 점포(연동 999, 추자면 999)는 합계·선택지에 들어가지 않는다."""
    opts = client.get(OPT).json()
    r = client.get(SUM, params={'dong': '연동'})
    body = record.check(r, 200, sample='최신 기준월만', yearMonth='202609')
    record.same((330, False), (body['kpi']['totalCount'], any(d['name'] == '추자면' for d in opts['dongs'])), '연동 330, 추자면 없음', resp=r)


def test_D7_more_than_top_limit(client):
    """한 목록 최대 개수보다 많을 때: 읍면동 12개 → 막대·히트맵 10개, 세부 업종 9개 → 8개."""
    a = client.get(SUM).json()
    r = client.get(SUM, params={'industry': '음식'})
    b = record.check(r, 200, sample='상위 개수 넘는 데이터')
    record.same((10, 10, 8), (len(a['dongChart']), len(a['heatmap']['dongs']), len(b['industryChart'])), '상위 10·10·8', resp=r)


# (조건, 0개 행을 섞을 조회 함수, 섞을 행). 섞은 행은 고른 범위 안에 있고, 그 범위에서 그 항목은 0개다.
# 결과 목록이 상위 개수(세부 업종 8개)보다 짧아야 0개 항목이 잘리지 않고 드러난다: 남원읍 음식은 한식·카페 2개뿐이다.
ZERO_ROW_CASES = [
    ({'segment': 'specialized', 'region': '서귀포시'}, 'count_by_dong_view',
     dict(emd_name='성산읍', sigungu_name='서귀포시', view_name='보건의료')),
    ({'industry': '음식', 'dong': '남원읍'}, 'count_by_dong_mcls',
     dict(emd_name='남원읍', sigungu_name='서귀포시', mcls_name='중식')),
]


@pytest.mark.parametrize('params,repo_fn,row', ZERO_ROW_CASES, ids=['업종 전체', '업종 선택'])
def test_D7_zero_count_item_not_listed(client, monkeypatch, params, repo_fn, row):
    """점포 0개 항목은 업종 막대(industryChart)에 넣지 않는다(규칙 13).

    DB 는 CHECK store_count > 0 으로 0개 행을 막아 올바른 데이터로는 확인할 수 없으므로,
    조회 결과에 0개 행 하나를 섞어 돌려준다(쿼리·계산은 그대로).
    업종 묶음은 실제로 있는 것(보건의료)을 써야 한다. 제주 전체에 점포가 없는 묶음은 DB에 나올 수 없다.
    """
    from types import SimpleNamespace

    from app.services import sub3 as service
    real = getattr(service.repo, repo_fn)

    def with_zero_row(*args):
        return list(real(*args)) + [SimpleNamespace(store_count=0, **row)]
    monkeypatch.setattr(service.repo, repo_fn, with_zero_row)

    r = client.get(SUM, params=params)
    body = record.check(r, 200, sample=f'0개 행 섞기 {params}')
    record.same(expected(**params)['chart'], got(body)['chart'], f'0개 항목 제외 {params}', resp=r)


def test_D7_empty_view_not_listed(client):
    """점포가 없는 업종 묶음(수리·개인)은 선택지·차트·히트맵 열에 나오지 않는다."""
    opts = client.get(OPT).json()
    r = client.get(SUM)
    body = record.check(r, 200, sample='점포 없는 업종')
    record.same((False, False), ('수리·개인' in opts['segments'][0]['industries'], '수리·개인' in body['heatmap']['industries']), '수리·개인 없음', resp=r)


def test_D7_empty_view_is_404(client):
    """점포가 없는 업종 묶음은 고를 수 없는 업종이다(404)."""
    r = client.get(SUM, params={'industry': '수리·개인'})
    record.check(r, 404, kind='없는 조건', sample='점포 없는 업종')


# ───────── F. 최소 점포 기준(한도)의 끝 ─────────

BOUNDS = [
    ({}, '연동', '소매', 100, True, '일반 전체 업종 100 = 기준'),
    ({}, '노형동', '소매', 99, False, '일반 전체 업종 99 = 기준-1'),
    ({'industry': '음식'}, '남원읍', '음식', 30, True, '일반 업종 선택 30 = 기준'),
    ({'industry': '소매'}, '남원읍', '소매', 29, False, '일반 업종 선택 29 = 기준-1'),
    ({'segment': 'specialized'}, '노형동', '부동산', 30, True, '전문 전체 업종 30 = 기준'),
    ({'segment': 'specialized'}, '애월읍', '부동산', 29, False, '전문 전체 업종 29 = 기준-1'),
    ({'segment': 'specialized', 'industry': '보건의료'}, '연동', '보건의료', 10, True, '전문 업종 선택 10 = 기준'),
    ({'segment': 'specialized', 'industry': '보건의료'}, '노형동', '보건의료', 9, False, '전문 업종 선택 9 = 기준-1'),
]


@pytest.mark.parametrize('params,dong,view,count,inside,label', BOUNDS, ids=[x[5] for x in BOUNDS])
def test_F1_min_stores_boundary(client, params, dong, view, count, inside, label):
    """쏠림 지수 최소 점포 기준: 기준과 같은 수는 넣고 1 적으면 뺀다. 히트맵 reliable 도 같다."""
    r = client.get(SUM, params=params)
    body = record.check(r, 200, sample=label)
    in_list = any(c['dong'] == dong and c['industry'] == view for c in body['concentration'])
    cell = next(c for c in body['heatmap']['cells'] if c['dong'] == dong and c['industry'] == view)
    record.same((count, inside, inside), (cell['count'], in_list, cell['reliable']), f'{dong} {view} {count}개', resp=r)


# ───────── F. 검사 순서 ─────────

def test_F6_segment_before_region(client):
    """구분 코드(422)를 시·군(404)보다 먼저 본다."""
    r = client.get(SUM, params={'segment': 'x', 'region': '부산시'})
    record.check(r, 422, kind='잘못된 입력', sample='구분·시·군 모두 틀림')


@pytest.mark.parametrize('path', [SUM, INS])
def test_F6_region_before_industry(client, ai, path):
    """시·군을 업종보다 먼저 본다."""
    r = client.get(path, params={'region': '부산시', 'industry': '없는업종'})
    record.check(r, 404, kind='없는 조건', sample='시·군·업종 모두 틀림', detail='없는 시·군입니다: 부산시')


@pytest.mark.parametrize('path', [SUM, INS])
def test_F6_industry_before_dong(client, ai, path):
    """업종을 읍면동보다 먼저 본다."""
    r = client.get(path, params={'industry': '없는업종', 'dong': '없는동'})
    record.check(r, 404, kind='없는 조건', sample='업종·읍면동 모두 틀림', detail='선택한 분석 구분에 없는 업종입니다: 없는업종')


def test_F6_dong_exists_before_region_match(client):
    """읍면동이 있는지를 시·군과 짝이 맞는지보다 먼저 본다."""
    r = client.get(SUM, params={'region': '서귀포시', 'dong': '없는동'})
    record.check(r, 404, kind='없는 조건', sample='없는 읍면동 + 서귀포시', detail='없는 읍면동입니다: 없는동')


def test_F6_dong_region_mismatch(client, ai):
    """시·군과 읍면동이 맞지 않으면 404 — summary·insight·chat."""
    for r in (client.get(SUM, params={'region': '서귀포시', 'dong': '애월읍'}), client.get(INS, params={'region': '서귀포시', 'dong': '애월읍'}),
              client.post(CHAT, json={'messages': Q, 'region': '서귀포시', 'dong': '애월읍'})):
        record.check(r, 404, kind='없는 조건', sample='서귀포시 + 애월읍', detail='애월읍은(는) 서귀포시에 속하지 않습니다.')


@pytest.mark.parametrize('params,detail', [
    ({'industry': '부동산'}, '선택한 분석 구분에 없는 업종입니다: 부동산'),
    ({'segment': 'specialized', 'industry': '음식'}, '선택한 분석 구분에 없는 업종입니다: 음식'),
    ({'dong': '추자면'}, '없는 읍면동입니다: 추자면'),
    ({'segment': 'specialized', 'dong': '남원읍'}, '선택한 분석 구분에 점포가 없는 읍면동입니다: 남원읍'),
], ids=['일반에 부동산', '전문에 음식', '점포 없는 추자면', '전문에 남원읍'])
def test_F6_condition_not_in_segment(client, ai, params, detail):
    """다른 구분의 업종, 점포가 없는 읍면동, 그 구분에 점포가 없는 읍면동은 404 이고 이유가 다르다 — summary·chat."""
    for r in (client.get(SUM, params=params), client.post(CHAT, json={'messages': Q, **params})):
        record.check(r, 404, kind='없는 조건', sample=str(params), detail=detail)


def test_F6_body_validation_before_condition(client, ai):
    """질문하기는 본문 형식(422)을 조건(404)보다 먼저 본다."""
    r = client.post(CHAT, json={'messages': [], 'region': '부산시'})
    record.check(r, 422, kind='잘못된 입력', sample='빈 messages + 없는 시·군')


# ───────── I. 전체 흐름 ─────────

def test_I1_founder_flow(client, ai):
    """예비 창업자: 선택지 → 기본 화면 → 업종 음식 → 노형동 → 인사이트 → 질문 → 이어 묻기."""
    opts = record.check(client.get(OPT), 200, sample='선택지')
    record.check(client.get(SUM), 200, sample='기본 화면', kpi=got_kpi(GENERAL_TOTAL))
    record.check(client.get(SUM, params={'industry': opts['segments'][0]['industries'][0]}), 200, sample='업종 음식', industry='음식')
    r = client.get(SUM, params={'industry': '음식', 'region': '제주시', 'dong': '노형동'})
    body = record.check(r, 200, sample='노형동 음식')
    record.same((250, 1), (body['kpi']['totalCount'], body['kpi']['dongRank']), '노형동 음식 250개, 1위', resp=r)
    record.check(client.get(INS, params={'industry': '음식', 'region': '제주시', 'dong': '노형동'}), 200, sample='인사이트', parsed=True)
    ai.reply = '노형동 음식점은 250개입니다.'
    first = record.check(client.post(CHAT, json={'messages': Q, 'industry': '음식', 'region': '제주시', 'dong': '노형동'}), 200, sample='질문')
    ai.reply = '1위입니다.'
    msgs = Q + [{'role': 'assistant', 'content': first['answer']}, {'role': 'user', 'content': '그럼 순위는?'}]
    r = client.post(CHAT, json={'messages': msgs, 'industry': '음식', 'region': '제주시', 'dong': '노형동'})
    record.check(r, 200, sample='이어 묻기', answer='1위입니다.')
    record.same(True, '노형동 음식점은 250개입니다.' in ai.prompts[-1] and '"읍면동": "노형동"' in ai.prompts[-1], '이어 묻기에 앞 답과 조건이 들어감', resp=r)


def got_kpi(total):
    return {'totalCount': total, 'topItem': {'name': '음식', 'value': 668}, 'topDong': {'name': '노형동', 'value': 400}, 'dongRank': None, 'dongRankTotal': None}


def test_I1_policy_flow(client, ai):
    """정책 담당자: 전문·사무서비스형으로 바꿔 서귀포시를 보고, 없는 동을 잘못 고른 뒤 바로잡아 인사이트를 만든다."""
    opts = client.get(OPT).json()
    record.same(['부동산', '보건의료'], opts['segments'][1]['industries'], '전문 구분의 업종')
    record.check(client.get(SUM, params={'segment': 'specialized', 'region': '서귀포시'}), 200, sample='전문 서귀포시',
                 kpi={'totalCount': 10, 'topItem': {'name': '부동산', 'value': 10}, 'topDong': {'name': '성산읍', 'value': 10}, 'dongRank': None, 'dongRankTotal': None})
    record.check(client.get(SUM, params={'segment': 'specialized', 'region': '서귀포시', 'dong': '남원읍'}), 404, kind='없는 조건', sample='점포 없는 남원읍')
    r = client.get(INS, params={'segment': 'specialized', 'region': '서귀포시', 'dong': '성산읍'})
    record.check(r, 200, sample='성산읍 인사이트', parsed=True)
    record.same(1, len(ai.prompts), '거절된 요청은 AI 를 부르지 않고 인사이트만 1번', resp=r)


# ───────── J. 데이터베이스 ─────────

def _real_session_client(monkeypatch, session_local):
    from app import main as app_main
    from app.core import database
    monkeypatch.setattr(app_main, 'open_pool', lambda: None)
    monkeypatch.setattr(app_main, 'close_pool', lambda: None)
    app_main.app.dependency_overrides.clear()
    monkeypatch.setattr(database, 'SessionLocal', session_local)
    return record.Client(TestClient(app_main.app, raise_server_exceptions=False))


def test_J3_database_not_configured_is_503(monkeypatch, ai):
    """DB 주소가 없으면 DB를 쓰는 API 4개는 한국어 안내와 함께 503 이다."""
    client = _real_session_client(monkeypatch, None)
    for r in (client.get(OPT), client.get(SUM), client.get(INS), client.post(CHAT, json={'messages': Q})):
        body = record.check(r, 503, kind='DB 사용 불가', sample='DATABASE_URL 없음')
        record.same(True, 'DATABASE_URL' in body['detail'], '원인 안내', resp=r)


def test_J3_database_down_is_503(monkeypatch, tmp_path, ai):
    """DB 에 연결할 수 없으면 503 이다(서버 오류 500 이 아니다)."""
    engine = create_engine(f'sqlite:///{tmp_path / "missing" / "x.db"}')
    client = _real_session_client(monkeypatch, sessionmaker(bind=engine))
    for r in (client.get(OPT), client.get(SUM), client.get(INS)):
        record.check(r, 503, kind='DB 사용 불가', sample='DB 연결 실패')


def test_J3_no_data_loaded_is_404(client_with, ai):
    """적재 전(기준월 없음)이면 API 4개 모두 404 이고 적재하라고 안내한다(팀 결정: 503 아님). AI 는 부르지 않는다."""
    c = client_with(snapshot=False)
    for r in (c.get(OPT), c.get(SUM), c.get(INS), c.post(CHAT, json={'messages': Q})):
        body = record.check(r, 404, kind='데이터 없음', sample='적재 전')
        record.same(True, 'load.py' in body['detail'], '적재 안내', resp=r)
    record.same(0, len(ai.prompts), 'AI 호출 0번')


def test_I1_board_steps(client, ai):
    """보드 2페이지의 단계가 적은 대로 동작한다(가짜 DB·가짜 AI). sub3 는 데이터를 바꾸지 않으므로 비울 것이 없다."""
    record.run_steps(client, reset=lambda: None)


def test_D4_db_row_order_does_not_matter(client, monkeypatch):
    """DB 가 행을 어떤 순서로 돌려줘도(ORDER BY 없는 쿼리) 동점 순서가 같다. 쿼리 결과를 거꾸로 돌려줄 뿐 쿼리·계산은 그대로다."""
    from app.services import sub3 as service
    for name in ('count_by_dong_view', 'count_by_dong_mcls', 'list_dongs'):
        real = getattr(service.repo, name)
        monkeypatch.setattr(service.repo, name, lambda *a, _real=real: list(reversed(_real(*a))))
    for params in ({}, {'dong': '애월읍'}, {'industry': '음식'}, {'segment': 'specialized'}):
        r = client.get(SUM, params=params)
        body = record.check(r, 200, sample=f'행 순서 거꾸로 {params}')
        record.same(expected(**params), got(body), f'DB 행 순서가 달라도 같음 {params}', resp=r)


@pytest.mark.parametrize('params,detail', [
    ({'region': '부산시', 'industry': '없는업종'}, '없는 시·군입니다: 부산시'),
    ({'industry': '없는업종', 'dong': '없는동'}, '선택한 분석 구분에 없는 업종입니다: 없는업종'),
    ({'region': '서귀포시', 'dong': '없는동'}, '없는 읍면동입니다: 없는동'),
], ids=['시·군→업종', '업종→읍면동', '읍면동 있는지→짝'])
def test_F6_chat_check_order(client, ai, params, detail):
    """질문하기 본문의 조건도 같은 순서(시·군 → 업종 → 읍면동 → 짝)로 확인한다."""
    r = client.post(CHAT, json={'messages': Q, **params})
    record.check(r, 404, kind='없는 조건', sample=str(params), detail=detail)


def test_F6_chat_segment_before_region(client, ai):
    """질문하기도 구분 코드(422)를 시·군(404)보다 먼저 본다."""
    r = client.post(CHAT, json={'messages': Q, 'segment': 'x', 'region': '부산시'})
    record.check(r, 422, kind='잘못된 입력', sample='구분·시·군 모두 틀림')
