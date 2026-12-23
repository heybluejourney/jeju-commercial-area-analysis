"""sub4 시간대·연령대별 소비 패턴 비즈니스 계층.

흐름: routers/sub4.py → 이 파일 → repositories/sub4.py → models/sub4.py
- 연도(year)를 월 목록(months)으로 바꿔 repository 에 넘긴다.
- 비율·정렬·KPI 계산은 모두 여기서 한 번만 한다 (calc_summary). 화면은 받은 값을 그리기만 한다.
- 금액은 백만원 그대로, ratio 는 0~100(%) 소수 2자리, 지수는 소수 1자리.
- 이용자 구분은 팀 기준 3개(도민·내국인 관광객·외국인 관광객)로 묶는다. 법인은 DB 조회에서 빼고,
  비율은 모두 법인을 뺀 합계를 기준으로 한다.
- 방문객 유형(visitor_type, sub5 와 같은 이름)으로 한 구분만 고르면 모든 조회를 그 구분의 원본 유형으로 좁힌다.
  이때 비율의 분모는 그 구분 합계이고, 그 구분이 전체에서 차지하는 비중은 kpi.visitor_share 로 따로 준다.
"""

from collections import defaultdict

from sqlalchemy.orm import Session

from app.common.chat import build_chat_prompt, create_chat_answer
from app.common.insight import create_insight_cached
from app.core.database import read_then_release
from app.repositories import sub4 as repository
from app.schemas.common import ChatMessage
from app.schemas.sub4 import (
    AgeTimeItem,
    HolidayGap,
    HourlyItem,
    Sub4Kpi,
    Sub4Summary,
    TopAge,
    TopTime,
    TrendItem,
    UserAgeItem,
    UserTimeItem,
)

# 원본 이용자 유형(7개) → 팀 공통 이용자 구분(3개, sub1 과 같은 기준)
USER_GROUP_MAP = {
    '제주도민': '도민',
    '내국인': '내국인 관광객',
    '일본': '외국인 관광객',
    '중국': '외국인 관광객',
    '동남아': '외국인 관광객',
    '기타외국': '외국인 관광객',
}
# 분석에서 빼는 원본 이용자 유형. repository 가 DB 조회 단계에서 거른다
EXCLUDED_USER_TYPES = ('법인',)

# 표시 순서
TIME_ORDER = ('오전', '점심', '오후', '저녁', '밤')
USER_ORDER = ('도민', '내국인 관광객', '외국인 관광객')
AGE_ORDER = ('10대', '20대', '30대', '40대', '50대', '60대', '70대 이상', '알수없음')
UNKNOWN_AGE = '알수없음'
RESIDENT = '도민'
ALL_VISITORS = '전체'
VISITOR_TYPES = (ALL_VISITORS, *USER_ORDER)   # 방문객 유형 선택지 (sub5 의 visitorType 과 같은 값)
MANY_HOLIDAYS = 2   # 평일 공휴일이 이 값 이상이면 "공휴일 많은 달"
FEW_HOLIDAYS = 0    # 평일 공휴일이 이 값이면 "공휴일 적은 달"

# AI 인사이트 프롬프트 (공통 build_prompt 가 역할·주제·조건·집계값·관점·JSON 형식을 조립한다)
ROLE = '제주 카드 소비 데이터 분석가'
TOPIC = '제주 카드 이용금액의 시간대·연령대·이용자 구분(도민·내국인 관광객·외국인 관광객)별 소비 패턴과 공휴일 수의 관계'
FOCUS = [
    '주어진 집계 데이터의 숫자만 쓰고, 없는 숫자는 만들거나 추정하지 않는다.',
    '왜 그런 패턴이 나타나는지 이유를 말할 때는 "~일 수 있다"처럼 가설로만 말하고 원인으로 단정하지 않는다.',
    '가장 많이 쓰는 시간대와 그 비율, 두 번째 시간대와의 차이를 먼저 짚는다.',
    '이용자 구분·연령대별로 시간대 비율이 어떻게 다른지 비교한다.',
    '공휴일 많은 달과 적은 달의 소비 지수 차이는 명절·휴가철 같은 계절 영향이 섞여 있어 참고값으로만 쓴다.',
    # 공통 파서는 문자열 속 줄바꿈·따옴표에서 JSON 해석에 실패한다(parsed=false). 형식을 지시해 줄인다
    'JSON 문자열 값 안에서는 줄을 바꾸지 말고 한 줄로 쓰며, 큰따옴표 대신 「」를 쓴다. '
    'summary 는 문자열 하나, risks·actions 는 문자열 목록으로 쓴다.',
    # AI 서버는 긴 답을 중간에 자른다(잘리면 JSON 이 깨진다). 분량을 정해 준다 (sub1 과 같은 방식)
    '답변 분량: summary 는 3문장 이내, risks·actions 는 각 2~3개로 항목마다 한 문장(80자 안팎)으로 쓴다.',
]
LIMITS = '법인 카드 제외 / 외국인 관광객은 연령 정보 없음(연령대 값은 도민·내국인 관광객 기준) / 요일 정보 없음 / 지역·업종 구분 없는 제주 전체 값'

