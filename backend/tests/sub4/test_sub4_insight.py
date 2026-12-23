"""sub4 AI 인사이트(GET /api/sub4/insight) 테스트.

실행 (저장소 루트에서): python -m pytest backend/tests/sub4 -v

AI 서버는 실제로 부르지 않는다(conftest.py 의 fake_ai). 공통 create_insight → build_prompt → (가짜) generate
→ parse_ai_result 흐름은 그대로 탄다. 프롬프트 길이 테스트만 실제 DB 값을 읽는다(real_db, AI 는 부르지 않음).
"""

import pytest
from fastapi import HTTPException

from app.common.chat import build_chat_prompt
from app.common.prompt import build_prompt
from app.services import sub4 as service
from sub4_ai_fakes import AI_FAILURES

URL = '/api/sub4/insight'
YEARS = [None] + [str(year) for year in range(2017, 2027)]   # 전체 기간 + 2017~2026


# ① 프롬프트에 /summary 와 같은 조건의 숫자와 작성 규칙이 들어가는지
def test_prompt_has_summary_numbers_and_rules(client, fake_db, fake_ai):
    res = client.get(URL, params={'year': '2025'})
    assert res.status_code == 200

    # /summary 와 같은 조건: 2025년 12개월로 다섯 조회 모두 좁힌다
    assert fake_db['sum_by_time']['months'] == service.year_to_months('2025')
    assert fake_db['monthly_trend_with_holiday']['months'] == service.year_to_months('2025')

    prompt = fake_ai['prompts'][0]
    assert prompt.startswith('너는 제주 카드 소비 데이터 분석가야.')   # 첫 줄 역할 지정
    assert service.get_summary(None, '2025').hourly[2].ratio == 40.0   # summary 의 오후 비율
    assert '"시간대별_비율(%)": "오전 20.0 / 점심 10.0 / 오후 40.0 / 저녁 20.0 / 밤 10.0"' in prompt
    assert '"최다_시간대": "오후 40.0%, 2위 오전 20.0%"' in prompt
    assert '"합계_백만원": 1000' in prompt
    assert '"기간": "2025년"' in prompt
    assert '주어진 집계 데이터의 숫자만 쓰고' in prompt
    assert '가설로만 말하고' in prompt
    assert '"summary"' in prompt and '"risks"' in prompt and '"actions"' in prompt   # JSON 형식 강제
    assert '"월별_백만원(평일공휴일수)": "01월 120(2) / 02월 80(0) / 01월 100(0)"' in prompt   # 연도를 고르면 월별
    assert '연도별_백만원' not in prompt


def test_prompt_all_period_uses_yearly_and_visitor_share(client, fake_db, fake_ai):
    res = client.get(URL, params={'visitorType': '외국인 관광객'})
    assert res.status_code == 200
    assert fake_db['sum_by_time'] == {'months': None, 'include': ('일본', '중국', '동남아', '기타외국')}

    prompt = fake_ai['prompts'][0]
    assert '"기간": "전체 기간"' in prompt
    assert '"방문객 유형": "외국인 관광객"' in prompt
    assert '"선택한_유형의_전체_대비_비중(%)": 35.0' in prompt   # 350 / 1,000
    assert '"연도별_백만원(개월수)": "2025 200(2) / 2026 100(1)"' in prompt


def test_focus_has_json_format_rule():
    """공통 파서가 문자열 속 줄바꿈·큰따옴표에서 실패하므로 형식을 지시한다. 분량도 정해 응답 잘림을 막는다."""
    focus = '\n'.join(service.FOCUS)
    assert 'JSON 문자열 값 안에서는 줄을 바꾸지 말고 한 줄로 쓰며, 큰따옴표 대신 「」를 쓴다.' in focus
    assert 'summary 는 문자열 하나, risks·actions 는 문자열 목록으로 쓴다.' in focus
    assert '답변 분량' in focus


# ② 목업처럼 JSON 이 아닌 응답: 오류 없이 원문을 summary 에, parsed=false
def test_mock_text_goes_to_summary(client, fake_db, fake_ai):
    fake_ai['reply'] = '[MOCK] 너는 제주 카드 소비 데이터 분석가야. [분석 주제] 제주 카드'
    res = client.get(URL)
    assert res.status_code == 200
    body = res.json()
    assert body.pop('generatedAt')                 # 만든 시각(2026-12-23 인사이트 DB 저장)
    assert body == {'summary': fake_ai['reply'], 'risks': [], 'actions': [], 'parsed': False}


