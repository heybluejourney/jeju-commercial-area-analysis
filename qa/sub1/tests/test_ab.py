"""A(기본 동작), B(입력값) 항목."""

import pytest
from qa_kit import record

from exp import (B, BY_TYPE_2025, GROWTH_2025, INDUSTRIES, PREV_TOTAL_2025, TOTAL_2024, TOTAL_2025, TOURIST_SHARE_2025, TYPES,
                 YEAR_TOTALS, r1)
from fakedb import MONTHS

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]
AREAS = ['제주시 동지역', '제주시 동부지역', '제주시 서부지역', '서귀포시 동지역', '서귀포시 동부지역', '서귀포시 서부지역']


def kpi_of(body):
    k = body['kpi']
    return k['total'], k['prev'], r1(k['growth']), [(t['visitorType'], t['amount'], r1(t['growth'])) for t in k['byType']], r1(k['touristShare'])


# ───────── A. 기본 동작 ─────────

def test_A1_options(client):
    """조회 조건 선택지와 기준 정보를 모두 돌려준다."""
    r = client.get(f'{B}/options')
    body = record.check(r, 200, sample='options', baseYm='202503', months=MONTHS, years=['2022', '2023', '2024', '2025'], visitorTypes=TYPES,
                        industries=INDUSTRIES, areas=AREAS, outlierCells=1, covidFrom='202002', covidTo='202212', minCount=30, verySmallCount=10,
                        indexForeignFrom='2023')
    record.same(43, len(body['dongs']), '읍면동 43개', resp=r)
    record.same([8, 43], [len(body['zones']), sum(len(z['dongs']) for z in body['zones'])], '지도 구역 8개에 읍면동 43개가 모두 들어 있다', resp=r)


def test_A1_summary_default(client):
    """조건 없이 부르면 가장 최근 연도(2025년 1~3월)·제주 전체·모든 업종이고 핵심 지표가 손계산과 같다."""
    r = client.get(f'{B}/summary')
    body = record.check(r, 200, sample='기본 조건')
    record.same({'year': '2025', 'yearLabel': '2025년 1~3월', 'monthsInYear': 3, 'prevYearLabel': '2024년 1~3월', 'label': '제주 전체', 'level': 'jeju', 'industryLabel': '모든 업종'},
                {k: body['scope'][k] for k in ('year', 'yearLabel', 'monthsInYear', 'prevYearLabel', 'label', 'level', 'industryLabel')}, '정리된 조건', resp=r)
    record.same((TOTAL_2025, PREV_TOTAL_2025, GROWTH_2025, BY_TYPE_2025, TOURIST_SHARE_2025), kpi_of(body), '합계·전년·증감·유형별·관광객 비중', resp=r)


def test_A1_summary_all_sections(client):
    """상세 응답의 모든 칸(추이·핵심 숫자·업종 구성·지역 비교·지수·표·지도·방문객)이 약속한 모양이다."""
    r = client.get(f'{B}/summary', params={'year': '2024'})
    body = record.check(r, 200, sample='2024년 상세', outlierInScope=1)
    record.same([TYPES, [len(MONTHS)] * 3], [[t['visitorType'] for t in body['trend']], [len(t['amounts']) for t in body['trend']]], '추이: 유형 3개 × 월 수', resp=r)
    record.same([TYPES, [5, 5, 5]], [[row['label'] for row in body['typeShare']], [len(row['parts']) for row in body['typeShare']]], '업종 구성: 유형 3개 × 업종 5개', resp=r)
    record.same([AREAS, '제주 전체 권역(제공처 구분)'], [[row['label'] for row in body['regionShare']['rows']], body['regionShare']['title']], '지역 비교: 권역 6개', resp=r)
    record.same([43, 4], [len(body['table']), len(body['table'][0]['cells'])], '읍면동 표 43행 × (유형 3 + 합계)', resp=r)
    record.same([8, 43], [len(body['map']['zones']), len(body['map']['dongs'])], '지도: 구역 8 + 읍면동 43', resp=r)
    record.same([len(MONTHS)] * 3, [len(body['visitors'][k]) for k in ('domestic', 'foreign', 'foreignShare')], '방문객 월별 배열 길이', resp=r)


def test_A1_overview_all_period(client):
    """기간을 비우면 분석 기간 전체: 연도별 금액, 완결된 해 묶음(2022~2024년), 진행 중인 해(2025년 1~3월)."""
    r = client.get(f'{B}/overview')
    body = record.check(r, 200, sample='분석 기간 전체', total=sum(YEAR_TOTALS.values()), selected=None, monthly=None)
    record.same([('2022', '2022년', 12, YEAR_TOTALS['2022']), ('2023', '2023년', 12, YEAR_TOTALS['2023']), ('2024', '2024년', 12, YEAR_TOTALS['2024']), ('2025', '2025년 1~3월', 3, YEAR_TOTALS['2025'])],
                [(y['year'], y['label'], y['months'], y['total']) for y in body['years']], '연도별 4줄', resp=r)
    record.same(['2022.01~2025.03', '2022~2024년', ['2022', '2023', '2024'], '2025년 1~3월', '2024년 1~3월', GROWTH_2025],
                [body['scope']['periodLabel'], body['full']['label'], body['full']['years'], body['partial']['label'], body['partial']['prevLabel'], r1(body['partial']['growth'])], '묶음과 진행 중인 해', resp=r)
    record.same(None, body['full']['growth'], '완결된 해 묶음은 증감률을 내지 않는다', resp=r)


