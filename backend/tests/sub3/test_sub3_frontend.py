"""sub3 화면(frontend/js/sub3/main.js)의 AI 인사이트 자동 생성 연결을 확인한다.

실행 (저장소 루트에서): python -m pytest backend/tests/sub3/test_sub3_frontend.py -v

저장소에 JS 실행 환경(node 등)이 없어 브라우저 동작은 직접 돌리지 못한다.
대신 main.js 소스에서 자동 생성 흐름이 끊기지 않았는지(DB·AI 불필요) 확인한다.
  - 인사이트는 버튼을 누르지 않아도 만든다: 조건이 바뀌면 대기(pending) → 차트 조회 성공 뒤 예약 → 잠시 뒤 loadInsight
  - 조건을 연달아 바꾸면 이전 예약을 취소해 마지막 조건으로 한 번만 부른다(팀 AI 호출 한도 1분 10회 보호)
  - 차트 조회가 실패하면 부르지 않고, 오류 시 「다시 시도」는 그대로 둔다
  - 「다시 만들기」 버튼과 refresh 는 없다(2026-12-23 인사이트 DB 저장, 결정 D3)
실제 화면 확인은 docs/02_구축운영가이드/03_sub3_서버실행_검증가이드.md 6절을 따른다.
"""

import re
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[3]
MAIN_JS = ROOT_DIR / 'frontend' / 'js' / 'sub3' / 'main.js'


@pytest.fixture(scope='module')
def source():
    return MAIN_JS.read_text(encoding='utf-8')


def _body(source, name):
    """`const name = (...) => { ... };` 함수 본문을 돌려준다(중괄호 짝 맞추기)."""
    match = re.search(rf'const {name} = (?:async )?\([^)]*\) => \{{', source)
    assert match, f'{name} 함수를 찾지 못함'
    depth, start = 1, match.end()
    for i in range(start, len(source)):
        depth += {'{': 1, '}': -1}.get(source[i], 0)
        if depth == 0:
            return source[start:i]
    raise AssertionError(f'{name} 함수 끝을 찾지 못함')


def test_delay_is_set(source):
    """자동 생성은 바로 부르지 않고 잠시 기다린다(0초면 조건을 바꿀 때마다 호출이 쌓인다)."""
    match = re.search(r'const AUTO_INSIGHT_DELAY_MS = (\d+);', source)
    assert match and int(match.group(1)) >= 500


def test_condition_change_marks_pending_and_cancels(source):
    """조건이 바뀌면 만들던 결과를 버리고, 예약을 취소하고, 자동 생성 대기로 둔다. 같은 조건이면 그대로."""
    body = _body(source, 'resetInsightIfChanged')
    assert 'if (key === insightKey) return;' in body
    assert 'insightSeq += 1;' in body
    assert 'clearTimeout(autoInsightTimer);' in body
    assert 'insightPending = true;' in body


def test_schedule_only_when_pending_and_debounced(source):
    """대기 중일 때만, 이전 예약을 지우고 다시 예약한다(연달아 바꾸면 마지막 조건 한 번)."""
    body = _body(source, 'scheduleAutoInsight')
    assert 'if (!insightPending) return;' in body
    assert body.index('clearTimeout(autoInsightTimer)') < body.index('setTimeout(loadInsight, AUTO_INSIGHT_DELAY_MS)')


def test_render_schedules_after_summary_success(source):
    """차트 조회가 성공한 뒤에만 예약한다. 실패(catch 의 return) 뒤에는 부르지 않는다."""
    body = _body(source, 'render')
    assert body.index('resetInsightIfChanged();') < body.index("api.get('/api/sub3/summary'")
    catch_return = body.index('showSummaryError(error);\n    return;')
    assert catch_return < body.index('scheduleAutoInsight();')


def test_load_insight_clears_pending_schedule(source):
    """버튼으로 직접 만들면 예약된 자동 생성을 취소해 같은 조건으로 두 번 부르지 않는다."""
    body = _body(source, 'loadInsight')
    head = body[:body.index('++insightSeq')]
    assert 'clearTimeout(autoInsightTimer);' in head
    assert 'insightPending = false;' in head


def test_retry_still_wired(source):
    """오류 시 「다시 시도」는 남겨 두고, 불러오는 중에는 무시한다."""
    assert "$('insight-retry').addEventListener('click', () => { if (!insightLoading) loadInsight(); });" in source


def test_no_refresh_button_or_param(source):
    """2026-12-23 결정 D3: 인사이트는 DB 에 저장해 모두가 같은 결과를 보므로 「다시 만들기」와 refresh 를 쓰지 않는다."""
    html = (ROOT_DIR / 'frontend' / 'pages' / 'sub3.html').read_text(encoding='utf-8')
    assert 'id="insight-refresh"' not in html
    assert 'insight-refresh' not in source
    assert 'refresh' not in _body(source, 'loadInsight')
    assert "api.getInsight('/api/sub3/insight', conditionParams())" in source
    assert 'setTimeout(loadInsight, AUTO_INSIGHT_DELAY_MS)' in source


def test_no_button_only_wording(source):
    """화면 안내에 '누를 때만 만든다'는 옛 문구가 남지 않았다."""
    assert '누를 때만' not in source


def test_auto_insight_waits_for_ai_server(source):
    """AI 서버 연결이 확인되기 전(layout.js 헬스체크)에는 자동 생성을 예약하지 않고, 연결되면 그때 예약한다."""
    body = _body(source, 'scheduleAutoInsight')
    gate = body.index('if (!isAiReady())')
    assert body.index('if (!insightPending) return;') < gate < body.index('setTimeout(loadInsight, AUTO_INSIGHT_DELAY_MS)')
    assert 'aiReady.then(' in body
