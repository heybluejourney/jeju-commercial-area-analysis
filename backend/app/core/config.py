"""프로젝트 루트의 .env 를 읽어 설정값을 한곳에 모은다.

다른 모듈은 os.getenv 를 직접 쓰지 말고 `from app.core.config import settings` 로 가져다 쓴다.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

# 환경변수 파일은 프로젝트 루트에 하나만 둔다. 실행 위치와 상관없이 읽고, 이미 있는 환경변수는 덮어쓰지 않는다.
ENV_PATH = ROOT_DIR / '.env'
load_dotenv(ENV_PATH)


def _get_list(name, default=''):
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(',') if item.strip()]


@dataclass(frozen=True)
class Settings:
    ai_server_url: str = os.getenv('AI_SERVER_URL', 'http://172.18.31.50:8001').rstrip('/')
    ai_team_token: str = os.getenv('AI_TEAM_TOKEN', '')
    ai_timeout_seconds: float = float(os.getenv('AI_TIMEOUT_SECONDS', '30'))

    database_url: str = os.getenv('DATABASE_URL', '')

    data_go_kr_api_key: str = os.getenv('DATA_GO_KR_API_KEY', '')
    kosis_api_key: str = os.getenv('KOSIS_API_KEY', '')
    jeju_datahub_api_key: str = os.getenv('JEJU_DATAHUB_API_KEY', '')

    # sub3: 쏠림 지수에서 점포가 너무 적은 읍면동 × 업종 칸을 뺄 기준(미만 제외). 값을 바꾸려면 .env 에 적는다.
    sub3_min_stores_all_general: int = int(os.getenv('SUB3_MIN_STORES_ALL_GENERAL') or 100)
    sub3_min_stores_industry_general: int = int(os.getenv('SUB3_MIN_STORES_INDUSTRY_GENERAL') or 30)
    sub3_min_stores_all_specialized: int = int(os.getenv('SUB3_MIN_STORES_ALL_SPECIALIZED') or 30)
    sub3_min_stores_industry_specialized: int = int(os.getenv('SUB3_MIN_STORES_INDUSTRY_SPECIALIZED') or 10)

    cors_origins: list[str] = field(
        default_factory=lambda: _get_list('CORS_ORIGINS', 'http://localhost:5500,http://127.0.0.1:5500')
    )


settings = Settings()