def test_A1_overview_one_year(client):
    """연도를 주면 그 해(selected, 전년 대비)와 월별 금액(monthly)을 주고 full·partial은 null이다."""
    r = client.get(f'{B}/overview', params={'year': '2024'})
    body = record.check(r, 200, sample='2024년', full=None, partial=None, total=TOTAL_2024)
    record.same(['2024년', '2023년', 32.7, 12], [body['selected']['label'], body['selected']['prevLabel'], r1(body['selected']['growth']), len(body['monthly'])], '그 해 묶음과 월별 12개', resp=r)
    record.same(['1월', '12월'], [body['monthly'][0]['label'], body['monthly'][-1]['label']], '월 표시', resp=r)


def test_A1_insight(client, ai):
    """인사이트: AI 답을 해석해 summary·risks·actions를 돌려준다."""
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
    r = client.get(f'{B}/summary', params={'year': '24'})
    body = record.check(r, 422, kind='잘못된 입력', sample='연도 24')
    record.same(True, isinstance(body['detail'], list) and body['detail'][0]['loc'] == ['query', 'year'], '422는 어느 칸이 틀렸는지 알려 준다', resp=r)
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
    """API 문서에 sub1의 5개 API가 모두 있다."""
    r = client.get('/openapi.json')
    paths = r.json()['paths']
    record.same(True, all(f'{B}/{p}' in paths for p in ('options', 'overview', 'summary', 'insight', 'chat')), 'sub1 API 5개가 문서에 있다', resp=r)
    record.same([{'get'}, {'get'}, {'post'}], [set(paths[f'{B}/summary']), set(paths[f'{B}/overview']), set(paths[f'{B}/chat'])], 'summary·overview는 GET, chat은 POST', resp=r)
    record.check(client.get('/docs'), 200, sample='/docs')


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
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '   안덕면은 어때요?   '}]})
    record.check(r, 200, sample='앞뒤 공백 질문')
    record.same(True, '[사용자 질문]\n안덕면은 어때요?' in ai.prompts[-1], '앞뒤 공백을 지우고 보낸다', resp=r)


@pytest.mark.parametrize('name,value,field,expect', [('dong', ' 안덕면 ', 'dong', '안덕면'), ('dong', '안덕면\u3000', 'dong', '안덕면'), ('area', ' 제주시 서부지역', 'area', '제주시 서부지역'),
                                                     ('sigungu', '제주시 ', 'sigungu', '제주시'), ('industry', ' 숙박업 ', 'industry', '숙박업'), ('year', ' 2024 ', 'year', '2024')])
def test_B2_condition_spaces_are_trimmed(client, name, value, field, expect):
    """조건 값의 앞뒤 공백은 지우고 본다(공백 때문에 404가 나지 않는다)."""
    r = client.get(f'{B}/summary', params={name: value})
    body = record.check(r, 200, sample=f'{name}={value!r}')
    record.same(expect, body['scope'][field], f'{name} 정리된 값', resp=r)


@pytest.mark.parametrize('path', ['/overview', '/insight'])
def test_B2_condition_spaces_other_apis(client, ai, path):
    """overview·insight도 같은 공백 규칙이다."""
    r = client.get(B + path, params={'dong': ' 안덕면 ', 'industry': '숙박업 '})
    record.check(r, 200, sample=f'{path} 공백 붙은 조건')


def test_B2_chat_condition_spaces(client, ai):
    """질문하기 본문의 조건도 앞뒤 공백을 지운다."""
    r = client.post(CHAT, json={'dong': ' 안덕면 ', 'messages': Q})
    record.check(r, 200, sample='본문 dong 공백')
    record.same(True, '"지역": "안덕면"' in ai.prompts[-1], '프롬프트의 지역은 공백 없는 이름', resp=r)


@pytest.mark.parametrize('value', ['', '   '])
@pytest.mark.parametrize('name', ['dong', 'area', 'sigungu', 'industry', 'year'])
def test_B2_blank_is_default(client, name, value):
    """빈 값·공백만 있는 값은 기본값(전체, 가장 최근 연도)이다."""
    r = client.get(f'{B}/summary', params={name: value})
    body = record.check(r, 200, sample=f'{name}={value!r}')
    record.same(['제주 전체', '모든 업종', '2025'], [body['scope']['label'], body['scope']['industryLabel'], body['scope']['year']], '기본 조건과 같다', resp=r)


