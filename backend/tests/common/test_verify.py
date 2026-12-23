"""AI 인사이트 수치 검증(common/verify.py, 2026-12-22 팀 공통 규칙)."""

import asyncio

import pytest
from fastapi import HTTPException

from app.common import ai_client, insight
from app.common.verify import MISMATCH_DETAIL, collect_refs, mismatched_numbers, verify_insight

DATA = {
    '소비금액_억원': 19324.0,
    '전년_대비_증감률_퍼센트': -2.8,
    '방문객_유형별': '도민 19324.0억(+0.7%) / 관광객 5,432.1억(-3.4%)',
    '총_건수': 1234567,
    '관광객_비중': 0.1234,
    '이용금액(백만원)': 12345,
}
CONDITIONS = {'기간': '2020.01~2026.09', '지역': '제주시'}
REFS = collect_refs(DATA) + collect_refs(CONDITIONS)


def bad(text):
    return mismatched_numbers(text, REFS)


# ---------------------------------------------------------------- 숫자 읽기·일치 판정

@pytest.mark.parametrize('text', [
    '소비금액은 19,324억 원이다.',
    '소비금액은 1조 9,324억 원이다.',       # 큰 단위 이어 쓰기
    '약 1.9조 원을 썼다.',                   # 반올림 + 단위 바꾸기
    '이용 건수는 약 123만 건이다.',          # 1,234,567 → 123만(버림)
    '이용 건수는 약 120만 건이다.',          # 끝자리 0 은 그 자리에서 반올림한 것으로 본다
    '이용 건수는 1,234,567건이다.',
    '전년보다 2.8% 감소했다.',
    '전년 대비 -2.8%다.',
    '도민은 0.7% 늘었다.',
    '관광객 비중은 12.3%다.',                # 0.1234 로 저장된 비율 → ×100
    '이용금액은 123억 원이다.',              # 키 이름의 백만원 → 12,345백만 = 123.45억
    '관광객은 5,432억 원을 썼다.',
])
def test_matching_numbers_pass(text):
    assert bad(text) == []


@pytest.mark.parametrize('text, wrong', [
    ('소비금액은 25,000억 원이다.', '25,000억'),
    ('이용 건수는 약 130만 건이다.', '130만'),        # 반올림·버림 어느 쪽도 130 이 아님
    ('관광객 비중은 12.4%다.', '12.4%'),
    ('전년보다 2.8% 증가했다.', '2.8%'),              # 부호가 반대
    ('도민은 0.7% 줄었다.', '0.7%'),
    ('관광객은 5,500억 원을 썼다.', '5,500억'),
    ('점포는 9,999곳이다.', '9,999'),
    ('관광객 비중은 45%다.', '45%'),                  # 작은 수라도 % 는 검사
])
def test_wrong_numbers_are_found(text, wrong):
    assert bad(text) == [wrong]


@pytest.mark.parametrize('text', [
    '2026년 9월 기준이다.',
    '2020.01~2026.09 동안의 값이다.',
    '202609 자료다.',
    '1~9월 합계다.',
    '20대와 30대가 18시에 많이 쓴다.',
    '노형동이 1위다.',
    '상위 3개 업종과 2곳의 읍면동.',
    '이도2동과 sub3 화면.',
])
def test_period_rank_and_small_counts_are_not_checked(text):
    assert bad(text) == []


# ---------------------------------------------------------------- 결과 처리

def test_removes_only_wrong_sentences_and_items():
    result = {
        'summary': '소비금액은 19,324억 원이다. 관광객 비중은 45%다. 전년보다 2.8% 감소했다.',
        'risks': ['관광객 비중 12.3%로 의존이 크다.', '건수가 999만 건으로 늘었다.'],
        'actions': ['도민 소비 0.7% 증가 요인을 점검한다.', '현장 점검을 한다.'],
        'parsed': True,
    }
    out = verify_insight(result, DATA, CONDITIONS)
    assert out['summary'] == '소비금액은 19,324억 원이다. 전년보다 2.8% 감소했다.'
    assert out['risks'] == ['관광객 비중 12.3%로 의존이 크다.']
    assert out['actions'] == result['actions']
    assert out['removed_count'] == 2
    assert out['parsed'] is True


def test_all_correct_keeps_everything():
    result = {'summary': '소비금액은 19,324억 원이다.', 'risks': ['위험'], 'actions': ['제안'], 'parsed': True}
    out = verify_insight(result, DATA, CONDITIONS)
    assert out == {**result, 'removed_count': 0}


def test_all_summary_sentences_wrong_is_502():
    result = {'summary': '소비금액은 99,999억 원이다. 비중은 77%다.', 'risks': ['위험'], 'actions': [], 'parsed': True}
    with pytest.raises(HTTPException) as err:
        verify_insight(result, DATA, CONDITIONS)
    assert err.value.status_code == 502
    assert err.value.detail == MISMATCH_DETAIL


def test_empty_summary_is_not_502():
    out = verify_insight({'summary': '', 'risks': [], 'actions': [], 'parsed': True}, DATA, CONDITIONS)
    assert out['removed_count'] == 0


def test_unparsed_text_is_kept_whole_or_502():
    ok = {'summary': '{"summary": "소비금액은 19,324억 원이다', 'risks': [], 'actions': [], 'parsed': False}
    assert verify_insight(ok, DATA, CONDITIONS) == {**ok, 'removed_count': 0}   # 주제별 복구(sub2)를 위해 원문을 자르지 않는다
    wrong = {**ok, 'summary': '소비금액은 19,324억 원이다. 비중은 77%다.'}
    with pytest.raises(HTTPException):
        verify_insight(wrong, DATA, CONDITIONS)


# ---------------------------------------------------------------- create_insight·create_insight_stored 연결

@pytest.fixture
def reply(monkeypatch):
    state = {'text': '', 'calls': 0}

    async def generate(prompt):
        state['calls'] += 1
        return state['text']

    monkeypatch.setattr(ai_client, 'generate', generate)
    insight.clear_insight_cache()
    yield state
    insight.clear_insight_cache()


def test_create_insight_verifies(reply):
    reply['text'] = '{"summary": "소비금액은 19,324억 원이다. 비중은 77%다.", "risks": [], "actions": []}'
    out = asyncio.run(insight.create_insight('분석가', '주제', DATA, CONDITIONS))
    assert out['summary'] == '소비금액은 19,324억 원이다.'
    assert out['removed_count'] == 1


def test_stored_keeps_verified_result_and_skips_502(reply):
    reply['text'] = '{"summary": "비중은 77%다.", "risks": [], "actions": []}'
    for _ in range(2):   # 502 는 저장하지 않아 두 번 모두 AI 를 부른다
        with pytest.raises(HTTPException):
            asyncio.run(insight.create_insight_stored('sub1', '분석가', '주제', DATA, CONDITIONS))
    assert reply['calls'] == 2
    reply['text'] = '{"summary": "소비금액은 19,324억 원이다. 비중은 77%다.", "risks": [], "actions": []}'
    first = asyncio.run(insight.create_insight_stored('sub1', '분석가', '주제', DATA, CONDITIONS))
    again = asyncio.run(insight.create_insight_stored('sub1', '분석가', '주제', DATA, CONDITIONS))
    assert first == again and first['removed_count'] == 1
    assert reply['calls'] == 3
