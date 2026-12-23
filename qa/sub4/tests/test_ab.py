"""A(기본 동작), B(입력값) 항목."""

import pytest
from qa_kit import record

from exp import (CHAT, INSIGHT, KPI_ALL, SUMMARY, TREND_FIRST, TREND_LAST, B, age_time, camel_problems, hourly, user_age,
                 user_time)

Q = [{'role': 'user', 'content': '어느 시간대에 가장 많이 써?'}]


# ───────── A. 기본 동작 ─────────

def test_A1_summary_all_fields(client):
    """전체 기간·전체 방문객 요약의 모든 칸이 손계산과 같다(법인 제외)."""
    r = client.get(SUMMARY)
    body = record.check(r, 200, sample='조건 없음(전체 기간)', hourly=hourly(), kpi=KPI_ALL)
    record.same(user_time(), body['userTime'], '이용자 구분 × 시간대 15행', resp=r)
    record.same(user_age(), body['userAge'], '이용자 구분 × 연령대 7행', resp=r)
    record.same(age_time(), body['ageTime'], '연령대 × 시간대 15행(알수없음 제외)', resp=r)
    record.same([27, TREND_FIRST, TREND_LAST], [len(body['trend']), body['trend'][0], body['trend'][-1]], '월별 추이 27개월, 처음과 끝', resp=r)


def test_A1_summary_year(client):
    """연도를 고르면 그해 값만 더한다(2018년 = 배수 30)."""
    r = client.get(SUMMARY, params={'year': '2018'})
    body = record.check(r, 200, sample='year=2018', hourly=hourly('2018'))
    record.same(['201801', '201812', 12], [body['trend'][0]['yearMonth'], body['trend'][-1]['yearMonth'], len(body['trend'])], '2018년 12개월', resp=r)


def test_A1_insight(client, ai):
    """인사이트: AI 답을 해석해 summary·risks·actions·parsed를 돌려준다."""
    r = client.get(INSIGHT)
    record.check(r, 200, sample='정상 응답', summary='요약', risks=['위험'], actions=['제안'], parsed=True)


def test_A1_chat(client, ai):
    """질문하기: AI 답을 answer로 돌려준다."""
    ai.reply = '오후에 가장 많이 씁니다.'
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='질문 1개', answer='오후에 가장 많이 씁니다.')


@pytest.mark.parametrize('path,params', [('summary', {}), ('summary', {'visitorType': '외국인 관광객'}), ('insight', {})])
def test_A1_response_keys_are_camel_case(client, ai, path, params):
    """응답 칸 이름은 모두 camelCase다(규칙 3)."""
    r = client.get(f'{B}/{path}', params=params)
    record.same([], camel_problems(r.json()), f'{path} {params}: camelCase 아닌 칸', resp=r)


def test_A1_chat_response_keys_are_camel_case(client, ai):
    """질문하기 응답도 camelCase다."""
    r = client.post(CHAT, json={'messages': Q})
    record.same(['answer'], list(r.json()), '응답 칸', resp=r)


def test_A3_error_shapes(client):
    """모든 오류는 {detail: ...} 모양이다."""
    r = client.get(SUMMARY, params={'visitorType': '없는유형'})
    body = record.check(r, 404, kind='없는 조건', sample='없는 방문객 유형')
    record.same(True, isinstance(body['detail'], str) and '없는유형' in body['detail'], '404 안내에 고른 값이 나온다', resp=r)
    r = client.get(SUMMARY, params={'year': '2016'})
    record.check(r, 404, kind='없는 조건', sample='데이터 없는 연도', detail='2016년 데이터가 없습니다.')
    r = client.get(SUMMARY, params={'year': '17'})
    body = record.check(r, 422, kind='잘못된 입력', sample='연도 2자리')
    record.same(True, isinstance(body['detail'], list) and body['detail'][0]['loc'] == ['query', 'year'], '422는 어느 칸이 틀렸는지 알려 준다', resp=r)
    r = client.post(SUMMARY)
    record.check(r, 405, kind='허용하지 않는 방식', sample='summary에 POST', detail='Method Not Allowed')
    r = client.post(CHAT, content='{bad json', headers={'Content-Type': 'application/json'})
    record.check(r, 422, kind='잘못된 입력', sample='깨진 JSON')
    r = client.get(f'{B}/nope')
    record.check(r, 404, kind='없는 주소', sample='없는 API 주소', detail='Not Found')


def test_A3_get_on_post_only_api(client, ai):
    """POST만 받는 질문하기 주소에 GET을 보내면 405다(없는 주소 404와 구별된다). 같은 주소에 정상 POST를 뒤에 보내 이 API에 묶는다."""
    r = client.get(CHAT)
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='정상 질문은 된다')
    record.check(r, 405, kind='허용하지 않는 방식', sample='chat에 GET', detail='Method Not Allowed')


