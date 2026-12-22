"""AI 인사이트 수치 검증 (팀 공통 규칙, 2026-12-22).

AI 가 집계값을 잘못 옮기거나 없는 수치를 만들면 같은 화면의 차트·KPI 와 인사이트 숫자가 달라진다.
응답을 돌려주기 전에 인사이트 속 숫자를 프롬프트에 넣은 집계값(= 화면과 같은 calc_summary 결과)과 맞춰 보고,
맞지 않는 숫자가 든 부분은 보여 주지 않는다. AI 는 다시 부르지 않는다(팀 호출 한도 1분 10회 보호).

- 검사 단위: summary 는 문장, risks·actions 는 항목. 맞지 않으면 그 문장·항목을 뺀다.
- summary 문장이 모두 빠지면 인사이트 전체를 숨기고 502 를 낸다.
- parsed=false(원문 그대로)는 문장 경계를 믿기 어렵고 주제별 복구(sub2 salvage)가 원문을 써야 하므로,
  잘라 내지 않고 맞지 않는 숫자가 하나라도 있으면 502 를 낸다.
- 숫자 읽기: 쉼표·소수·부호, 천·만·억·조(십·백·천 접두 포함), %, %p, 배. 「1조 9,324억」처럼 이어 쓴 값은 하나로 합친다.
- 일치 판정: 기준값을 표기한 자릿수로 반올림하거나 버린 값과 같으면 통과(정수 끝자리 0 은 그 자리에서 반올림한 것으로 본다).
  비율이 1 이하 소수로 저장된 기준값은 100 을 곱한 값도 기준값으로 본다. 키 이름에 「억원」「백만원」 등이 있으면
  그 단위로 환산한 값도 기준값으로 본다.
- 부호: % / %p 숫자 바로 뒤의 증가·감소 표현(또는 +/- 부호)이 기준값 부호와 반대이면 불일치.
- 검사하지 않는 숫자: 기간(2025년, 3월, 2025.01, 202501, 1~9월, 18시, 20대), 순위(1위), 단위 없는 10 이하 정수(3개, 2곳).
"""

import logging
import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import HTTPException

logger = logging.getLogger(__name__)

MISMATCH_DETAIL = 'AI 인사이트의 수치가 집계값과 맞지 않아 표시하지 않습니다. 다시 만들어 주세요.'

_MULT = {'십': 10, '백': 100, '천': 1000}
_BIG = {'만': 10 ** 4, '억': 10 ** 8, '조': 10 ** 12}
# 키 이름의 단위 표기 → 환산 배수 (긴 것부터 검사)
_KEY_UNITS = [('천억', 10 ** 11), ('백억', 10 ** 10), ('십억', 10 ** 9), ('억', 10 ** 8), ('천만', 10 ** 7), ('백만', 10 ** 6),
              ('십만', 10 ** 5), ('만원', 10 ** 4), ('만 원', 10 ** 4), ('천원', 10 ** 3), ('천 원', 10 ** 3)]

_NUMBER = re.compile(
    r'(?P<sign>[+\-−])?'
    r'(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)'
    r'(?:\s*(?P<mult>[십백천]?[만억조]|천(?![만억조])))?'
    r'(?P<unit>\s*(?:%\s*p|%\s*포인트|퍼센트\s*포인트|%|퍼센트|배))?'
)
_PERIOD_AFTER = re.compile(r'\s*(?:년|월|일|분기|시(?!간|장|민|가|설|점|기|각|도|군)|대(?!비|형|상|규|표|략|체|부분|한|다수|응|책|신|폭|량|출|금|구|학|회))')
_RANGE_AFTER = re.compile(r'\s*[~∼\-–]\s*\d+\s*(?:년|월|일|시|대)')
_RANK_AFTER = re.compile(r'\s*(?:위|등(?!급)|번째|째)')
_UP = re.compile(r'\s*(?:로|으로|이|가|나|만큼|정도|가량|포인트|씩)?\s*(?:증가|늘|상승|올라|오른|올랐|높아|높은|성장|확대|많아)')
_DOWN = re.compile(r'\s*(?:로|으로|이|가|나|만큼|정도|가량|포인트|씩)?\s*(?:감소|줄|하락|떨어|내려|내린|낮아|낮은|축소|적어)')
_SENTENCE_END = re.compile(r'(?<=[.!?。])\s+|\n+')


