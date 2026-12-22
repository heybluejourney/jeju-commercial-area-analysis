"""공통 입력 검증 QA 테스트 (명세 docs/SPEC_common.md C1~C9, 사용법 qa/README.md).

혼자서는 돌리지 않는다. 주제 폴더의 tests/test_common.py 가 아래처럼 불러오면 그 주제의 테스트로 함께 돈다.
    from qa.common.input_cases import *  # noqa: F401,F403

주제 conftest.py 가 준비할 fixture
- client, ai, ai_http : 주제 QA 에 이미 있는 것 (가짜 DB 앱, 가짜 AI, 가짜 AI 서버 HTTP)
- chat_url            : 질문하기 주소 (예: '/api/sub3/chat')
- chat_body           : messages 말고 질문하기 본문에 늘 넣을 조건 (없으면 {})
- summary_url         : 조건 칸 검사에 쓸 조회 주소 (예: '/api/sub3/summary')
- condition_names     : 특이한 글자를 넣어 볼 글자 조건 칸 이름 (예: ['region', 'industry', 'dong'])

이름은 qa_kit 항목 번호(A3·B1·B5·B6·B7)를 앞에 붙여 보드에서 같은 항목으로 묶이게 한다.
주제마다 다른 규칙(조건 공백, 기간 형식·범위, 확인 순서)은 여기서 보지 않는다.
"""

import json

import pytest
from qa_kit import record

__all__ = [
    'test_A3_common_method_and_path',
    'test_B1_common_chat_content_length',
    'test_K4_common_blank_question',
    'test_B5_common_chat_bad_body',
    'test_B5_common_chat_bad_raw_body',
    'test_B5_common_chat_role',
    'test_B6_common_chat_message_count',
    'test_B7_common_chat_weird_text',
    'test_B7_common_condition_weird_text',
    'test_B7_common_broken_unicode',
]

Q = [{'role': 'user', 'content': '질문'}]
JSON = {'Content-Type': 'application/json'}


def _body(chat_body, messages):
    return {**chat_body, 'messages': messages}


def _no_surrogate(resp):
    """응답 본문을 UTF-8 로 읽을 수 있고 깨진 유니코드가 남지 않았다."""
    text = resp.content.decode('utf-8')
    return not any('\ud800' <= ch <= '\udfff' for ch in text)


# ───────── C1·C2·C3 질문 길이와 개수 ─────────

@pytest.mark.parametrize('who,n,status', [('user', 0, 422), ('user', 1, 200), ('user', 500, 200), ('user', 501, 422),
                                          ('history', 500, 200), ('history', 501, 422)],
                         ids=['질문0자', '질문1자', '질문500자', '질문501자', '이전대화500자', '이전대화501자'])
def test_B1_common_chat_content_length(client, ai, chat_url, chat_body, who, n, status):
    """C2. 메시지 하나는 1~500자다. 이전 대화(AI 답변 포함)도 같은 규칙으로 센다."""
    if who == 'user':
        msgs = [{'role': 'user', 'content': '가' * n}]
    else:
        msgs = [{'role': 'user', 'content': '앞'}, {'role': 'assistant', 'content': '나' * n}, {'role': 'user', 'content': '질문'}]
    r = client.post(chat_url, json=_body(chat_body, msgs))
    record.check(r, status, kind='잘못된 입력', sample=f'{"질문" if who == "user" else "이전 대화"} {n}자')