def test_A3_post_on_insight(client, ai):
    """GET만 받는 인사이트 주소에 POST를 보내면 405다."""
    record.check(client.post(INSIGHT), 405, kind='허용하지 않는 방식', sample='insight에 POST', detail='Method Not Allowed')
    record.same(0, len(ai.prompts), 'AI를 부르지 않는다')


def test_A4_api_docs(client):
    """API 문서에 sub4의 3개 API가 모두 있다."""
    r = client.get('/openapi.json')
    paths = r.json()['paths']
    record.same([True, True, True], [p in paths for p in (SUMMARY, INSIGHT, CHAT)], 'sub4 API 3개가 문서에 있다', resp=r)
    record.same([{'get'}, {'get'}, {'post'}], [set(paths[p]) for p in (SUMMARY, INSIGHT, CHAT)], '방식: summary·insight GET, chat POST', resp=r)
    record.same(['year', 'visitorType'], [p['name'] for p in paths[SUMMARY]['get']['parameters']], 'summary 조건 이름', resp=r)
    record.check(client.get('/docs'), 200, sample='/docs')


# ───────── B. 입력값 ─────────

@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (500, 200), (501, 422)])
def test_B1_chat_content_length(client, ai, n, status):
    """질문 길이는 1~500자다(규칙 9)."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '가' * n}]})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'질문 {n}자')


@pytest.mark.parametrize('n,status', [(500, 200), (501, 422)])
def test_B1_history_content_length(client, ai, n, status):
    """이전 대화(AI 답 포함)도 메시지 하나 500자까지다."""
    msgs = [{'role': 'user', 'content': '앞 질문'}, {'role': 'assistant', 'content': '나' * n}, {'role': 'user', 'content': '이어서 질문'}]
    record.check(client.post(CHAT, json={'messages': msgs}), status, kind='잘못된 입력' if status == 422 else None, sample=f'이전 AI 답 {n}자')


@pytest.mark.parametrize('text', [' ', '   ', '\n\t', '\u3000'], ids=['space', 'spaces', 'newline_tab', 'ideographic_space'])
def test_B1_chat_whitespace_only(client, ai, text):
    """공백만 있는 질문은 AI로 넘기지 않고 거절한다(팀 결정 항목, 지금 동작 확인)."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.check(r, 422, kind='잘못된 입력', sample=f'공백만 {text!r}')
    record.same(0, len(ai.prompts), 'AI를 부르지 않는다', resp=r)


def test_B2_chat_spaces_are_trimmed_in_prompt(client, ai):
    """질문 앞뒤 공백은 지우고, 안쪽 연속 공백은 그대로 AI에게 보낸다."""
    client.post(CHAT, json={'messages': [{'role': 'user', 'content': '   오후  비율은?   '}]})
    record.same(True, ai.prompts[-1].endswith('[사용자 질문]\n오후  비율은?'), '앞뒤 공백만 지운다')


def _call(client, api, cond):
    if api == 'chat':
        return client.post(CHAT, json={**cond, 'messages': Q})
    return client.get(f'{B}/{api}', params={**cond, 'refresh': 'true'} if api == 'insight' else cond)


@pytest.mark.parametrize('value', ['도민 ', ' 도민', '도민\u3000'])
@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_B2_visitor_type_spaces_are_trimmed(client, ai, api, value):
    """방문객 유형의 앞뒤 공백은 지운다(팀 결정 C3, 2026-12-22. 전에는 404). 공백을 뺀 이름과 같은 결과·프롬프트다(세 API 모두)."""
    r = _call(client, api, {'visitorType': value})
    record.check(r, 200, sample=f'{api} visitorType={value!r}')
    clean = _call(client, api, {'visitorType': '도민'})
    if api == 'summary':
        record.same(clean.json(), r.json(), "'도민' 과 같은 결과", resp=r)
    else:
        record.same(ai.prompts[0], ai.prompts[-1], "'도민' 과 같은 프롬프트", resp=r)


@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_B2_visitor_type_inner_spaces_are_not_matched(client, ai, api):
    """안쪽 공백이 겹치면 없는 유형(404)이다(세 API 모두)."""
    r = _call(client, api, {'visitorType': '내국인  관광객'})
    record.check(r, 404, kind='없는 조건', sample=f'{api} visitorType=\'내국인  관광객\'')


