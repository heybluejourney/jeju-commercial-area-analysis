"""C(설정값·공개 API·밖으로 보내는 내용), H(외부 서비스: AI 서버) 항목. 명세: docs/SPEC_sub3.md"""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from qa_kit import record

from exp import B, expected, got, messages, phone_like

SUM, INS, CHAT = f'{B}/summary', f'{B}/insight', f'{B}/chat'
Q = [{'role': 'user', 'content': '경쟁이 심한 곳은 어디야?'}]
ROOT = Path(__file__).resolve().parents[3]


# ───────── C. 설정값과 공개 API ─────────

@pytest.mark.parametrize('method,path', [('GET', '/options'), ('GET', '/summary'), ('GET', '/insight'), ('POST', '/chat')])
def test_C4_public_api_needs_no_token(client, ai, method, path):
    """로그인 없이 누구나 쓰는 API다. 토큰·쿠키 없이 불러도 거절되지 않는다."""
    r = client.request(method, B + path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 200, sample=f'{method} {path} (토큰 없음)')


def _config_values(env):
    """새 파이썬에서 설정을 읽어 sub3 기준값 4개를 돌려준다(환경 변수 없음·빈 값·바꾼 값 확인)."""
    code = ('from app.core.config import settings as s;'
            'print(s.sub3_min_stores_all_general, s.sub3_min_stores_industry_general, s.sub3_min_stores_all_specialized, s.sub3_min_stores_industry_specialized)')
    base = {k: v for k, v in os.environ.items() if not k.startswith('SUB3_')}
    p = subprocess.run([sys.executable, '-c', code], cwd=ROOT / 'backend', env={**base, **env}, capture_output=True, text=True, timeout=60)
    return p.stdout.split()


KEYS = ['SUB3_MIN_STORES_ALL_GENERAL', 'SUB3_MIN_STORES_INDUSTRY_GENERAL', 'SUB3_MIN_STORES_ALL_SPECIALIZED', 'SUB3_MIN_STORES_INDUSTRY_SPECIALIZED']


@pytest.mark.parametrize('env,want,label', [
    ({}, ['100', '30', '30', '10'], '값 없음'),
    ({k: '' for k in KEYS}, ['100', '30', '30', '10'], '빈 값'),
    (dict(zip(KEYS, ['50', '20', '15', '5'])), ['50', '20', '15', '5'], '바꾼 값'),
], ids=['값 없음', '빈 값', '바꾼 값'])
def test_C3_min_stores_setting(env, want, label):
    """쏠림 지수 기준은 환경 변수로 바꾸고, 없거나 비면 기본값(100/30/30/10)이다."""
    record.same(want, _config_values(env), f'설정 {label}')


def test_C3_min_stores_changed_value_used(client, monkeypatch):
    """바꾼 기준값(일반 50/20)으로 계산하고 응답 minStores 에 그대로 담는다."""
    from app.services import sub3 as service
    monkeypatch.setattr(service, 'settings', SimpleNamespace(sub3_min_stores_all_general=50, sub3_min_stores_industry_general=20,
                                                             sub3_min_stores_all_specialized=15, sub3_min_stores_industry_specialized=5))
    r = client.get(SUM)
    body = record.check(r, 200, sample='기준 50/20', minStores={'applied': 50, 'allIndustries': 50, 'selectedIndustry': 20})
    record.same(expected(min_all=50), got(body), '기준 50으로 쏠림 지수·히트맵 다시 계산', resp=r)


def test_C3_min_stores_changed_while_running(client, monkeypatch):
    """실행 중에 기준값을 바꾸면 다음 요청부터 반영된다."""
    from app.services import sub3 as service
    first = client.get(SUM).json()['minStores']['applied']
    monkeypatch.setattr(service, 'settings', SimpleNamespace(sub3_min_stores_all_general=0, sub3_min_stores_industry_general=0,
                                                             sub3_min_stores_all_specialized=0, sub3_min_stores_industry_specialized=0))
    r = client.get(SUM)
    body = record.check(r, 200, sample='실행 중 기준 0으로')
    record.same((100, 0, 10), (first, body['minStores']['applied'], len(body['concentration'])), '바뀐 기준 반영, 쏠림 목록은 최대 10개', resp=r)


