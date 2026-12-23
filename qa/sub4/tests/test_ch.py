"""C(공개 API·설정·밖으로 보내는 내용), H(외부 서비스 = AI 서버) 항목."""

import httpx
import pytest
from qa_kit import record

from exp import CHAT, INSIGHT, SUMMARY, phone_like

Q = [{'role': 'user', 'content': '오후 비율은 얼마야?'}]
LIMIT_TEXT = 'AI 서버 호출 한도를 넘었습니다(429). 팀 토큰은 팀 전체가 나눠 쓰니 잠시 후 다시 시도하세요.'


def _call(client, api, **cond):
    if api == 'chat':
        return client.post(CHAT, json={**cond, 'messages': Q})
    return client.get(INSIGHT, params=cond)


# ───────── C. 공개 API, 설정값, 밖으로 보내는 내용 ─────────

@pytest.mark.parametrize('method,path', [('GET', SUMMARY), ('GET', INSIGHT), ('POST', CHAT)])
def test_C4_public_api_needs_no_token(client, ai, method, path):
    """로그인 없이 누구나 쓰는 API다. 토큰 없이 불러도 거절되지 않는다."""
    r = client.request(method, path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 200, sample=f'{method} {path} (토큰 없음)')


@pytest.mark.parametrize('api', ['insight', 'chat'])
@pytest.mark.parametrize('value,label', [(None, '값 없음'), ('', '빈 값')])
def test_C3_token_missing_or_empty(client, ai_http, api, value, label):
    """AI 토큰이 없거나 빈 값이면 AI 서버를 부르지 않고 한국어 안내와 함께 502다."""
    from app.common import ai_client
    ai_client.settings.ai_team_token = value
    r = _call(client, api)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=f'{api} 토큰 {label}')
    record.same([True, 0], ['AI_TEAM_TOKEN' in body['detail'], ai_http.calls], f'토큰 {label}: 원인 안내와 AI 미호출', resp=r)


def test_C3_server_url_and_token_changed_while_running(client, ai_http):
    """AI 서버 주소·토큰을 실행 중에 바꾸면 다음 요청부터 반영된다. 토큰은 헤더로만 보낸다."""
    from app.common import ai_client
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='처음 설정')
    ai_client.settings.ai_server_url = 'http://other.test'
    ai_client.settings.ai_team_token = 'changed-token'
    r = client.get(INSIGHT)
    record.check(r, 200, sample='실행 중에 바꾼 주소·토큰')
    record.same([('http://ai.test/ai/generate', 'test-token'), ('http://other.test/ai/generate', 'changed-token')],
                [(s['url'], s['headers']['X-Team-Token']) for s in ai_http.sent], '요청 주소와 토큰 헤더', resp=r)
    record.same(['prompt'], list(ai_http.sent[-1]['json']), '본문에는 prompt 하나만 보낸다', resp=r)


def test_C3_timeout_setting(client, ai_http):
    """AI_TIMEOUT_SECONDS를 바꾸면 그 값으로 기다리고, 시간 초과 안내에도 그 값이 나온다."""
    from app.common import ai_client
    ai_client.settings.ai_timeout_seconds = 7
    ai_http.behavior = httpx.ReadTimeout('timeout')
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample='시간 초과(7초 설정)')
    record.same([7, True], [ai_http.sent[-1]['timeout'], '7초' in body['detail']], '기다린 시간과 안내', resp=r)


@pytest.mark.parametrize('cond', [{}, {'visitorType': '도민', 'year': '2018'}, {'visitorType': '외국인 관광객'}], ids=['all', 'resident_2018', 'foreign'])
def test_C8_prompts_have_no_phone_number(client, ai, cond):
    """AI에게 보낸 글에서 숫자만 뽑아도 전화번호가 없다(하이픈을 뺀 번호 포함)."""
    client.get(INSIGHT, params=cond)
    client.post(CHAT, json={**cond, 'messages': [{'role': 'user', 'content': '요약해 줘'}]})
    digits = [''.join(ch if ch.isdigit() else ' ' for ch in p) for p in ai.prompts]
    record.same([[], []], [phone_like(p) for p in ai.prompts], '프롬프트 2개에 전화번호 모양 없음')
    record.same([], [n for d in digits for n in d.split() if len(n) in (10, 11) and n.startswith('01')], '숫자만 뽑아도 01로 시작하는 10~11자리 없음')


