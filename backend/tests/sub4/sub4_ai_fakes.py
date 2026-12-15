"""sub4 AI 테스트(insight·chat)가 함께 쓰는 가짜 합계 행과 상수. 픽스처는 conftest.py 에 있다."""

import json

TIME_ROWS = [   # 법인 제외 합계 1,000 → 오후 40%가 최다, 오전·저녁 20%
    {'time_type': '오전', 'amount_million': 200},
    {'time_type': '점심', 'amount_million': 100},
    {'time_type': '오후', 'amount_million': 400},
    {'time_type': '저녁', 'amount_million': 200},
    {'time_type': '밤', 'amount_million': 100},
]
USER_AGE_ROWS = [
    {'user_type': '제주도민', 'age_range': '50대', 'amount_million': 300},
    {'user_type': '제주도민', 'age_range': '20대', 'amount_million': 100},
    {'user_type': '내국인', 'age_range': '30대', 'amount_million': 250},
    {'user_type': '중국', 'age_range': '알수없음', 'amount_million': 350},
]
USER_TIME_ROWS = [
    {'user_type': '제주도민', 'time_type': '오후', 'amount_million': 400},
    {'user_type': '내국인', 'time_type': '저녁', 'amount_million': 250},
    {'user_type': '중국', 'time_type': '오전', 'amount_million': 350},
]
AGE_TIME_ROWS = [
    {'age_range': '50대', 'time_type': '오후', 'amount_million': 300},
    {'age_range': '30대', 'time_type': '저녁', 'amount_million': 250},
    {'age_range': '20대', 'time_type': '점심', 'amount_million': 100},
]
TREND_ROWS = [
    {'year_month': '202501', 'amount_million': 120, 'holiday_count': 3, 'weekday_holiday_count': 2},
    {'year_month': '202502', 'amount_million': 80, 'holiday_count': 0, 'weekday_holiday_count': 0},
    {'year_month': '202601', 'amount_million': 100, 'holiday_count': 1, 'weekday_holiday_count': 0},
]
USER_TYPE_ROWS = [
    {'user_type': '제주도민', 'amount_million': 400},
    {'user_type': '내국인', 'amount_million': 250},
    {'user_type': '중국', 'amount_million': 350},
]
QUERY_NAMES = ('sum_by_time', 'sum_by_user_age', 'monthly_trend_with_holiday', 'sum_by_user_time', 'sum_by_age_time')

AI_JSON = json.dumps(
    {'summary': '오후 소비가 40%로 가장 많습니다.', 'risks': ['외국인 관광객 연령 정보 없음'], 'actions': ['오후 시간대 집중 운영']},
    ensure_ascii=False,
)
# ai_client 가 실패를 바꿔 내는 502 detail (연결 실패·401·400·시간 초과)
AI_FAILURES = [
    'AI 서버 호출 실패: 서버에 연결할 수 없습니다.',
    'AI 서버 호출 실패: 토큰이 없거나 틀립니다(401).',
    'AI 서버 호출 실패: AI 서버가 400 를 돌려주었습니다.',
    'AI 서버 호출 실패: 30초 안에 응답이 없습니다.',
]