@pytest.mark.parametrize('value,status', [('2016', 404), ('2017', 200), ('2019', 200), ('2020', 404), ('0000', 404), ('9999', 404)])
@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_B3_year_range(client, ai, api, value, status):
    """연도는 데이터가 있는 2017~2019(최근 월이 있는 해)만 되고, 밖이면 404 「{year}년 데이터가 없습니다.」다(세 API 모두)."""
    if api == 'chat':
        r = client.post(CHAT, json={'year': value, 'messages': Q})
    else:
        r = client.get(f'{B}/{api}', params={'year': value})
    if status == 404:
        record.check(r, 404, kind='없는 조건', sample=f'{api} year={value}', detail=f'{value}년 데이터가 없습니다.')
    else:
        record.check(r, 200, sample=f'{api} year={value}')


@pytest.mark.parametrize('value', [True, 2017, 2017.0, 2017.5, [2017], {'y': 2017}])
def test_B3_chat_year_types(client, ai, value):
    """질문하기 본문의 연도는 4자리 숫자 글자만 받는다(숫자·true·배열은 거절)."""
    r = client.post(CHAT, json={'year': value, 'messages': Q})
    record.check(r, 422, kind='잘못된 입력', sample=f'year={value!r}')


def test_B3_chat_year_null_is_all_period(client, ai):
    """질문하기 본문의 연도가 null이면 비운 것과 같다(전체 기간)."""
    r = client.post(CHAT, json={'year': None, 'messages': Q})
    record.check(r, 200, sample='year=null')
    record.same(True, '"기간": "전체 기간"' in ai.prompts[-1], '전체 기간으로 묻는다', resp=r)


@pytest.mark.parametrize('value', ['201', '20171', '17', '20 17', '2017-01', '201701', '2017.0', '2017년', 'abcd', '-201', '+201', '1e03',
                                   '0x7E1'])
