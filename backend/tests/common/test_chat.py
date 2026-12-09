import pytest
from pydantic import ValidationError

from app.common.chat import MAX_CONTENT_LENGTH, MAX_HISTORY, build_chat_prompt
from app.schemas.common import ChatRequest


def _q(text):
    return {'role': 'user', 'content': text}


def test_prompt_has_role_summary_and_question():
    prompt = build_chat_prompt('제주 상권 데이터 분석가', '점포·경쟁 강도', {'총 점포 수': 59100}, [_q('어디가 많아?')], {'지역': '제주 전체'})
    assert prompt.splitlines()[0] == '너는 제주 상권 데이터 분석가야.'
    assert '"총 점포 수": 59100' in prompt
    assert '"지역": "제주 전체"' in prompt
    assert prompt.endswith('어디가 많아?')
    assert '[이전 대화]' not in prompt


def test_prompt_includes_history_in_order():
    messages = [_q('첫 질문'), {'role': 'assistant', 'content': '첫 답변'}, _q('두 번째 질문')]
    prompt = build_chat_prompt('역할', '주제', {}, messages)
    assert prompt.index('사용자: 첫 질문') < prompt.index('AI: 첫 답변') < prompt.index('[사용자 질문]\n두 번째 질문')


def test_prompt_limits_history_and_length():
    messages = [_q(f'질문{i}') for i in range(30)] + [_q('x' * (MAX_CONTENT_LENGTH + 100))]
    prompt = build_chat_prompt('역할', '주제', {}, messages)
    assert prompt.count('사용자: 질문') == MAX_HISTORY
    assert '사용자: 질문0\n' not in prompt
    assert 'x' * (MAX_CONTENT_LENGTH + 1) not in prompt


def test_prompt_requires_last_user_message():
    with pytest.raises(ValueError):
        build_chat_prompt('역할', '주제', {}, [_q('질문'), {'role': 'assistant', 'content': '답'}])
    with pytest.raises(ValueError):
        build_chat_prompt('역할', '주제', {}, [])


def test_request_schema_accepts_camel_and_checks_last_role():
    ok = ChatRequest.model_validate({'messages': [{'role': 'user', 'content': '질문'}]})
    assert ok.messages[0].content == '질문'
    with pytest.raises(ValidationError):
        ChatRequest.model_validate({'messages': [{'role': 'assistant', 'content': '답'}]})
    with pytest.raises(ValidationError):
        ChatRequest.model_validate({'messages': []})
