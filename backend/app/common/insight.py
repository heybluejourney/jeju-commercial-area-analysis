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

from app.common import ai_client
from app.common.prompt import build_prompt, parse_ai_result


async def create_insight(role: str, topic: str, summary: dict, conditions: dict | None = None, focus: list[str] | None = None) -> dict:
    prompt = build_prompt(role, topic, summary, conditions, focus)
    raw = await ai_client.generate(prompt)
    return parse_ai_result(raw)
