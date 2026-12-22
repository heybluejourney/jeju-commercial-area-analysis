"""A(기본 동작), B(입력값) 항목. 명세: docs/SPEC_sub3.md"""

import pytest
from qa_kit import record

from exp import (B, FOOD_DETAIL_TOP8, GENERAL_DONG_TOP10, GENERAL_TOTAL, GENERAL_VIEWS, SPECIALIZED_TOTAL, SPECIALIZED_VIEWS,
                 expected, got, messages)

SUM, INS, CHAT = f'{B}/summary', f'{B}/insight', f'{B}/chat'
Q = [{'role': 'user', 'content': '점포가 가장 많은 동네는 어디야?'}]


# ───────── A. 기본 동작 ─────────

def test_A1_options(client):
    """선택지: 기준월, 구분별 업종 묶음(점포 많은 순), 시·군, 점포가 있는 읍면동(소속 시·군)."""
    r = client.get(f'{B}/options')
    body = record.check(r, 200, sample='options', yearMonth='202609', regions=['전체', '제주시', '서귀포시'], segments=[
        {'code': 'general', 'name': '일반 상권형', 'industries': ['음식', '소매', '숙박']},
        {'code': 'specialized', 'name': '전문·사무서비스형', 'industries': ['부동산', '보건의료']},
    ])
    record.same(sorted([('제주시', d) for d in ['구좌읍', '노형동', '삼도1동', '애월읍', '연동', '용담1동', '이도1동', '일도1동', '조천읍', '한림읍']]
                       + [('서귀포시', '남원읍'), ('서귀포시', '성산읍')]),
                sorted((d['sigungu'], d['name']) for d in body['dongs']), '점포가 있는 읍면동 12개(추자면은 점포가 없어 빠짐)')


def test_A1_summary_default(client):
    """기본 조건(일반 상권형·전체)의 모든 칸이 명세 공식으로 계산한 값과 같다."""
    r = client.get(SUM)
    body = record.check(r, 200, sample='기본 조건', yearMonth='202609', segment='general', segmentName='일반 상권형', region='전체', industry='전체', dong='전체',
                        minStores={'applied': 100, 'allIndustries': 100, 'selectedIndustry': 30},
                        kpi={'totalCount': GENERAL_TOTAL, 'topItem': {'name': '음식', 'value': 668}, 'topDong': {'name': '노형동', 'value': 400},
                             'dongRank': None, 'dongRankTotal': None})
    record.same(expected(), got(body), '차트·히트맵·쏠림 지수 전부', resp=r)


def test_A1_summary_hand_totals(client):
    """손으로 더한 합계와 같다: 업종 묶음 3개, 읍면동 상위 10개."""
    body = client.get(SUM).json()
    record.same((GENERAL_VIEWS, GENERAL_DONG_TOP10), ([(i['name'], i['value']) for i in body['industryChart']], [(i['name'], i['value']) for i in body['dongChart']]), '업종·읍면동 막대')


def test_A1_summary_specialized(client):
    """전문·사무서비스형: 그 구분의 점포만으로 계산한다."""
    r = client.get(SUM, params={'segment': 'specialized'})
    body = record.check(r, 200, sample='전문·사무서비스형', segment='specialized', segmentName='전문·사무서비스형',
                        minStores={'applied': 30, 'allIndustries': 30, 'selectedIndustry': 10})
    record.same((SPECIALIZED_TOTAL, SPECIALIZED_VIEWS), (body['kpi']['totalCount'], [(i['name'], i['value']) for i in body['industryChart']]), '구분 합계와 업종 묶음', resp=r)
    record.same(expected('specialized'), got(body), '전문·사무서비스형 전부', resp=r)


def test_A1_summary_industry_detail(client):
    """업종(음식)을 고르면 세부 업종 상위 8개, 업종 선택 기준(30)을 쓴다."""
    r = client.get(SUM, params={'industry': '음식'})
    body = record.check(r, 200, sample='업종 음식', industry='음식', minStores={'applied': 30, 'allIndustries': 100, 'selectedIndustry': 30})
    record.same(FOOD_DETAIL_TOP8, [(i['name'], i['value']) for i in body['industryChart']], '세부 업종 8개(패스트푸드 5는 9위라 빠짐)', resp=r)
    record.same(expected(industry='음식'), got(body), '업종 음식 전부', resp=r)


def test_A1_summary_dong(client):
    """읍면동(애월읍)을 고르면 그 읍면동만 합하고 제주 내 순위를 준다."""
    r = client.get(SUM, params={'region': '제주시', 'dong': '애월읍'})
    body = record.check(r, 200, sample='제주시 애월읍', region='제주시', dong='애월읍')
    record.same(expected(region='제주시', dong='애월읍'), got(body), '애월읍 전부', resp=r)
    record.same((400, 2, 12), (body['kpi']['totalCount'], body['kpi']['dongRank'], body['kpi']['dongRankTotal']), '400개, 12개 중 2위(노형동과 동점, 이름순)', resp=r)


