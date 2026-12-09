from app.common.prompt import build_prompt, parse_ai_result


def test_build_prompt_rules():
    prompt = build_prompt('제주 소비 데이터 분석가', '월별 소비 추이', {'증감률': 3.2}, {'기간': '2026-01~2026-03'})
    assert prompt.splitlines()[0] == '너는 제주 소비 데이터 분석가야.'
    assert '"증감률": 3.2' in prompt
    assert '반드시 JSON 한 개로만 답해' in prompt


def test_parse_plain_json():
    result = parse_ai_result('{"summary": "요약", "risks": ["r1"], "actions": ["a1", "a2"]}')
    assert result == {'summary': '요약', 'risks': ['r1'], 'actions': ['a1', 'a2'], 'parsed': True}


def test_parse_code_block_and_extra_text():
    text = '분석 결과입니다.\n```json\n{"summary": "요약", "risks": "하나", "actions": []}\n```'
    result = parse_ai_result(text)
    assert result['parsed'] is True
    assert result['risks'] == ['하나']


def test_parse_mock_response_falls_back():
    result = parse_ai_result('[MOCK] 너는 제주 소비 데이터 분석가야.')
    assert result == {'summary': '[MOCK] 너는 제주 소비 데이터 분석가야.', 'risks': [], 'actions': [], 'parsed': False}


def test_parse_empty():
    assert parse_ai_result('')['parsed'] is False
