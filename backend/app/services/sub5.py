"""sub5 제주지역 물가지수 동향 비즈니스 계층 (calc_summary, 인사이트, 질문하기).

설계: docs/01_서비스기획_아키텍처설계서/sub5.md, sub5_DB_ERD.md
핵심 계산은 카드 이용금액(명목)을 소비자물가지수로 나눈 실질 금액의 전년 대비 증감률이다.
    실질 금액 = 명목 금액 ÷ (소비자물가지수 ÷ 100)
카드 자료는 sub1 BC카드(주력)만 쓴다. sub4 카드와 한 계산 안에서 섞지 않는다.
"""

import json
import math
import re
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.common.chat import build_chat_prompt, create_chat_answer
from app.common.insight import create_insight
from app.models.common import CommonRegion
from app.repositories import sub5 as repo
from app.schemas.common import ChatMessage
from app.schemas.sub5 import (
    Correlation,
    DongOption,
    GroupComparison,
    GroupItem,
    Kpi,
    OptionsResult,
    SummaryResult,
    Sub5Condition,
    SurveyPoint,
    SurveyResult,
    YearIndicator,
)

ALL = '전체'
SIGUNGU = ['제주시', '서귀포시']
SOURCE = 'BC카드 개인 소비(제주관광빅데이터플랫폼, sub1 적재). 이상치 제외'
RESIDENT = '도민'
SENTIMENT = '소비자심리지수'
OUTLOOK = '소비지출전망CSI'
SURVEY_INDICATORS = [SENTIMENT, OUTLOOK]
COVID_YEARS = ('2020', '2021')
MIN_COUNT_RANK = 30   # 그룹의 끝 연도 이용건수가 이보다 적으면 순위·AI 프롬프트에서 뺀다(증감률은 보여 주되 "건수 적음")
MIN_COUNT_RATE = 10   # 이보다 적으면 증감률 자체를 내지 않는다(null)
MIN_SENTIMENT_MONTHS = 6  # 연도별 소비자심리 평균은 값이 있는 달이 이만큼 이상일 때만 낸다
MIN_PAIRS = 10          # 상관계수를 내려면 두 값이 모두 있는 달이 이만큼은 있어야 한다
# AI 서버는 프롬프트를 4000자까지만 받는다(넘으면 400 → 502). 여유를 두고 입력(프롬프트)·출력(인사이트·답변)을 모두 3800자 이내로 맞춘다(2026-12-16).
# 집계값은 '이름 값 / 이름 값' 한 줄 문자열로 줄여 공통 build_prompt 의 JSON 들여쓰기에 드는 글자를 아낀다. 숫자와 항목은 줄이지 않는다.
PROMPT_MAX_CHARS = 3800   # 입력(프롬프트) 상한
OUTPUT_MAX_CHARS = 3800   # 출력(인사이트 summary + risks + actions 합계, 질문 답변) 상한
DEFAULT_FROM_YEAR = 2021
DEFAULT_TO_YEAR = 2024