def test_A1_insight(client, ai):
    """인사이트: AI 답을 해석해 summary·risks·actions·parsed 를 돌려준다."""
    r = client.get(INS)
    record.check(r, 200, sample='정상 응답', summary='요약', risks=['위험'], actions=['제안'], parsed=True)


def test_A1_chat(client, ai):
    """질문하기: AI 답을 answer 로 돌려준다."""
    ai.reply = '노형동이 가장 많습니다.'
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='질문 1개', answer='노형동이 가장 많습니다.')


def test_A3_error_shapes(client):
    """모든 오류는 {detail: ...} 모양이다: 404, 422, 405, 깨진 JSON, 없는 주소."""
    r = client.get(SUM, params={'region': '부산시'})
    record.check(r, 404, kind='없는 조건', sample='없는 시·군', detail='없는 시·군입니다: 부산시')
    r = client.get(SUM, params={'segment': 'x'})
    body = record.check(r, 422, kind='잘못된 입력', sample='없는 구분 코드')
    record.same(['query', 'segment'], body['detail'][0]['loc'], '422는 어느 칸이 틀렸는지 알려 준다', resp=r)
    r = client.post(SUM)
    record.check(r, 405, kind='허용하지 않는 방식', sample='summary에 POST', detail='Method Not Allowed')
    r = client.post(CHAT, content='{bad json', headers={'Content-Type': 'application/json'})
    body = record.check(r, 422, kind='잘못된 입력', sample='깨진 JSON')
    record.same('json_invalid', body['detail'][0]['type'], '깨진 JSON이라고 알려 준다', resp=r)
    r = client.get(f'{B}/nope')
    record.check(r, 404, kind='없는 주소', sample='없는 API 주소', detail='Not Found')


def test_A3_get_on_post_only_api(client, ai):
    """POST만 받는 질문하기 주소에 GET을 보내면 405다(없는 주소 404와 구별된다)."""
    r = client.get(CHAT)
    # 같은 주소가 POST로는 있다는 것을 보인다. 마지막 요청이 POST라 보드에서 질문하기 API에 묶인다.
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='정상 질문은 된다')
    record.check(r, 405, kind='허용하지 않는 방식', sample='chat에 GET', detail='Method Not Allowed')


def test_A3_options_post_not_allowed(client):
    """GET만 받는 선택지 주소에 POST를 보내면 405다."""
    r = client.post(f'{B}/options')
    record.check(r, 405, kind='허용하지 않는 방식', sample='options에 POST', detail='Method Not Allowed')


def test_A4_api_docs_have_all_apis(client):
    """API 문서(/openapi.json)에 sub3 API 4개가 모두 있고 방식이 맞다."""
    r = client.get('/openapi.json')
    paths = record.check(r, 200, sample='API 문서')['paths']
    found = sorted((p, m.upper()) for p, ms in paths.items() if p.startswith(B) for m in ms)
    record.same([(f'{B}/chat', 'POST'), (f'{B}/insight', 'GET'), (f'{B}/options', 'GET'), (f'{B}/summary', 'GET')], found, 'sub3 API 4개', resp=r)


def test_A4_api_docs_korean_summary(client):
    """API 문서의 설명(summary)이 한국어다."""
    r = client.get('/openapi.json')
    paths = r.json()['paths']
    summaries = [ms[m]['summary'] for p, ms in paths.items() if p.startswith(B) for m in ms]
    record.same(True, all(any('가' <= ch <= '힣' for ch in s) for s in summaries), '4개 모두 한국어 설명', resp=r)


# ───────── B. 입력값 ─────────

@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (500, 200), (501, 422)])
def test_B1_question_length(client, ai, n, status):
    """질문 한 개는 1~500자다(최소-1, 최소, 최대, 최대+1)."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '가' * n}]})
    record.check(r, status, kind='잘못된 입력', sample=f'질문 {n}자')


@pytest.mark.parametrize('text,status', [(' ' + '가' * 499, 200), (' ' + '가' * 499 + ' ', 422)])
def test_B1_question_length_counts_spaces(client, ai, text, status):
    """질문 길이는 앞뒤 공백을 포함한 원래 글자 수로 센다(해석)."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.check(r, status, kind='잘못된 입력', sample=f'공백 포함 {len(text)}자')


