"""입력 검증 공통 처리 (00_공통설계서.md 4.6): common/errors.py, ConditionModel, main.py 의 HTTPException 처리기."""

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient
from pydantic import Field, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.common import errors
from app.main import app, http_error
from app.schemas.common import YEAR_MONTH_PATTERN, YEAR_PATTERN, ChatRequest, ConditionModel

BROKEN = '\ud800'


class _Cond(ConditionModel):
    region: str = Field(default='전체')
    year: str | None = Field(default=None, pattern=YEAR_PATTERN)
    count: int = 0


class _ChatCond(ChatRequest, _Cond):
    pass


# ---------------------------------------------------------------- common/errors.py

def test_not_found_is_404_and_cleans_broken_unicode():
    exc = errors.not_found(f'없는 읍면동입니다: {BROKEN}')
    assert exc.status_code == 404
    assert exc.detail == '없는 읍면동입니다: ?'
    json.dumps(exc.detail, ensure_ascii=False).encode('utf-8')   # 응답으로 보낼 수 있다


def test_no_data_message():
    exc = errors.no_data('sub3')
    assert exc.status_code == 404
    assert exc.detail == 'sub3 데이터가 없습니다. backend/collectors/sub3/load.py 로 먼저 적재하세요.'


# ---------------------------------------------------------------- ConditionModel

def test_condition_model_replaces_broken_unicode():
    assert _Cond(region=f'제주{BROKEN}').region == '제주?'


def test_condition_model_keeps_normal_values():
    cond = _Cond(region='제주시', year='2024', count=3)
    assert (cond.region, cond.year, cond.count) == ('제주시', '2024', 3)


@pytest.mark.parametrize('raw', [' 제주시 ', '제주시\n', '\t제주시', '\u3000제주시\u3000'])
def test_condition_model_strips_spaces(raw):
    """팀 결정 C3(2026-12-22): 글자 칸의 앞뒤 공백(띄어쓰기·줄바꿈·탭·전각 공백)은 지운다. 가운데 공백은 그대로."""
    assert _Cond(region=raw).region == '제주시'
    assert _Cond(region=' 내국인 관광객 ').region == '내국인 관광객'


def test_condition_model_strips_before_pattern_check():
    """공백을 지운 값으로 형식을 본다. 공백만 있으면 빈 값이 되고, 빈 값의 뜻은 주제 모델이 정한다."""
    assert _Cond(year=' 2024 ').year == '2024'
    with pytest.raises(ValidationError):
        _Cond(year='   ')   # 이 테스트 모델의 year 는 빈 값을 받지 않는다


def test_topic_condition_models_inherit_condition_model():
    """팀 결정 C3: 다섯 주제의 조건 모델이 모두 ConditionModel 을 상속해 같은 공백 규칙을 쓴다."""
    from app.schemas.common import ConditionModel
    from app.schemas.sub1 import Sub1Condition, Sub1OverviewCondition
    from app.schemas.sub2 import Sub2Condition
    from app.schemas.sub3 import Sub3Condition
    from app.schemas.sub4 import Sub4Condition
    from app.schemas.sub5 import Sub5Condition
    for model in (Sub1Condition, Sub1OverviewCondition, Sub2Condition, Sub3Condition, Sub4Condition, Sub5Condition):
        assert issubclass(model, ConditionModel), model.__name__


def test_condition_model_keeps_type_and_pattern_checks():
    with pytest.raises(ValidationError):
        _Cond(region=123)
    with pytest.raises(ValidationError):
        _Cond(year='20244')


def test_condition_model_with_chat_request():
    """질문하기 요청(ChatRequest + 조건)에서도 조건 칸만 정리하고 messages 검증은 그대로다."""
    req = _ChatCond(region=BROKEN, messages=[{'role': 'user', 'content': '질문'}])
    assert req.region == '?'
    with pytest.raises(ValidationError):
        _ChatCond(messages=[{'role': 'assistant', 'content': '답'}])
    with pytest.raises(ValidationError):
        _ChatCond(messages=[{'role': 'user', 'content': '   '}])


@pytest.mark.parametrize('pattern,ok,bad', [
    (YEAR_PATTERN, ['2024', '1999'], ['24', '20244', '2024-01', '+2024']),
    (YEAR_MONTH_PATTERN, ['202601', '209912'], ['202613', '202600', '19991', '2026-01', '20261']),
])
def test_period_patterns(pattern, ok, bad):
    assert all(re.match(pattern, v) for v in ok)
    assert not any(re.match(pattern, v) for v in bad)


# ---------------------------------------------------------------- main.py HTTPException 처리기

def test_http_error_handler_cleans_detail():
    res = asyncio.run(http_error(None, StarletteHTTPException(status_code=404, detail=f'없는 시입니다: {BROKEN}')))
    assert res.status_code == 404
    assert json.loads(res.body) == {'detail': '없는 시입니다: ?'}


def test_http_error_handler_keeps_headers():
    res = asyncio.run(http_error(None, StarletteHTTPException(status_code=405, detail='Method Not Allowed', headers={'Allow': 'POST'})))
    assert res.status_code == 405
    assert res.headers['allow'] == 'POST'


def test_unknown_api_and_method_unchanged():
    """기존 동작 유지: 없는 API 404, POST 전용 API 에 GET 은 405."""
    with TestClient(app) as client:
        assert client.get('/api/nope').status_code == 404
        res = client.get('/api/sub3/chat')
    assert res.status_code == 405
    assert res.json() == {'detail': 'Method Not Allowed'}