def test_C3_ai_token_missing_or_empty(client, ai_http):
    """AI 토큰이 없거나 빈 값이면 AI를 부르지 않고 한국어 안내와 함께 502 다(인사이트·질문하기)."""
    from app.common import ai_client
    for value, label in ((None, '값 없음'), ('', '빈 값')):
        ai_client.settings.ai_team_token = value
        for r in (client.post(CHAT, json={'messages': Q}), client.get(INS)):
            record.check(r, 502, kind='AI 서버 호출 실패', sample=f'토큰 {label}')
            record.same(True, 'AI_TEAM_TOKEN' in r.json()['detail'] and ai_http.calls == 0, f'토큰 {label}: 원인 안내와 AI 미호출', resp=r)


def test_C3_ai_server_url_changed_while_running(client, ai_http):
    """AI 서버 주소를 바꾸면 그 주소로 보낸다. 실행 중에 바꿔도 다음 요청부터 반영된다."""
    from app.common import ai_client
    client.post(CHAT, json={'messages': Q})
    ai_client.settings.ai_server_url = 'http://changed.test'
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='AI 서버 주소 바꿈')
    record.same(['http://ai.test/ai/generate', 'http://changed.test/ai/generate'], [s['url'] for s in ai_http.sent], '보낸 주소', resp=r)


def test_C3_ai_token_sent_in_header(client, ai_http):
    """토큰은 X-Team-Token 헤더로만 보내고 본문(프롬프트)에는 넣지 않는다."""
    r = client.get(INS)
    record.check(r, 200, sample='토큰 헤더')
    sent = ai_http.sent[-1]
    record.same((True, False), (sent['headers'] == {'X-Team-Token': 'test-token'}, 'test-token' in sent['json']['prompt']), '헤더에만 토큰', resp=r)


def test_C8_prompts_have_no_phone_number(client, ai):
    """AI에게 보낸 글에서 숫자만 뽑아도 전화번호가 없다(하이픈을 뺀 번호 포함). 조건 3가지."""
    client.get(INS)
    client.post(CHAT, json={'messages': Q, 'segment': 'specialized'})
    r = client.get(INS, params={'region': '서귀포시', 'industry': '숙박', 'dong': '성산읍'})
    record.same([[], [], []], [phone_like(p) for p in ai.prompts], '인사이트·질문하기 프롬프트 3개에 전화번호 없음', resp=r)


def test_C8_phone_like_detector_works():
    """전화번호 찾기 도구가 하이픈·점·공백을 뺀 번호도 잡는지 먼저 확인한다."""
    record.same([['01012345678'], ['01098765432'], []], [phone_like('연락 010-1234-5678'), phone_like('010.9876 5432'), phone_like('점포 58688개')], '찾기 도구 점검')


def test_C8_prompt_has_no_secret(client, ai):
    """AI에게 보낸 글에 토큰이나 내부 주소가 들어 있지 않다."""
    client.get(INS)
    r = client.post(CHAT, json={'messages': Q})
    record.same(True, all('test-token' not in p and 'X-Team-Token' not in p and '172.18.' not in p and 'DATABASE_URL' not in p and 'postgresql' not in p for p in ai.prompts),
                '토큰·내부 주소·DB 주소 없음', resp=r)


# ───────── H. 외부 서비스(AI 서버) ─────────

HTTP_FAILS = [
    (httpx.ReadTimeout('timeout'), '시간 초과', '응답이 없습니다'),
    (httpx.ConnectError('refused'), '연결 실패', '연결할 수 없습니다'),
    (httpx.RemoteProtocolError('server disconnected'), '연결이 끊김', '연결할 수 없습니다'),
    (httpx.ReadError('reset'), '읽기 오류', '연결할 수 없습니다'),
    ((401, {'detail': 'x'}), '토큰 오류 401', '토큰'),
    ((422, {'detail': 'x'}), '형식 오류 422', '형식'),
    ((400, {'detail': '너무 김'}), '거절 400', '4000자'),
    ((429, {'detail': '한도'}), '한도 초과 429', '잠시 후'),
    ((500, {'detail': 'boom'}), '서버 오류 500', '500'),
    ((503, 'upstream down'), '서버 오류 503', '503'),
    ((200, {'answer': 'x'}), 'result 없음', 'result'),
    ((200, 'not json'), '본문이 JSON 아님', 'result'),
]
H1 = HTTP_FAILS


