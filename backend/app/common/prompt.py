"""프롬프트 생성과 AI 응답 파싱 (팀 공통 규칙).

프롬프트 규칙
1. 첫 줄에 AI 의 역할을 지정한다.
2. 원본 행 대신 집계값(calc_summary 결과)만 넣는다.
3. 출력 형식을 JSON 한 개로 강제한다.
4. 응답이 JSON 이 아니면 원문을 summary 에 넣고 parsed=False 로 표시한다.
"""

import json
import re

from app.common.ai_client import clean_text

OUTPUT_RULE = (
    '반드시 JSON 한 개로만 답해. 설명이나 코드블록 없이 아래 형식만 출력해:\n'
    '{"summary": "핵심 요약 2~3문장", "risks": ["위험 요인", ...], "actions": ["실행 제안", ...]}'
)


def build_prompt(role: str, topic: str, summary: dict, conditions: dict | None = None, focus: list[str] | None = None) -> str:
    """주제별 프롬프트를 만든다.

    role: '제주 외식 소비 데이터 분석가' 처럼 역할만 적는다.
    topic: 분석 주제 한 줄.
    summary: calc_summary() 가 만든 집계값 dict (원본 행 금지).
    conditions: 사용자가 고른 조건 (기간, 지역 등).
    focus: AI 가 특히 봐야 할 관점 목록.
    """
    lines = [f'너는 {role}야.', '', f'[분석 주제]\n{topic}']
    if conditions:
        lines += ['', '[조회 조건]', _to_json(conditions)]
    lines += ['', '[집계 데이터]', _to_json(summary)]
    if focus:
        lines += ['', '[분석 관점]'] + [f'- {item}' for item in focus]
    lines += [
        '',
        '[작성 규칙]',
        '- 집계 데이터에 있는 숫자만 근거로 쓰고, 없는 수치를 만들지 마.',
        '- 숫자는 집계 데이터 값을 그대로 쓰고(반올림·만·억 단위 바꾸기만 허용), 두 값의 차이·비율처럼 직접 계산한 숫자는 쓰지 마.',
        '- 한국어로 쓰고, risks 와 actions 는 각각 2~4개로 써.',
        '',
        OUTPUT_RULE,
    ]
    return '\n'.join(lines)


def parse_ai_result(text: str) -> dict:
    """AI 응답 원문을 {summary, risks, actions, parsed} 로 바꾼다. 실패해도 예외를 내지 않는다."""
    data = _extract_json(text)
    if isinstance(data, dict) and isinstance(data.get('summary'), str):
        return {
            'summary': clean_text(data['summary'].strip()),
            'risks': [clean_text(item) for item in _to_str_list(data.get('risks'))],
            'actions': [clean_text(item) for item in _to_str_list(data.get('actions'))],
            'parsed': True,
        }
    return {'summary': clean_text((text or '').strip()), 'risks': [], 'actions': [], 'parsed': False}


def _to_json(value):
    # default=str: Decimal, date 같은 DB 값도 문자열로 넣는다.
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _extract_json(text):
    if not text:
        return None
    candidates = [text.strip()]
    # ```json ... ``` 코드블록으로 감싼 경우
    fenced = re.search(r'```(?:json)?\s*(.*?)```', text, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1).strip())
    # 앞뒤에 설명이 붙은 경우: 첫 '{' 부터 마지막 '}' 까지
    start, end = text.find('{'), text.rfind('}')
    if 0 <= start < end:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (ValueError, RecursionError):   # 아주 깊게 겹친 구조는 RecursionError 로 실패한다
            continue
    return None


def _to_str_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value)]
