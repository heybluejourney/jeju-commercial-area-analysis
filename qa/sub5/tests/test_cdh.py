"""C(공개 API·설정·밖으로 보내는 내용), H(외부 서비스=AI 서버) 항목."""

import httpx
import pytest
from qa_kit import record

from exp import B, phone_like

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '물가를 빼면 소비가 늘었어?'}]


# ───────── C. 공개 API, 설정값, 밖으로 보내는 내용 ─────────

@pytest.mark.parametrize('method,path', [('GET', '/options'), ('GET', '/summary'), ('GET', '/survey'), ('GET', '/insight'), ('POST', '/chat')])
def test_C4_public_api_needs_no_token(client, ai, method, path):
    """로그인 없이 누구나 쓰는 API다. 토큰 없이 불러도 거절되지 않는다."""
    r = client.request(method, B + path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 200, sample=f'{method} {path} (토큰 없음)')


def test_C3_token_missing_or_empty(client, ai_http, monkeypatch):
    """AI 토큰이 없거나 빈 값이면 AI를 부르지 않고 한국어 안내와 함께 502, 인사이트는 규칙 요약이다."""
    from app.common import ai_client
    for value, label in ((None, '값 없음'), ('', '빈 값')):
        ai_client.settings.ai_team_token = value
        r = client.post(CHAT, json={'messages': Q})
        record.check(r, 502, kind='AI 서버 호출 실패', sample=f'토큰 {label}')
        record.same(True, 'AI_TEAM_TOKEN' in r.json()['detail'] and ai_http.calls == 0, f'토큰 {label}: 원인 안내와 AI 미호출', resp=r)
        r = client.get(f'{B}/insight')
        record.check(r, 200, sample=f'토큰 {label}: 인사이트는 규칙 요약', fallback=True, parsed=True)


def test_C3_server_url_changed_and_changed_while_running(client, ai_http):
    """AI 서버 주소를 바꾸면 그 주소로 보낸다. 실행 중에 바꿔도 다음 요청부터 반영된다."""
    from app.common import ai_client
    seen = []
    original = ai_client.httpx.AsyncClient

    class Spy(original):
        async def post(self, url, headers=None, json=None):
            seen.append((url, headers))
            return await super().post(url, headers=headers, json=json)

    ai_client.httpx.AsyncClient = Spy
    try:
        record.check(client.post(CHAT, json={'messages': Q}), 200, sample='처음 주소')
        ai_client.settings.ai_server_url = 'http://other.test'
        record.check(client.post(CHAT, json={'messages': Q}), 200, sample='실행 중에 바꾼 주소')
    finally:
        ai_client.httpx.AsyncClient = original
    record.same(['http://ai.test/ai/generate', 'http://other.test/ai/generate'], [u for u, _ in seen], '요청 주소')
    record.same(['test-token', 'test-token'], [h['X-Team-Token'] for _, h in seen], '토큰은 헤더로만 보낸다')


def test_C8_prompts_have_no_phone_number(client, ai):
    """AI에게 보낸 글에서 숫자만 뽑아도 전화번호가 없다(하이픈을 뺀 번호 포함)."""
    client.get(f'{B}/insight')
    client.post(CHAT, json={'messages': Q})
    client.get(f'{B}/insight', params={'visitorType': '도민', 'region': '제주시', 'dong': '애월읍'})
    record.same([[], [], []], [phone_like(p) for p in ai.prompts], '인사이트·질문하기 프롬프트 3개에 전화번호 없음')


def test_C8_prompt_has_no_secret(client, ai):
    """AI에게 보낸 글에 토큰이나 내부 주소가 들어 있지 않다."""
    client.get(f'{B}/insight')
    client.post(CHAT, json={'messages': Q})
    record.same(True, all('test-token' not in p and 'X-Team-Token' not in p and '172.18.' not in p and 'DATABASE_URL' not in p for p in ai.prompts), '토큰·내부 주소·DB 주소 없음')


