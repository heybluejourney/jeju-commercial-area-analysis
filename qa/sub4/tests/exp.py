"""기대값(손으로 계산한 상수). fakedb.py 의 규칙으로 앱 코드를 쓰지 않고 산술로 구했다. 금액은 백만원, 비율은 %.

한 달(배수 1)의 법인 제외 합계는 192 = 도민 72 + 내국인 관광객 84 + 외국인 관광객 36.
기간 배수 합: 2017년 15(=1·5·10월 2 + 나머지 9개월 1), 2018년 30, 2019년 12(1~3월 × 3), 전체 57.
"""

B = '/api/sub4'
SUMMARY, INSIGHT, CHAT = f'{B}/summary', f'{B}/insight', f'{B}/chat'
TIMES = ['오전', '점심', '오후', '저녁', '밤']
FACTOR = {None: 57, '2017': 15, '2018': 30, '2019': 12}

# 배수 1 기준 시간대 금액 (법인 제외)
HOUR_UNIT = {'오전': 23, '점심': 36, '오후': 53, '저녁': 48, '밤': 32}
HOUR_RATIO = {'오전': 11.98, '점심': 18.75, '오후': 27.6, '저녁': 25.0, '밤': 16.67}
GROUP_UNIT = {'도민': 72, '내국인 관광객': 84, '외국인 관광객': 36}

# 이용자 구분 × 시간대: (배수 1 금액, 구분 안 비율)
USER_TIME = [
    ('도민', '오전', 12, 16.67), ('도민', '점심', 18, 25.0), ('도민', '오후', 24, 33.33), ('도민', '저녁', 12, 16.67), ('도민', '밤', 6, 8.33),
    ('내국인 관광객', '오전', 7, 8.33), ('내국인 관광객', '점심', 14, 16.67), ('내국인 관광객', '오후', 21, 25.0), ('내국인 관광객', '저녁', 28, 33.33), ('내국인 관광객', '밤', 14, 16.67),
    ('외국인 관광객', '오전', 4, 11.11), ('외국인 관광객', '점심', 4, 11.11), ('외국인 관광객', '오후', 8, 22.22), ('외국인 관광객', '저녁', 8, 22.22), ('외국인 관광객', '밤', 12, 33.33),
]
# 이용자 구분 × 연령대: (배수 1 금액, 전체 대비 비율)
USER_AGE = [
    ('도민', '20대', 12, 6.25), ('도민', '30대', 24, 12.5), ('도민', '40대', 36, 18.75),
    ('내국인 관광객', '20대', 36, 18.75), ('내국인 관광객', '30대', 36, 18.75), ('내국인 관광객', '알수없음', 12, 6.25),
    ('외국인 관광객', '알수없음', 36, 18.75),
]
# 연령대 × 시간대 ('알수없음' 제외): (배수 1 금액, 연령대 안 비율)
AGE_TIME = [
    ('20대', '오전', 5, 10.42), ('20대', '점심', 9, 18.75), ('20대', '오후', 13, 27.08), ('20대', '저녁', 14, 29.17), ('20대', '밤', 7, 14.58),
    ('30대', '오전', 7, 11.67), ('30대', '점심', 12, 20.0), ('30대', '오후', 17, 28.33), ('30대', '저녁', 16, 26.67), ('30대', '밤', 8, 13.33),
    ('40대', '오전', 6, 16.67), ('40대', '점심', 9, 25.0), ('40대', '오후', 12, 33.33), ('40대', '저녁', 6, 16.67), ('40대', '밤', 3, 8.33),
]

GAP_ALL = {'manyIndex': 158.6, 'fewIndex': 79.5, 'gap': 79.1, 'manyMonths': 7, 'fewMonths': 11}   # (6×160+150)/7, (10×80+75)/11
GAP_FULL_YEAR = {'manyIndex': 160.0, 'fewIndex': 80.0, 'gap': 80.0, 'manyMonths': 3, 'fewMonths': 5}
GAP_2019 = {'manyIndex': 150.0, 'fewIndex': 75.0, 'gap': 75.0, 'manyMonths': 1, 'fewMonths': 1}

