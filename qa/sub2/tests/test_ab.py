"""A(기본 동작), B(입력값) 항목."""

import pytest
from qa_kit import record

from exp import (B, BY_DONG, CHANGES, COMBINED, COMBINED_ORDER, COMPARE, COMPOSITION, DECREASES, DONGS, INCREASES, KPI_DINING,
                 KPI_RESIDENT, KPI_TOURIST, KPI_TOURIST_DINING, LOW_VEHICLE_THRESHOLD, MONTHLY_RESIDENT, MONTHLY_TOURIST, MONTHS,
                 PERIOD_NOTE, SEASON, SHARE_JEJU, SPEND_AVG, SPEND_CHANGE, SPEND_TOTAL, SPEND_VS_AVG, SUPPLY, SUPPLY_BASE, kpi)

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]


# ───────── A. 기본 동작 ─────────

def test_A1_options(client):
    """조회 조건 선택지: 세 테이블이 모두 있는 달(2025-12 제외), 시 3개, 읍면동 6곳, 제외 메뉴·읍면동과 사유."""
    r = client.get(f'{B}/options')
    body = record.check(r, 200, sample='options', yearMonths=MONTHS, sigungus=['전체', '제주시', '서귀포시'])
    record.same(sorted(DONGS), sorted((d['name'], d['sigungu']) for d in body['dongs']), '읍면동과 소속 시')
    record.same([('BD', '삼겹살 환산 전')], [(m['code'], m['name']) for m in body['excludedMenus']], '비교에서 뺀 메뉴')
    record.same(['추자면', '우도면'], [d['name'] for d in body['excludedDongs']], '순위에서 뺀 읍면동')
    record.same(True, all(x['reason'] for x in body['excludedMenus'] + body['excludedDongs']), '뺀 항목마다 사유가 있다')


def test_A1_summary_inflow(client):
    """기본 조건(전체 기간·전체 지역): KPI 도착 2개와 유입 패턴이 손계산과 같다."""
    r = client.get(f'{B}/summary')
    body = record.check(r, 200, sample='기본 조건', ymFrom='202601', ymTo='202604', sigungu='전체', dong='전체')
    record.same(KPI_TOURIST, kpi(body['kpi']['touristArrivals']), 'KPI 관광객 도착(끝 월·전월 대비)')
    record.same(KPI_RESIDENT, kpi(body['kpi']['residentArrivals']), 'KPI 도민 도착')
    inflow = body['inflow']
    record.same([MONTHLY_TOURIST, MONTHLY_RESIDENT], [[m['tourist'] for m in inflow['monthly']], [m['resident'] for m in inflow['monthly']]], '월별 관광객·도민 도착')
    record.same(BY_DONG, [(d['dong'], d['tourist'], d['resident'], d['touristShare']) for d in inflow['byDong']], '읍면동별 도착·관광객 비중(큰 순, 섬은 맨 뒤)')
    record.same(SEASON, [(s['dong'], s['maxMonth'], s['maxCount'], s['minMonth'], s['minCount'], s['ratio']) for s in inflow['seasonality']], '계절 변동폭')
    record.same(SHARE_JEJU, inflow['touristShareJeju'], '제주 전체(섬 제외) 관광객 비중')
    record.same({'dong': '용담2동', 'sigungu': '제주시', 'touristShare': 0.8333}, body['kpi']['topTouristShareDong'], '관광객 비중 1위')


def test_A1_summary_dining(client):
    """도민 외식 구성: 월 총액·전월 대비·월평균 대비, 구성비, 증감 상위·하위가 손계산과 같다."""
    r = client.get(f'{B}/summary')
    d = r.json()['dining']
    record.same(KPI_DINING, kpi(r.json()['kpi']['diningSpend']), 'KPI 도민 외식 소비', resp=r)
    record.same([SPEND_TOTAL, SPEND_CHANGE, SPEND_VS_AVG], [[m['amount'] for m in d['monthly']], [m['changeRate'] for m in d['monthly']], [m['vsAvgRate'] for m in d['monthly']]], '월별 총액·전월 대비·월평균 대비', resp=r)
    record.same(SPEND_AVG, d['monthlyAvg'], '월평균', resp=r)
    record.same(COMPOSITION, [(c['code'], c['amount'], c['share']) for c in d['composition']], '구성비(큰 순)', resp=r)
    record.same([INCREASES, DECREASES], [[(c['code'], c['fromAmount'], c['toAmount'], c['changeRate'], c['shareFrom'], c['shareTo']) for c in d[k]] for k in ('increases', 'decreases')], '증가·감소 업종(구성비 1% 미만 제외)', resp=r)