@pytest.mark.parametrize('api', ['summary', 'insight'])
def test_B4_year_format(client, ai, api, value):
    """year가 4자리 숫자가 아니면 422다(자릿수 ±1, 안쪽 공백, 구분자, 연월, 소수, 글자)."""
    r = client.get(f'{B}/{api}', params={'year': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'{api} year={value!r}')


@pytest.mark.parametrize('value', [' 2017', '2017 ', '2017\n'])
@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_B4_year_spaces_are_trimmed(client, ai, api, value):
    """연도의 앞뒤 공백은 지우고 형식을 본다(팀 결정 C3, 2026-12-22. 전에는 422)."""
    r = _call(client, api, {'year': value})
    record.check(r, 200, sample=f'{api} year={value!r}')


@pytest.mark.parametrize('value', ['201', '20171', '20 17', '2017-01', 'abcd', '２０１７'])
def test_B4_chat_year_format(client, ai, value):
    """질문하기 본문의 year도 같은 규칙이다(규칙 8)."""
    r = client.post(CHAT, json={'year': value, 'messages': Q})
    record.check(r, 422, kind='잘못된 입력', sample=f'chat year={value!r}')
    record.same(0, len(ai.prompts), 'AI를 부르지 않는다', resp=r)


@pytest.mark.parametrize('value', ['２０１７', '٢٠١٧', '२०१७'], ids=['fullwidth', 'arabic', 'devanagari'])
def test_B4_year_non_ascii_digits(client, value):
    """전각·아랍 숫자로 쓴 연도는 보통 숫자(0~9) 4자리가 아니므로 422다(팀 결정 Q2, 2026-12-22)."""
    r = client.get(SUMMARY, params={'year': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'year={value}')


@pytest.mark.parametrize('api', ['summary', 'chat'])
def test_B4_visitor_type_empty(client, ai, api):
    """빈 방문객 유형("")은 「전체」로 본다(팀 결정 Q3, 2026-12-22). 「전체」와 같은 결과·프롬프트다."""
    r = _call(client, api, {'visitorType': ''})
    record.check(r, 200, sample=f'{api} visitorType=""')
    whole = _call(client, api, {'visitorType': '전체'})
    if api == 'summary':
        record.same(whole.json(), r.json(), "'전체' 와 같은 결과", resp=r)
    else:
        record.same(ai.prompts[0], ai.prompts[-1], "'전체' 와 같은 프롬프트", resp=r)


def test_B4_year_empty_is_all_period(client):
    """year를 비우면 전체 기간이다."""
    r = client.get(SUMMARY, params={'year': ''})
    body = record.check(r, 200, sample="year=''")
    record.same(27, len(body['trend']), '전체 기간 27개월', resp=r)


@pytest.mark.parametrize('body', [{}, {'messages': None}, {'messages': 'abc'}, {'messages': {}}, [], 'text', None, {'messages': [{'role': 'user'}]},
                                  {'messages': [{'content': '질문'}]}, {'messages': [{'role': 'user', 'content': None}]},
                                  {'messages': [{'role': 'user', 'content': 123}]}, {'messages': [None]},
                                  {'messages': Q, 'visitorType': None}, {'messages': Q, 'visitorType': 1}])
def test_B5_chat_bad_body(client, ai, body):
    """본문이 비었거나 칸이 빠졌거나 타입이 다르면 422다."""
    r = client.post(CHAT, json=body)
    record.check(r, 422, kind='잘못된 입력', sample=str(body)[:40])
    record.same(0, len(ai.prompts), 'AI를 부르지 않는다', resp=r)


def test_B5_chat_empty_body(client, ai):
    """본문이 아예 없으면 422다."""
    record.check(client.post(CHAT), 422, kind='잘못된 입력', sample='본문 없음')


@pytest.mark.parametrize('role', ['USER', 'system', '', None, 1])
def test_B5_chat_role(client, ai, role):
    """role은 user 또는 assistant만 받는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '앞'}, {'role': role, 'content': '뒤'}, {'role': 'user', 'content': '질문'}]})
    record.check(r, 422, kind='잘못된 입력', sample=f'role={role!r}')


@pytest.mark.parametrize('last', ['assistant'])
def test_B5_chat_last_must_be_user(client, ai, last):
    """마지막 메시지가 사용자 질문이 아니면 422다(규칙 10)."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '질문'}, {'role': last, 'content': '답'}]})
    body = record.check(r, 422, kind='잘못된 입력', sample='마지막이 AI 말')
    record.same(True, '사용자 질문' in str(body['detail']), '안내에 마지막은 사용자 질문이어야 한다고 나온다', resp=r)


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_chat_message_count(client, ai, n, status):
    """대화는 1~21개다(마지막은 사용자 질문)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i}'} for i in range(n)]
    if msgs:
        msgs[-1]['role'] = 'user'
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, status, kind='잘못된 입력' if status == 422 else None, sample=f'메시지 {n}개')


WEIRD = ['😀😀😀', '"\'`', '<script>alert(1)</script>', '{"a": {"b": 1}}', '%s %d {0} {x}', '\u202e뒤집힌\u202c', '가\x00나', '9' * 30, '../../etc/passwd',
         "'; DROP TABLE sub4_card_time_monthly; --"]


@pytest.mark.parametrize('text', WEIRD)
def test_B7_chat_weird_text(client, ai_http, text):
    """특이한 글자를 질문에 넣어도 서버 오류(500)가 나지 않고 정상 답이 온다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.check(r, 200, sample=f'질문 {text[:12]!r}')


@pytest.mark.parametrize('text', ['😀' * 3, "'; DROP TABLE x; --", '<b>도민</b>', '%', '_', '9' * 30, '가\x00나', '전 체'])
@pytest.mark.parametrize('api', ['summary', 'insight'])
def test_B7_visitor_type_weird_text(client, ai, api, text):
    """방문객 유형에 특이한 글자를 넣으면 없는 유형(404)이고 서버 오류가 아니다."""
    r = client.get(f'{B}/{api}', params={'visitorType': text})
    record.check(r, 404, kind='없는 조건', sample=f'{api} visitorType={text[:12]!r}')


def test_B7_broken_unicode_question(client, ai_http):
    """짝이 맞지 않는 유니코드(\\ud800)를 질문에 넣어도 서버 오류(500)가 나지 않는다."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "\\ud800"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'깨진 유니코드 질문: 응답 코드 {r.status_code}')


def test_B7_broken_unicode_visitor_type_in_chat(client, ai_http):
    """짝이 맞지 않는 유니코드를 질문하기의 방문객 유형에 넣으면 없는 유형(404)이고 서버 오류(500)가 아니다."""
    r = client.post(CHAT, content='{"visitorType": "\\ud800", "messages": [{"role": "user", "content": "q"}]}', headers={'Content-Type': 'application/json'})
    record.check(r, 404, kind='없는 조건', sample='깨진 유니코드 visitorType')


def test_B7_broken_unicode_year_in_chat(client, ai_http):
    """짝이 맞지 않는 유니코드를 질문하기의 연도에 넣으면 422이고 서버 오류(500)가 아니다."""
    r = client.post(CHAT, content='{"year": "\\ud800", "messages": [{"role": "user", "content": "q"}]}', headers={'Content-Type': 'application/json'})
    record.check(r, 422, kind='잘못된 입력', sample='깨진 유니코드 year')


def test_B7_huge_values(client, ai):
    """아주 큰 값(30자리 숫자)은 거절한다(서버 오류가 아니다)."""
    record.check(client.get(SUMMARY, params={'year': '9' * 30}), 422, kind='잘못된 입력', sample='year 30자리')
    record.check(client.post(CHAT, json={'messages': Q, 'year': 10 ** 30}), 422, kind='잘못된 입력', sample='chat year 10^30')
