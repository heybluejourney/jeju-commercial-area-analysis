"""C(공개 API·설정·밖으로 보내는 내용), H(외부 서비스=AI 서버) 항목."""

import httpx
import pytest
from qa_kit import record

from exp import B, phone_like

CHAT = f'{B}/chat'
INSIGHT = f'{B}/insight'
Q = [{'role': 'user', 'content': '관광객이 가장 많이 오는 동네는 어디야?'}]


# ───────── C. 공개 API, 설정값, 밖으로 보내는 내용 ─────────

@pytest.mark.parametrize('method,path', [('GET', '/options'), ('GET', '/summary'), ('GET', '/insight'), ('POST', '/chat')])
def test_C4_public_api_needs_no_token(client, ai, method, path):
    """로그인 없이 누구나 쓰는 API다. 토큰 없이 불러도 거절되지 않는다."""
    r = client.request(method, B + path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 200, sample=f'{method} {path} (토큰 없음)')


@pytest.mark.parametrize('value,label', [(None, '값 없음'), ('', '빈 값')])
def test_C3_token_missing_or_empty(client, ai_http, value, label):
    """AI 토큰이 없거나 빈 값이면 AI를 부르지 않고 한국어 안내와 함께 502다(인사이트·질문하기 모두)."""
    from app.common import ai_client
    ai_client.settings.ai_team_token = value
    for method, path in (('POST', CHAT), ('GET', INSIGHT)):
        r = client.request(method, path, **({'json': {'messages': Q}} if method == 'POST' else {}))
        record.check(r, 502, kind='AI 서버 호출 실패', sample=f'토큰 {label} {method}')
        record.same(True, 'AI_TEAM_TOKEN' in r.json()['detail'] and ai_http.calls == 0, f'토큰 {label}: 원인 안내와 AI 미호출', resp=r)


def test_C3_server_url_changed_and_changed_while_running(client, ai_http):
    """AI 서버 주소를 바꾸면 그 주소로 보낸다. 실행 중에 바꿔도 다음 요청부터 반영되고, 토큰은 헤더로만 보낸다."""
    from app.common import ai_client
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='처음 주소')
    ai_client.settings.ai_server_url = 'http://other.test'
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='실행 중에 바꾼 주소')
    record.same(['http://ai.test/ai/generate', 'http://other.test/ai/generate'], [u for u, _, _ in ai_http.sent], '요청 주소')
    record.same(['test-token', 'test-token'], [h['X-Team-Token'] for _, h, _ in ai_http.sent], '토큰은 헤더로만 보낸다')
    record.same(True, all('test-token' not in body['prompt'] for _, _, body in ai_http.sent), '본문(프롬프트)에는 토큰이 없다')


def test_C8_prompts_have_no_phone_number(client, ai):
    """AI에게 보낸 글에서 숫자만 뽑아도 전화번호가 없다(하이픈을 뺀 번호 포함)."""
    client.get(INSIGHT)
    client.post(CHAT, json={'messages': Q})
    client.get(INSIGHT, params={'sigungu': '서귀포시', 'dong': '정방동'})
    record.same([[], [], []], [phone_like(p) for p in ai.prompts], '인사이트·질문하기 프롬프트 3개에 전화번호 없음')


def test_C8_phone_in_question_is_only_in_question(client, ai):
    """사용자가 질문에 전화번호를 넣으면 그 질문 칸에만 들어간다(앱이 다른 곳에 퍼뜨리지 않는다)."""
    client.post(CHAT, json={'messages': [{'role': 'user', 'content': '010-1234-5678로 연락 줘'}]})
    head, tail = ai.prompts[-1].rsplit('[사용자 질문]\n', 1)
    record.same([[], ['010-1234-5678']], [phone_like(head), phone_like(tail)], '전화번호는 질문 칸에만')


def test_C8_prompt_has_no_secret(client, ai):
    """AI에게 보낸 글에 토큰이나 내부 주소가 들어 있지 않다."""
    client.get(INSIGHT)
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
def test_H1_insight_ai_failure_is_502(client, ai_http, behavior, label):
    """AI 서버가 고장 나면 인사이트도 502와 한국어 원인을 돌려준다(규칙 요약으로 바꾸지 않는다)."""
    ai_http.behavior = behavior
    r = client.get(INSIGHT)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=label)
    record.same(True, body['detail'].startswith('AI 서버 호출 실패'), f'{label}: 원인이 한국어로 적힘', resp=r)


def test_H1_429_message_tells_to_wait(client, ai_http):
    """한도 초과(429)는 잠시 후 다시 시도하라는 안내를 준다."""
    ai_http.behavior = (429, {'detail': 'limit'})
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 502, kind='AI 서버 호출 실패', sample='429',
                 detail='AI 서버 호출 실패: AI 서버 호출 한도를 넘었습니다(429). 팀 토큰은 팀 전체가 나눠 쓰니 잠시 후 다시 시도하세요.')


