"""팀 공용 LLM AI 서버 호출.

- 토큰(X-Team-Token)은 .env 의 AI_TEAM_TOKEN 에서만 읽는다. 프론트엔드에 절대 넣지 않는다.
- AI 서버 쪽 실패(토큰 오류, 연결 실패, 시간 초과 등)는 모두 502 로 바꾸고, 원인을 detail 에 한국어로 담는다.
"""

import logging

import httpx
from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger(__name__)

LOG_DETAIL_MAX = 500   # 로그에 남길 AI 서버 응답 최대 글자 수


def _log_reason(res) -> None:
    """AI 서버가 400·429 와 함께 준 이유는 화면에 내보내지 않고 로그에만 남긴다."""
    try:
        body = res.json()
        reason = body.get('detail', body) if isinstance(body, dict) else body
    except ValueError:
        reason = res.text
    logger.warning('AI 서버 %s 응답: %s', res.status_code, str(reason)[:LOG_DETAIL_MAX])


def clean_text(text):
    """짝이 맞지 않는 유니코드(서로게이트)를 '?' 로 바꾼다. 그대로 두면 JSON 으로 보내거나 응답을 만들 때 500 이 난다."""
    return text.encode('utf-8', 'replace').decode('utf-8') if isinstance(text, str) else text


def _bad_gateway(message):
    return HTTPException(status_code=502, detail=f'AI 서버 호출 실패: {message}')


async def generate(prompt: str) -> str:
    """프롬프트를 보내고 AI 가 돌려준 원문(result)을 그대로 돌려준다."""
    if not settings.ai_team_token:
        raise _bad_gateway('AI_TEAM_TOKEN 이 설정되지 않았습니다. 프로젝트 루트의 .env 를 확인하세요.')

    prompt = clean_text(prompt)
    url = f'{settings.ai_server_url}/ai/generate'
    headers = {'X-Team-Token': settings.ai_team_token}
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            res = await client.post(url, headers=headers, json={'prompt': prompt})
    except httpx.TimeoutException as exc:
        raise _bad_gateway(f'{settings.ai_timeout_seconds:g}초 안에 응답이 없습니다.') from exc
    except httpx.RequestError as exc:
        raise _bad_gateway(
            '서버에 연결할 수 없습니다. AI 서버가 켜져 있는지 확인하세요.'
        ) from exc

    if res.status_code == 401:
        raise _bad_gateway('토큰이 없거나 틀립니다(401). X-Team-Token 헤더와 AI_TEAM_TOKEN 값을 확인하세요.')
    if res.status_code == 422:
        raise _bad_gateway('요청 형식 오류(422). Body 가 {"prompt": "..."} 형태인지 확인하세요.')
    if res.status_code in (400, 429):
        _log_reason(res)
    if res.status_code == 400:
        raise _bad_gateway('AI 서버가 요청을 거절했습니다(400). 프롬프트가 4000자를 넘었거나 허용되지 않는 내용일 수 있습니다.')
    if res.status_code == 429:
        raise _bad_gateway('AI 서버 호출 한도를 넘었습니다(429). 팀 토큰은 팀 전체가 나눠 쓰니 잠시 후 다시 시도하세요.')
    if res.status_code >= 400:
        raise _bad_gateway(f'AI 서버가 {res.status_code} 를 돌려주었습니다.')

    try:
        result = res.json()['result']
    except (ValueError, KeyError, TypeError) as exc:
        raise _bad_gateway('응답에 result 가 없습니다.') from exc
    if not isinstance(result, str):   # null, 숫자, 배열, 객체 등은 글자가 아니므로 result 가 없는 것과 같이 502
        raise _bad_gateway('응답의 result 가 글자가 아닙니다.')
    return clean_text(result)


async def health() -> str:
    """AI 서버 /health 확인: 'ok' 또는 'error'.

    화면은 /api/health 를 3초까지만 기다리므로(화면 조회 3초 규칙) AI 서버 확인은 2초에서 끊어
    AI 서버만 꺼졌을 때도 3초 안에 'DB 정상 · AI 오류'를 돌려준다.
    """
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            res = await client.get(f'{settings.ai_server_url}/health')
        return 'ok' if res.status_code == 200 and res.json().get('status') == 'ok' else 'error'
    except Exception:
        return 'error'