@pytest.mark.parametrize('assistant_len,status', [(500, 200), (501, 422)])
def test_B1_assistant_message_length(client, ai, assistant_len, status):
    """이전 AI 답변도 한 메시지라 500자까지만 받는다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': '질문'}, {'role': 'assistant', 'content': '나' * assistant_len}, {'role': 'user', 'content': '다음'}]})
    record.check(r, status, kind='잘못된 입력', sample=f'AI 답변 {assistant_len}자')


SPACED = [('region', ' 제주시'), ('region', '제주시 '), ('industry', '음식 '), ('industry', '음 식'), ('dong', ' 연동'), ('dong', '애월  읍')]


@pytest.mark.parametrize('field,value', SPACED, ids=[f'{f}={v!r}' for f, v in SPACED])
def test_B2_condition_spaces_summary(client, field, value):
    """조건 이름에 공백이 붙거나 안쪽 공백이 다르면 없는 이름(404)이다 — summary."""
    r = client.get(SUM, params={field: value})
    record.check(r, 404, kind='없는 조건', sample=f'{field} {value!r}')


@pytest.mark.parametrize('field,value', SPACED, ids=[f'{f}={v!r}' for f, v in SPACED])
def test_B2_condition_spaces_insight(client, ai, field, value):
    """같은 규칙 — insight. AI 를 부르지 않는다."""
    r = client.get(INS, params={field: value})
    record.check(r, 404, kind='없는 조건', sample=f'{field} {value!r}')
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


@pytest.mark.parametrize('field,value', SPACED, ids=[f'{f}={v!r}' for f, v in SPACED])
def test_B2_condition_spaces_chat(client, ai, field, value):
    """같은 규칙 — chat 본문. AI 를 부르지 않는다."""
    r = client.post(CHAT, json={'messages': Q, field: value})
    record.check(r, 404, kind='없는 조건', sample=f'{field} {value!r}')
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


@pytest.mark.parametrize('text,sent', [('  노형동은?  ', '노형동은?'), ('노형동   애월읍  비교', '노형동   애월읍  비교')])
def test_B2_question_spaces(client, ai, text, sent):
    """질문의 앞뒤 공백은 지우고 안쪽 공백은 그대로 AI 에 보낸다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': text}]})
    record.check(r, 200, sample=f'질문 {text!r}')
    record.same(True, ai.prompts[-1].endswith(f'[사용자 질문]\n{sent}'), 'AI에 보낸 질문', resp=r)


SEGMENT_BAD = ['', ' ', 'GENERAL', 'General', 'general ', ' specialized', '일반 상권형', 'gen', 'generalx', 'ｇｅｎｅｒａｌ', 'specialized\n', '1']


