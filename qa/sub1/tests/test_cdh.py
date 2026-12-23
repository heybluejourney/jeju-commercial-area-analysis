"""C(공개 API·설정·밖으로 보내는 내용), H(외부 서비스=AI 서버) 항목."""

import httpx
import pytest
from qa_kit import record

from exp import B, phone_like

CHAT = f'{B}/chat'
INSIGHT = f'{B}/insight'
Q = [{'role': 'user', 'content': '안덕면 소비는 어때?'}]


# ───────── C. 공개 API, 설정값, 밖으로 보내는 내용 ─────────

@pytest.mark.parametrize('method,path', [('GET', '/options'), ('GET', '/overview'), ('GET', '/summary'), ('GET', '/insight'), ('POST', '/chat')])
def test_C4_public_api_needs_no_token(client, ai, method, path):
    """로그인 없이 누구나 쓰는 API다. 토큰 없이 불러도 거절되지 않는다."""
    r = client.request(method, B + path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 200, sample=f'{method} {path} (토큰 없음)')


@pytest.mark.parametrize('value,label', [(None, '값 없음'), ('', '빈 값')], ids=['none', 'empty'])
def test_C3_token_missing_or_empty(client, ai_http, value, label):
    """AI 토큰이 없거나 빈 값이면 AI를 부르지 않고 한국어 안내와 함께 502다(인사이트·질문하기 모두)."""
    from app.common import ai_client
    ai_client.settings.ai_team_token = value
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 502, kind='AI 서버 호출 실패', sample=f'질문하기 토큰 {label}')
    record.same(True, 'AI_TEAM_TOKEN' in r.json()['detail'] and ai_http.calls == 0, f'토큰 {label}: 원인 안내와 AI 미호출', resp=r)
    r = client.get(INSIGHT)
    record.check(r, 502, kind='AI 서버 호출 실패', sample=f'인사이트 토큰 {label}')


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
        record.check(client.get(INSIGHT), 200, sample='실행 중에 바꾼 주소')
    finally:
        ai_client.httpx.AsyncClient = original
    record.same(['http://ai.test/ai/generate', 'http://other.test/ai/generate'], [u for u, _ in seen], '요청 주소')
    record.same(['test-token', 'test-token'], [h['X-Team-Token'] for _, h in seen], '토큰은 헤더로만 보낸다')


def test_C8_prompts_have_no_phone_number(client, ai):
    """AI에게 보낸 글에서 숫자만 뽑아도 전화번호가 없다(하이픈을 뺀 번호 포함)."""
    client.get(INSIGHT)
    client.post(CHAT, json={'messages': Q})
    client.get(INSIGHT, params={'dong': '안덕면', 'industry': '숙박업', 'year': '2024'})
    record.same([[], [], []], [phone_like(p) for p in ai.prompts], '인사이트·질문하기 프롬프트 3개에 전화번호 없음')


def test_C8_prompt_has_no_secret(client, ai):
    """AI에게 보낸 글에 토큰이나 내부 주소가 들어 있지 않다."""
    client.get(INSIGHT)
    client.post(CHAT, json={'messages': Q})
    record.same(True, all('test-token' not in p and 'X-Team-Token' not in p and '172.18.' not in p and 'DATABASE_URL' not in p and 'postgresql' not in p for p in ai.prompts),
                '토큰·내부 주소·DB 주소 없음')


def test_C8_prompt_has_aggregates_not_rows(client, ai):
    """AI에게는 원본 행이 아니라 집계값(억 원)만 간다. 행정동 코드·원 단위 금액이 들어 있지 않다."""
    client.get(INSIGHT, params={'year': '2024'})
    prompt = ai.prompts[-1]
    record.same([False, False, True], ['5013031000' in prompt, '1123200000' in prompt, '"소비금액_억원": 36.6' in prompt], '코드·원 단위 없음, 억 원 합계 있음')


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
    """AI 서버가 고장 나면 인사이트도 502와 한국어 원인을 돌려준다(sub1은 규칙 요약으로 바꾸지 않는다)."""
    ai_http.behavior = behavior
    r = client.get(INSIGHT)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=label)
    record.same(True, body['detail'].startswith('AI 서버 호출 실패'), f'{label}: 원인이 한국어로 적힘', resp=r)


def test_H1_429_message_tells_to_wait(client, ai_http):
    """한도 초과(429)는 잠시 후 다시 시도하라는 안내를 준다."""
    ai_http.behavior = (429, {'detail': 'limit'})
    r = client.post(CHAT, json={'messages': Q})
    record.same(True, '429' in r.json()['detail'] and '잠시 후' in r.json()['detail'], '한도 초과 안내', resp=r)