@pytest.mark.parametrize('text', ['', ' ', '   ', '\n\t', '\u3000'], ids=['빈 글자', '공백', '공백 여러 개', '줄바꿈·탭', '전각 공백'])
def test_K4_common_blank_question(client, ai, chat_url, chat_body, text):
    """C2·C3. 빈 질문, 공백만 있는 질문은 422 이고 AI 를 부르지 않는다."""
    r = client.post(chat_url, json=_body(chat_body, [{'role': 'user', 'content': text}]))
    record.check(r, 422, kind='잘못된 입력', sample=f'질문 {text!r}')
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_common_chat_message_count(client, ai, chat_url, chat_body, n, status):
    """C1. messages 는 1~21개다(마지막은 사용자 질문)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i}'} for i in range(n)]
    if msgs:
        msgs[-1]['role'] = 'user'
    r = client.post(chat_url, json=_body(chat_body, msgs))
    record.check(r, status, kind='잘못된 입력', sample=f'메시지 {n}개')


# ───────── C4·C5 본문 형식과 role ─────────

@pytest.mark.parametrize('role', ['USER', 'system', '', None, 1, 'last_assistant'],
                         ids=['대문자 USER', 'system', '빈 글자', 'null', '숫자', '마지막이 assistant'])
def test_B5_common_chat_role(client, ai, chat_url, chat_body, role):
    """C4. role 은 user·assistant 만 받고, 마지막 메시지는 user 여야 한다. 거절하면 AI 를 부르지 않는다."""
    if role == 'last_assistant':
        msgs = [{'role': 'user', 'content': '질문'}, {'role': 'assistant', 'content': '답'}]
    else:
        msgs = [{'role': 'user', 'content': '앞'}, {'role': role, 'content': '뒤'}, {'role': 'user', 'content': '질문'}]
    r = client.post(chat_url, json=_body(chat_body, msgs))
    record.check(r, 422, kind='잘못된 입력', sample=f'role {role!r}')
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


BAD_BODY = [
    ({}, 'messages 빠짐'),
    ({'messages': None}, 'messages null'),
    ({'messages': '질문'}, 'messages 글자'),
    ({'messages': {'role': 'user', 'content': '질문'}}, 'messages 객체'),
    ({'messages': [None]}, '메시지 null'),
    ({'messages': [{'content': '질문'}]}, 'role 빠짐'),
    ({'messages': [{'role': 'user'}]}, 'content 빠짐'),
    ({'messages': [{'role': 'user', 'content': None}]}, 'content null'),
    ({'messages': [{'role': 'user', 'content': 123}]}, 'content 숫자'),
]


@pytest.mark.parametrize('body,label', BAD_BODY, ids=[label for _, label in BAD_BODY])
def test_B5_common_chat_bad_body(client, ai, chat_url, chat_body, body, label):
    """C5. messages 가 없거나 타입이 다르거나 메시지 칸이 빠지면 422 이고 AI 를 부르지 않는다."""
    r = client.post(chat_url, json={**chat_body, **body})
    record.check(r, 422, kind='잘못된 입력', sample=label)
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


@pytest.mark.parametrize('content,label', [(None, '본문 없음'), ('', '빈 본문'), ('[]', '배열 본문'), ('null', 'null 본문'), ('"질문"', '글자 본문'), ('{bad json', '깨진 JSON')],
                         ids=['본문 없음', '빈 본문', '배열', 'null', '글자', '깨진 JSON'])
def test_B5_common_chat_bad_raw_body(client, ai, chat_url, content, label):
    """C5. 본문이 없거나 객체가 아니거나 깨진 JSON 이면 422 다."""
    r = client.post(chat_url) if content is None else client.post(chat_url, content=content, headers=JSON)
    body = record.check(r, 422, kind='잘못된 입력', sample=label)
    record.same(True, isinstance(body, dict) and 'detail' in body, '오류는 {detail: ...} 형태', resp=r)


# ───────── C6·C7·C8 특이한 글자와 깨진 유니코드 ─────────

WEIRD = ['😀🏪😀', '"\'`', "O'Neil\"", '<script>alert(1)</script>', '{"a": {"b": 1}}', '%s %d {0} {x}', '%', '\\', '\u202e뒤집힌\u202c',
         '가\x00나', '9' * 30, '../../etc/passwd', "'; DROP TABLE common_region; --"]
WEIRD_IDS = ['이모지', '따옴표', '이름 따옴표', '태그', '중괄호', '서식 문자', '퍼센트', '역슬래시', '방향 제어', '널 문자', '30자리 숫자', '경로', 'SQL']


@pytest.mark.parametrize('text', WEIRD, ids=WEIRD_IDS)
def test_B7_common_chat_weird_text(client, ai, chat_url, chat_body, text):
    """C6. 특이한 글자를 질문에 넣어도 500 이 나지 않는다."""
    r = client.post(chat_url, json=_body(chat_body, [{'role': 'user', 'content': text}]))
    record.same(True, r.status_code < 500, f'질문 {text[:12]!r}: 응답 코드 {r.status_code}', resp=r)


@pytest.mark.parametrize('text', WEIRD + ['가' * 5000], ids=WEIRD_IDS + ['5000자'])
def test_B7_common_condition_weird_text(client, summary_url, condition_names, text):
    """C7. 조건 칸에 특이한 글자를 넣으면 없는 조건(404) 또는 형식 오류(422)이고 500 이 아니다."""
    for name in condition_names:
        r = client.get(summary_url, params={name: text})
        record.same(True, r.status_code in (404, 422), f'{name}={text[:12]!r}: 응답 코드 {r.status_code}', resp=r)


def test_B7_common_broken_unicode(client, ai_http, chat_url, chat_body, summary_url, condition_names):
    """C8. 짝이 맞지 않는 유니코드(\\ud800)를 질문·조건 칸에 넣어도 500 이 아니고, 응답에 깨진 글자가 남지 않는다."""
    body = json.dumps(_body(chat_body, [{'role': 'user', 'content': '노형동 @ 점포'}]), ensure_ascii=False).replace('@', '\\ud800')
    r = client.post(chat_url, content=body.encode('utf-8'), headers=JSON)
    record.same(True, r.status_code < 500 and _no_surrogate(r), f'질문 깨진 유니코드: 응답 코드 {r.status_code}', resp=r)
    for name in condition_names:
        body = json.dumps({**_body(chat_body, Q), name: '@'}, ensure_ascii=False).replace('"@"', '"\\ud800"')
        r = client.post(chat_url, content=body.encode('utf-8'), headers=JSON)
        record.same(True, r.status_code in (404, 422) and _no_surrogate(r), f'질문하기 본문 {name} 깨진 유니코드: 응답 코드 {r.status_code}', resp=r)
        r = client.get(f'{summary_url}?{name}=%ED%A0%80')
        record.same(True, r.status_code in (404, 422) and _no_surrogate(r), f'조회 {name} 깨진 UTF-8 바이트: 응답 코드 {r.status_code}', resp=r)


# ───────── C9 경로와 방식 ─────────

def test_A3_common_method_and_path(client, ai, chat_url, chat_body):
    """C9. POST 만 받는 질문하기에 GET 은 405(Allow: POST), 없는 경로는 404, 오류는 {detail: ...} 형태다."""
    r = client.get(chat_url)
    record.check(r, 405, kind='허용하지 않는 방식', sample='chat에 GET', detail='Method Not Allowed')
    record.same(True, 'POST' in r.headers.get('allow', ''), 'Allow 헤더에 POST', resp=r)
    r = client.get(chat_url.rsplit('/', 1)[0] + '/nope')
    record.check(r, 404, kind='없는 주소', sample='없는 API 주소', detail='Not Found')
    record.check(client.post(chat_url, json=_body(chat_body, Q)), 200, sample='정상 질문은 된다')
