"""sub2 원본 데이터 정제·가공.

sub2 범위는 내비게이션 도착(유입), 도민 외식(음식점 세부·외식물가)이다.
sub1 데이터(BC카드 소비, SKT 유동인구)와 결합하는 분석과 지표 계산은 여기서 하지 않고
DB에 적재한 뒤 조회 단계(repositories/services)에서 한다.

입력: data/raw/sub2/
    - 내비게이션 도착 데이터_*.csv       월 × 목적지, 관광객·도민 도착 수 (2026-01~10)
    - 제주 소비 음식점 세부_*.csv       월 × 음식점 세부업종 도민 소비금액, 지역 구분 없음 (2026-01~10)
    - mois_dining_price/*.json          행안부 외식비(개인서비스) 원본, collect_dining_price.py 로 수집
                                        (월 × 시도 16개 × 메뉴 9개 가격, 원본은 2011-09~)

    - backend/collectors/common/region.csv  팀 공통 읍면동 코드표 (common_region 원본)

출력: data/processed/sub2/ (CSV 컬럼 = 테이블 컬럼, 설계는 docs/01_서비스기획_아키텍처설계서/sub2_DB_ERD.md)
    - dong_exclude.csv           지표 계산에서 뺄 읍면동과 사유 (추자면·우도면)
    - nav_arrival_monthly.csv    월 × 읍면동 × 방문객 유형 내비 도착 수
    - dining_industry.csv        음식점 세부업종 코드표 (19개)
    - dining_spend_monthly.csv   월 × 음식점 세부업종 도민 외식 소비금액
    - dining_menu_industry.csv   외식물가 메뉴 → 음식점 세부업종 연결표 (제안안)
    - price_region.csv           외식물가 시도 코드표 (16개)
    - dining_price_monthly.csv   월 × 시도 × 메뉴 외식 가격

가공 규칙
    1. 읍면동은 팀 공통 코드표(common_region)의 행정동 코드 10자리(adm_dong_code)로 바꿔 쓴다.
       내비 원본 8자리 코드(예: 39010110)는 common_region.ijto_code8과 같다.
       코드표에 없거나 읍면동명이 다른 코드가 나오면 멈춘다. 시군구·읍면동명은 DB에서 common_region으로 찾는다.
    2. 추자면·우도면은 배로 들어가는 섬이라 내비(차량) 도착이 거의 없어 지수가 왜곡된다.
       도착 행은 남기고 dong_exclude.csv에 사유를 적는다. 도착을 분모로 쓰는 지표는 DB 조회 단계에서 뺀다.
    3. 내비게이션 도착은 목적지 단위를 월 × 읍면동 × 도민/관광객으로 합산한다.
       도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다(원본 약 3% 행은 둘의 합이 도착건수와 다름).
       내비 이용자 표본이라 실제 방문자 수가 아니며, 지역끼리 비교하는 상대 지표로 쓴다.
    4. 음식점 세부는 도민·개인 데이터만 있고 지역 컬럼이 없다. 같은 월·업종에 행이 여러 개(최대 191개)
       있으므로 월 × 세부업종으로 합산한다. 다른 구분 값(관광객, 법인 등)이 들어오면 멈춘다.
       업종코드는 원본 그대로 문자열로 둔다(제과점업은 원본이 4자리 '5615').
    5. 외식물가는 행안부 원본(월 × 시도 × 메뉴)을 그대로 쓴다. 제주와 다른 시도를 비교할 수 있도록
       시도 16개를 모두 남긴다(세종은 충남에 포함). 같은 월·시도·메뉴를 여러 번 받았으면 나중 값을 쓴다.
       시도 이름은 코드표(price_region.csv)로 빼고, 가격은 시도 코드·메뉴 코드로만 남긴다.
       기간은 DINING_PRICE_START(2026-01)부터 쓴다. 올해 가격 비교만 하기로 정했다.
       (과거 값에는 이상치가 있다: 2011-09 제주 삼계탕 4,000원, 2020-01 제주 짜장면·칼국수가 다른 메뉴 값과 같음)
       원본은 2011-09부터 그대로 보관하므로 시작 시점을 바꿀 때 다시 받을 필요가 없다.
       음식점 세부업종과 비교할 수 있도록
       한국표준산업분류(KSIC) 기준으로 메뉴 → 세부업종 연결표를 만든다.
       이 연결표는 팀 확정 전 제안안이다 (CLAUDE.md 확인 필요 목록 3번).

실행: 저장소 루트에서 python backend/collectors/sub2/preprocess.py
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_dining_price import ITEMS as DINING_PRICE_MENUS, read_raw_prices  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub2'
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub2'
COMMON_REGION_PATH = ROOT_DIR / 'backend' / 'collectors' / 'common' / 'region.csv'

# 내비게이션 도착 (유입)
NAV_PATTERN = '내비게이션 도착 데이터_*.csv'

# 도민 외식
DINING_SPEND_PATTERN = '제주 소비 음식점 세부_*.csv'
DINING_PRICE_START = '202601'
DINING_USER_TYPE = '개인'
DINING_VISITOR_TYPE = '도민'

# 외식물가 메뉴 → 음식점 세부업종 코드 (KSIC 기준 제안안, 팀 확정 전)
# 메뉴 이름은 행안부 원본 그대로 쓴다 (collect_dining_price.ITEMS).
MENU_INDUSTRY = {
    '김밥': ('56191', '김밥 전문점은 간이 음식점업으로 분류. 2016-12까지는 1인분, 2017-01부터 1줄'),
    '비빔밥': ('56111', ''),
    '김치찌개 백반': ('56111', ''),
    '냉면': ('56112', ''),
    '칼국수': ('56112', ''),
    '삼겹살 환산 전': ('56113', '판매 단위 그대로(100~250g)의 가격'),
    '삼겹살 환산 후': ('56113', '200g으로 환산한 가격. 메뉴끼리 비교할 때는 이 값을 쓴다'),
    '삼계탕': ('56113', '삼계탕 전문점은 육류요리 전문점으로 분류'),
    '짜장면': ('56121', ''),
}

# 내비 컬럼 → 방문객 유형
NAV_COLUMNS = {
    '도민 도착 수': '도민',
    '관광객 도착 수': '관광객',
}

# 지수 계산에서 제외할 읍면동 (읍면동명 → 사유)
EXCLUDED_DONGS = {
    '추자면': '섬 지역: 차량 도착이 거의 없어 지수 왜곡',
    '우도면': '섬 지역: 차량 반입 제한으로 지수 왜곡',
}


def find_raw_file(pattern, sub_dir=''):
    directory = RAW_DIR / sub_dir
    files = sorted(directory.glob(pattern))
    if len(files) != 1:
        raise FileNotFoundError(f'{directory}에서 {pattern} 파일을 1개 찾아야 하는데 {len(files)}개를 찾았습니다.')
    return files[0]


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(name, fieldnames, rows):
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    path = PROCESSED_DIR / name
    with open(path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f'  저장: {path.relative_to(ROOT_DIR)} ({len(rows):,}행)')


def build_dong_map(nav_rows):
    """내비 8자리 코드 → 공통 코드표 행정동 코드(adm_dong_code) 대응표를 만든다.

    내비 코드가 common_region.ijto_code8에 없거나 읍면동명이 다르면 멈춘다.
    """
    regions = {row['ijto_code8']: row for row in read_csv(COMMON_REGION_PATH)}

    nav_names = {}
    for row in nav_rows:
        code = row['읍면동코드'].strip()
        name = row['읍면동명'].strip()
        if nav_names.setdefault(code, name) != name:
            raise ValueError(f'읍면동코드 {code}의 이름이 둘 이상입니다: {nav_names[code]}, {name}')

    dong_map = {}
    for code, name in sorted(nav_names.items()):
        region = regions.get(code)
        if region is None:
            raise ValueError(f'공통 코드표(common_region)에 없는 내비 읍면동 코드: {code} {name}')
        if region['emd_name'] != name:
            raise ValueError(f"내비 읍면동 {code}의 이름이 공통 코드표와 다릅니다: {name} ↔ {region['emd_name']}")
        dong_map[code] = region
    print(f'  확인: 내비 읍면동 {len(dong_map)}개가 모두 공통 코드표와 일치 (공통 코드표 {len(regions)}개)')
    return dong_map


def build_dong_exclude(dong_map):
    """지표 계산에서 뺄 읍면동(추자면·우도면)과 사유를 행정동 코드로 정리한다."""
    by_name = {region['emd_name']: region['adm_dong_code'] for region in dong_map.values()}
    missing = set(EXCLUDED_DONGS) - set(by_name)
    if missing:
        raise ValueError(f'제외할 읍면동이 내비 데이터에 없습니다: {missing}')
    return [
        {'adm_dong_code': by_name[name], 'exclude_reason': reason}
        for name, reason in sorted(EXCLUDED_DONGS.items(), key=lambda item: by_name[item[0]])
    ]


def build_nav_arrival(nav_rows, dong_map):
    """목적지 단위 내비 도착을 월 × 읍면동 × 방문객 유형으로 합산한다.

    도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다.
    원본의 약 3% 행은 두 값을 더해도 도착건수와 맞지 않기 때문이다.
    """
    arrival = defaultdict(int)
    for row in nav_rows:
        adm_dong_code = dong_map[row['읍면동코드'].strip()]['adm_dong_code']
        for column, visitor_type in NAV_COLUMNS.items():
            arrival[(row['주행일자(YYYYMM)'], adm_dong_code, visitor_type)] += int(row[column])

    return [
        {
            'year_month': year_month,
            'adm_dong_code': adm_dong_code,
            'visitor_type': visitor_type,
            'arrival_count': count,
        }
        for (year_month, adm_dong_code, visitor_type), count in sorted(arrival.items())
    ]


def build_dining_spend(dining_rows):
    """음식점 세부 데이터를 업종 코드표와 월 × 세부업종 도민 외식 소비로 정리한다."""
    industry_names = {}
    spend = defaultdict(int)
    for row in dining_rows:
        if row['사용자 구분'] != DINING_USER_TYPE or row['관광객 구분'] != DINING_VISITOR_TYPE:
            raise ValueError(f"음식점 세부에 도민·개인이 아닌 행이 있습니다: {row['사용자 구분']}, {row['관광객 구분']}")
        code = row['업종코드'].strip()
        name = row['세부업종명'].strip()
        if industry_names.setdefault(code, name) != name:
            raise ValueError(f'업종코드 {code}의 이름이 둘 이상입니다: {industry_names[code]}, {name}')
        spend[(row['기준년월(YYYYMM)'], code)] += int(row['소비금액'])

    if len(set(industry_names.values())) != len(industry_names):
        raise ValueError('세부업종명 하나에 업종코드가 둘 이상입니다.')

    industries = [
        {'industry_code': code, 'industry_name': name}
        for code, name in sorted(industry_names.items())
    ]
    monthly = [
        {'year_month': year_month, 'industry_code': code, 'spend_amount': amount}
        for (year_month, code), amount in sorted(spend.items())
    ]
    return industries, monthly


def build_dining_price(raw_prices, industries):
    """행안부 외식물가를 시도 코드표, 월 × 시도 × 메뉴 가격, 메뉴 → 세부업종 연결표로 정리한다."""
    prices = sorted((r for r in raw_prices.values() if r['year_month'] >= DINING_PRICE_START),
                    key=lambda r: (r['year_month'], r['region_code'], r['menu_code']))
    region_names = {}
    for row in prices:
        if region_names.setdefault(row['region_code'], row['region_name']) != row['region_name']:
            raise ValueError(f"시도코드 {row['region_code']}의 이름이 둘 이상입니다.")
    if '제주' not in region_names.values():
        raise ValueError('외식물가 원본에 제주가 없습니다.')

    menus = {row['menu_name'] for row in prices}
    if menus != set(MENU_INDUSTRY):
        raise ValueError(f'연결표와 외식물가 메뉴가 다릅니다. 연결표에 없음: {menus - set(MENU_INDUSTRY)}, '
                         f'원본에 없음: {set(MENU_INDUSTRY) - menus}')
    industry_codes = {row['industry_code'] for row in industries}
    menu_industry = []
    menu_codes = {name: code for code, name in DINING_PRICE_MENUS.items()}
    for menu, (code, note) in sorted(MENU_INDUSTRY.items(), key=lambda m: menu_codes[m[0]]):
        if code not in industry_codes:
            raise ValueError(f'메뉴 {menu}의 업종코드 {code}가 음식점 세부 데이터에 없습니다.')
        menu_industry.append({'menu_code': menu_codes[menu], 'menu_name': menu,
                              'industry_code': code, 'mapping_note': note})

    regions = [
        {'region_code': code, 'region_name': name}
        for code, name in sorted(region_names.items())
    ]
    price_rows = [{k: row[k] for k in ('year_month', 'region_code', 'menu_code', 'price')}
                  for row in prices]
    return regions, price_rows, menu_industry


def check_dining_totals(dining_rows, dining_spend):
    raw_total = sum(int(row['소비금액']) for row in dining_rows)
    processed_total = sum(row['spend_amount'] for row in dining_spend)
    if raw_total != processed_total:
        raise ValueError(f'음식점 세부 소비 합계 불일치: {raw_total:,} → {processed_total:,}')
    print(f'  확인: 음식점 세부 소비 합계 (원본 → dining_spend) {raw_total:,}')


def check_nav_totals(nav_rows, nav_arrival):
    raw_total = sum(int(row[column]) for row in nav_rows for column in NAV_COLUMNS)
    processed_total = sum(row['arrival_count'] for row in nav_arrival)
    if raw_total != processed_total:
        raise ValueError(f'내비 도착 합계 불일치: {raw_total:,} → {processed_total:,}')
    print(f'  확인: 내비 도착 합계 (원본 → nav_arrival) {raw_total:,}')


def main():
    print('원본 읽는 중')
    nav_rows = read_csv(find_raw_file(NAV_PATTERN))
    dining_rows = read_csv(find_raw_file(DINING_SPEND_PATTERN))
    raw_prices = read_raw_prices()
    print(f'  내비 {len(nav_rows):,}행, 음식점 세부 {len(dining_rows):,}행, 외식물가 {len(raw_prices):,}개 값')

    print('가공 중')
    dong_map = build_dong_map(nav_rows)
    dong_exclude = build_dong_exclude(dong_map)
    nav_arrival = build_nav_arrival(nav_rows, dong_map)
    check_nav_totals(nav_rows, nav_arrival)
    dining_industries, dining_spend = build_dining_spend(dining_rows)
    price_regions, dining_price, menu_industry = build_dining_price(raw_prices, dining_industries)
    check_dining_totals(dining_rows, dining_spend)

    print('저장 중')
    outputs = [
        ('dong_exclude.csv', dong_exclude),
        ('nav_arrival_monthly.csv', nav_arrival),
        ('dining_industry.csv', dining_industries),
        ('dining_spend_monthly.csv', dining_spend),
        ('dining_menu_industry.csv', menu_industry),
        ('price_region.csv', price_regions),
        ('dining_price_monthly.csv', dining_price),
    ]
    for name, rows in outputs:
        write_csv(name, list(rows[0]), rows)


if __name__ == '__main__':
    main()