def test_H1_data_apis_work_when_ai_is_down(client, ai_http):
    """AI 서버가 꺼져도 차트 데이터(options·overview·summary)는 그대로 나온다."""
    ai_http.behavior = httpx.ConnectError('refused')
    for path in ('/options', '/overview', '/summary'):
        record.check(client.get(B + path), 200, sample=f'AI 꺼짐 + {path}')
    record.same(0, ai_http.calls, '조회 API는 AI를 부르지 않는다')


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


def test_H2_insight_not_json_keeps_original_text(client, ai):
    """JSON이 아닌 답은 원문을 summary에 넣고 risks·actions는 빈 목록이다."""
    ai.reply = '  JSON이 아닌 답입니다.  '
    record.check(client.get(INSIGHT), 200, sample='JSON 아님', summary='JSON이 아닌 답입니다.', risks=[], actions=[], parsed=False)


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


@pytest.mark.parametrize('body,label,key', CHAT_REPLIES[:3], ids=[x[2] for x in CHAT_REPLIES[:3]])
def test_H2_insight_odd_http_body(client, ai_http, body, label, key):
    """인사이트도 AI 서버 응답 본문이 이상하면 502다."""
    ai_http.behavior = (200, body)
    r = client.get(INSIGHT)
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
    """질문 답변은 3,800자를 넘지 않게 자른다(넘으면 끝에 '…')."""
    ai.reply = '가' * n
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 200, sample=f'답변 {n}자')
    record.same(expected_len, len(body['answer']), f'답변 {n}자 → {expected_len}자', resp=r)


@pytest.mark.parametrize('n', [3800, 3801], ids=['3800', '3801'])
def test_H3_insight_total_length_limit(client, ai, n):
    """인사이트 전체(summary+risks+actions)는 3,800자를 넘지 않는다(딱 맞는 값과 1 넘는 값)."""
    ai.reply = '{"summary": "' + '가' * (n - 1000) + '", "risks": ["' + '나' * 500 + '"], "actions": ["' + '다' * 500 + '"]}'
    r = client.get(INSIGHT)
    body = record.check(r, 200, sample=f'인사이트 {n}자')
    total = len(body['summary']) + sum(len(x) for x in body['risks'] + body['actions'])
    record.same(3800, total, f'{n}자 → 합계 {total}자', resp=r)


def test_H3_insight_long_parts_are_cut_in_order(client, ai):
    """너무 긴 인사이트는 summary → risks → actions 순서로 남은 글자 안에서 자른다."""
    ai.reply = '{"summary": "' + '가' * 3000 + '", "risks": ["' + '나' * 2000 + '"], "actions": ["' + '다' * 2000 + '"]}'
    r = client.get(INSIGHT)
    body = r.json()
    record.same([3000, [800], []], [len(body['summary']), [len(x) for x in body['risks']], body['actions']], 'summary 그대로, risks 800자, actions 없음', resp=r)
    ai.reply = '{"summary": "짧음", "risks": [], "actions": []}'
    from app.common.insight import clear_insight_cache
    clear_insight_cache()   # 저장된 결과를 비워 새로 만들게 한다(「다시 만들기」는 없앰, 2026-12-23 결정 D3)
    record.check(client.get(INSIGHT), 200, sample='짧은 답은 그대로', summary='짧음')


def test_H4_insight_same_condition_is_reused(client, ai):
    """인사이트는 화면이 열릴 때 자동으로 부르므로, 같은 조건이면 서버에 보관한 결과를 다시 쓰고 AI는 한 번만 부른다(2026-12-22)."""
    first = client.get(INSIGHT, params={'year': '2024'})
    ai.reply = '{"summary": "다른 답", "risks": [], "actions": []}'
    second = client.get(INSIGHT, params={'year': ' 2024 '})   # 앞뒤 공백은 같은 조건
    record.same([1, True], [len(ai.prompts), first.json() == second.json()], 'AI 1회, 같은 결과', resp=second)
    client.get(INSIGHT, params={'year': '2023'})
    record.same(2, len(ai.prompts), '조건이 다르면 새로 만든다')


def test_H4_insight_refresh_is_ignored(client, ai):
    """「다시 만들기」(refresh)는 없앴다(2026-12-23 결정 D3). refresh=true 를 보내도 저장된 결과를 쓰고 AI 를 다시 부르지 않는다."""
    first = client.get(INSIGHT)
    ai.reply = '{"summary": "새 답", "risks": [], "actions": []}'
    r = client.get(INSIGHT, params={'refresh': 'true'})
    record.check(r, 200, sample='refresh=true 무시')
    record.same([1, first.json()['summary']], [len(ai.prompts), r.json()['summary']], '저장된 결과 그대로, AI 1번', resp=r)


def test_H4_insight_failure_and_unparsed_are_not_reused(client, ai):
    """JSON으로 읽지 못한 답(parsed=false)은 보관하지 않아 다음 요청에서 다시 AI를 부른다."""
    ai.reply = '그냥 글자'
    first = client.get(INSIGHT)
    ai.reply = '{"summary": "제대로 된 답", "risks": [], "actions": []}'
    second = client.get(INSIGHT)
    record.same([False, True, 2], [first.json()['parsed'], second.json()['parsed'], len(ai.prompts)], '해석 실패는 보관하지 않음', resp=second)


