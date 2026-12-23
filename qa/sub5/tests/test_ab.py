"""A(기본 동작), B(입력값) 항목."""

import pytest
from qa_kit import record

from exp import B, BY_VISITOR_2024, DEFAULT_ROWS, DONGS, INDUSTRIES, KPI, VISITORS, YEARS, rows_of

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]


# ───────── A. 기본 동작 ─────────

def test_A1_options(client):
    """조회 조건 선택지를 모두 돌려준다."""
    r = client.get(f'{B}/options')
    body = record.check(r, 200, sample='options', defaultFromYear=2021, defaultToYear=2024, years=YEARS, priceYears=[2020, 2021, 2022, 2023, 2024],
                        regions=['전체', '제주시', '서귀포시'], latestCardMonth='202603', outlierExcluded=True)
    record.same(sorted(VISITORS), sorted(body['visitorTypes']), '방문객 유형 3개')
    record.same(sorted(INDUSTRIES), sorted(body['industries']), '업종 3개')
    record.same(sorted(DONGS), sorted((d['name'], d['sigungu']) for d in body['dongs']), '읍면동과 소속 시·군')


def test_A1_summary_default(client):
    """기본 조건(2021~2024)의 연도별 명목·물가·실질 값이 손계산과 같다."""
    r = client.get(f'{B}/summary')
    body = record.check(r, 200, sample='기본 조건', outlierExcluded=True, kpi=KPI)
    record.same(DEFAULT_ROWS, rows_of(body), '연도별 표 4행')
    record.same([round(y['realAmount']) for y in body['years']], [round(row[1] * 100 / row[3]) for row in DEFAULT_ROWS], '실질 금액 = 명목 × 100 ÷ 물가지수')


def test_A1_summary_groups(client):
    """방문객 유형별 비교(끝 연도 2024)가 손계산과 같고 실질 증감이 큰 순서다."""
    body = client.get(f'{B}/summary').json()
    got = [(i['name'], i['nominalAmount'], i['useCount'], i['nominalPct'], i['realPct']) for i in body['byVisitorType']['items']]
    r = client.get(f'{B}/summary')
    record.same(BY_VISITOR_2024, got, '방문객 유형별 금액·이용건수·증감', resp=r)


def test_A1_survey(client):
    """소비자동향 비교: 월별 값과 상관 참고값."""
    r = client.get(f'{B}/survey')
    body = record.check(r, 200, sample='survey', outlierExcluded=True)
    record.same(63, len(body['points']), '도민 카드 전년 동월 대비가 있는 달: 2021-01~2026-03')
    got = [[c['indicator'], c['scope'], c['n'], c['r']] for c in body['correlations']]
    record.same([['소비자심리지수', '전체 기간', 47, 1.0], ['소비자심리지수', '코로나(2020~2021) 제외', 35, 1.0],
                 ['소비지출전망CSI', '전체 기간', 24, -1.0], ['소비지출전망CSI', '코로나(2020~2021) 제외', 24, -1.0]], got, '상관 4개')


def test_A1_insight(client, ai):
    """조건별 요약: AI를 부르지 않고 집계값으로 만든 summary·risks·actions를 돌려준다(기본 조건 2021~2024)."""
    r = client.get(f'{B}/insight')
    body = record.check(r, 200, sample='정상 응답', parsed=True)
    record.same(True, '2024년에 명목 +3.4%, 물가 +10.0%, 실질 -6.0%' in body['summary'] and bool(body['risks']) and bool(body['actions']), '요약에 화면과 같은 숫자', resp=r)
    record.same(True, '2024년은 명목으로는 늘었지만 물가를 빼면 줄었습니다' in body['summary'], '명목은 늘고 실질은 준 해 문장', resp=r)
    record.same('실질 증감이 마이너스인 해: 2023년 -6.3%, 2024년 -6.0%.', body['risks'][0], '실질 마이너스 해 위험 문장', resp=r)
    record.same(0, len(ai.prompts), 'AI 호출 수')


def test_A1_chat(client, ai):
    """질문하기: AI 답을 answer로 돌려준다."""
    ai.reply = '답변입니다.'
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='질문 1개', answer='답변입니다.')


