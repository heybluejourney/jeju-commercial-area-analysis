"""sub3 가공 스크립트: 상가(상권)정보 원본을 읍면동 × 업종 소분류 점포 수 CSV 로 만든다.

입력: data/raw/sub3/  (collect.py 가 받은 원본, 고치지 않음)
  - stores_jeju.jsonl                              제주 전체 상가 (한 줄에 한 점포)
  - smallUpjongList.json                           업종 코드표 (대·중·소분류)
  - meta.json                                      기준월(stdrYm), 총 건수
코드표: backend/collectors/common/region.csv      (팀 공통 읍면동 코드표 43개, DB 의 common_region 과 같은 값)
출력: data/processed/sub3/*.csv
  - store_count.csv     기준월 × 읍면동 × 업종 소분류 점포 수 (중복 점포 제외, 중심 테이블)
  - industry.csv        업종 코드표 + 화면 업종 묶음(view_code·view_name) + 분석 구분(segment: general 일반 상권형 / specialized 전문·사무서비스형)
  - stores_quality.csv  점포 한 줄당 한 행: 중복 여부, 건물 단위 점포 수, 품질 플래그 (지도·점검용, 원본 59,100행 전부)

가공 규칙 (결정 근거는 docs/01_서비스기획_아키텍처설계서/sub3.md 와 2026-12-10 리더 결정)
1. 코드는 문자열로 둔다. 읍면동 기준 코드는 행정동 10자리(adm_dong_code)이며 상가정보의 8자리(adongCd)에서
   common/region.csv 의 adm_dong_code8 로 연결한다. 읍면동 코드·이름이 코드표와 다르면 멈춘다(행정구역 개편 감지).
2. 업종은 소상공인 업종 분류(inds*Cd)를 기준으로 한다. KSIC 는 참고용이라 대분류와 달라도 정상이다.
3. 중복: 이름·지점명·필지(lnoCd)·층·호·업종 소분류가 모두 같은 점포는 중복 등록으로 보고 bizesId 가 가장 작은 한 건만 남긴다.
   - 나머지는 is_duplicate=true 로 표시하고 점포 수 집계에서만 뺀다. 원본·stores_quality.csv 에는 남는다.
   - 마스킹 이름(변호사***법률사무소)은 그대로 두고 이름이 완전히 같을 때만 중복이다.
   - 업종만 다른 같은 점포(겸업 등록, 예: 카페 + 요리 주점)는 중복이 아니다. 둘 다 센다.
   - '업소명없음' 같은 대체 이름은 서로 다른 사업체일 수 있어 중복 판정에서 빼고 placeholder_name 플래그만 단다.
4. 영업 중으로 가정한다(원본에 영업 상태 컬럼 없음). 점포 수는 그 가정에서 나온 값이다.
5. 분석 구분(segment): 일반 상권형 = 음식·소매·숙박·수리개인·예술스포츠·교육 + 여행사·자동차 대여업.
   그 외(과학기술·시설관리임대·부동산·보건의료)는 specialized 로 따로 본다.
   쏠림 지수의 분모(전체 점포 수)는 구분 안에서 계산해야 하므로 서비스 단계에서 segment 로 나눠 쓴다.
   화면 업종 묶음(view_code)은 대분류와 같지만, 예외 소분류(여행사·자동차 대여업)만 '여행·렌터카'(N1G)로 따로 묶는다.
   그래서 시설관리·임대는 분리 그룹에 '시설관리·임대(여행·렌터카 제외)', 일반 상권에 '여행·렌터카'로 나뉜다.
6. 건물 단위 좌표: 건물관리번호(bldMngNo)별 점포 수를 building_store_count 로 남기고,
   BUILDING_MIN_STORES 이상이면 building_coord 플래그를 단다(지도에서는 건물당 마커 1개로 묶는 용도).
   읍면동 코드로 집계하므로 점포 수에는 영향이 없다.
7. 규칙 위반은 지우지 않고 quality_flags 에만 남긴다(';' 로 이어 붙임). 단, 집계 키(읍면동·업종 코드)가
   코드표에 없으면 집계할 수 없으므로 멈춘다.
   플래그: placeholder_name, name_whitespace, name_masked, ksic_missing, lno_main_missing,
           floor_suspect(호수로 의심되는 층), coord_out_of_range, code_hierarchy, building_coord
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BACKEND_DIR.parent / 'data' / 'raw' / 'sub3'
OUT_DIR = BACKEND_DIR.parent / 'data' / 'processed' / 'sub3'
REGION_CSV = BACKEND_DIR / 'collectors' / 'common' / 'region.csv'

# 조정할 수 있는 기준값
PLACEHOLDER_NAMES = {'업소명없음'}          # 중복 판정에서 빼는 대체 이름 (정해진 것만. '미정' 2건은 확인 필요)
BUILDING_MIN_STORES = 100                  # 건물 단위 좌표로 보는 건물당 점포 수 (초기값, 분포를 보고 조정)
JEJU_LAT = (33.0, 34.1)                    # 추자도(약 33.95)까지 포함
JEJU_LON = (126.0, 127.1)
FLOOR_SUSPECT_MIN = 60                     # 이 층 이상이면 호수로 의심
GENERAL_LARGE_CODES = {'I2', 'G2', 'I1', 'S2', 'R1', 'P1'}   # 음식·소매·숙박·수리개인·예술스포츠·교육
GENERAL_SMALL_EXCEPTIONS = {'N10501': '여행사', 'N10901': '자동차 대여업'}  # 분리 그룹이지만 일반 상권으로 보는 소분류
EXCEPTION_VIEW_CODE = 'N1G'                # 위 예외 소분류를 화면에서 묶는 업종 묶음 (시설관리·임대에서 따로 뺌)
EXCEPTION_VIEW_NAME = '여행·렌터카'

# 상가정보 API 가 중분류 이름을 잘라서 보내는 경우의 보정 (중분류 코드 → 표시 이름). 소분류 이름은 정상이다.
# 이름 끝 공백만 있는 것이 아니라 단어가 잘려 있어 코드로 지정한다. API 가 고쳐지면 이 표는 비워도 된다.
MIDDLE_NAME_FIXES = {
    'I212': '비알코올 음료점업',            # 원본 '비알코올 ' (카페)
    'M103': '법무관련 서비스업',            # 원본 '법무관련 ' (변호사·법무사 등)
    'S210': '장례식장 및 장의관련 서비스업',  # 원본 '장례식장 ' (장례식장·화장터 등)
}

STORE_COUNT_COLUMNS = ['year_month', 'adm_dong_code', 'industry_code', 'store_count']
INDUSTRY_COLUMNS = ['industry_code', 'industry_name', 'middle_code', 'middle_name', 'large_code', 'large_name',
                    'view_code', 'view_name', 'segment']
QUALITY_COLUMNS = ['bizes_id', 'adm_dong_code', 'industry_code', 'bld_mng_no', 'lat', 'lon',
                   'is_duplicate', 'building_store_count', 'quality_flags']


def read_jsonl(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def write_csv(name, columns, rows):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / name, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    print(f'  {name}: {len(rows):,}행')


def load_region():
    """규칙 1: 팀 공통 코드표를 8자리 코드 기준으로 읽는다."""
    with open(REGION_CSV, encoding='utf-8', newline='') as f:
        return {r['adm_dong_code8']: r for r in csv.DictReader(f)}


def check_regions(stores, region):
    """규칙 1: 상가의 읍면동 코드·이름·시군구가 코드표와 하나라도 다르면 멈춘다."""
    seen = {(s['adongCd'], s['adongNm'], s['signguNm']) for s in stores}
    unknown = sorted(code for code, _, _ in seen if code not in region)
    if unknown:
        raise SystemExit(f'코드표(common/region.csv)에 없는 읍면동 코드입니다: {unknown}')
    for code, name, sigungu in sorted(seen):
        row = region[code]
        if (row['emd_name'], row['sigungu_name']) != (name, sigungu):
            raise SystemExit(f'읍면동 {code} 이름이 코드표와 다릅니다: 상가 {sigungu} {name} / '
                             f'코드표 {row["sigungu_name"]} {row["emd_name"]}. 행정구역 개편을 확인하세요.')
    print(f'  읍면동 코드: 상가 {len(seen)}개 모두 코드표와 코드·이름·시군구 일치')


def segment_of(small_code, large_code):
    """규칙 5: 일반 상권형이면 'general', 아니면 'specialized'."""
    if large_code in GENERAL_LARGE_CODES or small_code in GENERAL_SMALL_EXCEPTIONS:
        return 'general'
    return 'specialized'


def load_industry():
    """규칙 2·5: 소분류 코드표를 읽고 분석 구분을 붙인다."""
    with open(RAW_DIR / 'smallUpjongList.json', encoding='utf-8') as f:
        items = json.load(f)
    return {i['indsSclsCd']: i for i in items}


def check_industries(stores, industries):
    """규칙 2·7: 상가의 업종 코드가 코드표에 없거나 계층·이름이 다르면 멈춘다."""
    for s in stores:
        item = industries.get(s['indsSclsCd'])
        if item is None:
            raise SystemExit(f'업종 코드표에 없는 소분류입니다: {s["indsSclsCd"]} ({s["indsSclsNm"]}), 점포 {s["bizesId"]}')
        if (item['indsMclsCd'], item['indsLclsCd'], item['indsSclsNm']) != (s['indsMclsCd'], s['indsLclsCd'], s['indsSclsNm']):
            raise SystemExit(f'업종 코드표와 상가의 분류·이름이 다릅니다: {s["indsSclsCd"]} 점포 {s["bizesId"]}')


def mark_duplicates(stores):
    """규칙 3: 같은 점포가 중복 등록된 행의 bizesId 집합을 돌려준다."""
    seen, duplicates = set(), set()
    for s in sorted(stores, key=lambda x: x['bizesId']):
        name = s['bizesNm'].strip()          # 전각 공백(　)도 strip 된다
        if name in PLACEHOLDER_NAMES:
            continue
        key = (name, s['brchNm'].strip(), s['lnoCd'], s['flrNo'].strip(), s['hoNo'].strip(), s['indsSclsCd'])
        if key in seen:
            duplicates.add(s['bizesId'])
        else:
            seen.add(key)
    return duplicates


def quality_flags(s, building_count):
    """규칙 7: 점포 한 곳의 품질 플래그 목록."""
    flags = []
    name = s['bizesNm']
    if name.strip() in PLACEHOLDER_NAMES:
        flags.append('placeholder_name')
    if name != name.strip():
        flags.append('name_whitespace')
    if '*' in name:
        flags.append('name_masked')
    if not s['ksicCd']:
        flags.append('ksic_missing')
    if s['lnoMnno'] == '':
        flags.append('lno_main_missing')
    floor = s['flrNo']
    if re.fullmatch(r'\d+', floor) and int(floor) >= FLOOR_SUSPECT_MIN:
        flags.append('floor_suspect')
    if not (JEJU_LAT[0] <= s['lat'] <= JEJU_LAT[1] and JEJU_LON[0] <= s['lon'] <= JEJU_LON[1]):
        flags.append('coord_out_of_range')
    if not (s['adongCd'].startswith(s['signguCd']) and s['ldongCd'].startswith(s['signguCd'])
            and s['lnoCd'].startswith(s['ldongCd']) and s['indsSclsCd'].startswith(s['indsMclsCd'])):
        flags.append('code_hierarchy')
    if building_count >= BUILDING_MIN_STORES:
        flags.append('building_coord')
    return flags


def main():
    print('sub3 가공 시작')
    meta = json.loads((RAW_DIR / 'meta.json').read_text(encoding='utf-8'))
    stores = read_jsonl(RAW_DIR / 'stores_jeju.jsonl')
    if not (meta['totalCount'] == meta['savedCount'] == len(stores)):
        raise SystemExit(f'원본 건수가 맞지 않습니다: meta {meta["totalCount"]}/{meta["savedCount"]}, 파일 {len(stores)}. 다시 수집하세요.')
    print(f'  원본 {len(stores):,}행 (기준월 {meta["stdrYm"]}, meta 건수와 일치)')

    region = load_region()
    check_regions(stores, region)
    industries = load_industry()
    check_industries(stores, industries)

    duplicates = mark_duplicates(stores)
    kept = [s for s in stores if s['bizesId'] not in duplicates]
    print(f'  중복(규칙 3): {len(duplicates):,}행을 집계에서 제외, 집계 대상 {len(kept):,}행')

    building_count = Counter(s['bldMngNo'] for s in kept)

    # 중심 테이블: 읍면동 × 업종 소분류 점포 수
    counts = Counter((region[s['adongCd']]['adm_dong_code'], s['indsSclsCd']) for s in kept)
    count_rows = [[meta['stdrYm'], dong, industry, n] for (dong, industry), n in sorted(counts.items())]
    if sum(counts.values()) != len(stores) - len(duplicates):
        raise SystemExit('집계 합계가 (원본 - 중복)과 다릅니다.')

    industry_rows = []
    for code in sorted(industries):
        i = industries[code]
        if code in GENERAL_SMALL_EXCEPTIONS:
            view_code, view_name = EXCEPTION_VIEW_CODE, EXCEPTION_VIEW_NAME
        else:
            view_code, view_name = i['indsLclsCd'], i['indsLclsNm']
        industry_rows.append([code, i['indsSclsNm'], i['indsMclsCd'],
                              MIDDLE_NAME_FIXES.get(i['indsMclsCd'], i['indsMclsNm'].strip()), i['indsLclsCd'], i['indsLclsNm'],
                              view_code, view_name, segment_of(code, i['indsLclsCd'])])

    quality_rows, flag_counter = [], Counter()
    for s in sorted(stores, key=lambda x: x['bizesId']):
        flags = quality_flags(s, building_count[s['bldMngNo']])
        flag_counter.update(flags)
        quality_rows.append([s['bizesId'], region[s['adongCd']]['adm_dong_code'], s['indsSclsCd'], s['bldMngNo'],
                             s['lat'], s['lon'], 'true' if s['bizesId'] in duplicates else 'false',
                             building_count.get(s['bldMngNo'], 0), ';'.join(flags)])

    print('출력')
    write_csv('store_count.csv', STORE_COUNT_COLUMNS, count_rows)
    write_csv('industry.csv', INDUSTRY_COLUMNS, industry_rows)
    write_csv('stores_quality.csv', QUALITY_COLUMNS, quality_rows)

    print('검증·요약')
    by_sigungu = Counter(s['signguNm'] for s in kept)
    print(f'  시군구별 집계 대상: {dict(by_sigungu)}')
    segment = {c: segment_of(c, industries[c]['indsLclsCd']) for c in industries}
    by_segment = Counter(segment[s['indsSclsCd']] for s in kept)
    print(f'  분석 구분별 점포 수: {dict(by_segment)}')
    print(f'  품질 플래그 건수: {dict(sorted(flag_counter.items()))}')
    placeholders = [s for s in stores if s['bizesNm'].strip() in PLACEHOLDER_NAMES]
    print(f'  대체 이름 점포 {len(placeholders)}건은 중복 판정에서 제외')


if __name__ == '__main__':
    sys.exit(main())
