"""sub5가 읽는 적재 데이터의 정합성 테스트 (실제 DB 읽기 전용, AI 서버 불필요).

실행 (저장소 루트): python -m pytest backend/tests/sub5/test_sub5_integrity.py -v
DB 가 없으면 건너뛴다. 기댓값을 숫자로 적지 않고 관계식으로 확인하므로, 데이터를 다시 받아 적재해도 그대로 통과해야 한다.
카드 자료는 sub1 이 적재한 테이블이라 읽기만 한다.
"""

from sqlalchemy import func, select, text

from app.models.sub5 import Sub5ConsumerSurveyMonthly as Survey, Sub5PriceIndexYearly as Price
from app.repositories import sub5 as repo
from app.repositories.sub5 import CARD


def test_every_card_dong_is_in_common_region(session):
    """카드 자료의 행정동 코드는 모두 공통 코드표 common_region 에 있다(없으면 읍면동 비교에서 이름을 못 붙인다)."""
    missing = session.execute(text(
        'SELECT DISTINCT adm_dong_code FROM sub1_card_consumption_monthly '
        'WHERE adm_dong_code IS NOT NULL AND adm_dong_code NOT IN (SELECT adm_dong_code FROM common_region)'
    )).scalars().all()
    assert missing == []


def test_complete_card_years_have_twelve_months(session):
    """12개월 자료가 모두 있다고 한 연도는 실제로 서로 다른 12개 달이 있다."""
    complete = repo.get_complete_card_years(session)
    assert complete
    for year in complete:
        months = session.scalar(select(func.count(func.distinct(CARD.c.year_month))).where(func.left(CARD.c.year_month, 4) == year))
        assert months == 12, year


def test_region_totals_add_up_to_all(session):
    """제주시 + 서귀포시 = 전체 (시·군 조건이 빠뜨리는 읍면동이 없다)."""
    regions = repo.list_regions(session)
    years = repo.get_complete_card_years(session)
    total = repo.card_yearly(session, years)['전체']
    by_region = {}
    for sigungu in {region.sigungu_name for region in regions}:
        codes = [region.adm_dong_code for region in regions if region.sigungu_name == sigungu]
        for year, (amount, _) in repo.card_yearly(session, years, dong_codes=codes)['전체'].items():
            by_region[year] = by_region.get(year, 0) + amount
    for year in years:
        assert by_region[year] == total[year][0], year


def test_visitor_type_and_industry_totals_add_up_to_all(session):
    """방문객 유형별 합, 업종별 합은 각각 전체와 같다(유형·업종이 비어 있는 행이 없다)."""
    years = repo.get_complete_card_years(session)
    total = repo.card_yearly(session, years)['전체']
    for group in ['visitorType', 'industry']:
        grouped = repo.card_yearly(session, years, group)
        for year in years:
            assert sum(by_year[year][0] for by_year in grouped.values() if year in by_year) == total[year][0], (group, year)


def test_price_index_is_complete_and_positive(session):
    """물가지수는 연속된 연도로 있고 모두 양수이며, 기준 연도(2020)는 100이다."""
    price = repo.get_price_index(session)
    years = sorted(int(year) for year in price)
    assert years == list(range(years[0], years[-1] + 1))
    assert all(value > 0 for value in price.values())
    assert price['2020'] == 100.0


def test_survey_has_no_duplicate_rows_and_values_are_plausible(session):
    """소비자동향 행은 (월, 지표, 통계종류)마다 하나뿐이고, 지수 값은 0보다 크고 300보다 작다."""
    duplicates = session.execute(
        select(Survey.year_month, Survey.indicator, Survey.stat_type)
        .group_by(Survey.year_month, Survey.indicator, Survey.stat_type)
        .having(func.count() > 1)
    ).all()
    assert duplicates == []
    values = session.scalars(select(Survey.value).where(Survey.stat_type == repo.SURVEY_STAT_TYPE)).all()
    assert values and all(0 < value < 300 for value in values)