# AI 서버는 프롬프트를 4000자까지만 받는다(넘으면 400 → 502). 집계값은 '이름 값 / 이름 값' 한 줄 문자열로 줄여
# 공통 build_prompt 의 JSON 들여쓰기에 드는 글자를 아낀다(sub1 과 같은 방식). 숫자 항목은 줄이지 않는다.
PROMPT_MAX_CHARS = 4000


class NoDataError(Exception):
    """조회 조건에 맞는 데이터가 없을 때. 라우터가 404 로 바꾼다."""


class UnknownVisitorTypeError(NoDataError):
    """없는 방문객 유형을 골랐을 때. 라우터가 404 로 바꾼다."""


def visitor_to_user_types(visitor_type: str | None) -> tuple[str, ...] | None:
    """방문객 유형 → 원본 이용자 유형 목록. '전체'(또는 비움)면 None(좁히지 않음).
    예: '외국인 관광객' → ('일본', '중국', '동남아', '기타외국')"""
    if not visitor_type or visitor_type == ALL_VISITORS:
        return None
    if visitor_type not in USER_ORDER:
        raise UnknownVisitorTypeError(f"방문객 유형 '{visitor_type}'은(는) 없습니다. 선택지: {', '.join(VISITOR_TYPES)}")
    return tuple(user_type for user_type, group in USER_GROUP_MAP.items() if group == visitor_type)


def year_to_months(year: str | None) -> list[str] | None:
    """'2025' → ['202501', ..., '202512']. 비우면 None(전체 기간)."""
    if not year:
        return None
    return [f'{year}{month:02d}' for month in range(1, 13)]


def get_summary(session: Session, year: str | None = None, visitor_type: str | None = ALL_VISITORS) -> Sub4Summary:
    """연도(비우면 전체 기간)·방문객 유형(전체면 모두)의 시간대·이용자 구분·연령대·월별 추이와 KPI 를
    한 번에 돌려준다 (법인 제외)."""
    include = visitor_to_user_types(visitor_type)   # 없는 유형이면 여기서 UnknownVisitorTypeError
    months = year_to_months(year)
    args = (session, months, EXCLUDED_USER_TYPES)
    time_rows = repository.sum_by_time(*args, include_user_types=include)
    user_age_rows = repository.sum_by_user_age(*args, include_user_types=include)
    trend_rows = repository.monthly_trend_with_holiday(*args, include_user_types=include)
    user_time_rows = repository.sum_by_user_time(*args, include_user_types=include)
    age_time_rows = repository.sum_by_age_time(*args, include_user_types=include)
    if not time_rows:
        raise NoDataError(f'{year}년 데이터가 없습니다.' if year else '데이터가 없습니다.')
    visitor_share = calc_visitor_share(repository.sum_by_user_type(*args), include) if include else None
    return calc_summary(time_rows, user_age_rows, trend_rows, user_time_rows, age_time_rows,
                        visitor_type=None if include is None else visitor_type, visitor_share=visitor_share)


async def get_insight(session: Session, year: str | None = None, visitor_type: str | None = ALL_VISITORS,
                      refresh: bool = False) -> dict:
    """/summary 와 같은 조건으로 집계한 뒤, 줄인 집계값만 AI 에 보내 요약·위험·행동을 받는다.
    데이터가 없으면 NoDataError(라우터가 404), AI 서버 실패는 공통 ai_client 가 502 로 바꾼다.
    응답이 JSON 이 아니면(목업 등) 공통 parse_ai_result 가 원문을 summary 에 넣고 parsed=False 로 준다.
    같은 프롬프트의 결과는 서버 메모리에 30분 보관해 다시 쓰고, refresh=True 면 새로 만든다(2026-12-22 팀 결정 C4)."""
    data, conditions = await read_then_release(session, _prompt_data, year, visitor_type)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=refresh)