def test_A3_error_shapes(client):
    """모든 오류는 {detail: ...} 모양이다."""
    r = client.get(f'{B}/summary', params={'visitorType': '없는유형'})
    record.check(r, 404, kind='없는 조건', sample='없는 방문객 유형', detail='없는 방문객 유형입니다: 없는유형')
    r = client.get(f'{B}/summary', params={'fromYear': 2019})
    body = record.check(r, 422, kind='잘못된 입력', sample='2019년')
    record.same(True, isinstance(body['detail'], list) and body['detail'][0]['loc'] == ['query', 'fromYear'], '422는 어느 칸이 틀렸는지 알려 준다', resp=r)
    r = client.post(f'{B}/summary')
    record.check(r, 405, kind='허용하지 않는 방식', sample='summary에 POST', detail='Method Not Allowed')
    r = client.post(CHAT, content='{bad json', headers={'Content-Type': 'application/json'})
    record.check(r, 422, kind='잘못된 입력', sample='깨진 JSON')
    r = client.get(f'{B}/nope')
    record.check(r, 404, kind='없는 주소', sample='없는 API 주소', detail='Not Found')


def test_A3_get_on_post_only_api(client, ai):
    """POST만 받는 질문하기 주소에 GET을 보내면 405다(없는 주소 404와 구별된다)."""
    r = client.get(CHAT)
    record.check(client.post(CHAT, json={'messages': [{'role': 'user', 'content': '질문'}]}), 200, sample='정상 질문은 된다')
    record.check(r, 405, kind='허용하지 않는 방식', sample='chat에 GET', detail='Method Not Allowed')


def test_A4_api_docs(client):
    """API 문서에 sub5의 5개 API가 모두 있다."""
    r = client.get('/openapi.json')
    paths = r.json()['paths']
    record.same(True, all(p in paths for p in [f'{B}/options', f'{B}/summary', f'{B}/survey', f'{B}/insight', f'{B}/chat']), 'sub5 API 5개가 문서에 있다', resp=r)
    record.same({'get'}, set(paths[f'{B}/summary']), 'summary는 GET만')
    record.same({'post'}, set(paths[f'{B}/chat']), 'chat은 POST만')
    r = client.get('/docs')
    record.check(r, 200, sample='/docs')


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
    """질문 앞뒤 공백은 AI에게 보내기 전에 지운다."""
    client.post(CHAT, json={'messages': [{'role': 'user', 'content': '   물가가 올랐나요?   '}]})
    record.same(True, '[사용자 질문]\n물가가 올랐나요?' in ai.prompts[-1], '앞뒤 공백을 지우고 보낸다')