class _Num:
    __slots__ = ('value', 'step', 'sign', 'percent', 'text')

    def __init__(self, value, step, sign, percent, text):
        self.value, self.step, self.sign, self.percent, self.text = value, step, sign, percent, text


def verify_insight(result: dict, summary, conditions=None) -> dict:
    """인사이트에서 집계값과 맞지 않는 숫자가 든 문장·항목을 빼고 removed_count 를 붙여 돌려준다.

    summary·conditions: 프롬프트에 넣은 집계값과 조회 조건(build_prompt 에 넘긴 것과 같은 값).
    summary 문장이 모두 빠지거나 parsed=false 원문에 맞지 않는 숫자가 있으면 HTTPException(502).
    """
    refs = collect_refs(summary) + collect_refs(conditions)

    if not result.get('parsed'):
        bad = mismatched_numbers(result.get('summary') or '', refs)
        if bad:
            logger.warning('AI 인사이트 원문(parsed=false)에 집계값과 맞지 않는 숫자 %s 가 있어 표시하지 않습니다.', bad)
            raise HTTPException(status_code=502, detail=MISMATCH_DETAIL)
        return {**result, 'removed_count': 0}

    removed = 0

    def keep(text):
        nonlocal removed
        bad = mismatched_numbers(text, refs)
        if bad:
            removed += 1
            logger.warning('AI 인사이트에서 집계값과 맞지 않는 숫자 %s 가 있는 부분을 뺐습니다: %s', bad, text)
        return not bad

    sentences = [s for s in _SENTENCE_END.split((result.get('summary') or '').strip()) if s.strip()]
    kept = [s.strip() for s in sentences if keep(s)]
    risks = [item for item in result.get('risks', []) if keep(item)]
    actions = [item for item in result.get('actions', []) if keep(item)]
    if sentences and not kept:
        raise HTTPException(status_code=502, detail=MISMATCH_DETAIL)
    return {**result, 'summary': ' '.join(kept), 'risks': risks, 'actions': actions, 'removed_count': removed}


def mismatched_numbers(text: str, refs: list[Decimal]) -> list[str]:
    """text 에서 기준값(refs)과 맞지 않는 숫자 표기 목록."""
    return [n.text for n in read_numbers(text) if not _matches(n, refs)]


def read_numbers(text: str, keep_all: bool = False) -> list[_Num]:
    """text 의 숫자를 읽는다. keep_all=False 면 검사하지 않는 숫자(기간·순위·작은 개수)를 뺀다."""
    found = []
    pending = None   # 「1조 9,324억」처럼 큰 단위로 이어 쓴 앞부분
    for m in _NUMBER.finditer(text or ''):
        start, end = m.span()
        if start > 0 and text[start - 1].isascii() and text[start - 1].isalpha():
            pending = None
            continue   # sub3, Q3 같은 이름 속 숫자
        if start > 0 and (text[start - 1].isdigit() or text[start - 1] in '.,'):
            continue
        raw = m.group('num')
        try:
            base = Decimal(raw.replace(',', ''))
        except InvalidOperation:
            continue
        mult_text = m.group('mult') or ''
        mult = _multiplier(mult_text)
        unit = re.sub(r'\s', '', m.group('unit') or '')
        percent = unit.startswith('%') or unit.startswith('퍼센트')
        decimals = len(raw.split('.')[1]) if '.' in raw else 0
        if decimals:
            step = Decimal(1).scaleb(-decimals)
        else:
            digits = raw.replace(',', '')
            zeros = len(digits) - len(digits.rstrip('0'))
            step = Decimal(10) ** min(zeros, len(digits) - 1)
        step *= mult
        value = base * mult
        sign = m.group('sign')
        sign = -1 if sign in ('-', '−') else 1 if sign == '+' else 0
        after = text[end:]

        # 큰 단위 이어 쓰기 합치기: 앞 숫자가 더 큰 단위로 끝났고 사이가 공백뿐이면 하나로 본다
        if pending is not None and mult_text and not sign and text[pending[1]:start].strip() == '' \
                and _multiplier(mult_text) < pending[2]:
            prev = pending[0]
            prev.value += value
            prev.step = step
            prev.text = text[pending[3]:end].strip()
            prev.percent = prev.percent or percent
            pending = (prev, end, _multiplier(mult_text), pending[3]) if mult_text and not unit else None
            continue

        if percent and not sign:
            if _UP.match(after):
                sign = 1
            elif _DOWN.match(after):
                sign = -1
        num = _Num(value, step, sign, percent, text[start:end].strip())
        pending = (num, end, mult, start) if mult_text and not unit else None
        if not keep_all and _skip(num, raw, mult_text, unit, after, decimals):
            continue
        found.append(num)
    return found