def test_A1_summary_price(client):
    """외식물가: 제주 vs 다른 시도, 메뉴별 가격 변화, 가장 비싼 메뉴가 손계산과 같다(삼겹살 환산 전 제외)."""
    r = client.get(f'{B}/summary')
    p = r.json()['price']
    record.same(COMPARE, [(c['code'], c['jejuPrice'], c['othersAvg'], c['priceRatio'], c['rank'], c['rankTotal']) for c in p['compare']], '제주 vs 다른 시도(비율 큰 순)', resp=r)
    got = [(c['code'], c['priceFirst'], c['priceLast'], round(c['changeRate'], 6), c['changedMonths']) for c in p['changes']]
    record.same([(c, a, b, round(rate, 6), m) for c, a, b, rate, m in CHANGES], got, '메뉴별 제주 가격 변화(증감 큰 순)', resp=r)
    record.same({'code': 'BA', 'name': '냉면', 'jejuPrice': 12000, 'othersAvg': 11000.0, 'priceRatio': 1.0909}, r.json()['kpi']['priciestMenu'], '가장 비싼 메뉴', resp=r)


def test_A1_summary_combined(client):
    """유입 대비 소비(sub1 결합): 기간을 2026-03에서 자르고, 1건당 소비·차량 의존도·순위가 손계산과 같다."""
    r = client.get(f'{B}/summary')
    c = r.json()['combined']
    record.same([True, '202601', '202603', PERIOD_NOTE], [c['available'], c['ymFrom'], c['ymTo'], c['periodNote']], '결합 기간', resp=r)
    record.same(COMBINED_ORDER, [d['dong'] for d in c['dongs']], '순위(이상치 뺀 1건당 소비 큰 순, 뺀 곳은 뒤)', resp=r)
    got = {d['dong']: (d['touristArrivals'], d['touristSpend'], d['useCount'], d['spendPerArrival'], d['vehicleDependency'], d['lowVehicle'], d['ranked']) for d in c['dongs']}
    record.same(COMBINED, got, '읍면동별 도착·소비·이용건수·1건당 소비·차량 의존도', resp=r)
    record.same(LOW_VEHICLE_THRESHOLD, c['lowVehicleThreshold'], '차량 의존도 하위 25% 기준값', resp=r)
    record.same(KPI_TOURIST_DINING, kpi(r.json()['kpi']['touristDiningSpend']), 'KPI 관광객 외식 소비(sub1 마지막 달)', resp=r)
    record.same({'dong': '남원읍', 'sigungu': '서귀포시', 'spendPerArrival': 400.0, 'lowVehicle': False}, r.json()['kpi']['topSpendPerArrivalDong'], '1건당 소비 1위', resp=r)


def test_A1_summary_supply(client):
    """상권 분석(sub3 결합, 2026-03): 음식점 수·도착·관광객 비중·도착 1만 건당 음식점 수·1곳당 소비·유형."""
    r = client.get(f'{B}/summary')
    s = r.json()['supply']
    record.same([True, '202603', *SUPPLY_BASE], [s['available'], s['yearMonth'], s['touristShareJeju'], s['storeDensityJeju']], '기준월과 기준선', resp=r)
    got = [(d['dong'], d['foodStores'], d['arrivals'], d['touristShare'], d['storeDensity'], d['spendPerStore'], d['type']) for d in s['dongs']]
    record.same(SUPPLY, got, '읍면동별 상권(1만 건당 음식점 적은 순)', resp=r)
    record.same(['all', 'korean', 'snack', 'cafe', 'pub', 'western', 'chinese', 'japanese', 'other'], [g['code'] for g in s['groups']], '업종 칩 9개(전체가 처음)', resp=r)


def test_A1_insight(client, ai):
    """인사이트: AI 답을 해석해 summary·risks·actions·parsed를 돌려준다."""
    r = client.get(f'{B}/insight')
    record.check(r, 200, sample='정상 응답', summary='요약', risks=['위험'], actions=['제안'], parsed=True)


def test_A1_chat(client, ai):
    """질문하기: AI 답을 answer로 돌려준다."""
    ai.reply = '답변입니다.'
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='질문 1개', answer='답변입니다.')


