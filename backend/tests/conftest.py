import sys
from pathlib import Path

# 어디서 pytest 를 실행해도 `import app` 이 되도록 backend 폴더를 경로에 넣는다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_insight_cache():
    """인사이트 보관(캐시)이 테스트끼리 섞이지 않게 테스트마다 비운다(sub1·sub2 인사이트 자동 표시, 2026-12-22)."""
    from app.common.insight import clear_insight_cache
    clear_insight_cache()
    yield
    clear_insight_cache()
