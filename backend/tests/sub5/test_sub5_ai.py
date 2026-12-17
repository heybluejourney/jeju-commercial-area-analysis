"""sub5 AI 프롬프트·응답 길이 검증 (AI 서버 4000자 제한 대응).

AI 서버는 프롬프트가 4000자를 넘으면 400 으로 거절한다. sub5 는 3,800자를 상한으로 두고,
집계 데이터를 압축하고 질문하기 대화는 오래된 것부터 덜어낸다. 실제 DB 를 읽기만 하고 AI 호출은 가짜로 대체한다.
실행 (저장소 루트): python -m pytest backend/tests/sub5/test_sub5_ai.py -v
"""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.common import ai_client
from app.core.config import settings
from app.main import app
from app.services import sub5 as service

BASE = '/api/sub5'
LIMIT = service.PROMPT_MAX_CHARS
JSON_ANSWER = '{"summary": "요약", "risks": ["위험"], "actions": ["제안"]}'


# ───────── DB 가 필요 없는 단위 검증 ─────────

def test_cut_keeps_limit():
    assert service._cut('가나다', 10) == '가나다'
    cut = service._cut('가' * 100, 10)
    assert len(cut) == 10 and cut.endswith('…')


def test_fit_insight_output_within_limit():
    result = {
        'summary': '가' * 3000,
        'risks': ['나' * 500 for _ in range(4)],
        'actions': ['다' * 500 for _ in range(4)],
        'parsed': True,
    }
    fitted = service.fit_insight_output(result, limit=1000)
    total = len(fitted['summary']) + sum(len(x) for x in fitted['risks'] + fitted['actions'])
    assert total <= 1000


def test_fit_insight_output_short_is_unchanged():
    result = {'summary': '짧은 요약', 'risks': ['위험'], 'actions': ['제안'], 'parsed': True}
    assert service.fit_insight_output(dict(result)) == result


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

@pytest.fixture(scope='module')
def client():
    if not settings.database_url:
        pytest.skip('DATABASE_URL 이 없어 DB 테스트를 건너뜁니다.')
    url = settings.database_url.replace('postgresql://', 'postgresql+psycopg://', 1)
    eng = create_engine(url, pool_pre_ping=True)
    try:
        with eng.connect():
            pass
    except OperationalError:
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')
    finally:
        eng.dispose()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def prompts(monkeypatch):
    sent = []

    async def fake_generate(prompt):
        sent.append(prompt)
        return JSON_ANSWER

    monkeypatch.setattr(ai_client, 'generate', fake_generate)
    return sent


@pytest.mark.parametrize('region', ['전체', '제주시', '서귀포시'])
@pytest.mark.parametrize('visitor', ['전체', '도민', '내국인 관광객', '외국인 관광객'])
@pytest.mark.parametrize('years', [(2021, 2024), (2020, 2025)])
def test_insight_prompt_within_limit(client, prompts, region, visitor, years):
    res = client.get(f'{BASE}/insight', params={
        'region': region, 'visitorType': visitor, 'fromYear': years[0], 'toYear': years[1]})
    assert res.status_code == 200
    assert len(prompts) == 1 and len(prompts[0]) <= LIMIT


def test_insight_prompt_is_compact_text(client, prompts):
    client.get(f'{BASE}/insight')
    prompt = prompts[0]
    assert '명목' in prompt and '실질' in prompt and '1000자' in prompt   # 압축 문장 + 분량 지시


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


# ───────── AI 서버를 쓸 수 없을 때: 규칙 기반 요약 ─────────

def test_insight_fallback_when_ai_fails(client, monkeypatch):
    async def broken(prompt):
        raise HTTPException(status_code=502, detail='AI 서버 호출 실패: 테스트')

    monkeypatch.setattr(ai_client, 'generate', broken)
    res = client.get(f'{BASE}/insight')
    assert res.status_code == 200
    body = res.json()
    assert body['fallback'] is True and body['parsed'] is True
    # 기본 조건(2021~2024) 집계값이 그대로 문장에 들어간다: 끝 연도 명목 +0.7, 물가 +2.2, 실질 -1.5
    assert '2024년에 명목 +0.7%' in body['summary'] and '실질 -1.5%' in body['summary']
    assert '2024년은 명목으로는 늘었지만 물가를 빼면 줄었습니다' in body['summary']    # 2023년은 명목도 줄어 해당 없음
    assert body['risks'] and body['actions']


def test_insight_normal_is_not_fallback(client, prompts):
    assert client.get(f'{BASE}/insight').json()['fallback'] is False


def test_insight_non_502_error_is_not_swallowed(client, monkeypatch):
    async def forbidden(prompt):
        raise HTTPException(status_code=401, detail='토큰 오류')

    monkeypatch.setattr(ai_client, 'generate', forbidden)
    assert client.get(f'{BASE}/insight').status_code == 401
    assert client.get(f'{BASE}/insight', params={'visitorType': '없는유형'}).status_code == 404   # 없는 조건은 AI 호출 전에 404


def test_rule_insight_no_price_year(client, monkeypatch):
    async def broken(prompt):
        raise HTTPException(status_code=502, detail='실패')

    monkeypatch.setattr(ai_client, 'generate', broken)
    body = client.get(f'{BASE}/insight', params={'fromYear': 2024, 'toYear': 2025}).json()
    assert body['fallback'] is True and '물가지수가 없어 실질 증감을 계산하지 못했습니다' in body['summary']


# ---------------------------------------------------------------- 끊긴 JSON 응답 살리기

def test_salvage_truncated_insight_keeps_complete_parts():
    from app.services.sub5 import salvage_truncated_insight
    raw = ('{"summary": "2022년 실질은 +5.4%입니다.", "risks": ["명목만 늘었습니다.", "소매업은 [주의] 정체."], '
           '"actions": ["막대그래프로 보세요.", "도민 생활권과 소매업은 실질 감소 원인을 이후 연도 자료와 함께 점')
    result = salvage_truncated_insight({'summary': raw, 'risks': [], 'actions': [], 'parsed': False})
    assert result['parsed'] is True
    assert result['summary'] == '2022년 실질은 +5.4%입니다.'
    assert result['risks'] == ['명목만 늘었습니다.', '소매업은 [주의] 정체.']
    assert result['actions'] == ['막대그래프로 보세요.']   # 끊긴 마지막 항목은 버린다


def test_salvage_truncated_insight_leaves_unusable_text():
    from app.services.sub5 import salvage_truncated_insight
    for raw in ('{"summary": "요약이 중간에 끊', '그냥 문장입니다.'):
        original = {'summary': raw, 'risks': [], 'actions': [], 'parsed': False}
        assert salvage_truncated_insight(original) == original
    done = {'summary': 'a', 'risks': ['b'], 'actions': [], 'parsed': True}
    assert salvage_truncated_insight(done) is done


def test_get_insight_salvages_truncated_ai_answer(client, monkeypatch):
    raw = '{"summary": "요약입니다.", "risks": ["위험 하나."], "actions": ["조치 하나.", "끊긴 조'

    async def fake_create_insight(*args, **kwargs):
        return {'summary': raw, 'risks': [], 'actions': [], 'parsed': False}

    monkeypatch.setattr(service, 'create_insight', fake_create_insight)
    body = client.get(f'{BASE}/insight').json()
    assert body['parsed'] is True and body['fallback'] is False
    assert body['summary'] == '요약입니다.' and body['actions'] == ['조치 하나.']