def test_A3_error_shapes(client):
    """모든 오류는 {detail: ...} 모양이다."""
    r = client.get(f'{B}/summary', params={'dong': '없는동'})
    record.check(r, 404, kind='없는 조건', sample='없는 읍면동', detail='없는 읍면동입니다: 없는동')
    r = client.get(f'{B}/summary', params={'ymFrom': '2026-01'})
    body = record.check(r, 422, kind='잘못된 입력', sample='ymFrom 2026-01')
    record.same(True, isinstance(body['detail'], list) and body['detail'][0]['loc'] == ['query', 'ymFrom'], '422는 어느 칸이 틀렸는지 알려 준다', resp=r)
    r = client.get(f'{B}/summary', params={'ymTo': '202605'})
    record.check(r, 422, kind='잘못된 입력', sample='기간 밖 202605', detail='조회 기간은 202601~202604 안에서 고르세요: 202605')
    r = client.post(f'{B}/summary')
    record.check(r, 405, kind='허용하지 않는 방식', sample='summary에 POST', detail='Method Not Allowed')
    r = client.post(CHAT, content='{bad json', headers={'Content-Type': 'application/json'})
    record.check(r, 422, kind='잘못된 입력', sample='깨진 JSON')
    r = client.get(f'{B}/nope')
    record.check(r, 404, kind='없는 주소', sample='없는 API 주소', detail='Not Found')


def test_A3_get_on_post_only_api(client, ai):
    """POST만 받는 질문하기 주소에 GET을 보내면 405다(없는 주소 404와 구별된다)."""
    r = client.get(CHAT)
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='정상 질문은 된다')
    record.check(r, 405, kind='허용하지 않는 방식', sample='chat에 GET', detail='Method Not Allowed')


def test_A4_api_docs(client):
    """API 문서에 sub2의 4개 API가 모두 있다."""
    r = client.get('/openapi.json')
    paths = r.json()['paths']
    record.same(True, all(p in paths for p in [f'{B}/options', f'{B}/summary', f'{B}/insight', f'{B}/chat']), 'sub2 API 4개가 문서에 있다', resp=r)
    record.same({'get'}, set(paths[f'{B}/summary']), 'summary는 GET만')
    record.same({'post'}, set(paths[f'{B}/chat']), 'chat은 POST만')
    record.check(client.get('/docs'), 200, sample='/docs')


def test_A5_missing_dong_with_data(client):
    """데이터가 있을 때 없는 읍면동(코드표에 없는 이름)을 고르면 404다."""
    record.check(client.get(f'{B}/summary', params={'dong': '추자면'}), 404, kind='없는 조건', sample='코드표에 없는 추자면', detail='없는 읍면동입니다: 추자면')


def test_A5_no_data_loaded_is_404(client_with_data):
    """sub2 데이터가 하나도 없으면 options·summary 모두 404와 적재 안내다."""
    client = client_with_data('DELETE FROM sub2_nav_arrival_monthly')
    for path in ('/options', '/summary'):
        body = record.check(client.get(B + path), 404, kind='데이터 없음', sample=f'내비 테이블 비움 {path}')
        record.same(True, 'sub2 데이터가 없습니다' in body['detail'], f'{path}: 적재 안내')


# ───────── B. 입력값 ─────────

@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (500, 200), (501, 422)])
def test_B1_chat_content_length(client, ai, n, status):
    """질문 길이는 1~500자다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '가' * n}]})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'{n}자')


@pytest.mark.parametrize('text', [' ', '   ', '\n\t', '\u3000'], ids=['space', 'spaces', 'newline_tab', 'ideographic_space'])
def test_B1_chat_whitespace_only(client, ai, text):
    """공백만 있는 질문은 빈 질문처럼 거절한다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.check(r, 422, kind='잘못된 입력', sample=f'공백만 {text!r}')


def test_B1_chat_long_boundary_in_history(client, ai):
    """이전 대화의 500자와 501자도 같은 규칙으로 센다."""
    ok = [{'role': 'user', 'content': '가' * 500}, {'role': 'assistant', 'content': '나' * 500}, {'role': 'user', 'content': '질문'}]
    record.check(client.post(CHAT, json={'messages': ok}), 200, sample='이전 대화 500자')
    bad = [{'role': 'user', 'content': '가'}, {'role': 'assistant', 'content': '나' * 501}, {'role': 'user', 'content': '질문'}]
    record.check(client.post(CHAT, json={'messages': bad}), 422, kind='잘못된 입력', sample='이전 대화 501자')