@pytest.mark.parametrize('behavior,label,word', H1, ids=[x[1] for x in H1])
def test_H1_chat_ai_failure_is_502(client, ai_http, behavior, label, word):
    """AI 서버가 실패하면 질문하기는 502 이고 원인을 한국어로 알려 준다."""
    ai_http.behavior = behavior
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=label)
    record.same(True, body['detail'].startswith('AI 서버 호출 실패') and word in body['detail'], f'{label}: 한국어 원인', resp=r)


@pytest.mark.parametrize('behavior,label,word', H1, ids=[x[1] for x in H1])
def test_H1_insight_ai_failure_is_502(client, ai_http, behavior, label, word):
    """AI 서버가 실패하면 인사이트도 502 이고 원인을 한국어로 알려 준다."""
    ai_http.behavior = behavior
    r = client.get(INS)
    body = record.check(r, 502, kind='AI 서버 호출 실패', sample=label)
    record.same(True, word in body['detail'], f'{label}: 한국어 원인', resp=r)


def test_H1_chart_still_works_after_ai_failure(client, ai_http):
    """인사이트가 실패해도 같은 조건의 summary(차트)는 정상이다."""
    ai_http.behavior = httpx.ConnectError('refused')
    client.get(INS, params={'industry': '음식'})
    r = client.get(SUM, params={'industry': '음식'})
    body = record.check(r, 200, sample='AI 실패 뒤 차트')
    record.same(expected(industry='음식'), got(body), '차트 값 그대로', resp=r)


INSIGHT_REPLIES = [
    ('그냥 글입니다', False, '그냥 글입니다', 'JSON 아님'),
    ('[1, 2]', False, '[1, 2]', '배열'),
    ('null', False, 'null', 'null'),
    ('true', False, 'true', 'true'),
    ('7', False, '7', '숫자 글자(10 이하라 검사 안 함)'),
    ('"요약 글자"', False, '"요약 글자"', 'JSON 글자'),
    ('{"risks": ["r"], "actions": ["a"]}', False, None, 'summary 빠짐'),
    ('{"summary": 1, "risks": [], "actions": []}', False, None, 'summary 숫자'),
    ('{"summary": null}', False, None, 'summary null'),
    ('```json\n{"summary": "코드블록", "risks": [], "actions": []}\n```', True, '코드블록', '```json 감쌈'),
    ('앞에 {중괄호} 설명\n```json\n{"summary": "코드블록 안", "risks": [], "actions": []}\n```', True, '코드블록 안', '```json + 바깥 중괄호'),
    # 코드블록 바깥에도 "summary" 가 있으면 끊긴 JSON 살리기(공통, 2026-12-23)는 바깥 값을 고르므로 코드블록 해석이 꼭 필요하다
    ('예시 {"summary": "바깥"} 무시\n```json\n{"summary": "코드블록 안", "risks": [], "actions": []}\n```', True, '코드블록 안', '```json + 바깥 summary'),
    ('결과입니다: {"summary": "앞 설명", "risks": [], "actions": []} 끝.', True, '앞 설명', '앞뒤 설명 글'),
    ('{"summary": "S", "risks": "하나", "actions": null}', True, 'S', 'risks 글자·actions null'),
    ('{"summary": "S", "risks": [1, 2], "actions": [true]}', True, 'S', '목록 안 숫자·true'),
    ('{"summary": "\\ud800 깨짐", "risks": [], "actions": []}', True, '? 깨짐', '깨진 유니코드'),
    ('[' * 6000, False, None, '아주 깊은 구조'),
    ('{"summary": "끊긴', False, None, '끊긴 JSON'),
    ('', False, '', '빈 답'),
    ('   \n ', False, '', '공백만'),
]