INSIGHT_REPLIES = [
    ('그냥 문장입니다.', False, '문장', 'sentence'),
    ('[1, 2, 3]', False, '배열', 'array'),
    ('null', False, 'null', 'null'),
    ('true', False, 'true', 'true'),
    ('7', False, '숫자 글자(10 이하라 수치 검증 안 함)', 'number_text'),
    ('{"risks": ["a"], "actions": ["b"]}', False, 'summary 빠짐', 'no_summary'),
    ('{"summary": 7}', False, 'summary가 숫자', 'summary_number'),
    ('{"summary": null}', False, 'summary가 null', 'summary_null'),
    ('', False, '빈 답', 'empty'),
    ('   ', False, '공백만', 'whitespace'),
    ('{"summary": "깨진', False, '끊긴 JSON(요약도 끊김)', 'cut_json'),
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
    r = client.get(INSIGHT)
    record.same(200, r.status_code, f'{label}: 응답 코드', resp=r)
    body = r.json()
    record.same(parsed, body['parsed'], f'{label}: parsed', resp=r)
    record.same(True, isinstance(body['summary'], str) and isinstance(body['risks'], list) and isinstance(body['actions'], list), f'{label}: 응답 칸 타입', resp=r)


NUMBER_MISMATCH = 'AI 인사이트의 수치가 집계값과 맞지 않아 표시하지 않습니다. 다시 만들어 주세요.'


@pytest.mark.parametrize('reply,key', [('12345', 'number_text'), ('{"summary": 123}', 'summary_number')], ids=['number_text', 'summary_number'])
def test_H2_insight_number_not_in_data_is_502(client, ai, reply, key):
    """JSON 이 아닌 원문에 집계값에 없는 숫자가 있으면 자르지 않고 전체를 숨긴다(502, 공통 수치 검증 2026-12-22)."""
    ai.reply = reply
    record.check(client.get(INSIGHT), 502, kind='수치 불일치', sample=f'원문 숫자({key})', detail=NUMBER_MISMATCH)


def test_H2_insight_wrong_numbers_are_removed(client, ai):
    """숫자가 집계값과 다른 summary 문장과 risks·actions 항목만 빼고 나머지는 남긴다(공통 수치 검증)."""
    ai.reply = ('{"summary": "숫자 없는 요약 문장이다. 총 9,876,543건이다.", '
                '"risks": ["위험 문장이다.", "99.9% 감소했다."], "actions": ["제안 문장이다."]}')
    record.check(client.get(INSIGHT), 200, sample='틀린 숫자 문장·항목 제외', summary='숫자 없는 요약 문장이다.',
                 risks=['위험 문장이다.'], actions=['제안 문장이다.'], parsed=True)


def test_H2_insight_all_summary_wrong_is_502(client, ai):
    """summary 문장이 모두 집계값과 다르면 인사이트 전체를 숨긴다(502)."""
    ai.reply = '{"summary": "총 9,876,543건이다.", "risks": ["위험 문장이다."], "actions": []}'
    record.check(client.get(INSIGHT), 502, kind='수치 불일치', sample='summary 전부 불일치', detail=NUMBER_MISMATCH)


def test_H2_insight_truncated_reply_is_salvaged(client, ai):
    """AI가 JSON을 중간에 끊어 보내면 완결된 요약과 따옴표가 닫힌 항목만 살려 parsed를 true로 돌려준다."""
    ai.reply = '{"summary": "완결된 요약입니다.", "risks": ["위험 하나.", "끊긴 위'
    r = client.get(INSIGHT)
    record.check(r, 200, sample='끊긴 JSON', parsed=True, summary='완결된 요약입니다.', risks=['위험 하나.'], actions=[])


def test_H2_insight_truncated_in_actions(client, ai):
    """actions 중간에서 끊겨도 risks는 모두, actions는 닫힌 항목만 살린다."""
    ai.reply = '{"summary": "요약.", "risks": ["가", "나"], "actions": ["다", "라 끊'
    r = client.get(INSIGHT)
    record.check(r, 200, sample='actions에서 끊김', parsed=True, summary='요약.', risks=['가', '나'], actions=['다'])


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


@pytest.mark.parametrize('reply,label', [('', '빈 답'), ('   \n', '공백만'), ('{"summary": "JSON 모양"}', 'JSON 모양'), ('```코드```', '코드블록'), ('\ud800', '깨진 유니코드'), ('가' * 9000, '아주 긴 답')],
                         ids=['empty', 'whitespace', 'json_like', 'code_block', 'broken_unicode', 'very_long'])
def test_H2_chat_odd_answer_text(client, ai, reply, label):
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


@pytest.mark.parametrize('sizes,limit_hit', [((3000, 400, 400), False), ((3000, 2000, 2000), True), ((5000, 0, 0), True)], ids=['3800exact', 'over', 'summary_only_over'])
def test_H3_insight_total_length_limit(client, ai, sizes, limit_hit):
    """인사이트 전체(summary + risks + actions 글자 수)는 3,800자를 넘지 않는다. 딱 맞으면 자르지 않는다."""
    s, rk, ac = sizes
    ai.reply = '{"summary": "' + '가' * s + '", "risks": ["' + '나' * rk + '"], "actions": ["' + '다' * ac + '"]}'
    r = client.get(INSIGHT)
    body = r.json()
    total = len(body['summary']) + sum(len(x) for x in body['risks'] + body['actions'])
    record.same(3800 if limit_hit or sum(sizes) == 3800 else sum(sizes), total, f'합계 {sum(sizes)}자 → {total}자', resp=r)


def test_H3_chat_answer_is_trimmed(client, ai):
    """답변 앞뒤 공백은 지우고 돌려준다."""
    ai.reply = '  \n답변입니다.\n  '
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='앞뒤 공백', answer='답변입니다.')