@pytest.mark.parametrize('value', SEGMENT_BAD, ids=[repr(v) for v in SEGMENT_BAD])
def test_B4_segment_code_summary(client, value):
    """구분 코드는 general·specialized 두 가지뿐이다. 빈 값·대소문자·공백·전각·한글 이름은 422 — summary."""
    r = client.get(SUM, params={'segment': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'segment {value!r}')


@pytest.mark.parametrize('value', ['', 'GENERAL', '전문·사무서비스형'], ids=['빈 값', '대문자', '한글 이름'])
def test_B4_segment_code_insight(client, ai, value):
    """같은 규칙 — insight."""
    r = client.get(INS, params={'segment': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'segment {value!r}')


@pytest.mark.parametrize('value', ['', 'GENERAL', '전문·사무서비스형', None, 1], ids=['빈 값', '대문자', '한글 이름', 'null', '숫자'])
def test_B4_segment_code_chat(client, ai, value):
    """같은 규칙 — chat 본문(null·숫자 포함)."""
    r = client.post(CHAT, json={'messages': Q, 'segment': value})
    record.check(r, 422, kind='잘못된 입력', sample=f'segment {value!r}')


@pytest.mark.parametrize('value', ['general', 'specialized'])
def test_B4_segment_code_accepted(client, value):
    """올바른 두 코드는 받는다."""
    r = client.get(SUM, params={'segment': value})
    record.check(r, 200, sample=f'segment {value}', segment=value)


BODY_BAD = [
    ({}, 'messages 빠짐'),
    ({'messages': None}, 'messages null'),
    ({'messages': '질문'}, 'messages 글자'),
    ({'messages': {'role': 'user', 'content': '질문'}}, 'messages 객체'),
    ({'messages': [{'content': '질문'}]}, 'role 빠짐'),
    ({'messages': [{'role': 'user'}]}, 'content 빠짐'),
    ({'messages': [{'role': None, 'content': '질문'}]}, 'role null'),
    ({'messages': [{'role': 'user', 'content': None}]}, 'content null'),
    ({'messages': [{'role': 'user', 'content': 123}]}, 'content 숫자'),
    ({'messages': [{'role': 'system', 'content': '질문'}]}, 'role system'),
    ({'messages': Q, 'region': None}, 'region null'),
    ({'messages': Q, 'region': 1}, 'region 숫자'),
    ({'messages': Q, 'industry': ['음식']}, 'industry 배열'),
    ({'messages': Q, 'dong': True}, 'dong true'),
]


@pytest.mark.parametrize('body,label', BODY_BAD, ids=[x[1] for x in BODY_BAD])
def test_B5_chat_body_missing_or_wrong_type(client, ai, body, label):
    """질문하기 본문: 필수 칸 빠짐, null, 다른 타입은 422 이고 AI 를 부르지 않는다."""
    r = client.post(CHAT, json=body)
    record.check(r, 422, kind='잘못된 입력', sample=label)
    record.same(0, len(ai.prompts), 'AI 호출 0번', resp=r)


@pytest.mark.parametrize('content,label', [('[]', '배열 본문'), ('', '빈 본문'), ('null', 'null 본문'), ('"질문"', '글자 본문')])
def test_B5_chat_body_not_object(client, ai, content, label):
    """본문이 객체가 아니면 422."""
    r = client.post(CHAT, content=content, headers={'Content-Type': 'application/json'})
    record.check(r, 422, kind='잘못된 입력', sample=label)


def test_B5_chat_conditions_default(client, ai):
    """조건 칸을 모두 빼면 기본값(일반 상권형·전체)으로 답한다."""
    r = client.post(CHAT, json={'messages': Q})
    record.check(r, 200, sample='조건 칸 없음')
    record.same(True, '"분석 구분": "일반 상권형"' in ai.prompts[-1] and '"읍면동": "전체"' in ai.prompts[-1], '기본 조건으로 AI에 보냄', resp=r)


@pytest.mark.parametrize('n,status', [(0, 422), (1, 200), (21, 200), (22, 422)])
def test_B6_message_count(client, ai, n, status):
    """messages 는 1~21개다(0, 1, 최대, 최대+1)."""
    texts = [f'말{i}' for i in range(n)]
    r = client.post(CHAT, json={'messages': messages(*texts)})
    record.check(r, status, kind='잘못된 입력', sample=f'메시지 {n}개')


WEIRD = ['😀🏪', "O'Neil\"", '<script>alert(1)</script>', '1' * 30, '%', '\\', '\u0000']


@pytest.mark.parametrize('value', WEIRD, ids=['그림 글자', '따옴표', '태그', '30자리 숫자', '퍼센트', '역슬래시', '널 문자'])
def test_B7_condition_weird_text(client, value):
    """조건 칸에 특이한 글자를 넣어도 500 이 아니라 404 다."""
    r = client.get(SUM, params={'dong': value})
    record.check(r, 404, kind='없는 조건', sample=f'읍면동 {value[:12]!r}')


def test_B7_condition_broken_utf8_query(client):
    """쿼리에 깨진 UTF-8 바이트가 와도 500 이 아니다."""
    r = client.get(f'{SUM}?dong=%ED%A0%80')
    record.check(r, 404, kind='없는 조건', sample='읍면동 깨진 UTF-8')


@pytest.mark.parametrize('value', WEIRD, ids=['그림 글자', '따옴표', '태그', '30자리 숫자', '퍼센트', '역슬래시', '널 문자'])
def test_B7_question_weird_text(client, ai, value):
    """질문에 특이한 글자를 넣어도 200 이다."""
    r = client.post(CHAT, json={'messages': [{'role': 'user', 'content': value}]})
    record.check(r, 200, sample=f'질문 {value[:12]!r}')


def test_B7_question_broken_unicode(client, ai_http):
    """질문에 짝이 맞지 않는 유니코드가 있어도 500 이 아니다(명세 규칙 30은 500이 아닌 것만 약속한다)."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "노형동 \\ud800 점포"}]}', headers={'Content-Type': 'application/json'})
    record.same(True, r.status_code < 500, f'질문 깨진 유니코드: 응답 코드 {r.status_code}')


@pytest.mark.parametrize('field', ['region', 'industry', 'dong'])
def test_B7_condition_broken_unicode_in_body(client, ai, field):
    """chat 본문의 조건 칸에 짝이 맞지 않는 유니코드가 있어도 500 이 아니다(없는 조건 404)."""
    r = client.post(CHAT, content='{"messages": [{"role": "user", "content": "q"}], "%s": "\\ud800"}' % field, headers={'Content-Type': 'application/json'})
    record.check(r, 404, kind='없는 조건', sample=f'{field} 깨진 유니코드')


def test_B7_insight_huge_number_condition(client, ai):
    """인사이트 조건에 30자리 숫자를 넣어도 404 이고 AI 를 부르지 않는다."""
    r = client.get(INS, params={'industry': '9' * 30})
    record.check(r, 404, kind='없는 조건', sample='업종 30자리 숫자')
