"""인사이트 하루 1회 배치(backend/jobs/generate_insights.py) 규칙. AI·DB 없이 확인한다."""

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

JOB = Path(__file__).resolve().parents[2] / 'jobs' / 'generate_insights.py'


@pytest.fixture
def job(monkeypatch):
    spec = importlib.util.spec_from_file_location('generate_insights', JOB)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, 'generate_insights', module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'PAUSE_SECONDS', 0)
    return module


def test_representative_conditions_are_81(job):
    counts = {topic: len(conds) for topic, conds in job.representative_conditions().items()}
    assert counts == {'sub1': 21, 'sub2': 3, 'sub3': 13, 'sub4': 44}


def test_connect_failure_detection(job):
    assert job._is_connect_failure(HTTPException(502, 'AI 서버 호출 실패: 서버에 연결할 수 없습니다.'))
    assert job._is_connect_failure(HTTPException(502, 'AI 서버 호출 실패: 30초 안에 응답이 없습니다.'))
    assert not job._is_connect_failure(HTTPException(502, 'AI 서버 호출 실패: AI 서버 호출 한도를 넘었습니다(429).'))
    assert not job._is_connect_failure(HTTPException(404, '없는 지역입니다.'))


def test_stops_after_consecutive_connect_failures(job, monkeypatch):
    calls = []

    async def run_one(topic, args):
        calls.append(topic)
        raise HTTPException(502, 'AI 서버 호출 실패: 서버에 연결할 수 없습니다.')
    monkeypatch.setattr(job, '_run_one', run_one)
    stats = asyncio.run(job.run(['sub1'], force=False))
    assert stats['stopped'] is True
    assert len(calls) == job.MAX_CONNECT_FAILURES


def test_other_failures_do_not_stop(job, monkeypatch):
    async def run_one(topic, args):
        raise HTTPException(502, 'AI 서버 호출 실패: AI 서버 호출 한도를 넘었습니다(429).')
    monkeypatch.setattr(job, '_run_one', run_one)
    stats = asyncio.run(job.run(['sub2'], force=False))
    assert stats == {'made': 0, 'kept': 0, 'failed': 3, 'stopped': False}


def test_unparsed_result_counts_as_failed(job, monkeypatch):
    async def run_one(topic, args):
        return {'summary': '원문', 'risks': [], 'actions': [], 'parsed': False}
    monkeypatch.setattr(job, '_run_one', run_one)
    stats = asyncio.run(job.run(['sub2'], force=False))
    assert stats == {'made': 0, 'kept': 0, 'failed': 3, 'stopped': False}