def collect_refs(value, scale: int | None = None) -> list[Decimal]:
    """집계값(dict·list·숫자·문자열)에 든 숫자를 모두 기준값으로 모은다."""
    refs = []
    if value is None or isinstance(value, bool):
        return refs
    if isinstance(value, dict):
        for key, item in value.items():
            refs += collect_refs(key, None) if isinstance(key, str) else []
            refs += collect_refs(item, _key_scale(str(key)) or scale)
        return refs
    if isinstance(value, (list, tuple, set)):
        for item in value:
            refs += collect_refs(item, scale)
        return refs
    if isinstance(value, (int, float, Decimal)):
        try:
            numbers = [Decimal(str(value))]
        except InvalidOperation:
            return refs
        with_mult = [False]
    else:
        parsed = read_numbers(str(value), keep_all=True)
        numbers = [n.value * (n.sign or 1) for n in parsed]
        with_mult = [n.step >= 10 ** 4 and n.value >= 10 ** 4 for n in parsed]
    for number, has_mult in zip(numbers, with_mult):
        refs.append(number)
        if abs(number) <= 1:
            refs.append(number * 100)   # 0.1234 로 저장된 비율 → 12.34%
        if scale and not has_mult:
            refs.append(number * scale)   # 키 이름의 단위(억원 등)로 환산한 값
    return refs


def _multiplier(text: str) -> int:
    if not text:
        return 1
    if text == '천':
        return 1000
    return _MULT.get(text[0], 1) * _BIG[text[-1]]


def _key_scale(key: str) -> int | None:
    for unit, scale in _KEY_UNITS:
        if unit in key:
            return scale
    return None


def _skip(num: _Num, raw: str, mult_text: str, unit: str, after: str, decimals: int) -> bool:
    if mult_text or unit:
        return False
    if _PERIOD_AFTER.match(after) or _RANGE_AFTER.match(after) or _RANK_AFTER.match(after):
        return True
    plain = raw.replace(',', '')
    if ',' not in raw:
        if not decimals and len(plain) == 4 and 1900 <= int(plain) <= 2100:
            return True   # 연도
        if not decimals and len(plain) == 6 and 1900 <= int(plain[:4]) <= 2100 and 1 <= int(plain[4:]) <= 12:
            return True   # 202501
        if decimals and 1900 <= int(plain.split('.')[0]) <= 2100 and 1 <= int(plain.split('.')[1]) <= 12 \
                and len(plain.split('.')[1]) <= 2:
            return True   # 2025.01
        if not decimals and re.match(r'\s*[-/]\s*\d{1,2}\b', after) and 1900 <= int(plain) <= 2100:
            return True   # 2025-01
    if not decimals and abs(num.value) <= 10:
        return True   # 3개, 2곳 같은 작은 개수
    return False


def _matches(num: _Num, refs: list[Decimal]) -> bool:
    shown = abs(num.value)
    for ref in refs:
        if num.sign and ref and (ref > 0) != (num.sign > 0):
            continue
        size = abs(ref)
        for mode in (ROUND_HALF_UP, ROUND_DOWN):
            if (size / num.step).quantize(Decimal(1), rounding=mode) * num.step == shown:
                return True
    return False