# ───────── H. 외부 서비스(AI 서버) ─────────

HTTP_FAILS = [
    (httpx.ReadTimeout('timeout'), '시간 초과'),
    (httpx.ConnectError('refused'), '연결 실패'),
    ((401, {'detail': 'x'}), '토큰 오류 401'),
    ((422, {'detail': 'x'}), '형식 오류 422'),
    ((400, {'detail': '너무 김'}), '거절 400'),
    ((429, {'detail': '한도'}), '한도 초과 429'),
    ((500, {'detail': 'boom'}), '서버 오류 500'),
    ((503, 'upstream down'), '서버 오류 503'),
]


@pytest.mark.parametrize('behavior,label', HTTP_FAILS, ids=[x[1] for x in HTTP_FAILS])
def test_H1_chat_ai_failure_is_502(client, ai_http, behavior, label):
    """AI 서버가 고장 나면 질문하기는 502와 한국어 원인을 돌려준다."""
    ai_http.behavior = behavior
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=label)
    record.same(True, body['detail'].startswith('AI 서버 호출 실패'), f'{label}: 원인이 한국어로 적힘', resp=r)


@pytest.mark.parametrize('behavior,label', HTTP_FAILS, ids=[x[1] for x in HTTP_FAILS])
def test_H1_insight_ai_failure_is_rule_summary(client, ai_http, behavior, label):
    """AI 서버가 고장 나도 인사이트는 규칙 요약(fallback)으로 200이다."""
    ai_http.behavior = behavior
    r = client.get(f'{B}/insight')
    body = record.check(r, 200, sample=label, fallback=True, parsed=True)
    record.same(True, '2024년' in body['summary'] and bool(body['risks']) and bool(body['actions']), f'{label}: 규칙 요약에 집계값이 들어 있다', resp=r)


def test_H1_429_message_tells_to_wait(client, ai_http):
    """한도 초과(429)는 잠시 후 다시 시도하라는 안내를 준다."""
    ai_http.behavior = (429, {'detail': 'limit'})
    r = client.post(CHAT, json={'messages': Q})
    record.same(True, '429' in r.json()['detail'] and '잠시 후' in r.json()['detail'], '한도 초과 안내', resp=r)


INSIGHT_REPLIES = [
    ('그냥 문장입니다.', False, '문장', 'sentence'),
    ('[1, 2, 3]', False, '배열', 'array'),
    ('null', False, 'null', 'null'),
    ('true', False, 'true', 'true'),
    ('12345', False, '숫자 글자', 'number_text'),
    ('{"risks": ["a"], "actions": ["b"]}', False, 'summary 빠짐', 'no_summary'),
    ('{"summary": 123}', False, 'summary가 숫자', 'summary_number'),
    ('{"summary": null}', False, 'summary가 null', 'summary_null'),
    ('', False, '빈 답', 'empty'),
    ('   ', False, '공백만', 'whitespace'),
    ('{"summary": "깨진', False, '끊긴 JSON', 'cut_json'),
    ('```json\n{"summary": "코드블록", "risks": [], "actions": []}\n```', True, '코드블록 JSON', 'fenced'),
    ('아래와 같습니다.\n{"summary": "앞뒤 설명", "risks": ["r"], "actions": ["a"]}\n이상입니다.', True, '앞뒤 설명 붙은 JSON', 'text_around'),
    ('{"summary": "x", "risks": "문자열 하나", "actions": null}', True, 'risks가 문자열', 'risks_string'),
    ('{"summary": "x", "risks": [1, null, {"a": 1}], "actions": [true]}', True, '목록에 다른 타입', 'list_mixed_types'),
    ('{"summary": "' + 'a' * 5000 + '", "risks": [], "actions": []}', True, '아주 긴 summary', 'long_summary'),
    ('[' * 6000, False, '아주 깊은 구조', 'deep_nesting'),
    ('{"summary": "\\ud800"}', True, '깨진 유니코드', 'broken_unicode'),
]