@pytest.mark.parametrize('reply,answer', [
    ('첫 문장입니다. 둘째 문장이 잘', '첫 문장입니다. (AI 서버 응답 시간 제한으로 답변 뒷부분이 잘렸습니다.)'),
    ('관광객이 많습니다', '관광객이 많습니다'),
    ('끝까지 왔습니다!', '끝까지 왔습니다!'),
    ('마침표 없는 짧은 답', '마침표 없는 짧은 답'),
    # 13.7%는 가짜 집계에 없는 숫자라 질문하기 숫자 확인(공통, 12-23)이 앞에 안내를 붙인다. 안내가 있어도 소수점에서 자르지 않는지 본다.
    ('비중은 13.7%이고 계속', '※ 확인 필요: 아래 답변의 13.7%는 집계 데이터에서 찾지 못한 숫자입니다\n\n비중은 13.7%이고 계속'),
], ids=['cut_after_sentence', 'ends_with_da', 'ends_with_bang', 'no_sentence_end', 'decimal_point'])
def test_H3_chat_truncated_answer(client, ai, reply, answer):
    """질문하기 답이 문장 중간에서 끝났으면 마지막 완결 문장까지만 남기고 잘렸다는 안내를 붙인다."""
    ai.reply = reply
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample=reply[:12], answer=answer)


def test_H3_prompt_limit(client, ai):
    """AI에게 보내는 프롬프트는 가장 긴 대화에서도 3,800자 이하이고 마지막 질문이 들어 있다."""
    msgs = []
    for i in range(10):
        msgs += [{'role': 'user', 'content': f'질문{i} ' + '가' * 490}, {'role': 'assistant', 'content': f'답{i} ' + '나' * 490}]
    msgs.append({'role': 'user', 'content': '마지막 질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='21개 × 500자 대화')
    record.same(True, len(ai.prompts[-1]) <= 3800 and '마지막 질문입니다' in ai.prompts[-1], f'프롬프트 {len(ai.prompts[-1])}자')


@pytest.mark.parametrize('params', [{}, {'sigungu': '서귀포시'}, {'sigungu': '제주시', 'dong': '애월읍'}, {'ymFrom': '202604', 'ymTo': '202604'}])
def test_H3_insight_prompt_limit(client, ai, params):
    """인사이트 프롬프트도 조건마다 3,800자 이하다."""
    record.check(client.get(INSIGHT, params=params), 200, sample=str(params))
    record.same(True, len(ai.prompts[-1]) <= 3800, f'{params}: 프롬프트 {len(ai.prompts[-1])}자')


def test_H3_chat_prompt_keeps_only_last_10_history(client, ai):
    """프롬프트에는 이전 대화를 최근 10개까지만 넣는다(질문은 따로)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'대화번호{i:02d}끝'} for i in range(20)]
    msgs.append({'role': 'user', 'content': '마지막질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='이전 대화 20개')
    prompt = ai.prompts[-1]
    record.same([False, True, True, True], ['대화번호09끝' in prompt, '대화번호10끝' in prompt, '대화번호19끝' in prompt, '마지막질문입니다' in prompt], '오래된 9번은 빠지고 10~19번과 질문은 들어간다', resp=r)


def test_H4_ai_called_once_when_needed(client, ai):
    """인사이트와 질문하기는 AI를 한 번만 부른다."""
    client.get(INSIGHT)
    record.same(1, len(ai.prompts), '인사이트 1회')
    client.post(CHAT, json={'messages': Q})
    record.same(2, len(ai.prompts), '질문하기 1회 더')


def test_H4_ai_not_called_for_data_apis(client, ai):
    """options·summary는 AI를 부르지 않는다."""
    for path in ('/options', '/summary'):
        client.get(B + path)
    record.same(0, len(ai.prompts), '조회 API 2개 호출 뒤 AI 호출 수')


@pytest.mark.parametrize('params', [{'sigungu': '울릉군'}, {'dong': '없는동'}, {'sigungu': '서귀포시', 'dong': '애월읍'}, {'ymTo': '202605'}, {'ymFrom': '2026-01'}, {'ymFrom': '202604', 'ymTo': '202601'}])
def test_H4_ai_not_called_when_input_is_bad(client, ai, params):
    """조건이 틀리면 AI를 부르지 않는다(인사이트·질문하기 모두)."""
    client.get(INSIGHT, params=params)
    client.post(CHAT, json={**params, 'messages': Q})
    record.same(0, len(ai.prompts), f'{params}: AI 호출 수')