def test_C8_prompt_has_no_secret(client, ai_http):
    """AI에게 보낸 글에 토큰이나 내부 주소·DB 주소가 들어 있지 않다(규칙 4)."""
    client.get(INSIGHT)
    client.post(CHAT, json={'messages': Q})
    prompts = [s['json']['prompt'] for s in ai_http.sent]
    record.same([True, True], [all(x not in p for x in ('test-token', 'X-Team-Token', 'ai.test', '172.18.', 'DATABASE_URL', 'postgresql')) for p in prompts],
                '토큰·내부 주소·DB 주소 없음')


@pytest.mark.parametrize('path,params', [(SUMMARY, {}), (INSIGHT, {}), (SUMMARY, {'year': '2016'})])
def test_C8_responses_have_no_token(client, ai_http, path, params):
    """브라우저로 가는 응답에 AI 토큰·AI 서버 주소가 없다(규칙 4)."""
    r = client.get(path, params=params)
    record.same(True, 'test-token' not in r.text and 'ai.test' not in r.text, f'{path} {params}: 응답에 토큰·주소 없음')


# ───────── H. 외부 서비스(AI 서버) ─────────

HTTP_FAILS = [
    (httpx.ReadTimeout('timeout'), '시간 초과'),
    (httpx.ConnectError('refused'), '연결 실패'),
    (httpx.RemoteProtocolError('broken'), '알 수 없는 연결 오류'),
    ((401, {'detail': 'x'}), '토큰 오류 401'),
    ((422, {'detail': 'x'}), '형식 오류 422'),
    ((400, {'detail': '너무 김'}), '거절 400'),
    ((429, {'detail': '한도'}), '한도 초과 429'),
    ((500, {'detail': 'boom'}), '서버 오류 500'),
    ((503, 'upstream down'), '서버 오류 503'),
]


@pytest.mark.parametrize('api', ['insight', 'chat'])
@pytest.mark.parametrize('behavior,label', HTTP_FAILS, ids=[x[1] for x in HTTP_FAILS])
def test_H1_ai_failure_is_502(client, ai_http, api, behavior, label):
    """AI 서버가 고장 나면 인사이트·질문하기 모두 502와 한국어 원인을 돌려준다(규칙 12)."""
    ai_http.behavior = behavior
    r = _call(client, api)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=f'{api} {label}')
    record.same(True, body['detail'].startswith('AI 서버 호출 실패: ') and any('가' <= ch <= '힣' for ch in body['detail'][10:]), f'{label}: 원인이 한국어로 적힘', resp=r)


@pytest.mark.parametrize('api', ['insight', 'chat'])
def test_H1_429_message(client, ai_http, api):
    """한도 초과(429)는 502와 함께 정해진 안내를 준다(규칙 13)."""
    ai_http.behavior = (429, {'detail': 'limit'})
    r = _call(client, api)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=f'{api} 한도 초과')
    record.same(True, LIMIT_TEXT in body['detail'], '한도 초과 안내 문구', resp=r)


def test_H1_summary_works_when_ai_is_down(client, ai_http):
    """AI 서버가 꺼져도 차트용 summary는 그대로 200이다(인사이트와 따로 부른다)."""
    ai_http.behavior = httpx.ConnectError('refused')
    record.check(client.get(INSIGHT), 502, kind='AI 서버 호출 실패', sample='인사이트 실패')
    record.check(client.get(SUMMARY), 200, sample='AI가 꺼져도 summary는 된다')