@pytest.mark.parametrize('reply,parsed,label,key', INSIGHT_REPLIES, ids=[x[3] for x in INSIGHT_REPLIES])
def test_H2_insight_odd_reply(client, ai, reply, parsed, label, key):
    """AI가 엉뚱한 답을 해도 인사이트는 200이고, 해석했는지(parsed)가 맞다."""
    ai.reply = reply
    r = client.get(f'{B}/insight')
    record.same(200, r.status_code, f'{label}: 응답 코드', resp=r)
    body = r.json()
    record.same(parsed, body['parsed'], f'{label}: parsed', resp=r)
    record.same(True, isinstance(body['summary'], str) and isinstance(body['risks'], list) and isinstance(body['actions'], list) and body['fallback'] is False, f'{label}: 응답 칸 타입', resp=r)


CHAT_REPLIES = [
    ({'result': None}, 'result가 null', 'result_null'),
    ({'result': 123}, 'result가 숫자', 'result_number'),
    ({'result': ['a']}, 'result가 배열', 'result_array'),
    ({'result': {'a': 1}}, 'result가 객체', 'result_object'),
    ({'result': True}, 'result가 true', 'result_true'),
    ({'other': 'x'}, 'result 칸 없음', 'no_result'),
    ([1, 2], '본문이 배열', 'body_array'),
    ('not json at all', '본문이 JSON 아님', 'body_not_json'),
]


@pytest.mark.parametrize('body,label,key', CHAT_REPLIES, ids=[x[2] for x in CHAT_REPLIES])
def test_H2_chat_odd_http_body(client, ai_http, body, label, key):
    """AI 서버 응답 본문이 이상해도 질문하기는 서버 오류(500)가 아니라 502로 알린다."""
    ai_http.behavior = (200, body)
    r = client.post(CHAT, json={'messages': Q})
    record.same(502, r.status_code, f'{label}: 응답 코드 {r.status_code}', resp=r)


@pytest.mark.parametrize('reply,label,key', [('', '빈 답', 'empty'), ('   \n', '공백만', 'whitespace'), ('{"summary": "JSON 모양"}', 'JSON 모양', 'json_like'), ('```코드```', '코드블록', 'code_block'), ('\ud800', '깨진 유니코드', 'broken_unicode'), ('가' * 9000, '아주 긴 답', 'very_long')], ids=['empty', 'whitespace', 'json_like', 'code_block', 'broken_unicode', 'very_long'])
def test_H2_chat_odd_answer_text(client, ai, reply, label, key):
    """답변 글이 이상해도 질문하기는 서버 오류(500)가 나지 않는다."""
    ai.reply = reply
    r = client.post(CHAT, json={'messages': Q})
    record.same(True, r.status_code < 500, f'{label}: 응답 코드 {r.status_code}', resp=r)


@pytest.mark.parametrize('n,expected_len', [(3799, 3799), (3800, 3800), (3801, 3800), (9000, 3800)])
def test_H3_chat_answer_length_limit(client, ai, n, expected_len):
    """질문 답변은 3,800자를 넘지 않게 자른다."""
    ai.reply = '가' * n
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 200, sample=f'답변 {n}자')
    record.same(expected_len, len(body['answer']), f'답변 {n}자 → {expected_len}자', resp=r)


def test_H3_insight_total_length_limit(client, ai):
    """인사이트 전체(summary+risks+actions)는 3,800자를 넘지 않는다."""
    ai.reply = '{"summary": "' + '가' * 3000 + '", "risks": ["' + '나' * 2000 + '"], "actions": ["' + '다' * 2000 + '"]}'
    body = client.get(f'{B}/insight').json()
    total = len(body['summary']) + sum(len(x) for x in body['risks'] + body['actions'])
    record.same(True, total <= 3800, f'합계 {total}자', resp=client.get(f'{B}/insight'))
    ai.reply = '{"summary": "짧음", "risks": [], "actions": []}'
    record.same('짧음', client.get(f'{B}/insight').json()['summary'], '짧은 답은 그대로')


