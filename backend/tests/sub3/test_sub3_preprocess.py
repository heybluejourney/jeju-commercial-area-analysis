"""sub3 가공 규칙 단위 테스트 (collectors/sub3/preprocess.py).

작은 가짜 점포로 함수를 직접 부른다. data/ 폴더(원본·가공 결과)와 DB 는 필요 없다(data/ 는 git 에 없다).
실행 (저장소 루트에서): python -m pytest backend/tests/sub3/test_sub3_preprocess.py -v
"""

import pytest

from collectors.sub3 import preprocess


def store(**kwargs):
    """규칙 위반이 없는 기본 점포(상가정보 원본 필드 이름). 테스트마다 바꿀 필드만 넘긴다."""
    base = {
        'bizesId': 'B1', 'bizesNm': '가게', 'brchNm': '', 'lnoCd': '5011025000100010000', 'flrNo': '1', 'hoNo': '',
        'indsSclsCd': 'I21201', 'indsMclsCd': 'I212', 'indsLclsCd': 'I2', 'indsSclsNm': '카페',
        'ksicCd': 'I56221', 'lnoMnno': '1', 'lat': 33.5, 'lon': 126.5,
        'adongCd': '50110250', 'signguCd': '50110', 'ldongCd': '5011025000',
    }
    return {**base, **kwargs}


# ---------------------------------------------------------------- 규칙 3: 중복

def test_same_store_registered_twice_is_duplicate():
    stores = [store(bizesId='B1'), store(bizesId='B2')]
    assert preprocess.mark_duplicates(stores) == {'B2'}   # bizesId 순으로 먼저 나온 한 곳만 남긴다


def test_different_industry_same_place_is_not_duplicate():
    """업종만 다른 겸업 등록(카페 + 요리 주점)은 둘 다 센다."""
    stores = [store(bizesId='B1'), store(bizesId='B2', indsSclsCd='I21101')]
    assert preprocess.mark_duplicates(stores) == set()


def test_placeholder_name_is_never_duplicate():
    """'업소명없음'은 서로 다른 사업체일 수 있어 같아도 중복으로 보지 않는다."""
    stores = [store(bizesId='B1', bizesNm='업소명없음'), store(bizesId='B2', bizesNm='업소명없음')]
    assert preprocess.mark_duplicates(stores) == set()


def test_masked_names_are_compared_as_is():
    """마스킹 이름은 글자 그대로 비교한다: 같으면 중복, 다르면 아니다."""
    same = [store(bizesId='B1', bizesNm='변호사***법률사무소'), store(bizesId='B2', bizesNm='변호사***법률사무소')]
    other = [store(bizesId='B1', bizesNm='변호사***법률사무소'), store(bizesId='B2', bizesNm='변호사***사무소')]
    assert preprocess.mark_duplicates(same) == {'B2'}
    assert preprocess.mark_duplicates(other) == set()


def test_whitespace_around_name_is_ignored_and_floor_or_branch_differences_split():
    stores = [store(bizesId='B1'), store(bizesId='B2', bizesNm=' 가게　'),      # 앞뒤·전각 공백만 다름 → 중복
              store(bizesId='B3', flrNo='2'), store(bizesId='B4', brchNm='2호점')]   # 층·지점명이 다름 → 중복 아님
    assert preprocess.mark_duplicates(stores) == {'B2'}


# ---------------------------------------------------------------- 규칙 5: 분석 구분

@pytest.mark.parametrize('large', ['I2', 'G2', 'I1', 'S2', 'R1', 'P1'])
def test_general_large_codes_are_general(large):
    assert preprocess.segment_of('X00000', large) == 'general'


@pytest.mark.parametrize('large', ['M1', 'N1', 'L1', 'Q1'])
def test_other_large_codes_are_specialized(large):
    assert preprocess.segment_of('X00000', large) == 'specialized'


def test_travel_agency_and_car_rental_move_to_general():
    """대분류는 시설관리·임대(N1)지만 여행사·자동차 대여업은 일반 상권형이다. 다른 N1 소분류는 그대로 전문·사무서비스형."""
    assert preprocess.segment_of('N10501', 'N1') == 'general'
    assert preprocess.segment_of('N10901', 'N1') == 'general'
    assert preprocess.segment_of('N10999', 'N1') == 'specialized'   # 기타 운송장비 대여업(2026-12-17 확정)


# ---------------------------------------------------------------- 규칙 7: 품질 플래그

def test_clean_store_has_no_flags():
    assert preprocess.quality_flags(store(), building_count=1) == []


@pytest.mark.parametrize('changes, flag', [
    ({'bizesNm': '업소명없음'}, 'placeholder_name'),
    ({'bizesNm': '가게 '}, 'name_whitespace'),
    ({'bizesNm': '변호사***사무소'}, 'name_masked'),
    ({'ksicCd': ''}, 'ksic_missing'),
    ({'lnoMnno': ''}, 'lno_main_missing'),
    ({'flrNo': '60'}, 'floor_suspect'),
    ({'lat': 40.0}, 'coord_out_of_range'),
    ({'adongCd': '51110250'}, 'code_hierarchy'),
])
def test_each_quality_flag(changes, flag):
    assert flag in preprocess.quality_flags(store(**changes), building_count=1)


def test_floor_below_threshold_and_text_floor_are_not_suspect():
    assert 'floor_suspect' not in preprocess.quality_flags(store(flrNo='59'), 1)
    assert 'floor_suspect' not in preprocess.quality_flags(store(flrNo='B1'), 1)


def test_building_coord_flag_at_threshold():
    below = preprocess.BUILDING_MIN_STORES - 1
    assert 'building_coord' not in preprocess.quality_flags(store(), below)
    assert 'building_coord' in preprocess.quality_flags(store(), preprocess.BUILDING_MIN_STORES)


# ---------------------------------------------------------------- 코드표 대조 (어긋나면 멈춘다)

REGION = {'50110250': {'emd_name': '한림읍', 'sigungu_name': '제주시', 'adm_dong_code': '5011025000'}}


def test_region_check_passes_when_matching(capsys):
    preprocess.check_regions([store(adongNm='한림읍', signguNm='제주시')], REGION)


def test_region_check_stops_on_unknown_code():
    with pytest.raises(SystemExit, match='코드표'):
        preprocess.check_regions([store(adongCd='99999999', adongNm='새동', signguNm='제주시')], REGION)


def test_region_check_stops_on_renamed_dong():
    with pytest.raises(SystemExit, match='행정구역 개편'):
        preprocess.check_regions([store(adongNm='바뀐이름', signguNm='제주시')], REGION)


INDUSTRIES = {'I21201': {'indsMclsCd': 'I212', 'indsLclsCd': 'I2', 'indsSclsNm': '카페'}}


def test_industry_check_passes_when_matching():
    preprocess.check_industries([store()], INDUSTRIES)


def test_industry_check_stops_on_unknown_or_changed_industry():
    with pytest.raises(SystemExit, match='코드표에 없는'):
        preprocess.check_industries([store(indsSclsCd='Z99999')], INDUSTRIES)
    with pytest.raises(SystemExit, match='다릅니다'):
        preprocess.check_industries([store(indsSclsNm='바뀐이름')], INDUSTRIES)