KPI_ALL = {
    'topTime': {'timeType': '오후', 'ratio': 27.6}, 'secondTime': {'timeType': '저녁', 'ratio': 25.0},
    'topAge': {'ageRange': '30대', 'ratio': 31.25}, 'unknownAgeRatio': 25.0, 'residentRatio': 37.5,
    'visitorType': None, 'visitorShare': None, 'holidayGap': GAP_ALL,
}
KPI_RESIDENT = {
    'topTime': {'timeType': '오후', 'ratio': 33.33}, 'secondTime': {'timeType': '점심', 'ratio': 25.0},
    'topAge': {'ageRange': '40대', 'ratio': 50.0}, 'unknownAgeRatio': 0.0, 'residentRatio': None,
    'visitorType': '도민', 'visitorShare': 37.5, 'holidayGap': GAP_ALL,
}
KPI_DOMESTIC = {   # 20대와 30대가 36으로 같다(동점) → 앞 연령대(20대)
    'topTime': {'timeType': '저녁', 'ratio': 33.33}, 'secondTime': {'timeType': '오후', 'ratio': 25.0},
    'topAge': {'ageRange': '20대', 'ratio': 42.86}, 'unknownAgeRatio': 14.29, 'residentRatio': None,
    'visitorType': '내국인 관광객', 'visitorShare': 43.75, 'holidayGap': GAP_ALL,
}
KPI_FOREIGN = {   # 오후와 저녁이 8로 같다(동점) → 앞 시간대(오후)가 2위
    'topTime': {'timeType': '밤', 'ratio': 33.33}, 'secondTime': {'timeType': '오후', 'ratio': 22.22},
    'topAge': None, 'unknownAgeRatio': 100.0, 'residentRatio': None,
    'visitorType': '외국인 관광객', 'visitorShare': 18.75, 'holidayGap': GAP_ALL,
}

TREND_FIRST = {'yearMonth': '201701', 'amountMillion': 384, 'holidayCount': 2, 'weekdayHolidayCount': 2}
TREND_LAST = {'yearMonth': '201903', 'amountMillion': 576, 'holidayCount': 1, 'weekdayHolidayCount': 1}


def hourly(year=None):
    f = FACTOR[year]
    return [{'timeType': t, 'amountMillion': HOUR_UNIT[t] * f, 'ratio': HOUR_RATIO[t]} for t in TIMES]


def user_time(f=57):
    return [{'userType': u, 'timeType': t, 'amountMillion': a * f, 'ratio': r} for u, t, a, r in USER_TIME]


def user_age(f=57):
    return [{'userType': u, 'ageRange': g, 'amountMillion': a * f, 'ratio': r} for u, g, a, r in USER_AGE]


def age_time(f=57):
    return [{'ageRange': g, 'timeType': t, 'amountMillion': a * f, 'ratio': r} for g, t, a, r in AGE_TIME]


def total(body):
    return sum(i['amountMillion'] for i in body['hourly'])


def messages(*texts):
    """질문 하나를 마지막에 둔 대화."""
    return [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': t} for i, t in enumerate(texts)]


def phone_like(text):
    """글에서 전화번호처럼 보이는 것(010 등으로 시작하는 10~11자리, 하이픈·점·공백으로 끊은 것 포함)을 찾는다."""
    import re
    return re.findall(r'(?<!\d)01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)', text)


def camel_problems(value, path='$'):
    """응답 칸 이름 중 camelCase 가 아닌 것(밑줄이 있거나 대문자로 시작)을 모은다."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            if '_' in k or not k[:1].islower():
                out.append(f'{path}.{k}')
            out += camel_problems(v, f'{path}.{k}')
    elif isinstance(value, list):
        for i, v in enumerate(value[:3]):
            out += camel_problems(v, f'{path}[{i}]')
    return out
