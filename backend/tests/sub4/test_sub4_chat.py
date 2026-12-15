"""sub4 「AI에게 질문하기」(POST /api/sub4/chat) 테스트.

실행 (저장소 루트에서): python -m pytest backend/tests/sub4 -v

AI 서버는 실제로 부르지 않는다(conftest.py 의 fake_ai). 공통 create_chat_answer → build_chat_prompt
→ (가짜) generate 흐름은 그대로 탄다.
"""

import pytest
from fastapi import HTTPException

from app.common.chat import build_chat_prompt
from app.services import sub4 as service
from sub4_ai_fakes import AI_FAILURES

URL = '/api/sub4/chat'


def _ask(question, history=()):
    return [*history, {'role': 'user', 'content': question}]


# 정상 답: /summary 와 같은 조건의 줄인 숫자 + 질문으로 묻고, 받은 글자를 그대로 answer 로 준다
def test_chat_answers_with_same_numbers(client, fake_db, fake_ai):
    fake_ai['reply'] = '  오후가 40.0%로 가장 많습니다.  '
    history = [{'role': 'user', 'content': '요약해줘'}, {'role': 'assistant', 'content': '오후 소비가 많습니다.'}]
    res = client.post(URL, json={'year': '2025', 'visitorType': '도민', 'messages': _ask('언제 가장 많이 써?', history)})
    assert res.status_code == 200
    assert res.json() == {'answer': '오후가 40.0%로 가장 많습니다.'}   # 공통 함수가 앞뒤 공백을 지운다

    # 인사이트와 같은 조건으로 조회한다: 2025년 12개월, 도민 원본 유형만
    assert fake_db['sum_by_time'] == {'months': service.year_to_months('2025'), 'include': ('제주도민',)}

    prompt = fake_ai['prompts'][0]
    assert prompt.startswith('너는 제주 카드 소비 데이터 분석가야.')
    assert '"시간대별_비율(%)": "오전 20.0 / 점심 10.0 / 오후 40.0 / 저녁 20.0 / 밤 10.0"' in prompt
    assert '"기간": "2025년"' in prompt and '"방문객 유형": "도민"' in prompt
    assert '[이전 대화]\n사용자: 요약해줘\nAI: 오후 소비가 많습니다.' in prompt
    assert prompt.endswith('[사용자 질문]\n언제 가장 많이 써?')
    assert len(prompt) <= service.PROMPT_MAX_CHARS


def test_chat_default_condition_is_all(client, fake_db, fake_ai):
    res = client.post(URL, json={'messages': _ask('요약해줘')})
    assert res.status_code == 200
    assert fake_db['sum_by_time'] == {'months': None, 'include': None}
    assert '"기간": "전체 기간"' in fake_ai['prompts'][0] and '"방문객 유형": "전체"' in fake_ai['prompts'][0]


# 마지막 메시지가 사용자 질문이 아니면 422 (공통 ChatRequest 검사). AI 는 부르지 않는다
@pytest.mark.parametrize('body', [
    {'messages': [{'role': 'assistant', 'content': '안녕'}]},
    {'messages': []},
    {'messages': [{'role': 'user', 'content': '질문'}], 'year': '25'},
])
def test_chat_bad_request_is_422(client, fake_db, fake_ai, body):
    assert client.post(URL, json=body).status_code == 422
    assert fake_ai['prompts'] == []


# AI 서버 실패(연결 실패·401·400·시간 초과)는 502, detail 은 공통 ai_client 의 한국어 원인 그대로
@pytest.mark.parametrize('detail', AI_FAILURES)
def test_chat_ai_failure_is_502(client, fake_db, fake_ai, detail):
    fake_ai['error'] = HTTPException(status_code=502, detail=detail)
    res = client.post(URL, json={'messages': _ask('요약해줘')})
    assert res.status_code == 502
    assert res.json()['detail'] == detail


# 없는 연도·없는 방문객 유형은 404, AI 는 부르지 않는다
def test_chat_no_data_year_is_404(client, empty_db, fake_ai):
    res = client.post(URL, json={'year': '2030', 'messages': _ask('요약해줘')})
    assert res.status_code == 404
    assert '2030' in res.json()['detail']
    assert fake_ai['prompts'] == []


def test_chat_unknown_visitor_type_is_404(client, fake_db, fake_ai):
    res = client.post(URL, json={'visitorType': '법인', 'messages': _ask('요약해줘')})
    assert res.status_code == 404
    assert fake_ai['prompts'] == []


# 대화가 길어 4000자를 넘으면 오래된 대화부터 덜어내고, 마지막 질문은 남긴다
def test_fit_chat_messages_trims_old_history_only():
    data, conditions = {'합계_백만원': 1000}, {'기간': '전체 기간', '방문객 유형': '전체'}
    short = _ask('질문')
    assert service.fit_chat_messages(data, conditions, short) == short

    long_chat = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'{i % 10}' * 500} for i in range(20)]
    long_chat = _ask('마지막 질문', long_chat)
    fitted = service.fit_chat_messages(data, conditions, long_chat)
    assert fitted[-1] == long_chat[-1]
    assert fitted == long_chat[-len(fitted):]   # 앞(오래된 쪽)에서만 덜어낸다
    assert len(fitted) < len(long_chat)
    assert len(build_chat_prompt(service.ROLE, service.TOPIC, data, fitted, conditions)) <= service.PROMPT_MAX_CHARS


def test_chat_long_history_is_trimmed_before_ai(client, fake_db, fake_ai):
    history = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': '가' * 500} for i in range(20)]
    res = client.post(URL, json={'messages': _ask('마지막 질문', history)})
    assert res.status_code == 200
    prompt = fake_ai['prompts'][0]
    assert len(prompt) <= service.PROMPT_MAX_CHARS
    assert prompt.endswith('[사용자 질문]\n마지막 질문')