@pytest.mark.parametrize('reply,parsed,summary,label', INSIGHT_REPLIES, ids=[x[3] for x in INSIGHT_REPLIES])
def test_H2_insight_odd_reply(client, ai, reply, parsed, summary, label):
    """AI가 엉뚱한 답을 해도 인사이트는 200 이고, 해석했는지(parsed)가 맞다. 해석 못 하면 원문이 summary 다."""
    ai.reply = reply
    r = client.get(INS)
    fields = {'parsed': parsed}
    if summary is not None:
        fields['summary'] = summary
    elif not parsed:
        fields['summary'] = reply.strip()[:3800 - 1] + '…' if len(reply.strip()) > 3800 else reply.strip()
    record.check(r, 200, sample=label, **fields)


def test_H2_insight_number_not_in_data_is_502(client, ai):
    """JSON 이 아닌 원문에 집계값에 없는 숫자가 있으면 자르지 않고 전체를 숨긴다(502, 수치 검증 2026-12-22)."""
    ai.reply = '123'
    r = client.get(INS)
    record.check(r, 502, kind='수치 불일치', sample='원문 숫자 123(집계값에 없음)',
                 detail='AI 인사이트의 수치가 집계값과 맞지 않아 표시하지 않습니다. 다시 만들어 주세요.')


def test_H2_insight_wrong_numbers_are_removed(client, ai):
    """숫자가 집계값과 다른 summary 문장과 risks·actions 항목만 빼고, 맞는 부분은 남긴다(수치 검증)."""
    ai.reply = ('{"summary": "음식 점포가 668개로 가장 많다. 총 점포는 9,999개다.", '
                '"risks": ["노형동에 400개가 몰려 있다.", "점포가 37% 줄었다."], "actions": ["현장 점검을 한다."]}')
    r = client.get(INS)
    record.check(r, 200, sample='맞는 숫자만 남김', summary='음식 점포가 668개로 가장 많다.',
                 risks=['노형동에 400개가 몰려 있다.'], actions=['현장 점검을 한다.'], parsed=True)


def test_H2_insight_all_summary_wrong_is_502(client, ai):
    """summary 문장이 모두 집계값과 다르면 인사이트 전체를 숨긴다(502)."""
    ai.reply = '{"summary": "총 점포는 9,999개다.", "risks": ["노형동에 400개가 있다."], "actions": []}'
    r = client.get(INS)
    record.check(r, 502, kind='수치 불일치', sample='summary 전부 불일치',
                 detail='AI 인사이트의 수치가 집계값과 맞지 않아 표시하지 않습니다. 다시 만들어 주세요.')


def test_H2_insight_list_items_are_text(client, ai):
    """risks·actions 안의 숫자·true 도 글자로 바꾸고, 글자 하나면 목록 하나로 만든다."""
    ai.reply = '{"summary": "S", "risks": [1, 2], "actions": "하나"}'
    r = client.get(INS)
    record.check(r, 200, sample='목록 모양 바로잡기', risks=['1', '2'], actions=['하나'])


HTTP_BODIES = [
    ({'result': None}, 'result null'),
    ({'result': 3}, 'result 숫자'),
    ({'result': ['a']}, 'result 배열'),
    ({'result': {'summary': 'x'}}, 'result 객체'),
    ({'result': True}, 'result true'),
    (['result'], '본문 배열'),
    ('null', '본문 null'),
]


@pytest.mark.parametrize('body,label', HTTP_BODIES, ids=[x[1] for x in HTTP_BODIES])
def test_H2_odd_http_body_is_502(client, ai_http, body, label):
    """AI 서버 본문의 result 가 글자가 아니거나 모양이 틀리면 502(500이 아니다) — 질문하기·인사이트."""
    ai_http.behavior = (200, body)
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 502, kind='AI 서버 호출 실패', sample=f'질문하기 {label}')
    r = client.get(INS)
    record.check(r, 502, kind='AI 서버 호출 실패', sample=f'인사이트 {label}')