async def get_chat(session: Session, year: str | None, visitor_type: str | None, messages: list[ChatMessage]) -> str:
    """인사이트와 같은 줄인 집계값 + 대화로 질문에 답한다. 프롬프트가 4000자를 넘으면 오래된 대화부터 덜어낸다."""
    data, conditions = await read_then_release(session, _prompt_data, year, visitor_type)   # 집계 후 DB 연결을 돌려주고 AI 를 기다린다
    fitted = fit_chat_messages(data, conditions, [message.model_dump() for message in messages])
    return await create_chat_answer(ROLE, TOPIC, data, fitted, conditions)


def _prompt_data(session: Session, year: str | None, visitor_type: str | None) -> tuple[dict, dict]:
    """/summary 와 같은 조건으로 집계해 프롬프트용 집계값과 조건을 만든다. 데이터가 없으면 NoDataError."""
    summary = get_summary(session, year, visitor_type)
    conditions = {'기간': f'{year}년' if year else '전체 기간', '방문객 유형': visitor_type or ALL_VISITORS}
    return build_insight_summary(summary, year), conditions


def fit_chat_messages(data: dict, conditions: dict, messages: list[dict]) -> list[dict]:
    """질문하기 프롬프트가 PROMPT_MAX_CHARS 를 넘으면 오래된 대화부터 덜어낸다. 마지막 질문은 늘 남긴다."""
    messages = list(messages)
    while len(messages) > 1 and len(build_chat_prompt(ROLE, TOPIC, data, messages, conditions)) > PROMPT_MAX_CHARS:
        messages.pop(0)
    return messages


# ───────── 계산 (DB 없이 테스트할 수 있게 순수 함수로 둔다) ─────────

def build_insight_summary(summary: Sub4Summary, year: str | None = None) -> dict:
    """AI 프롬프트에 넣을 집계값 (원본 행 금지, 팀 공통 규칙 2).

    AI 서버 한도(4000자) 때문에 값은 '이름 값 / 이름 값' 한 줄 문자열로 줄인다. 비율은 소수 1자리(%), 금액은 백만원.
    """
    kpi = summary.kpi
    second = f', 2위 {_pct_text(kpi.second_time.time_type, kpi.second_time.ratio)}' if kpi.second_time else ''
    data: dict = {
        '합계_백만원': sum(item.amount_million for item in summary.hourly),
        '시간대별_비율(%)': _pairs((item.time_type, item.ratio) for item in summary.hourly),
        '최다_시간대': f'{_pct_text(kpi.top_time.time_type, kpi.top_time.ratio)}{second}' if kpi.top_time else None,
    }

    # 이용자 구분별 비중: 전체면 구분끼리 비교, 한 구분만 골랐으면 그 구분의 전체 대비 비중
    if kpi.visitor_type:
        data['선택한_유형의_전체_대비_비중(%)'] = _pct1(kpi.visitor_share)
    else:
        by_user: dict[str, float] = defaultdict(float)
        for item in summary.user_age:
            by_user[item.user_type] += item.ratio or 0
        data['이용자_구분별_비중(%)'] = _pairs(by_user.items())
    data['이용자_구분별_시간대_비율(%,구분마다_합100)'] = _nested_pairs(summary.user_time, 'user_type')

    # 연령대: '알수없음'을 빼고 비율만, 연령대 × 시간대는 연령대마다 합 100
    by_age: dict[str, float] = defaultdict(float)
    for item in summary.user_age:
        if item.age_range != UNKNOWN_AGE:
            by_age[item.age_range] += item.ratio or 0
    data['연령대별_비율(%,알수없음_제외)'] = _pairs((age, by_age[age]) for age in AGE_ORDER if age in by_age) or None
    data['연령_알수없음_비율(%)'] = _pct1(kpi.unknown_age_ratio)
    data['연령대별_시간대_비율(%,연령대마다_합100)'] = _nested_pairs(summary.age_time, 'age_range') or None

    gap = kpi.holiday_gap
    data['공휴일_비교(그해_월평균=100_지수)'] = (
        f'평일공휴일 2일 이상 달 {_none_text(gap.many_index)}({gap.many_months}개월) / '
        f'0일 달 {_none_text(gap.few_index)}({gap.few_months}개월) / 차이 {_none_text(gap.gap)}%p'
    )

    # 기간 흐름: 연도를 골랐으면 월별, 전체 기간이면 연도별 합계(월 수 포함, 진행 중인 해를 구분하려고)
    if year:
        data['월별_백만원(평일공휴일수)'] = ' / '.join(
            f'{item.year_month[4:]}월 {item.amount_million}({item.weekday_holiday_count})' for item in summary.trend
        )
    else:
        yearly: dict[str, list[int]] = defaultdict(list)
        for item in summary.trend:
            yearly[item.year_month[:4]].append(item.amount_million)
        data['연도별_백만원(개월수)'] = ' / '.join(
            f'{y} {sum(amounts)}({len(amounts)})' for y, amounts in sorted(yearly.items())
        )

    data['한계'] = LIMITS
    return data