# ③ 정상 JSON 응답: 공통 InsightResult 모양 그대로
def test_json_reply_is_parsed(client, fake_db, fake_ai):
    res = client.get(URL, params={'year': '2025', 'visitorType': '도민'})
    assert res.status_code == 200
    body = res.json()
    assert body.pop('generatedAt')
    assert body == {
        'summary': '오후 소비가 40%로 가장 많습니다.',
        'risks': ['외국인 관광객 연령 정보 없음'],
        'actions': ['오후 시간대 집중 운영'],
        'parsed': True,
    }


# ④ AI 서버 실패(연결 실패·401·400·시간 초과)는 공통 ai_client 가 502 로 바꾼다 → 그대로 502
@pytest.mark.parametrize('detail', AI_FAILURES)
def test_ai_failure_is_502_and_summary_still_works(client, fake_db, fake_ai, detail):
    fake_ai['error'] = HTTPException(status_code=502, detail=detail)
    res = client.get(URL)
    assert res.status_code == 502
    assert res.json()['detail'] == detail

    # 인사이트가 실패해도 그래프용 /summary 는 그대로 동작한다
    assert client.get('/api/sub4/summary').status_code == 200


# ⑥ 데이터가 없는 연도·없는 방문객 유형은 404, 형식이 틀린 연도는 422. 모두 AI 서버는 부르지 않는다
def test_no_data_year_is_404(client, empty_db, fake_ai):
    res = client.get(URL, params={'year': '2030'})
    assert res.status_code == 404
    assert '2030' in res.json()['detail']
    assert fake_ai['prompts'] == []


def test_unknown_visitor_type_is_404(client, fake_db, fake_ai):
    res = client.get(URL, params={'visitorType': '법인'})
    assert res.status_code == 404
    assert fake_ai['prompts'] == []


def test_bad_year_is_422(client, fake_db, fake_ai):
    assert client.get(URL, params={'year': '25'}).status_code == 422
    assert client.get('/api/sub4/summary', params={'year': '25'}).status_code == 422
    assert fake_ai['prompts'] == []


# AI 서버 한도: 프롬프트 4000자 (넘으면 400 → 502). 실제 DB 값 44개 조건 모두 확인 (AI 는 부르지 않음)
@pytest.mark.parametrize('year', YEARS)
def test_prompts_within_ai_limit(real_db, year):
    longest_chat = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': '가' * 500} for i in range(21)]
    for visitor_type in service.VISITOR_TYPES:
        data, conditions = service._prompt_data(real_db, year, visitor_type)
        insight = build_prompt(service.ROLE, service.TOPIC, data, conditions, service.FOCUS)
        assert len(insight) <= service.PROMPT_MAX_CHARS, (year, visitor_type, len(insight))

        fitted = service.fit_chat_messages(data, conditions, longest_chat)   # 가장 긴 대화(21개 × 500자)
        chat = build_chat_prompt(service.ROLE, service.TOPIC, data, fitted, conditions)
        assert len(chat) <= service.PROMPT_MAX_CHARS, (year, visitor_type, len(chat))
        assert fitted[-1] == longest_chat[-1]


# ⑦ 2026-12-22 팀 결정: 연도는 보통 숫자만(Q2), 빈 방문객 유형은 전체(Q3), 앞뒤 공백은 지움(C3), 인사이트는 서버 보관(C4)
@pytest.mark.parametrize('year', ['２０２５', '٢٠٢٥', '२०२५'])
def test_non_ascii_digit_year_is_422(client, fake_db, fake_ai, year):
    assert client.get(URL, params={'year': year}).status_code == 422
    assert client.get('/api/sub4/summary', params={'year': year}).status_code == 422
    assert fake_ai['prompts'] == []


def test_blank_visitor_type_is_all(client, fake_db, fake_ai):
    res = client.get(URL, params={'visitorType': ''})
    assert res.status_code == 200
    assert fake_db['sum_by_time']['include'] is None   # 전체: 유형으로 좁히지 않음
    assert '"방문객 유형": "전체"' in fake_ai['prompts'][0]


def test_condition_spaces_are_trimmed(client, fake_db, fake_ai):
    res = client.get(URL, params={'year': ' 2025 ', 'visitorType': ' 도민 '})
    assert res.status_code == 200
    assert fake_db['sum_by_time']['months'] == service.year_to_months('2025')
    assert '"방문객 유형": "도민"' in fake_ai['prompts'][0]


def test_same_condition_reuses_saved_insight_and_refresh_is_ignored(client, fake_db, fake_ai):
    first = client.get(URL, params={'year': '2025'})
    again = client.get(URL, params={'year': '2025'})
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    assert len(fake_ai['prompts']) == 1          # 같은 조건은 저장된 결과(AI 미호출)
    assert client.get(URL, params={'year': '2025', 'refresh': 'true'}).status_code == 200
    assert len(fake_ai['prompts']) == 1          # 「다시 만들기」를 없애 refresh 는 받지 않음(2026-12-23 결정 D3)