@pytest.mark.parametrize('reply,want,label', [
    ('  답변  \n', '답변', '앞뒤 공백'), ('', '', '빈 답'), ('{"summary": "JSON 모양"}', '{"summary": "JSON 모양"}', 'JSON 모양'),
    ('\ud800 깨짐', '? 깨짐', '깨진 유니코드'), ('**굵게** 답', '**굵게** 답', '마크다운'),
], ids=['앞뒤 공백', '빈 답', 'JSON 모양', '깨진 유니코드', '마크다운'])
def test_H2_chat_odd_answer_text(client, ai, reply, want, label):
    """답변 글이 이상해도 질문하기는 200 이고, 앞뒤 공백만 지운 글을 돌려준다."""
    ai.reply = reply
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample=label, answer=want)


@pytest.mark.parametrize('n,want_len,ends', [(3799, 3799, '가'), (3800, 3800, '가'), (3801, 3800, '…'), (9000, 3800, '…')])
def test_H3_chat_answer_length_limit(client, ai, n, want_len, ends):
    """질문 답변은 3,800자 이내다. 넘으면 잘라 끝에 … 를 붙인다(최대-1, 최대, 최대+1, 아주 김)."""
    ai.reply = '가' * n
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 200, sample=f'답변 {n}자')
    record.same((want_len, ends), (len(body['answer']), body['answer'][-1]), f'답변 {n}자 → 길이·끝 글자', resp=r)


def test_H3_chat_answer_length_after_trim(client, ai):
    """앞뒤 공백을 지운 뒤 3,800자면 자르지 않는다."""
    ai.reply = '   ' + '가' * 3800 + '   '
    r = client.post(CHAT, json={'messages': Q})
    body = record.check(r, 200, sample='공백 포함 3,806자')
    record.same((3800, '가'), (len(body['answer']), body['answer'][-1]), '공백을 지운 뒤 3,800자', resp=r)


@pytest.mark.parametrize('s,risks,label', [
    (3800, [], 'summary 딱 3,800자'),
    (3801, [], 'summary 3,801자'),
    (3000, ['r' * 500, 'r' * 500], 'summary + risks 4,000자'),
    (3790, ['r' * 10, 'r' * 5], 'summary + risks 3,805자'),
], ids=['3800', '3801', '4000', '3805'])
def test_H3_insight_total_length_limit(client, ai, s, risks, label):
    """인사이트 summary + risks + actions 글자 수 합은 3,800자 이내다."""
    import json
    ai.reply = json.dumps({'summary': 's' * s, 'risks': risks, 'actions': ['a' * 100]})
    r = client.get(INS)
    body = record.check(r, 200, sample=label, parsed=True)
    total = len(body['summary']) + sum(map(len, body['risks'])) + sum(map(len, body['actions']))
    record.same(True, total <= 3800 and (total == 3800 or s + sum(map(len, risks)) + 100 < 3800), f'{label}: 합계 {total}자', resp=r)


def test_H3_insight_short_output_untouched(client, ai):
    """3,800자보다 짧은 인사이트는 자르지 않는다."""
    import json
    ai.reply = json.dumps({'summary': 's' * 1000, 'risks': ['r' * 100] * 3, 'actions': ['a' * 100] * 3})
    r = client.get(INS)
    body = record.check(r, 200, sample='1,600자')
    record.same((1000, [100] * 3, [100] * 3), (len(body['summary']), list(map(len, body['risks'])), list(map(len, body['actions']))), '그대로', resp=r)


CONDS = [{}, {'segment': 'specialized'}, {'industry': '음식'}, {'region': '서귀포시'}, {'region': '제주시', 'dong': '애월읍', 'industry': '소매'},
         {'segment': 'specialized', 'industry': '보건의료', 'dong': '연동'}]


