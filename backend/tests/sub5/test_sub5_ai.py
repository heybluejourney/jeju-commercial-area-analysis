"""sub5 AI 프롬프트·응답 길이 검증 (AI 서버 4000자 제한 대응).

AI 서버는 프롬프트가 4000자를 넘으면 400 으로 거절한다. sub5 는 3,800자를 상한으로 두고,
집계 데이터를 압축하고 질문하기 대화는 오래된 것부터 덜어낸다. 실제 DB 를 읽기만 하고 AI 호출은 가짜로 대체한다.
실행 (저장소 루트): python -m pytest backend/tests/sub5/test_sub5_ai.py -v
"""

import pytest
from app.common import ai_client
from app.services import sub5 as service

BASE = '/api/sub5'
LIMIT = service.PROMPT_MAX_CHARS


# ───────── DB 가 필요 없는 단위 검증 ─────────

def test_cut_keeps_limit():
    assert service._cut('가나다', 10) == '가나다'
    cut = service._cut('가' * 100, 10)
    assert len(cut) == 10 and cut.endswith('…')


def test_fit_chat_messages_drops_oldest_and_keeps_last_question():
    data = {'연도별': '가' * 500}
    conditions = {'기간': '2021~2024년'}
    messages = []
    for i in range(30):
        messages.append({'role': 'user', 'content': f'질문{i} ' + '나' * 400})
        messages.append({'role': 'assistant', 'content': f'답{i} ' + '다' * 400})
    messages.append({'role': 'user', 'content': '마지막 질문'})
    fitted = service.fit_chat_messages(data, conditions, messages)
    assert fitted[-1]['content'] == '마지막 질문'
    assert len(fitted) < len(messages)
    assert fitted[0]['content'] == messages[len(messages) - len(fitted)]['content']   # 앞쪽(오래된 것)부터 덜어냄


# ───────── 실제 DB 를 읽는 검증 ─────────

def test_chat_long_history_within_limit(client, prompts):
    history = []
    for i in range(10):   # 요청 한도(21개, 메시지당 500자)까지 꽉 채운 대화
        history.append({'role': 'user', 'content': f'질문{i} ' + '가' * 480})
        history.append({'role': 'assistant', 'content': f'답{i} ' + '나' * 480})
    history.append({'role': 'user', 'content': '마지막 질문입니다'})
    res = client.post(f'{BASE}/chat', json={'messages': history})
    assert res.status_code == 200
    assert len(prompts) == 1 and len(prompts[0]) <= LIMIT
    assert '마지막 질문입니다' in prompts[0]


def test_chat_answer_cut_to_limit(client, monkeypatch):
    async def long_answer(prompt):
        return '가' * 6000

    monkeypatch.setattr(ai_client, 'generate', long_answer)
    res = client.post(f'{BASE}/chat', json={'messages': [{'role': 'user', 'content': '물가 영향은?'}]})
    assert res.status_code == 200
    assert len(res.json()['answer']) <= service.OUTPUT_MAX_CHARS


# ───────── 조건별 요약: AI 를 쓰지 않는 고정 문장 ─────────

def test_insight_does_not_call_ai(client, prompts, monkeypatch):
    """조건별 요약은 AI 를 부르지 않는다. AI 호출이 있으면 실패하도록 막아 두고 조회한다."""
    async def never(prompt):
        raise AssertionError('조건별 요약이 AI 를 불렀습니다')

    monkeypatch.setattr(ai_client, 'generate', never)
    assert client.get(f'{BASE}/insight').status_code == 200
    assert prompts == []


def test_insight_summary_uses_summary_values(client):
    # 기본 조건(2021~2024) 집계값이 그대로 문장에 들어간다: 끝 연도 명목 +0.7, 물가 +2.2, 실질 -1.5
    body = client.get(f'{BASE}/insight').json()
    assert body['parsed'] is True and 'fallback' not in body
    assert '2024년에 명목 +0.7%' in body['summary'] and '실질 -1.5%' in body['summary']
    assert '2024년은 명목으로는 늘었지만 물가를 빼면 줄었습니다' in body['summary']    # 2023년은 명목도 줄어 해당 없음
    assert body['risks'] and body['actions']
    assert 'AI 서버' not in ' '.join(body['actions'])      # AI 를 다시 누르라는 안내가 남아 있지 않다


def test_insight_is_same_for_same_condition(client):
    first = client.get(f'{BASE}/insight', params={'visitorType': '도민'}).json()
    second = client.get(f'{BASE}/insight', params={'visitorType': '도민'}).json()
    assert first == second


def test_insight_changes_with_condition(client):
    assert client.get(f'{BASE}/insight').json() != client.get(f'{BASE}/insight', params={'visitorType': '도민'}).json()


def test_insight_no_price_year(client):
    body = client.get(f'{BASE}/insight', params={'fromYear': 2024, 'toYear': 2025}).json()
    assert '물가지수가 없어 실질 증감을 계산하지 못했습니다' in body['summary']