def _pct1(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _none_text(value) -> str:
    return '없음' if value is None else str(value)


def _pct_text(name: str, ratio: float | None) -> str:
    return f'{name} {"없음" if ratio is None else f"{_pct1(ratio)}%"}'


def _pairs(items) -> str:
    """[(이름, 비율), ...] → '이름 12.3 / 이름 45.6'. 값이 None 이면 '없음'."""
    return ' / '.join(f'{name} {_none_text(_pct1(value))}' for name, value in items)


def _nested_pairs(items, key: str) -> dict[str, str]:
    """[{key, time_type, ratio}] → {key 값: '오전 12.3 / 점심 ...'}. 입력 순서(이미 정렬됨)를 그대로 둔다."""
    grouped: dict[str, list] = {}
    for item in items:
        grouped.setdefault(getattr(item, key), []).append((item.time_type, item.ratio))
    return {name: _pairs(pairs) for name, pairs in grouped.items()}


def _ratio(part: int, total: int) -> float | None:
    return round(part / total * 100, 2) if total else None


def calc_visitor_share(type_rows: list[dict], include: tuple[str, ...] | None) -> float | None:
    """고른 구분(원본 유형 목록 include)이 법인 제외 전체에서 차지하는 비중 (0~100). 전체(None)면 None.
    type_rows: [{user_type, amount_million}]  원본 유형별 합계 (제외 목록은 여기서도 한 번 더 거른다)"""
    if not include:
        return None
    rows = [row for row in type_rows if row['user_type'] not in EXCLUDED_USER_TYPES]
    all_total = sum(int(row['amount_million']) for row in rows)
    selected = sum(int(row['amount_million']) for row in rows if row['user_type'] in include)
    return _ratio(selected, all_total)


def _order_key(order: tuple[str, ...], value: str) -> int:
    """정해 둔 순서의 위치. 모르는 값이 들어오면 맨 뒤로 보낸다."""
    return order.index(value) if value in order else len(order)


def group_user_rows(rows: list[dict], key: str) -> list[dict]:
    """원본 이용자 유형 행을 3개 구분으로 묶어 (구분, key)별로 다시 더한다. key 는 'age_range' 나 'time_type'.

    - 제외 목록(법인)은 repository 에서 이미 빠지지만, 여기서도 한 번 더 거른다.
    - 매핑표에 없는 새 유형은 원래 이름을 그대로 둔다 (정렬에서 맨 뒤로 간다).
    - 원본에 없는 조합은 만들지 않는다 (외국인 관광객 연령은 '알수없음' 한 행뿐).
    """
    grouped: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        if row['user_type'] in EXCLUDED_USER_TYPES:
            continue
        group = USER_GROUP_MAP.get(row['user_type'], row['user_type'])
        grouped[(group, row[key])] += int(row['amount_million'])
    return [{'user_type': user, key: value, 'amount_million': amount}
            for (user, value), amount in grouped.items()]


def _calc_user_time(user_time_rows: list[dict]) -> list[UserTimeItem]:
    """구분 × 시간대 금액과, 그 구분 합계 대비 시간대 비율 (구분마다 합이 100%)."""
    grouped = group_user_rows(user_time_rows, 'time_type')
    user_total: dict[str, int] = defaultdict(int)
    for row in grouped:
        user_total[row['user_type']] += row['amount_million']
    return [
        UserTimeItem(user_type=row['user_type'], time_type=row['time_type'], amount_million=row['amount_million'],
                     ratio=_ratio(row['amount_million'], user_total[row['user_type']]))
        for row in sorted(grouped, key=lambda row: (_order_key(USER_ORDER, row['user_type']),
                                                    _order_key(TIME_ORDER, row['time_type'])))
    ]


def _calc_age_time(age_time_rows: list[dict]) -> list[AgeTimeItem]:
    """연령대 × 시간대 금액과, 그 연령대 합계 대비 시간대 비율 (연령대마다 합이 100%).

    '알수없음'은 뺀다 (외국인 관광객 전부와 내국인 일부). 그래서 연령 정보가 있는 도민·내국인 관광객 기준이 된다.
    """
    rows = [row for row in age_time_rows if row['age_range'] != UNKNOWN_AGE]
    age_total: dict[str, int] = defaultdict(int)
    for row in rows:
        age_total[row['age_range']] += int(row['amount_million'])
    return [
        AgeTimeItem(age_range=row['age_range'], time_type=row['time_type'], amount_million=int(row['amount_million']),
                    ratio=_ratio(int(row['amount_million']), age_total[row['age_range']]))
        for row in sorted(rows, key=lambda row: (_order_key(AGE_ORDER, row['age_range']),
                                                 _order_key(TIME_ORDER, row['time_type'])))
    ]


def calc_summary(
    time_rows: list[dict], user_age_rows: list[dict], trend_rows: list[dict], user_time_rows: list[dict],
    age_time_rows: list[dict], visitor_type: str | None = None, visitor_share: float | None = None,
) -> Sub4Summary:
    """repository 가 준 합계 행으로 응답 전체를 만든다.

    time_rows:     [{time_type, amount_million}]  (법인 제외 합계)
    user_age_rows: [{user_type, age_range, amount_million}]  원본 유형 그대로 → 여기서 3개 구분으로 묶는다
                   (원본에 없는 조합은 행이 없다 → 그대로 뺀다)
    trend_rows:    [{year_month, amount_million, holiday_count, weekday_holiday_count}]  (법인 제외 합계)
    user_time_rows: [{user_type, time_type, amount_million}]  원본 유형 그대로 → 여기서 3개 구분으로 묶는다
    age_time_rows: [{age_range, time_type, amount_million}]  ('알수없음'은 여기서 뺀다)
    visitor_type:  한 구분만 골랐으면 그 이름(전체면 None). 위 행들은 이미 그 구분으로 좁혀져 있다
    visitor_share: 그 구분이 법인 제외 전체에서 차지하는 비중 (전체면 None)
    ratio 의 분모는 time_rows 합계(법인 제외 전체, 구분을 골랐으면 그 구분 합계)다.
    단, userTime 의 ratio 는 그 구분 합계, ageTime 의 ratio 는 그 연령대 합계가 분모다.
    """
    total = sum(int(row['amount_million']) for row in time_rows)
    user_age_rows = group_user_rows(user_age_rows, 'age_range')

    hourly = [
        HourlyItem(time_type=row['time_type'], amount_million=int(row['amount_million']),
                   ratio=_ratio(int(row['amount_million']), total))
        for row in sorted(time_rows, key=lambda row: _order_key(TIME_ORDER, row['time_type']))
    ]

    user_age = [
        UserAgeItem(user_type=row['user_type'], age_range=row['age_range'],
                    amount_million=int(row['amount_million']), ratio=_ratio(int(row['amount_million']), total))
        for row in sorted(user_age_rows, key=lambda row: (_order_key(USER_ORDER, row['user_type']),
                                                          _order_key(AGE_ORDER, row['age_range'])))
    ]

    # 공휴일 자료가 없는 달: 매출은 그대로 넣고 공휴일 수는 0 으로 보여 준다 (화면 표시 규칙은 팀 결정 대기).
    # 가짜 repository 행에는 holiday_missing 키가 없을 수 있어 .get 으로 읽는다
    trend = [
        TrendItem(year_month=row['year_month'], amount_million=int(row['amount_million']),
                  holiday_count=int(row['holiday_count'] or 0),
                  weekday_holiday_count=int(row['weekday_holiday_count'] or 0))
        for row in sorted(trend_rows, key=lambda row: row['year_month'])
    ]
    holiday_missing_months = {row['year_month'] for row in trend_rows if row.get('holiday_missing', False)}

    kpi = _calc_kpi(hourly, user_age_rows, trend, total, visitor_type, visitor_share, holiday_missing_months)
    return Sub4Summary(hourly=hourly, user_age=user_age, user_time=_calc_user_time(user_time_rows),
                       age_time=_calc_age_time(age_time_rows), trend=trend, kpi=kpi)


def _calc_kpi(
    hourly: list[HourlyItem], user_age_rows: list[dict], trend: list[TrendItem], total: int,
    visitor_type: str | None = None, visitor_share: float | None = None,
    holiday_missing_months: set[str] | None = None,
) -> Sub4Kpi:
    # 금액 큰 순서. 같으면 시간대 순서(오전 → 밤)를 따른다 (sorted 는 안정 정렬)
    ranked = sorted(hourly, key=lambda item: -item.amount_million)
    top_time = ranked[0] if ranked else None
    second_time = ranked[1] if len(ranked) > 1 else None

    by_age: dict[str, int] = defaultdict(int)
    by_user: dict[str, int] = defaultdict(int)
    for row in user_age_rows:
        by_age[row['age_range']] += int(row['amount_million'])
        by_user[row['user_type']] += int(row['amount_million'])
    # 최다 연령대는 '알수없음'(외국인 관광객 결제 대부분)을 빼고 고른다
    known_ages = [age for age in by_age if age != UNKNOWN_AGE]
    top_age = max(known_ages, key=lambda age: (by_age[age], -_order_key(AGE_ORDER, age)), default=None)

    return Sub4Kpi(
        top_time=TopTime(time_type=top_time.time_type, ratio=top_time.ratio) if top_time and total else None,
        second_time=TopTime(time_type=second_time.time_type, ratio=second_time.ratio) if second_time and total else None,
        top_age=TopAge(age_range=top_age, ratio=_ratio(by_age[top_age], total)) if top_age and total else None,
        unknown_age_ratio=_ratio(by_age.get(UNKNOWN_AGE, 0), total),
        # 한 구분만 고르면 도민 비중은 100% 또는 0% 라 의미가 없으므로 null, 대신 visitor_share 를 준다
        resident_ratio=None if visitor_type else _ratio(by_user.get(RESIDENT, 0), total),
        visitor_type=visitor_type,
        visitor_share=visitor_share,
        holiday_gap=_calc_holiday_gap(trend, holiday_missing_months),
    )


def _calc_holiday_gap(trend: list[TrendItem], holiday_missing_months: set[str] | None = None) -> HolidayGap:
    """각 달 금액을 그 해 월평균 = 100 인 지수로 바꾼 뒤, 공휴일 많은 달과 적은 달의 평균을 비교한다.
    연도마다 소비 규모(성장, 코로나)가 달라 금액을 그대로 비교하면 연도 차이가 섞이기 때문이다.
    명절·휴가철 같은 계절 영향은 남아 있으므로 공휴일 효과로 단정하지 않는다.

    holiday_missing_months: 공휴일 자료가 없는 달. 공휴일 수를 0 으로 채웠을 뿐이라 "적은 달"로 세지 않는다.
    그해 월평균(지수의 기준)에는 그대로 넣는다 (매출 자체는 실제 값이므로)."""
    missing = holiday_missing_months or set()
    by_year: dict[str, list[int]] = defaultdict(list)
    for item in trend:
        by_year[item.year_month[:4]].append(item.amount_million)
    year_avg = {year: sum(amounts) / len(amounts) for year, amounts in by_year.items()}

    many: list[float] = []
    few: list[float] = []
    for item in trend:
        avg = year_avg[item.year_month[:4]]
        if not avg or item.year_month in missing:
            continue
        index = item.amount_million / avg * 100
        if item.weekday_holiday_count >= MANY_HOLIDAYS:
            many.append(index)
        elif item.weekday_holiday_count == FEW_HOLIDAYS:
            few.append(index)

    many_index = round(sum(many) / len(many), 1) if many else None
    few_index = round(sum(few) / len(few), 1) if few else None
    return HolidayGap(
        many_index=many_index,
        few_index=few_index,
        gap=round(many_index - few_index, 1) if many_index is not None and few_index is not None else None,
        many_months=len(many),
        few_months=len(few),
    )