def test_H3_insight_prompt_limit(client, ai):
    """인사이트 프롬프트는 여러 조건에서 모두 3,800자 이내다."""
    for cond in CONDS:
        client.get(INS, params=cond)
    from app.common.insight import clear_insight_cache
    clear_insight_cache()   # 기본 조건은 CONDS 와 겹칠 수 있어 저장된 결과를 비우고 새로 만들게 한다(인사이트 DB 저장, 2026-12-23)
    r = client.get(INS)
    record.same([True] * (len(CONDS) + 1), [len(p) <= 3800 for p in ai.prompts], f'프롬프트 길이 {[len(p) for p in ai.prompts]}', resp=r)


def test_H3_chat_prompt_limit_long_conversation(client, ai):
    """질문하기 프롬프트는 긴 대화(500자 × 21개)에서도 3,800자 이내이고 마지막 질문은 남는다."""
    texts = [f'{i}번' + '가' * 496 for i in range(20)] + ['마지막 질문입니다' + '나' * 400]
    r = client.post(CHAT, json={'messages': messages(*texts)})
    record.check(r, 200, sample='500자 × 21개')
    p = ai.prompts[-1]
    record.same((True, True), (len(p) <= 3800, p.endswith('마지막 질문입니다' + '나' * 400)), f'프롬프트 {len(p)}자, 마지막 질문 남음', resp=r)


def test_H4_ai_called_once_when_needed(client, ai):
    """인사이트·질문하기는 요청 한 번에 AI 를 딱 한 번 부른다."""
    client.get(INS)
    r = client.post(CHAT, json={'messages': Q})
    record.same(2, len(ai.prompts), '인사이트 1번 + 질문하기 1번', resp=r)


def test_H4_ai_not_called_for_data_apis(client, ai):
    """선택지·차트 조회는 AI 를 부르지 않는다(인사이트는 /insight 를 부를 때만. 화면이 조건마다 자동으로 부름)."""
    client.get(f'{B}/options')
    r = client.get(SUM)
    record.same(0, len(ai.prompts), 'options·summary 에서 AI 호출 0번', resp=r)


BAD_INPUT = [({'region': '부산시'}, '없는 시·군'), ({'industry': '부동산'}, '다른 구분의 업종'), ({'dong': '추자면'}, '점포 없는 읍면동'),
             ({'region': '서귀포시', 'dong': '애월읍'}, '시·군과 읍면동 불일치'), ({'segment': 'x'}, '없는 구분')]


@pytest.mark.parametrize('params,label', BAD_INPUT, ids=[x[1] for x in BAD_INPUT])
def test_H4_ai_not_called_when_input_is_bad(client, ai, params, label):
    """없는 조건은 AI 를 부르기 전에 거절한다 — 인사이트·질문하기."""
    r1 = client.get(INS, params=params)
    r2 = client.post(CHAT, json={'messages': Q, **params})
    record.same((True, 0), (r1.status_code in (404, 422) and r1.status_code == r2.status_code, len(ai.prompts)), f'{label}: 거절, AI 호출 0번', resp=r2)


# ───────── 인사이트 서버 보관 (팀 결정 C4, 2026-12-22, 규칙 21) ─────────

def test_H4_insight_same_condition_is_reused(client, ai):
    """같은 조건으로 다시 부르면 서버가 보관한 결과를 주고 AI 를 다시 부르지 않는다."""
    first = client.get(INS)
    again = client.get(INS)
    record.check(again, 200, sample='같은 조건 두 번')
    record.same((1, first.json()), (len(ai.prompts), again.json()), 'AI 1번, 같은 결과', resp=again)


def test_H4_insight_refresh_is_ignored(client, ai):
    """「다시 만들기」(refresh)는 없앴다(2026-12-23 결정 D3): refresh=true 를 보내도 저장된 결과를 쓴다. 다른 조건은 따로 만든다."""
    client.get(INS)
    r = client.get(INS, params={'refresh': 'true'})
    record.check(r, 200, sample='refresh=true 무시')
    client.get(INS, params={'region': '제주시'})
    record.same(2, len(ai.prompts), '기본 + 다른 조건 = AI 2번(refresh 는 AI 를 부르지 않음)', resp=r)
