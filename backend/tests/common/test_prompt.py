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


def test_parse_newline_inside_json_string():
    # JSON 문자열 안의 줄바꿈도 읽는다(strict=False, 통합 트러블슈팅 7장 3번, S4-05)
    result = parse_ai_result('{"summary": "첫 줄\n둘째 줄", "risks": ["위험"], "actions": []}')
    assert result['parsed'] is True
    assert result['summary'] == '첫 줄\n둘째 줄'


def test_parse_truncated_json_keeps_complete_parts():
    # AI 서버가 답을 끊어 JSON 이 닫히지 않으면 온전한 summary 와 닫힌 항목만 살린다(7장 2번, 공통으로 올림)
    text = '{"summary": "요약 문장입니다.", "risks": ["위험 하나", "위험 둘"], "actions": ["실행 하나", "실행 끊'
    result = parse_ai_result(text)
    assert result == {'summary': '요약 문장입니다.', 'risks': ['위험 하나', '위험 둘'],
                      'actions': ['실행 하나'], 'parsed': True}


def test_parse_truncated_summary_stays_raw():
    # summary 가 끊겼으면 살릴 것이 없으므로 원문 그대로 parsed=False
    text = '{"summary": "요약이 중간에'
    assert parse_ai_result(text) == {'summary': text, 'risks': [], 'actions': [], 'parsed': False}