INSIGHT_REPLIES = [
    ('그냥 문장입니다.', False, 'sentence'),
    ('[1, 2, 3]', False, 'array'),
    ('null', False, 'null'),
    ('true', False, 'true'),
    ('7', False, 'number_text'),   # 10 이하 정수는 수치 검증 안 함
    ('{"risks": ["a"], "actions": ["b"]}', False, 'no_summary'),
    ('{"summary": 7}', False, 'summary_number'),
    ('{"summary": null}', False, 'summary_null'),
    ('', False, 'empty'),
    ('   ', False, 'whitespace'),
    ('{"summary": "깨진', False, 'cut_json'),
    ('```json\n{"summary": "코드블록", "risks": [], "actions": []}\n```', True, 'fenced'),
    ('아래와 같습니다.\n{"summary": "앞뒤 설명", "risks": ["r"], "actions": ["a"]}\n이상입니다.', True, 'text_around'),
    ('{"summary": "x", "risks": "문자열 하나", "actions": null}', True, 'risks_string'),
    ('{"summary": "x", "risks": [1, null, {"a": 1}], "actions": [true]}', True, 'list_mixed_types'),
    ('{"summary": "' + 'a' * 5000 + '", "risks": [], "actions": []}', True, 'long_summary'),
    ('[' * 6000, False, 'deep_nesting'),
    ('{"summary": "\\ud800"}', True, 'broken_unicode'),
    ('{"summary": "줄\n바꿈"}', True, 'raw_newline_in_string'),   # 2026-12-23 공통 파서 strict=False 로 줄바꿈도 읽음(통합 트러블슈팅 7장 3번)
]


@pytest.mark.parametrize('reply,parsed,key', INSIGHT_REPLIES, ids=[x[2] for x in INSIGHT_REPLIES])
def test_H2_insight_odd_reply(client, ai, reply, parsed, key):
    """AI가 엉뚱한 답을 해도 인사이트는 200이고, 해석했는지(parsed)가 맞으며, 칸 타입이 지켜진다."""
    ai.reply = reply
    r = client.get(INSIGHT)
    body = record.check(r, 200, sample=f'AI 답: {key}', parsed=parsed)
    record.same(True, isinstance(body['summary'], str) and all(isinstance(x, str) for x in body['risks'] + body['actions']), f'{key}: 응답 칸 타입', resp=r)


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


def test_H2_insight_unparsed_keeps_original_text(client, ai):
    """JSON이 아닌 답은 원문을 summary에 넣는다(앞뒤 공백만 지운다)."""
    ai.reply = '  그냥 문장입니다.  '
    record.check(client.get(INSIGHT), 200, sample='JSON 아닌 답', summary='그냥 문장입니다.', risks=[], actions=[], parsed=False)


CHAT_REPLIES = [
    ({'result': None}, 'result_null'),
    ({'result': 123}, 'result_number'),
    ({'result': ['a']}, 'result_array'),
    ({'result': {'a': 1}}, 'result_object'),
    ({'result': True}, 'result_true'),
    ({'other': 'x'}, 'no_result'),
    ([1, 2], 'body_array'),
    ('not json at all', 'body_not_json'),
]


@pytest.mark.parametrize('api', ['insight', 'chat'])
@pytest.mark.parametrize('body,key', CHAT_REPLIES, ids=[x[1] for x in CHAT_REPLIES])
def test_H2_odd_http_body_is_502(client, ai_http, api, body, key):
    """AI 서버 응답 본문이 이상하면 서버 오류(500)가 아니라 502로 알린다."""
    ai_http.behavior = (200, body)
    record.check(_call(client, api), 502, kind='AI 서버 호출 실패', sample=f'{api} {key}')


@pytest.mark.parametrize('reply,key', [('', 'empty'), ('   \n', 'whitespace'), ('{"summary": "JSON 모양"}', 'json_like'), ('```코드```', 'code_block'),
                                       ('\ud800', 'broken_unicode'), ('가' * 9000, 'very_long')], ids=['empty', 'whitespace', 'json_like', 'code_block', 'broken_unicode', 'very_long'])
def test_H2_chat_odd_answer_text(client, ai, reply, key):
    """답변 글이 이상해도 질문하기는 서버 오류(500)가 나지 않는다."""
    ai.reply = reply
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample=f'AI 답: {key}')


def test_H3_chat_answer_is_trimmed(client, ai):
    """답변 앞뒤 공백은 지우고 돌려준다."""
    ai.reply = '  \n답변입니다.\n  '
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='앞뒤 공백 답', answer='답변입니다.')