ROLE = '제주 물가·소비 데이터 분석가'
TOPIC = '카드 소비 증감과 물가의 관계(명목 증감을 물가 효과와 실질 증감으로 분해)'
FOCUS = [
    '가장 먼저, 물가를 빼면 결론이 달라지는 해(명목은 늘었는데 실질은 줄었거나, 감소폭이 더 큰 해)를 짚는다.',
    '명목 증감을 물가 효과와 실질 증감으로 나눠서 설명한다.',
    '그룹 간 실질 증감 차이는 물가가 아니라 명목 금액 차이다. 읍면동·업종·방문객 유형에는 제주 전체 물가를 똑같이 적용했다.',
    '외국인 관광객의 큰 증감률은 코로나로 줄었던 작은 기저에서 회복한 효과일 수 있다.',
    '소비자심리는 보조 근거로만 쓴다. 도민 소비와의 관계는 뚜렷하지 않고, 상관은 참고값이며 원인으로 단정하지 않는다.',
    '소비자심리 연도별 값은 \'평균\'이 있는 해만 언급하고, 평균이 없는 해(자료가 적음)는 심리 상태를 말하지 않는다. 시점이 다른 값을 한 문장에 섞지 않는다.',
    '이상치(outlier)를 제외한 기준임을 밝힌다.',
    '답변 분량: summary 는 3문장 이내(350자 안팎), risks·actions 는 각 3개 이내로 항목마다 한 문장(80자 안팎)으로 쓴다. 답변 전체는 1000자 안팎으로 짧게 쓴다(AI 서버가 긴 답을 중간에 끊을 수 있다). 핵심 수치나 결론 한두 군데만 **굵게**(별표 두 개로 감싸기) 표시한다.',
]
LIMITS = [
    '이상치(outlier) 행을 제외한 값이다.',
    '물가지수는 연 단위 제주 전체 값 하나뿐이라 모든 방문객 유형·업종·읍면동에 똑같이 적용했다.',
    '카드 이용금액은 업체 매출이 아니라 제주에서 결제된 BC카드 금액이다(현금·계좌이체·도외 결제 제외).',
    '소비자동향조사(제주)는 값이 있는 달이 45개월뿐이고 2023년 이후는 결측이 많아 해석에 쓰기 어렵다. 상관은 인과가 아니다.',
]


# ---------------------------------------------------------------- 계산 도우미 (DB 와 무관)

def pct_change(current: float | None, previous: float | None) -> float | None:
    """전년 대비 증감률(%). 값이 없거나 이전 값이 0이면 None."""
    if current is None or previous is None or previous == 0:
        return None
    return (current / previous - 1) * 100


