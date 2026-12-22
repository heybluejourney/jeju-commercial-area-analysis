"""주제별 서비스에서 한 줄로 인사이트를 만드는 도우미.

사용 예 (app/services/sub1.py):
    from app.common.insight import create_insight

    async def get_insight(conn, ym_from, ym_to):
        summary = calc_summary(conn, ym_from, ym_to)
        return await create_insight(
            role='제주 관광 소비 데이터 분석가',
            topic='지역별 방문객 유형별 소비 동향',
            summary=summary,
            conditions={'기간': f'{ym_from}~{ym_to}'},
        )
"""

import asyncio
import time
from collections import OrderedDict

from app.common import ai_client
from app.common.prompt import build_prompt, parse_ai_result
from app.common.verify import verify_insight


async def create_insight(role: str, topic: str, summary: dict, conditions: dict | None = None, focus: list[str] | None = None) -> dict:
    prompt = build_prompt(role, topic, summary, conditions, focus)
    raw = await ai_client.generate(prompt)
    # 숫자가 집계값과 다른 문장·항목은 빼고 돌려준다(common/verify.py). summary 가 모두 빠지면 502
    return verify_insight(parse_ai_result(raw), summary, conditions)


# ---------------------------------------------------------------- 인사이트 자동 표시용 보관(캐시)
# 2026-12-22 강사 피드백: 버튼을 누르지 않아도 인사이트가 바로 보이게 한다(sub1·sub2 적용).
# 화면을 열거나 조건을 바꿀 때마다 AI 를 부르면 팀 호출 한도(1분 10회)를 넘기 쉬워,
# 같은 프롬프트(= 같은 조건·같은 집계값)의 결과를 서버 메모리에 잠시 보관해 다시 쓴다.
# - 키는 프롬프트 글자 그대로다. 데이터를 다시 적재해 값이 바뀌면 프롬프트가 달라져 새로 만든다.
# - JSON 으로 해석된 결과(parsed=true)만 보관한다. 실패(502)나 해석 실패는 보관하지 않아 다음에 다시 시도한다.
# - 같은 프롬프트 요청이 동시에 오면 한 번만 AI 를 부르고 나머지는 그 결과를 기다린다.
# - 서버를 다시 켜면 비워진다(DB 에 저장하지 않는다).
# - 수치 검증(verify_insight)을 마친 결과를 보관한다. 검증에서 전체를 숨긴 경우(502)는 보관하지 않는다.
CACHE_TTL_SECONDS = 30 * 60
CACHE_MAX_ITEMS = 200
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_locks: dict[str, asyncio.Lock] = {}


def clear_insight_cache() -> None:
    """보관한 인사이트를 모두 지운다(테스트용)."""
    _cache.clear()
    _locks.clear()


def _cached(prompt: str) -> dict | None:
    item = _cache.get(prompt)
    if item is None:
        return None
    saved_at, result = item
    if time.monotonic() - saved_at > CACHE_TTL_SECONDS:
        _cache.pop(prompt, None)
        return None
    _cache.move_to_end(prompt)
    return dict(result)


async def create_insight_cached(role: str, topic: str, summary: dict, conditions: dict | None = None,
                                focus: list[str] | None = None, refresh: bool = False) -> dict:
    """create_insight 와 같지만, 같은 프롬프트의 결과가 보관돼 있으면 AI 를 부르지 않고 돌려준다.

    refresh=True 면 보관한 결과를 쓰지 않고 새로 만든다(화면의 「다시 만들기」).
    """
    prompt = build_prompt(role, topic, summary, conditions, focus)
    if not refresh and (hit := _cached(prompt)) is not None:
        return hit
    lock = _locks.setdefault(prompt, asyncio.Lock())
    async with lock:
        if not refresh and (hit := _cached(prompt)) is not None:   # 기다리는 동안 앞 요청이 만들어 두었으면 그것을 쓴다
            return hit
        try:
            result = verify_insight(parse_ai_result(await ai_client.generate(prompt)), summary, conditions)
        finally:
            _locks.pop(prompt, None)
    if result.get('parsed'):
        _cache[prompt] = (time.monotonic(), dict(result))
        _cache.move_to_end(prompt)
        while len(_cache) > CACHE_MAX_ITEMS:
            _cache.popitem(last=False)
    return result