@pytest.mark.parametrize('name,value', [('visitorType', '도민 '), ('visitorType', ' 도민'), ('industry', '소매업\u3000'), ('dong', ' 애월읍'), ('region', '제주시 ')])
def test_B2_condition_spaces_are_trimmed(client, name, value):
    """조건 이름의 앞뒤 공백은 지운다(팀 결정 C3, 2026-12-22. 전에는 404). 공백을 뺀 이름과 같은 결과다."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 200, sample=f'{name}={value!r}')
    record.same(client.get(f'{B}/summary', params={name: value.strip()}).json(), r.json(), '공백을 뺀 이름과 같은 결과', resp=r)


@pytest.mark.parametrize('name,value', [('visitorType', '내국인  관광객'), ('dong', '애월 읍')])
def test_B2_condition_inner_spaces_are_not_matched(client, name, value):
    """안쪽 공백이 다르면 없는 조건(404)이다."""
    r = client.get(f'{B}/summary', params={name: value})
    record.check(r, 404, kind='없는 조건', sample=f'{name}={value!r}')


@pytest.mark.parametrize('year,status', [(2019, 422), (2020, 200), (2025, 200), (2026, 404), (2100, 404), (2101, 422), (-1, 422), (0, 422)])
@pytest.mark.parametrize('name', ['fromYear', 'toYear'])
def test_B3_year_range(client, name, year, status):
    """연도는 2020~2100 정수만 받고, 카드 자료가 12개월 모두 있는 연도만 쓸 수 있다."""
    params = {name: year}
    if name == 'fromYear' and year > 2025:
        params['toYear'] = year   # 시작 연도가 끝 연도보다 크면 서로 바뀌므로 함께 올린다
    r = client.get(f'{B}/summary', params=params)
    record.check(r, status, kind=None if status == 200 else ('잘못된 입력' if status == 422 else '없는 조건'), sample=f'{name}={year}')


@pytest.mark.parametrize('value', ['2021.5', 'abc', 'true', '', ' ', '1e3', '0x7e5', '２０２１', '9' * 30, '2021,2022'])
def test_B3_year_not_integer(client, value):
    """정수가 아닌 연도는 거절한다."""
    r = client.get(f'{B}/summary', params={'fromYear': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'fromYear={value[:12]!r}')


@pytest.mark.parametrize('value', [True, None, 2021.7, '2021', [2021], {'a': 1}])
def test_B3_chat_year_types(client, ai, value):
    """질문하기 본문의 연도도 같은 규칙이다(정수만, 숫자 글자 '2021'은 정수로 받는다)."""
    r = client.post(CHAT, json={'fromYear': value, 'messages': Q})
    record.check(r, 200 if value == '2021' else 422, kind=None if value == '2021' else '잘못된 입력', sample=f'fromYear={value!r}')


@pytest.mark.parametrize('value', ['2021.0', '+2021', ' 2021', '2021 '])
def test_B4_year_format_accepted(client, value):
    """정수로 읽을 수 있는 글자(소수점 0, 부호, 앞뒤 공백)는 받아들인다."""
    r = client.get(f'{B}/summary', params={'fromYear': value})
    record.check(r, 200, sample=f'fromYear={value!r}')


@pytest.mark.parametrize('body', [{}, {'messages': None}, {'messages': 'abc'}, {'messages': {}}, [], 'text', None, {'messages': [{'role': 'user'}]}, {'messages': [{'content': '질문'}]},
                                  {'messages': [{'role': 'user', 'content': None}]}, {'messages': [{'role': 'user', 'content': 123}]}, {'messages': [None]}])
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


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_chat_message_count(client, ai, n, status):
    """대화는 1~21개다(마지막은 사용자 질문)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i}'} for i in range(n)]
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'{n}개')


WEIRD = ['😀😀😀', '"\'`', '<script>alert(1)</script>', '{"a": {"b": 1}}', '%s %d {0} {x}', '\u202e뒤집힌\u202c', '가\x00나', '9' * 30, '../../etc/passwd', "'; DROP TABLE sub5_price_index_yearly; --"]


@pytest.mark.parametrize('text', WEIRD)
def test_B7_chat_weird_text(client, ai_http, text):
    """특이한 글자를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.same(True, r.status_code < 500, f'질문 {text[:20]!r}: 응답 코드 {r.status_code}')


@pytest.mark.parametrize('name', ['visitorType', 'industry', 'region', 'dong'])
@pytest.mark.parametrize('text', ['😀' * 3, "'; DROP TABLE x; --", '<b>', '%', '9' * 30, '가\x00나'])
def test_B7_condition_weird_text(client, name, text):
    """조건 칸에 특이한 글자를 넣으면 없는 조건(404)이고 서버 오류가 아니다."""
    r = client.get(f'{B}/summary', params={name: text})
    record.check(r, 404, kind='없는 조건', sample=f'{name}={text[:12]!r}')


def test_B7_broken_unicode(client, ai_http):
    """짝이 맞지 않는 유니코드(\\ud800)를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "\\ud800"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'깨진 유니코드 질문: 응답 코드 {r.status_code}')


def test_B7_huge_values(client, ai):
    """아주 큰 값은 거절한다(서버 오류가 아니다)."""
    record.check(client.get(f'{B}/summary', params={'toYear': '9' * 30}), 422, kind='잘못된 입력', sample='30자리 숫자')
    huge = client.post(CHAT, json={'messages': Q, 'fromYear': 10 ** 30})
    record.check(huge, 422, kind='잘못된 입력', sample='fromYear 10^30')


@pytest.mark.parametrize('n,status', [(21, 200), (22, 422)], ids=['21messages', '22messages'])
def test_B1_chat_message_count(client, ai, n, status):
    """대화 메시지는 최대 21개(질문 포함)까지 받는다."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말 {i}'} for i in range(n)]
    msgs[-1]['role'] = 'user'
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'{n}개')