@pytest.mark.parametrize('n', [1, 3800, 3801, 9000])
def test_H3_chat_answer_length_is_not_cut(client, ai, n):
    """sub4는 답변 길이 상한이 없다. 긴 답도 자르지 않고 그대로 돌려준다."""
    ai.reply = '가' * n
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 200, sample=f'답변 {n}자')
    record.same(n, len(body['answer']), f'답변 {n}자 그대로', resp=r)


@pytest.mark.parametrize('n', [20, 21])
def test_H3_chat_prompt_fits_4000(client, ai, n):
    """가장 긴 대화(500자 × 21개)에서도 AI에게 보내는 글은 4,000자 이하이고 마지막 질문이 들어 있다."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'말{i:02d} ' + '가' * 490} for i in range(n - 1)]
    msgs.append({'role': 'user', 'content': '마지막 질문입니다 ' + '나' * 480})
    r = client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample=f'{n}개 × 약 500자 대화')
    p = ai.prompts[-1]
    record.same([True, True], [len(p) <= 4000, '마지막 질문입니다' in p], f'프롬프트 {len(p)}자', resp=r)


@pytest.mark.parametrize('cond', [{}, {'year': '2018'}, {'visitorType': '내국인 관광객'}, {'year': '2019', 'visitorType': '외국인 관광객'}],
                         ids=['all', '2018', 'domestic', '2019_foreign'])
def test_H3_insight_prompt_fits_4000(client, ai, cond):
    """인사이트 프롬프트도 AI 서버 한도(4,000자) 안이다."""
    record.check(client.get(INSIGHT, params=cond), 200, sample=f'인사이트 {cond}')
    record.same(True, len(ai.prompts[-1]) <= 4000, f'프롬프트 {len(ai.prompts[-1])}자')


def test_H4_ai_called_once_when_needed(client, ai):
    """인사이트와 질문하기는 요청 한 번에 AI를 한 번만 부른다."""
    client.get(INSIGHT)
    record.same(1, len(ai.prompts), '인사이트 1회')
    client.post(CHAT, json={'messages': Q})
    record.same(2, len(ai.prompts), '질문하기 1회 더')


def test_H4_ai_not_called_for_summary(client, ai):
    """summary는 AI를 부르지 않는다."""
    for cond in ({}, {'year': '2018'}, {'visitorType': '도민'}):
        client.get(SUMMARY, params=cond)
    record.same(0, len(ai.prompts), 'summary 3번 뒤 AI 호출 수')


@pytest.mark.parametrize('cond', [{'visitorType': '없음'}, {'year': '2016'}, {'year': '2020'}, {'year': 'abcd'}, {'year': '201'}],
                         ids=['bad_visitor', 'year_2016', 'year_2020', 'year_text', 'year_3digits'])
def test_H4_ai_not_called_when_input_is_bad(client, ai, cond):
    """조건이 틀리면 AI를 부르지 않는다(인사이트·질문하기 모두)."""
    client.get(INSIGHT, params=cond)
    client.post(CHAT, json={**cond, 'messages': Q})
    record.same(0, len(ai.prompts), f'{cond}: AI 호출 수')


# ───────── 인사이트 서버 보관 (팀 결정 C4, 2026-12-22, 규칙 17) ─────────

def test_H4_insight_same_condition_is_reused(client, ai):
    """같은 조건으로 다시 부르면 서버가 보관한 결과를 주고 AI 를 다시 부르지 않는다."""
    first = client.get(INSIGHT, params={'year': '2018'})
    again = client.get(INSIGHT, params={'year': '2018'})
    record.check(again, 200, sample='같은 조건 두 번')
    record.same((1, first.json()), (len(ai.prompts), again.json()), 'AI 1번, 같은 결과', resp=again)


def test_H4_insight_refresh_is_ignored(client, ai):
    """「다시 만들기」(refresh)는 없앴다(2026-12-23 결정 D3): refresh=true 를 보내도 저장된 결과를 쓴다. 다른 조건은 따로 만든다."""
    client.get(INSIGHT, params={'year': '2018'})
    r = client.get(INSIGHT, params={'year': '2018', 'refresh': 'true'})
    record.check(r, 200, sample='refresh=true 무시')
    client.get(INSIGHT, params={'year': '2017'})
    record.same(2, len(ai.prompts), '처음 + 다른 조건 = AI 2번(refresh 는 AI 를 부르지 않음)', resp=r)