def test_H3_chat_answer_is_trimmed(client, ai):
    """답변 앞뒤 공백은 지우고 돌려준다."""
    ai.reply = '  \n답변입니다.\n  '
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='앞뒤 공백', answer='답변입니다.')


def test_H3_prompt_limit(client, ai):
    """AI에게 보내는 질문하기 프롬프트는 가장 긴 대화(21개 × 500자)에서도 3,800자 이하이고 마지막 질문이 들어 있다."""
    msgs = []
    for i in range(10):
        msgs += [{'role': 'user', 'content': f'질문{i} ' + '가' * 490}, {'role': 'assistant', 'content': f'답{i} ' + '나' * 490}]
    msgs.append({'role': 'user', 'content': '마지막 질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='21개 × 500자 대화')
    record.same(True, len(ai.prompts[-1]) <= 3800 and '마지막 질문입니다' in ai.prompts[-1], f'프롬프트 {len(ai.prompts[-1])}자', resp=r)


def test_H3_insight_prompt_within_limit(client, ai):
    """인사이트 프롬프트도 3,800자 이하다(표본 데이터의 여러 조건)."""
    for params in ({}, {'year': '2024'}, {'dong': '안덕면', 'industry': '숙박업'}, {'area': '제주시 서부지역', 'year': '2023'}):
        client.get(INSIGHT, params=params)
    record.same([True] * 4, [len(p) <= 3800 for p in ai.prompts], f'프롬프트 길이 {[len(p) for p in ai.prompts]}')


def test_H3_insight_prompt_is_fitted_to_limit(client, ai, monkeypatch):
    """집계값이 길어 인사이트 프롬프트가 3,800자를 넘어도, 덜 중요한 항목을 빼서 3,800자 안으로 보낸다(팀 결정 Q2)."""
    from app.services import sub1 as service
    original = service.build_insight_summary

    def long_summary(summary):
        data = original(summary)
        data['제주_전체_구역별_소비_억원(지역_조건과_무관)'] = '가' * 3000
        return data

    monkeypatch.setattr(service, 'build_insight_summary', long_summary)
    r = client.get(INSIGHT)
    record.check(r, 200, sample='집계값 3,000자 추가')
    record.same([1, True, True], [len(ai.prompts), len(ai.prompts[-1]) <= 3800, '소비금액_억원' in ai.prompts[-1]],
                f'AI 1회, 프롬프트 {len(ai.prompts[-1]) if ai.prompts else 0}자, 핵심 값은 남음', resp=r)


def test_H4_ai_called_once_when_needed(client, ai):
    """인사이트와 질문하기는 AI를 한 번만 부른다."""
    client.get(INSIGHT)
    record.same(1, len(ai.prompts), '인사이트 1회')
    client.post(CHAT, json={'messages': Q})
    record.same(2, len(ai.prompts), '질문하기 1회 더')


def test_H4_ai_not_called_for_data_apis(client, ai):
    """options·overview·summary는 AI를 부르지 않는다."""
    for path in ('/options', '/overview', '/summary'):
        client.get(B + path)
    record.same(0, len(ai.prompts), '조회 API 3개 호출 뒤 AI 호출 수')


@pytest.mark.parametrize('params', [{'dong': '없는동'}, {'area': '없는권역'}, {'sigungu': '울릉군'}, {'industry': '없음'}, {'year': '2026'}, {'year': '24'}])
def test_H4_ai_not_called_when_input_is_bad(client, ai, params):
    """조건이 틀리면 AI를 부르지 않는다(인사이트·질문하기 모두)."""
    a = client.get(INSIGHT, params=params)
    b = client.post(CHAT, json={**params, 'messages': Q})
    record.same(True, a.status_code in (404, 422) and b.status_code in (404, 422), f'{params}: 응답 코드 {a.status_code}, {b.status_code}', resp=b)
    record.same(0, len(ai.prompts), f'{params}: AI 호출 수', resp=b)


def test_H3_chat_prompt_keeps_only_last_10_history(client, ai):
    """프롬프트에는 이전 대화를 최근 10개까지만 넣는다(질문은 따로)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'대화번호{i:02d}끝'} for i in range(20)]
    msgs.append({'role': 'user', 'content': '마지막질문입니다'})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample='이전 대화 20개')
    prompt = ai.prompts[-1]
    record.same([False, True, True, True], ['대화번호09끝' in prompt, '대화번호10끝' in prompt, '대화번호19끝' in prompt, '마지막질문입니다' in prompt], '오래된 9번은 빠지고 10~19번과 질문은 들어간다', resp=r)