@pytest.mark.parametrize('year,status', [('2021', 404), ('2022', 200), ('2025', 200), ('2026', 404), ('999', 422), ('10000', 422), ('20.4', 422), ('abc', 422), ('true', 422), ('null', 422)])
def test_B3_year_range(client, year, status):
    """연도는 4자리 숫자이고, 자료가 있는 연도(2022~2025)만 쓸 수 있다."""
    r = client.get(f'{B}/summary', params={'year': year})
    record.check(r, status, kind=None if status == 200 else ('잘못된 입력' if status == 422 else '없는 조건'), sample=f'year={year}')


@pytest.mark.parametrize('value,status', [('2024', 200), (2024, 422), (True, 422), (None, 200), (2024.0, 422), (['2024'], 422), ({'y': 1}, 422), ('20244', 422)])
def test_B3_chat_year_types(client, ai, value, status):
    """질문하기 본문의 연도는 글자('2024')다. 숫자·true·목록은 거절하고 null은 가장 최근 연도다."""
    r = client.post(CHAT, json={'year': value, 'messages': Q})
    record.check(r, status, kind=None if status == 200 else '잘못된 입력', sample=f'year={value!r}')


@pytest.mark.parametrize('value,status', [('24', 422), ('02024', 422), ('2024-01', 422), ('202401', 422), ('2024.0', 422), ('+2024', 422), ('2 024', 422), ('2024년', 422),
                                          ('\uff12\uff10\uff12\uff14', 404), ('\u0662\u0660\u0662\u0664', 404)],
                         ids=['2digits', '5digits', 'year_month_dash', 'yyyymm', 'decimal', 'plus', 'inner_space', 'korean_suffix', 'fullwidth', 'arabic'])
def test_B4_year_format(client, value, status):
    """연도 형식(YYYY): 자릿수·구분자·글자가 섞이면 422. 전각·아랍 숫자 4자리는 형식은 통과하고 자료가 없는 연도(404)다."""
    r = client.get(f'{B}/summary', params={'year': value})
    record.check(r, status, kind='잘못된 입력' if status == 422 else '없는 조건', sample=f'year={value!r}')


@pytest.mark.parametrize('body', [{}, {'messages': None}, {'messages': 'abc'}, {'messages': {}}, [], 'text', None, {'messages': [{'role': 'user'}]}, {'messages': [{'content': '질문'}]},
                                  {'messages': [{'role': 'user', 'content': None}]}, {'messages': [{'role': 'user', 'content': 123}]}, {'messages': [None]},
                                  {'messages': Q, 'dong': 123}, {'messages': Q, 'industry': ['숙박업']}])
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
    """마지막 메시지가 AI의 말이면 거절한다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '질문'}, {'role': 'assistant', 'content': '답'}]})
    record.check(r, 422, kind='잘못된 입력', sample='마지막이 assistant')


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_chat_message_count(client, ai, n, status):
    """대화는 1~21개다(마지막은 사용자 질문)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i}'} for i in range(n)]
    if msgs:
        msgs[-1]['role'] = 'user'
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'{n}개')


WEIRD = ['😀😀😀', '"\'`', '<script>alert(1)</script>', '{"a": {"b": 1}}', '%s %d {0} {x}', '\u202e뒤집힌\u202c', '가\x00나', '9' * 30, '../../etc/passwd', "'; DROP TABLE sub1_card_consumption_monthly; --"]


@pytest.mark.parametrize('text', WEIRD)
def test_B7_chat_weird_text(client, ai_http, text):
    """특이한 글자를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.same(True, r.status_code < 500, f'질문 {text[:20]!r}: 응답 코드 {r.status_code}', resp=r)


@pytest.mark.parametrize('name', ['dong', 'area', 'sigungu', 'industry'])
@pytest.mark.parametrize('text', ['😀' * 3, "'; DROP TABLE x; --", '<b>', '%', '9' * 30, '가\x00나'])
def test_B7_condition_weird_text(client, name, text):
    """조건 칸에 특이한 글자를 넣으면 없는 조건(404)이고 서버 오류가 아니다."""
    r = client.get(f'{B}/summary', params={name: text})
    record.check(r, 404, kind='없는 조건', sample=f'{name}={text[:12]!r}')


def test_B7_broken_unicode(client, ai_http):
    """짝이 맞지 않는 유니코드(\\ud800)를 질문·조건에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "\\ud800"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'깨진 유니코드 질문: 응답 코드 {r.status_code}', resp=r)
    r = client.post(CHAT, content='{"dong": "\\ud800", "messages": [{"role": "user", "content": "질문"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'깨진 유니코드 조건: 응답 코드 {r.status_code}', resp=r)


def test_B7_huge_values(client, ai):
    """아주 큰 값은 거절한다(서버 오류가 아니다)."""
    record.check(client.get(f'{B}/summary', params={'year': '9' * 30}), 422, kind='잘못된 입력', sample='30자리 연도')
    record.check(client.post(CHAT, json={'messages': Q, 'year': '9' * 30}), 422, kind='잘못된 입력', sample='본문 30자리 연도')
    record.check(client.get(f'{B}/summary', params={'dong': '가' * 5000}), 404, kind='없는 조건', sample='5000자 읍면동')