def test_B2_chat_spaces_are_trimmed_in_prompt(client, ai):
    """질문 앞뒤 공백은 AI에게 보내기 전에 지우고, 안쪽 연속 공백은 그대로 둔다."""
    client.post(CHAT, json={'messages': [{'role': 'user', 'content': '   애월읍  관광객은?   '}]})
    record.same(True, ai.prompts[-1].rstrip().endswith('[사용자 질문]\n애월읍  관광객은?'), '앞뒤 공백만 지우고 보낸다')


# 팀 결정 C3(2026-12-22, SPEC_common.md C10): 앞뒤 공백은 지우고 본다(전에는 404). 안쪽 공백이 다르면 그대로 404
TRIMMED = [('sigungu', '제주시 ', '제주시'), ('sigungu', ' 서귀포시', '서귀포시'), ('dong', '애월읍 ', '애월읍'), ('dong', ' 애월읍', '애월읍'),
           ('dong', '애월읍\u3000', '애월읍')]


@pytest.mark.parametrize('name,value,clean', TRIMMED)
def test_B2_condition_spaces_are_trimmed(client, name, value, clean):
    """시·읍면동 이름의 앞뒤 공백은 지운다. 공백을 뺀 이름과 같은 결과다."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 200, sample=f'{name}={value!r}')
    record.same(client.get(f'{B}/summary', params={name: clean}).json(), r.json(), f'{clean!r} 와 같은 결과', resp=r)


@pytest.mark.parametrize('name,value', [('dong', '애월\u3000읍'), ('dong', '애월  읍')])
def test_B2_condition_inner_spaces_are_not_matched(client, name, value):
    """안쪽 공백이 섞이면 없는 조건(404)이다."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 404, kind='없는 조건', sample=f'{name}={value!r}')


@pytest.mark.parametrize('name,value', [('sigungu', '제주시 '), ('dong', ' 애월읍')])
def test_B2_condition_spaces_in_chat_body(client, ai, name, value):
    """질문하기 본문의 시·읍면동도 같은 규칙이다(앞뒤 공백을 지우고 AI 를 한 번 부름, 공백을 뺀 이름과 같은 프롬프트)."""
    r = client.post(CHAT, json={name: value, 'messages': Q})
    record.check(r, 200, sample=f'chat {name}={value!r}')
    client.post(CHAT, json={name: value.strip(), 'messages': Q})
    record.same(ai.prompts[0], ai.prompts[-1], '공백을 뺀 이름과 같은 프롬프트', resp=r)


YM_BAD = ['2026-01', '2026.01', '20261', '2026011', '２０２６０１', '٢٠٢٦٠١', '202613', '202600', '202601T00', '199901', '210001', 'abcdef', '2026 01', '   ']


@pytest.mark.parametrize('name', ['ymFrom', 'ymTo'])
@pytest.mark.parametrize('value', [' 202601', '202601 ', '202601\n'])
def test_B4_ym_spaces_are_trimmed(client, name, value):
    """월 값의 앞뒤 공백은 지우고 형식을 본다(팀 결정 C3, 2026-12-22. 전에는 422). 공백만 있으면 빈 글자라 422(팀 결정 Q1)."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 200, sample=f'{name}={value!r}')


@pytest.mark.parametrize('name', ['ymFrom', 'ymTo'])
@pytest.mark.parametrize('value', YM_BAD)
def test_B4_ym_format(client, name, value):
    """월은 YYYYMM(2000~2099년, 01~12월)만 받는다. 구분자·자릿수·전각·아랍 숫자·없는 달·시각이 붙은 값·공백은 422다."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 422, kind='잘못된 입력', sample=f'{name}={value!r}')


@pytest.mark.parametrize('name', ['ymFrom', 'ymTo'])
def test_B4_ym_empty_is_422(client, name):
    """월을 빈 글자로 보내면 형식 오류(422)다. 칸을 보내지 않을 때만 데이터 첫 달·마지막 달을 쓴다(2026-12-22 팀 결정 Q1)."""
    r = client.get(f'{B}/summary', params={name: ''})
    record.check(r, 422, kind='잘못된 입력', sample=f'{name}=빈 값')


@pytest.mark.parametrize('value', [202601, 2026.01, True, ['202601'], {'a': 1}])
def test_B4_chat_ym_types(client, ai, value):
    """질문하기 본문의 월은 글자 YYYYMM만 받는다(숫자로 쓴 월, 배열, 객체는 거절)."""
    r = client.post(CHAT, json={'ymFrom': value, 'messages': Q})
    record.check(r, 422, kind='잘못된 입력', sample=f'ymFrom={value!r}')


