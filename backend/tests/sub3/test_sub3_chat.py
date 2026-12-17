"""sub3 「AI에게 질문하기」 프롬프트 길이 테스트 (AI 서버 한도 4,000자, 넘으면 400. sub3 는 입력·출력 모두 3,800자 상한).

실행 (저장소 루트에서): python -m pytest backend/tests/sub3 -v
AI 서버는 부르지 않는다. 길이 검증은 실제 DB 값으로 하므로 DB 가 없으면 건너뛴다.
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.common.chat import build_chat_prompt
from app.schemas.sub3 import Sub3Condition
from app.services import sub3 as service

DATA = {'총 점포 수': 1000, '업종별 점포 수(또는 세부 업종)': [{'이름': f'업종{i}', '점포 수': i} for i in range(30)]}
CONDITIONS = {'분석 구분': '일반 상권형', '시·군': '전체'}


def _conversation(count, length):
    """user/assistant 가 번갈아 나오고 마지막이 user 인 대화."""
    return [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': '가' * length} for i in range(count)]


def test_short_conversation_is_kept():
    messages = _conversation(3, 50)
    assert service.fit_chat_messages(DATA, CONDITIONS, messages) == messages


def test_drops_oldest_messages_first_and_keeps_last_question():
    messages = _conversation(21, 500)
    fitted = service.fit_chat_messages({**DATA, '여분': '나' * 1200}, CONDITIONS, messages)
    assert 1 <= len(fitted) < len(messages)
    assert fitted == messages[-len(fitted):]   # 오래된 쪽만 빠진다
    assert fitted[-1] == messages[-1]
    prompt = build_chat_prompt(service.ROLE, service.TOPIC, {**DATA, '여분': '나' * 1200}, fitted, CONDITIONS)
    assert len(prompt) <= service.PROMPT_MAX_CHARS


def test_does_not_mutate_input():
    messages = _conversation(21, 500)
    before = list(messages)
    service.fit_chat_messages({**DATA, '여분': '나' * 1200}, CONDITIONS, messages)
    assert messages == before


# 실제 DB 의 모든 구분·시군·업종 조건에서, 가장 긴 대화(21개 × 500자)를 보내도 AI 서버 한도 안이다
def test_prompts_within_ai_limit_for_all_conditions(real_db):
    options = service.get_options(real_db)
    longest_chat = _conversation(21, 500)
    longest_chat[-1]['role'] = 'user'
    checked = 0
    for segment in options.segments:
        for region in options.regions:
            for industry in [service.ALL, *segment.industries]:
                cond = Sub3Condition(segment=segment.code, region=region, industry=industry, dong=service.ALL)
                summary = service.calc_summary(real_db, cond)
                data, conditions = service._ai_summary(summary), service._conditions(summary)
                fitted = service.fit_chat_messages(data, conditions, longest_chat)
                prompt = build_chat_prompt(service.ROLE, service.TOPIC, data, fitted, conditions)
                assert len(prompt) <= service.PROMPT_MAX_CHARS, (segment.code, region, industry, len(prompt))
                assert fitted[-1] == longest_chat[-1]
                checked += 1
    assert checked > 0


# get_chat 이 실제로 덜어낸 대화를 AI 에 보낸다 (가짜 AI 가 받은 프롬프트 길이 확인)
def test_get_chat_sends_fitted_prompt(real_db, fake_ai):
    messages = [SimpleNamespace(role=m['role'], content=m['content']) for m in _conversation(21, 500)]
    request = SimpleNamespace(segment='general', region=service.ALL, industry=service.ALL, dong=service.ALL, messages=messages)
    answer = asyncio.run(service.get_chat(real_db, request))
    assert answer == '답변입니다.'
    assert len(fake_ai['prompts'][0]) <= service.PROMPT_MAX_CHARS


# ---------------------------------------------------------------- 입력·출력 3,800자 상한 (팀 공통, 2026-12-17)

def test_input_output_limits_are_3800():
    assert service.PROMPT_MAX_CHARS == 3800
    assert service.OUTPUT_MAX_CHARS == 3800


def test_fit_insight_output_keeps_short_and_cuts_long():
    short = {'summary': '요약', 'risks': ['위험'], 'actions': ['제안'], 'parsed': True}
    assert service.fit_insight_output(short) == short

    long = {'summary': '가' * 3000, 'risks': ['나' * 600, '다' * 600], 'actions': ['라' * 600], 'parsed': False}
    fitted = service.fit_insight_output(long)
    total = len(fitted['summary']) + sum(map(len, fitted['risks'])) + sum(map(len, fitted['actions']))
    assert total <= service.OUTPUT_MAX_CHARS
    assert fitted['summary'] == long['summary']          # 앞에서부터 남긴다
    assert fitted['risks'][0] == long['risks'][0]
    assert fitted['risks'][1].endswith('…')
    assert fitted['actions'] == []
    assert fitted['parsed'] is False

    raw = service.fit_insight_output({'summary': '가' * 5000, 'risks': [], 'actions': [], 'parsed': False})
    assert len(raw['summary']) == service.OUTPUT_MAX_CHARS and raw['summary'].endswith('…')


def test_chat_answer_cut_to_output_limit(real_db, fake_ai):
    fake_ai['reply'] = '답' * 5000
    messages = [SimpleNamespace(role='user', content='질문')]
    request = SimpleNamespace(segment='general', region=service.ALL, industry=service.ALL, dong=service.ALL, messages=messages)
    answer = asyncio.run(service.get_chat(real_db, request))
    assert len(answer) == service.OUTPUT_MAX_CHARS and answer.endswith('…')


# 실제 DB 의 모든 구분·시군·업종 조건에서 인사이트 프롬프트도 3,800자 안이다(AI 는 부르지 않음)
def test_insight_prompts_within_limit_for_all_conditions(real_db, fake_ai):
    options = service.get_options(real_db)
    checked = 0
    for segment in options.segments:
        for region in options.regions:
            for industry in [service.ALL, *segment.industries]:
                cond = Sub3Condition(segment=segment.code, region=region, industry=industry, dong=service.ALL)
                asyncio.run(service.get_insight(real_db, cond))
                prompt = fake_ai['prompts'][-1]
                assert len(prompt) <= service.PROMPT_MAX_CHARS, (segment.code, region, industry, len(prompt))
                checked += 1
    assert checked > 0
