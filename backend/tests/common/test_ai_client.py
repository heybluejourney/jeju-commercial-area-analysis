"""ai_client.generate 의 오류 처리: 400·429 는 고정 한국어 문구로 502, 서버가 준 이유는 로그에만 남는다."""

import asyncio
import logging
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.common import ai_client


def _run(monkeypatch, status, body):
    monkeypatch.setattr(ai_client, 'settings', SimpleNamespace(
        ai_team_token='test-token', ai_server_url='http://ai.test', ai_timeout_seconds=30))

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            return httpx.Response(status, json=body)

    monkeypatch.setattr(ai_client.httpx, 'AsyncClient', FakeClient)
    return asyncio.run(ai_client.generate('프롬프트'))


@pytest.mark.parametrize('status, keyword', [(400, '4000자'), (429, '한도')])
def test_400_429_use_fixed_message_and_log_reason(monkeypatch, caplog, status, keyword):
    secret = '내부 필터 사유 XYZ'
    with caplog.at_level(logging.WARNING, logger='app.common.ai_client'):
        with pytest.raises(HTTPException) as error:
            _run(monkeypatch, status, {'detail': secret})
    assert error.value.status_code == 502
    assert keyword in error.value.detail
    assert secret not in error.value.detail          # 화면(응답)에는 서버가 준 이유를 내보내지 않는다
    assert secret in caplog.text                     # 로그에는 남긴다


def test_other_errors_keep_generic_message(monkeypatch):
    with pytest.raises(HTTPException) as error:
        _run(monkeypatch, 500, {'detail': 'x'})
    assert error.value.detail == 'AI 서버 호출 실패: AI 서버가 500 를 돌려주었습니다.'


def test_success_returns_result(monkeypatch):
    assert _run(monkeypatch, 200, {'result': '답'}) == '답'
