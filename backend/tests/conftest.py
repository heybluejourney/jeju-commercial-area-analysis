import sys
from pathlib import Path

# 어디서 pytest 를 실행해도 `import app` 이 되도록 backend 폴더를 경로에 넣는다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_insight_cache():
    """인사이트 저장을 테스트용 메모리 저장소로 바꾸고 테스트마다 비운다.

    2026-12-23 인사이트 DB 저장(common_insight): 테스트의 가짜 AI 결과가 공용 DB 에 저장되지 않게 한다.
    """
    from app.common import insight
    previous = insight.use_store(insight.MemoryInsightStore())
    insight.clear_insight_cache()
    yield
    insight.clear_insight_cache()
    insight.use_store(previous)