def test_B4_chat_ym_null_means_default(client, ai):
    """질문하기 본문의 월이 null이면 비운 것과 같다(데이터 전체 기간)."""
    r = client.post(CHAT, json={'ymFrom': None, 'ymTo': None, 'messages': Q})
    record.check(r, 200, sample='ymFrom·ymTo null')
    record.same(True, '"기간": "202601~202604"' in ai.prompts[-1], '전체 기간으로 묻는다', resp=r)


@pytest.mark.parametrize('body', [{}, {'messages': None}, {'messages': 'abc'}, {'messages': {}}, [], 'text', None, {'messages': [{'role': 'user'}]}, {'messages': [{'content': '질문'}]},
                                  {'messages': [{'role': 'user', 'content': None}]}, {'messages': [{'role': 'user', 'content': 123}]}, {'messages': [None]},
                                  {'messages': Q, 'sigungu': None}, {'messages': Q, 'dong': 123}])
def test_B5_chat_bad_body(client, ai, body):
    """본문이 비었거나 칸이 빠졌거나 타입이 다르면 거절한다."""
    r = client.post(CHAT, json=body)
    record.check(r, 422, kind='잘못된 입력', sample=str(body)[:40])


def test_B5_chat_empty_body(client, ai):
    """본문이 아예 없으면 거절한다."""
    record.check(client.post(CHAT), 422, kind='잘못된 입력', sample='본문 없음')


@pytest.mark.parametrize('role', ['USER', 'system', '', None, 1])
def test_B5_chat_role(client, ai, role):
    """role은 user 또는 assistant만 받는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '앞'}, {'role': role, 'content': '뒤'}, {'role': 'user', 'content': '질문'}]})
    record.check(r, 422, kind='잘못된 입력', sample=f'role={role!r}')


def test_B5_chat_last_must_be_user(client, ai):
    """마지막 메시지가 사용자 질문이 아니면 거절한다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '질문'}, {'role': 'assistant', 'content': '답'}]})
    record.check(r, 422, kind='잘못된 입력', sample='마지막이 AI 말')


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_chat_message_count(client, ai, n, status):
    """대화는 1~21개다(마지막은 사용자 질문)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i}'} for i in range(n)]
    if msgs:
        msgs[-1]['role'] = 'user'
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'{n}개')


WEIRD = ['😀😀😀', '"\'`', '<script>alert(1)</script>', '{"a": {"b": 1}}', '%s %d {0} {x}', '\u202e뒤집힌\u202c', '가\x00나', '9' * 30, '../../etc/passwd', "'; DROP TABLE sub2_nav_arrival_monthly; --"]


@pytest.mark.parametrize('text', WEIRD)
def test_B7_chat_weird_text(client, ai_http, text):
    """특이한 글자를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.same(True, r.status_code < 500, f'질문 {text[:20]!r}: 응답 코드 {r.status_code}')


@pytest.mark.parametrize('name', ['sigungu', 'dong'])
@pytest.mark.parametrize('text', ['😀' * 3, "'; DROP TABLE x; --", '<b>', '%', '9' * 30, '가\x00나'])
def test_B7_condition_weird_text(client, name, text):
    """조건 칸에 특이한 글자를 넣으면 없는 조건(404)이고 서버 오류가 아니다."""
    r = client.get(f'{B}/summary', params={name: text})
    record.check(r, 404, kind='없는 조건', sample=f'{name}={text[:12]!r}')


def test_B7_broken_unicode_question(client, ai_http):
    """짝이 맞지 않는 유니코드(\\ud800)를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "\\ud800"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'깨진 유니코드 질문: 응답 코드 {r.status_code}')


@pytest.mark.parametrize('name', ['sigungu', 'dong'])
def test_B7_broken_unicode_condition(client, ai, name):
    """짝이 맞지 않는 유니코드를 질문하기 본문의 시·읍면동에 넣으면 없는 조건(404)이고 서버 오류(500)가 아니다."""
    r = client.post(CHAT, content='{"%s": "\\ud800", "messages": [{"role": "user", "content": "q"}]}' % name, headers={'Content-Type': 'application/json'})
    record.check(r, 404, kind='없는 조건', sample=f'깨진 유니코드 {name}')


def test_B7_huge_values(client, ai):
    """아주 큰 값은 거절한다(서버 오류가 아니다)."""
    record.check(client.get(f'{B}/summary', params={'ymTo': '9' * 30}), 422, kind='잘못된 입력', sample='30자리 숫자')
    record.check(client.post(CHAT, json={'messages': Q, 'ymFrom': 10 ** 30}), 422, kind='잘못된 입력', sample='ymFrom 10^30')