def test_H3_chat_answer_is_trimmed(client, ai):
    """답변 앞뒤 공백은 지우고 돌려준다."""
    ai.reply = '  \n답변입니다.\n  '
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='앞뒤 공백', answer='답변입니다.')


def test_H3_prompt_limit(client, ai):
    """AI에게 보내는 프롬프트는 가장 긴 대화에서도 3,800자 이하이고 마지막 질문이 들어 있다."""
    msgs = []
    for i in range(10):
        msgs += [{'role': 'user', 'content': f'질문{i} ' + '가' * 490}, {'role': 'assistant', 'content': f'답{i} ' + '나' * 490}]
    msgs.append({'role': 'user', 'content': '마지막 질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='21개 × 500자 대화')
    record.same(True, len(ai.prompts[-1]) <= 3800 and '마지막 질문입니다' in ai.prompts[-1], f'프롬프트 {len(ai.prompts[-1])}자')


def test_H4_ai_called_once_when_needed(client, ai):
    """인사이트와 질문하기는 AI를 한 번만 부른다."""
    client.get(f'{B}/insight')
    record.same(1, len(ai.prompts), '인사이트 1회')
    client.post(CHAT, json={'messages': Q})
    record.same(2, len(ai.prompts), '질문하기 1회 더')


def test_H4_ai_not_called_for_data_apis(client, ai):
    """options·summary·survey는 AI를 부르지 않는다."""
    for path in ('/options', '/summary', '/survey'):
        client.get(B + path)
    record.same(0, len(ai.prompts), '조회 API 3개 호출 뒤 AI 호출 수')


@pytest.mark.parametrize('params', [{'visitorType': '없음'}, {'industry': '없음'}, {'region': '울릉군'}, {'dong': '없는동'}, {'toYear': 2026}, {'fromYear': 2019}])
def test_H4_ai_not_called_when_input_is_bad(client, ai, params):
    """조건이 틀리면 AI를 부르지 않는다(인사이트·질문하기 모두)."""
    client.get(f'{B}/insight', params=params)
    client.post(CHAT, json={**params, 'messages': Q})
    record.same(0, len(ai.prompts), f'{params}: AI 호출 수')


def test_H2_insight_truncated_reply_is_salvaged(client, ai):
    """AI가 JSON을 중간에 끊어 보내면 완결된 요약과 항목만 살려 parsed를 true로 돌려준다."""
    ai.reply = '{"summary": "완결된 요약입니다.", "risks": ["위험 하나.", "끊긴 위'
    r = client.get(f'{B}/insight')
    record.check(r, 200, sample='끊긴 JSON', parsed=True, summary='완결된 요약입니다.', risks=['위험 하나.'], actions=[])


def test_H1_insight_non_502_error_is_passed_through(client, ai):
    """AI 호출이 502가 아닌 오류(예: 401)로 실패하면 규칙 요약으로 덮지 않고 그대로 돌려준다."""
    from fastapi import HTTPException
    ai.error = HTTPException(status_code=401, detail='토큰 오류')
    record.check(client.get(f'{B}/insight'), 401, kind='권한 없음', sample='401')


def test_H3_chat_prompt_keeps_only_last_10_history(client, ai):
    """프롬프트에는 이전 대화를 최근 10개까지만 넣는다(질문은 따로)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'대화번호{i:02d}끝'} for i in range(20)]
    msgs.append({'role': 'user', 'content': '마지막질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='이전 대화 20개')
    prompt = ai.prompts[-1]
    record.same([False, True, True, True], ['대화번호09끝' in prompt, '대화번호10끝' in prompt, '대화번호19끝' in prompt, '마지막질문입니다' in prompt], '오래된 9번은 빠지고 10~19번과 질문은 들어간다', resp=r)