def pearson(xs: list[float], ys: list[float]) -> float | None:
    """상관계수. 짝이 MIN_PAIRS 개보다 적거나 한쪽 값이 모두 같으면 None."""
    n = len(xs)
    if n < MIN_PAIRS:
        return None
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    syy = sum((y - mean_y) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def real_amount(amount: float | None, price_index: float | None) -> float | None:
    """명목 금액을 2020년 가격 기준 실질 금액으로 바꾼다. 물가지수가 없으면 None."""
    if amount is None or not price_index:
        return None
    return amount * 100 / price_index


def build_year_rows(amounts: dict[str, float], price: dict[str, float], complete: set[str], years: list[int]) -> list[dict]:
    """연도별 명목·물가·실질 지표. 전년이 카드 12개월 자료가 없는 연도면 증감률은 None."""
    rows = []
    for year in years:
        key, prev = str(year), str(year - 1)
        nominal = amounts.get(key, 0.0)
        prev_nominal = amounts.get(prev, 0.0) if prev in complete else None
        index, prev_index = price.get(key), price.get(prev)
        rows.append({
            'year': key,
            'nominal_amount': nominal,
            'nominal_pct': pct_change(nominal, prev_nominal),
            'price_index': index,
            'price_pct': pct_change(index, prev_index),
            'real_amount': real_amount(nominal, index),
            'real_pct': pct_change(real_amount(nominal, index), real_amount(prev_nominal, prev_index)),
        })
    return rows


def build_group_items(groups: dict[str, dict[str, tuple[float, int]]], price: dict[str, float], complete: set[str],
                      year: int, describe) -> list[GroupItem]:
    """그룹별 끝 연도 증감률. describe(키) → (이름, 시·군 또는 None). 끝 연도 자료가 없는 그룹은 뺀다."""
    key, prev = str(year), str(year - 1)
    items = []
    for group_key, by_year in groups.items():
        if key not in by_year:
            continue
        amount, use_count = by_year[key]
        prev_amount = by_year.get(prev, (0.0, 0))[0] if prev in complete else None
        name, sigungu = describe(group_key)
        hidden = use_count < MIN_COUNT_RATE
        items.append(GroupItem(
            name=name,
            sigungu=sigungu,
            nominal_amount=round(amount),
            use_count=use_count,
            low_count=use_count < MIN_COUNT_RANK,
            nominal_pct=None if hidden else _round(pct_change(amount, prev_amount)),
            real_pct=None if hidden else _round(pct_change(real_amount(amount, price.get(key)), real_amount(prev_amount, price.get(prev)))),
        ))
    items.sort(key=_rank)
    return items


def _rank(item: GroupItem):
    """실질 증감률이 큰 순. 물가가 없으면 명목 증감률로. 이용건수가 적은 그룹과 증감률이 없는 그룹은 맨 뒤. 같으면 이름 가나다순."""
    value = item.real_pct if item.real_pct is not None else item.nominal_pct
    return (item.low_count or value is None, value is None, -(value or 0), item.name)


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


# ---------------------------------------------------------------- 조건 확인

@dataclass
class Filters:
    visitor_type: str | None
    industry: str | None
    dong_codes: list[str] | None


def _not_found(message: str):
    return HTTPException(status_code=404, detail=message)


def _check_years(cond: Sub5Condition, complete: set[str]):
    for year in (cond.from_year, cond.to_year):
        if str(year) not in complete:
            raise _not_found(f'{year}년은 카드 자료가 12개월 모두 있는 연도가 아닙니다. 선택할 수 있는 연도: {", ".join(sorted(complete))}')


def _resolve_filters(session: Session, cond: Sub5Condition, regions: list[CommonRegion]) -> Filters:
    """조건 이름이 DB 에 있는지 확인하고 SQL 에 쓸 값으로 바꾼다. 없는 이름은 404."""
    visitor_type = None
    if cond.visitor_type != ALL:
        if cond.visitor_type not in repo.list_visitor_types(session):
            raise _not_found(f'없는 방문객 유형입니다: {cond.visitor_type}')
        visitor_type = cond.visitor_type

    industry = None
    if cond.industry != ALL:
        if cond.industry not in repo.list_industries(session):
            raise _not_found(f'없는 업종입니다: {cond.industry}')
        industry = cond.industry

    if cond.region != ALL and cond.region not in SIGUNGU:
        raise _not_found(f'없는 시·군입니다: {cond.region}')

    dong_codes = None
    if cond.dong != ALL:
        found = [region for region in regions if region.emd_name == cond.dong]
        if not found:
            raise _not_found(f'없는 읍면동입니다: {cond.dong}')
        if cond.region != ALL and found[0].sigungu_name != cond.region:
            raise _not_found(f'{cond.region}에 없는 읍면동입니다: {cond.dong}')
        dong_codes = [found[0].adm_dong_code]
    elif cond.region != ALL:
        dong_codes = [region.adm_dong_code for region in regions if region.sigungu_name == cond.region]

    return Filters(visitor_type, industry, dong_codes)


# ---------------------------------------------------------------- options

def get_options(session: Session) -> OptionsResult:
    complete = repo.get_complete_card_years(session)
    price = repo.get_price_index(session)
    return OptionsResult(
        years=[int(year) for year in complete],
        price_years=sorted(int(year) for year in price),
        default_from_year=DEFAULT_FROM_YEAR,
        default_to_year=DEFAULT_TO_YEAR,
        visitor_types=repo.list_visitor_types(session),
        industries=repo.list_industries(session),
        regions=[ALL, *SIGUNGU],
        dongs=[DongOption(name=region.emd_name, sigungu=region.sigungu_name) for region in repo.list_regions(session)],
        latest_card_month=repo.get_latest_card_month(session),
        outlier_excluded=True,
    )


# ---------------------------------------------------------------- summary

def calc_summary(session: Session, cond: Sub5Condition) -> SummaryResult:
    """연도별 명목·물가·실질 증감과 그룹별(방문객 유형·업종·읍면동) 비교를 계산한다."""
    complete = set(repo.get_complete_card_years(session))
    _check_years(cond, complete)
    regions = repo.list_regions(session)
    filters = _resolve_filters(session, cond, regions)
    price = repo.get_price_index(session)

    years = [year for year in range(cond.from_year, cond.to_year + 1) if str(year) in complete]
    query_years = [str(cond.from_year - 1)] + [str(year) for year in range(cond.from_year, cond.to_year + 1)]

    main = repo.card_yearly(session, query_years, None, filters.visitor_type, filters.industry, filters.dong_codes).get('전체', {})
    rows = build_year_rows({year: amount for year, (amount, _) in main.items()}, price, complete, years)
    year_indicators = [_to_year_indicator(row) for row in rows]

    compare_years = [str(cond.to_year - 1), str(cond.to_year)]
    region_by_code = {region.adm_dong_code: region for region in regions}

    def describe_dong(code):
        region = region_by_code[code]
        return region.emd_name, region.sigungu_name

    def compare(dimension, visitor_type, industry, dong_codes, describe):
        groups = repo.card_yearly(session, compare_years, dimension, visitor_type, industry, dong_codes)
        return GroupComparison(
            dimension=dimension,
            year=str(cond.to_year),
            items=build_group_items(groups, price, complete, cond.to_year, describe),
        )

    last = year_indicators[-1]
    return SummaryResult(
        outlier_excluded=True,
        source=SOURCE,
        years=year_indicators,
        kpi=Kpi(
            year=last.year,
            nominal_pct=last.nominal_pct,
            price_pct=last.price_pct,
            real_pct=last.real_pct,
        ),
        by_visitor_type=compare('visitorType', None, filters.industry, filters.dong_codes, lambda key: (key, None)),
        by_industry=compare('industry', filters.visitor_type, None, filters.dong_codes, lambda key: (key, None)),
        by_dong=compare('dong', filters.visitor_type, filters.industry, None, describe_dong),
        notes=_summary_notes(cond, last),
    )


def _to_year_indicator(row: dict) -> YearIndicator:
    return YearIndicator(
        year=row['year'],
        nominal_amount=round(row['nominal_amount']),
        nominal_pct=_round(row['nominal_pct']),
        price_index=_round(row['price_index'], 3),
        price_pct=_round(row['price_pct']),
        real_amount=None if row['real_amount'] is None else round(row['real_amount']),
        real_pct=_round(row['real_pct']),
    )


def _summary_notes(cond: Sub5Condition, last: YearIndicator) -> list[str]:
    notes = list(LIMITS[:3])
    if last.price_index is None:
        notes.append(f'{last.year}년은 물가지수가 없어 실질 증감을 계산하지 않았고 명목만 보여 줍니다.')
    notes.append('읍면동·업종 사이의 실질 증감 차이는 물가 차이가 아니라 명목 금액 차이와 같습니다(물가가 모두 같기 때문).')
    notes.append('외국인 관광객의 큰 증감률은 코로나로 줄었던 작은 기저에서 회복한 효과가 큽니다.')
    return notes


# ---------------------------------------------------------------- survey

def get_survey(session: Session) -> SurveyResult:
    """월별 소비자동향과 도민 카드 소비(전년 동월 대비)를 나란히 놓고 상관 참고값을 낸다."""
    monthly = repo.card_monthly(session, RESIDENT)
    yoy = {}
    for year_month, amount in monthly.items():
        previous = f'{int(year_month[:4]) - 1}{year_month[4:]}'
        pct = pct_change(amount, monthly.get(previous))
        if pct is not None:
            yoy[year_month] = pct

    values = {indicator: repo.survey_values(session, indicator) for indicator in SURVEY_INDICATORS}
    points = [
        SurveyPoint(
            year_month=year_month,
            consumer_sentiment=values[SENTIMENT].get(year_month),
            spending_outlook=values[OUTLOOK].get(year_month),
            resident_card_yoy_pct=_round(yoy[year_month]),
        )
        for year_month in sorted(yoy)
    ]

    correlations = []
    for indicator in SURVEY_INDICATORS:
        for scope, excluded in (('전체 기간', ()), ('코로나(2020~2021) 제외', COVID_YEARS)):
            pairs = [(yoy[ym], values[indicator][ym]) for ym in sorted(yoy) if ym in values[indicator] and ym[:4] not in excluded]
            r = pearson([x for x, _ in pairs], [y for _, y in pairs])
            correlations.append(Correlation(indicator=indicator, scope=scope, n=len(pairs), r=_round(r, 2)))

    return SurveyResult(
        outlier_excluded=True,
        points=points,
        correlations=correlations,
        notes=[
            '소비자동향조사는 제주 거주자 설문이라 도민 소비와 비교합니다.',
            '값이 없는 달은 null이며 상관은 두 값이 모두 있는 달만으로 계산합니다.',
            '상관은 표본이 작은 참고값이고 인과가 아닙니다. 관계가 뚜렷하지 않을 수 있습니다.',
            LIMITS[0],
        ],
    )


# ---------------------------------------------------------------- 인사이트·질문하기

def _conditions(cond: Sub5Condition) -> dict:
    return {
        '기간': f'{cond.from_year}~{cond.to_year}년',
        '방문객 유형': cond.visitor_type,
        '업종': cond.industry,
        '시·군': cond.region,
        '읍면동': cond.dong,
    }


def _signed(value: float | None) -> str:
    return '없음' if value is None else f'{value:+.1f}%'


def _group_text(comparison: GroupComparison, limit: int | None = None) -> str:
    """그룹 비교를 '이름 이용금액 명목 실질 / …' 한 줄로 만든다. limit 이 있으면 상위·하위 각 limit 곳만."""
    items = comparison.items
    skipped = 0
    if limit is not None:   # 상·하위 순위에는 이용건수가 적은 그룹을 넣지 않는다(적은 건수의 큰 증감률이 순위 맨 위로 올라오는 것을 막음)
        ranked = [item for item in items if not item.low_count]
        skipped = len(items) - len(ranked)
        items = ranked[:limit] + ranked[-limit:] if len(ranked) > limit * 2 else ranked
    texts = []
    for item in items:
        note = ''
        if item.nominal_pct is None:
            note = ' [이용건수가 적어 증감률 생략]'
        elif item.low_count:
            note = ' [이용건수 적음]'
        texts.append(f'{item.name} {item.nominal_amount / 1e8:.1f}억(명목 {_signed(item.nominal_pct)} 실질 {_signed(item.real_pct)}){note}')
    if skipped:
        texts.append(f'(이용건수가 {MIN_COUNT_RANK}건 미만이라 순위에서 뺀 곳 {skipped}곳)')
    return ' / '.join(texts)


def sentiment_yearly(values: dict[str, float], years: list[str], min_months: int = MIN_SENTIMENT_MONTHS) -> list[dict]:
    """연도별 소비자심리지수 요약. 값이 있는 달이 min_months 보다 적으면 평균을 내지 않는다."""
    rows = []
    for year in years:
        months = [value for year_month, value in values.items() if year_month[:4] == year]
        enough = len(months) >= min_months
        rows.append({
            '연도': year,
            '값이 있는 달 수': len(months),
            '평균': round(sum(months) / len(months), 1) if enough else None,
            '비고': '' if enough else f'값이 있는 달이 {len(months)}개월뿐이라 평균을 내지 않음',
        })
    return rows


def _sentiment_text(rows: list[dict]) -> str:
    return ' / '.join(
        f'{row["연도"]}년 {row["평균"]}({row["값이 있는 달 수"]}개월)' if row['평균'] is not None
        else f'{row["연도"]}년 평균 없음({row["값이 있는 달 수"]}개월뿐)'
        for row in rows
    )


def build_insight_summary(summary: SummaryResult, survey: SurveyResult, sentiment: dict[str, float] | None = None) -> dict:
    """AI 프롬프트에 넣을 집계값. 원본 행 없이 증감률·그룹별 값·상관만 담고, 값은 한 줄 문자열로 줄인다."""
    return {
        '카드 자료': summary.source,
        '연도별(명목·물가·실질 증감률)': ' / '.join(
            f'{year.year}년 명목 {_signed(year.nominal_pct)} 물가 {_signed(year.price_pct)} 실질 {_signed(year.real_pct)}'
            for year in summary.years
        ),
        '방문객 유형별(끝 연도, 이용금액 명목·실질 증감률)': _group_text(summary.by_visitor_type),
        '업종별': _group_text(summary.by_industry),
        '읍면동별(실질 증감률 상위·하위 각 3곳)': _group_text(summary.by_dong, limit=3),
        '소비자심리지수 연도별 평균(값이 있는 달 기준, 100=장기 평균)': _sentiment_text(
            sentiment_yearly(sentiment or {}, [year.year for year in summary.years])
        ),
        '도민 소비와 소비자동향 상관(참고, 인과 아님)': ' / '.join(
            f'{c.indicator} {c.scope} {"없음" if c.r is None else c.r}({c.n}개월)' for c in survey.correlations
        ),
        '한계': ' '.join(LIMITS),
    }


def _prompt_data(session: Session, cond: Sub5Condition) -> tuple[dict, dict]:
    """인사이트·질문하기 공통 근거: summary 와 같은 조건의 집계 + 소비자동향. 없는 조건은 AI 호출 전에 404."""
    data = build_insight_summary(calc_summary(session, cond), get_survey(session), repo.survey_values(session, SENTIMENT))
    return data, _conditions(cond)


def fit_chat_messages(data: dict, conditions: dict, messages: list[dict]) -> list[dict]:
    """질문하기 프롬프트가 PROMPT_MAX_CHARS 를 넘으면 오래된 대화부터 덜어낸다. 마지막 질문은 늘 남긴다."""
    messages = list(messages)
    while len(messages) > 1 and len(build_chat_prompt(ROLE, TOPIC, data, messages, conditions)) > PROMPT_MAX_CHARS:
        messages.pop(0)
    return messages


def _cut(text: str, limit: int) -> str:
    """limit 자를 넘으면 잘라 끝에 '…' 를 붙인다(결과도 limit 자 이내)."""
    text = text or ''
    if len(text) <= limit:
        return text
    return text[:limit - 1] + '…' if limit > 0 else ''


_STR = r'"((?:[^"\\]|\\.)*)"'   # JSON 문자열 하나(따옴표 짝이 맞는 것만)


def salvage_truncated_insight(result: dict) -> dict:
    """AI 서버가 JSON 을 중간에 끊어 보낸 경우(parsed=false), 끝까지 쓴 부분만 살려 parsed=true 로 돌려준다.

    summary 가 온전히 있어야 살린다. risks·actions 는 따옴표가 닫힌 항목만 남기고 끊긴 마지막 항목은 버린다.
    살릴 수 없으면(JSON 이 아니거나 summary 가 끊김) 그대로 돌려준다.
    """
    if result.get('parsed'):
        return result
    raw = result.get('summary') or ''
    start = raw.find('{')
    match = re.search(r'"summary"\s*:\s*' + _STR, raw[start:]) if start >= 0 else None
    if not match:
        return result

    def _load(text: str) -> str:
        try:
            return json.loads(f'"{text}"')
        except ValueError:
            return text

    def _items(key: str, next_key: str | None) -> list[str]:
        found = re.search(rf'"{key}"\s*:\s*\[', raw)
        if not found:
            return []
        end = raw.find(f'"{next_key}"', found.end()) if next_key else -1
        body = raw[found.end():end if end >= 0 else len(raw)]
        return [_load(item) for item in re.findall(_STR, body)]

    return {'summary': _load(match.group(1)).strip(), 'risks': _items('risks', 'actions'), 'actions': _items('actions', None), 'parsed': True}


def fit_insight_output(result: dict, limit: int = OUTPUT_MAX_CHARS) -> dict:
    """인사이트 출력(summary + risks + actions 글자 수 합계)을 limit 자 이내로 맞춘다.

    FOCUS 로 분량을 정해 두어 보통은 수백 자라 그대로 돌려준다. JSON 이 아니어서 원문이 summary 에 들어온 경우
    (parsed=false) 등 길게 온 답만 summary → risks → actions 순서로 남은 글자 안에서 자른다.
    """
    budget = limit
    summary = _cut(result.get('summary', ''), budget)
    budget -= len(summary)
    fitted = {}
    for key in ('risks', 'actions'):
        items = []
        for item in result.get(key, []):
            if budget <= 0:
                break
            item = _cut(item, budget)
            items.append(item)
            budget -= len(item)
        fitted[key] = items
    return {**result, 'summary': summary, **fitted}


def build_rule_insight(summary: SummaryResult) -> dict:
    """AI 서버를 쓸 수 없을 때 보여 줄 요약. 집계값을 정해진 문장 틀에 넣을 뿐이며 원인을 해석하지 않는다."""
    years = summary.years
    last = summary.kpi
    if years and last.real_pct is not None:
        sentences = [f'{years[0].year}~{years[-1].year}년 카드 이용금액(이상치 제외)은 {last.year}년에 명목 {_signed(last.nominal_pct)}, '
                     f'물가 {_signed(last.price_pct)}, 실질 {_signed(last.real_pct)} 변했습니다.']
    elif years:
        sentences = [f'{years[0].year}~{years[-1].year}년 카드 이용금액(이상치 제외)은 {last.year}년에 명목 {_signed(last.nominal_pct)} 변했습니다. '
                     '이 해는 물가지수가 없어 실질 증감을 계산하지 못했습니다.']
    else:
        sentences = ['조회 기간에 계산할 수 있는 연도가 없습니다.']
    flipped = [row.year for row in years if row.nominal_pct is not None and row.real_pct is not None
               and row.nominal_pct > 0 > row.real_pct]
    declined = [f'{row.year}년 {_signed(row.real_pct)}' for row in years if row.real_pct is not None and row.real_pct < 0]
    if flipped:
        sentences.append(f'{", ".join(flipped)}년은 명목으로는 늘었지만 물가를 빼면 줄었습니다.')
    risks = []
    if declined:
        risks.append(f'실질 증감이 마이너스인 해: {", ".join(declined)}.')
    for title, comparison in (('방문객 유형', summary.by_visitor_type), ('업종', summary.by_industry)):
        ranked = [item for item in comparison.items if item.real_pct is not None and not item.low_count]
        if ranked and ranked[-1].real_pct < 0:
            low = ranked[-1]
            risks.append(f'{title} 중 {comparison.year}년 실질 증감이 가장 낮은 곳은 {low.name}({_signed(low.real_pct)})입니다.')
    risks.append('물가지수는 제주 전체 연 단위 값 하나라 방문객 유형·업종·읍면동 차이는 물가가 아니라 명목 금액 차이입니다.')
    actions = []
    if declined:
        actions.append('실질 증감이 줄어든 해와 그룹을 화면의 연도별·그룹별 차트에서 함께 확인하세요.')
    actions.append('AI 서버가 연결되면 「다시 만들기」를 눌러 AI 분석을 받아 보세요.')
    return {'summary': ' '.join(sentences), 'risks': risks[:3], 'actions': actions, 'parsed': True, 'fallback': True}


async def get_insight(session: Session, cond: Sub5Condition) -> dict:
    data, conditions = _prompt_data(session, cond)
    try:
        return {**fit_insight_output(salvage_truncated_insight(await create_insight(ROLE, TOPIC, data, conditions, FOCUS))), 'fallback': False}
    except HTTPException as error:
        if error.status_code != 502:
            raise
        return build_rule_insight(calc_summary(session, cond))   # AI 서버 장애(토큰·네트워크·한도 초과)여도 규칙 요약은 보여 준다


async def get_chat(session: Session, cond: Sub5Condition, messages: list[ChatMessage]) -> str:
    data, conditions = _prompt_data(session, cond)
    fitted = fit_chat_messages(data, conditions, [message.model_dump() for message in messages])
    return _cut(await create_chat_answer(ROLE, TOPIC, data, fitted, conditions), OUTPUT_MAX_CHARS)
