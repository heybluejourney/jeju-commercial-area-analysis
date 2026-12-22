"""주제가 함께 쓰는 오류 응답 (입력 검증 공통 처리, 설계: 00_공통설계서.md 4.6).

서비스에서 `raise not_found('없는 읍면동입니다: …')` 처럼 쓴다. 응답 코드와 문구 규칙을 한 곳에서 맞춘다.
"""

from fastapi import HTTPException

from app.common.ai_client import clean_text


def not_found(message: str) -> HTTPException:
    """없는 조건(지역·업종·기간 등) 404. 안내에 사용자가 보낸 값이 들어가므로 짝이 맞지 않는 유니코드는 '?' 로 바꾼다."""
    return HTTPException(status_code=404, detail=clean_text(message))


def no_data(topic: str) -> HTTPException:
    """주제 테이블에 적재된 데이터가 없을 때의 404. 원인(적재 먼저)을 알려 준다."""
    return HTTPException(status_code=404, detail=f'{topic} 데이터가 없습니다. backend/collectors/{topic}/load.py 로 먼저 적재하세요.')
