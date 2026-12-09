"""sub2 원본 데이터 정제·가공.

sub2 범위는 내비게이션 도착(유입), 도민 외식(음식점 세부·외식물가)이다.
분석 4가지에 쓰려고 sub1 원본(BC카드 소비, SKT 유동인구)을 2020-01부터 읽어 sub2 데이터와 결합한다.
    분석 1. 읍면동별 유입 대비 소비   (내비 관광객 도착 + BC카드 내국인 관광객 소비)
    분석 2. 읍면동별 차량 의존도      (내비 관광객 도착 + SKT 내국인 방문객)
    분석 3. 도민 외식 비중과 구성     (BC카드 도민 소비 + 음식점 세부)
    분석 4. 외식물가 대비 외식 소비   (외식물가 + 음식점 세부)

입력: data/raw/sub2/
    - 내비게이션 도착 데이터_*.csv       월 × 목적지, 관광객·도민 도착 수 (2026-01~10)
    - 제주 소비 음식점 세부_*.csv       월 × 음식점 세부업종 도민 소비금액, 지역 구분 없음 (2026-01~10)
    - mois_dining_price/*.json          행안부 외식비(개인서비스) 원본, collect_dining_price.py 로 수집
                                        (월 × 시도 16개 × 메뉴 9개 가격, 원본은 2011-09~)
입력: data/raw/sub1/ (sub1 원본을 읽기만 한다)
    - 제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv  월 × 도민/내국인/외국인 관광객 × 읍면동 × 업종 5개 (2020-01~)
    - SKT 읍면동별 유동인구 (통합)_*.csv              월 × 읍면동 내국인·외국인 방문객 수 (2020-01~)

출력: data/processed/sub2/
    기본 데이터
    - dong_code.csv              읍면동 코드표 (내비 8자리, 카드 7자리, SKT 10자리, 시군구, 권역, 제외 사유)
    - nav_arrival_monthly.csv    월 × 읍면동 × 방문객 유형 내비 도착 수
    - card_spend_monthly.csv     월 × 읍면동 × 방문객 유형 × 업종 BC카드 소비 (2020-01~)
    - skt_visitor_monthly.csv    월 × 읍면동 SKT 내국인·외국인 방문객 수 (2020-01~)
    - dining_industry.csv        음식점 세부업종 코드표 (19개)
    - dining_spend_monthly.csv   월 × 음식점 세부업종 도민 외식 소비금액
    - dining_price_monthly.csv   월 × 시도 × 메뉴 외식 가격
    - dining_menu_industry.csv   외식물가 메뉴 → 음식점 세부업종 연결표 (제안안)
    분석용 데이터
    - inflow_spend_monthly.csv   [분석 1] 월 × 읍면동 관광객 도착·소비, 도착 1건당 소비
    - inflow_spend_industry.csv  [분석 1] 월 × 읍면동 × 업종 관광객 소비, 도착 1건당 소비, 업종 비중
    - car_dependency_monthly.csv [분석 2] 월 × 읍면동 내비 도착 ÷ SKT 방문객
    - resident_dining_share.csv  [분석 3] 월 × 읍면동 도민 소비 중 음식점업 비중 (2020-01~, 제주 전체는 dong_code 'ALL')
    - dining_industry_share.csv  [분석 3] 월 × 세부업종 외식 소비 구성비, 도민 전체 소비 대비 비중
    - dining_price_vs_spend.csv  [분석 4] 월 × 메뉴 제주 가격·다른 시도 평균, 연결 세부업종 소비, 지수

가공 규칙
    1. 읍면동 코드는 내비 원본의 8자리 코드(예: 39010110)를 기준으로 쓴다.
       앞 5자리로 시군구를 정한다(39010 제주시, 39020 서귀포시). 다른 값이 나오면 멈춘다.
       BC카드 7자리 코드 × 10 = 내비 코드, SKT 10자리 코드는 읍면동명으로 맞춘다. 하나라도 안 맞으면 멈춘다.
    2. 추자면·우도면은 배로 들어가는 섬이라 내비(차량) 도착이 거의 없어 지수가 왜곡된다.
       행은 남기고 exclude_reason에 사유를 적으며, 도착을 분모로 쓰는 지표(분석 1·2)는 비워 둔다.
    3. 내비게이션 도착은 목적지 단위를 월 × 읍면동 × 도민/관광객으로 합산한다.
       도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다(원본 약 3% 행은 둘의 합이 도착건수와 다름).
       내비 이용자 표본이라 실제 방문자 수가 아니며, 지역끼리 비교하는 상대 지표로 쓴다.
    4. 음식점 세부는 도민·개인 데이터만 있고 지역 컬럼이 없다. 같은 월·업종에 행이 여러 개(최대 191개)
       있으므로 월 × 세부업종으로 합산한다. 다른 구분 값(관광객, 법인 등)이 들어오면 멈춘다.
       업종코드는 원본 그대로 문자열로 둔다(제과점업은 원본이 4자리 '5615').
    5. 외식물가는 행안부 원본(월 × 시도 × 메뉴)을 그대로 쓴다. 제주와 다른 시도를 비교할 수 있도록
       시도 16개를 모두 남긴다(세종은 충남에 포함). 같은 월·시도·메뉴를 여러 번 받았으면 나중 값을 쓴다.
       기간은 DINING_PRICE_START(2026-01)부터 쓴다. 올해 가격 비교만 하기로 정했다.
       (과거 값에는 이상치가 있다: 2011-09 제주 삼계탕 4,000원, 2020-01 제주 짜장면·칼국수가 다른 메뉴 값과 같음)
       원본은 2011-09부터 그대로 보관하므로 시작 시점을 바꿀 때 다시 받을 필요가 없다.
       음식점 세부업종과 비교할 수 있도록
       한국표준산업분류(KSIC) 기준으로 메뉴 → 세부업종 연결표를 만든다.
       이 연결표는 팀 확정 전 제안안이다 (CLAUDE.md 확인 필요 목록 3번).
    6. BC카드는 SUB1_START(2020-01)부터 쓴다. 같은 키(월·구분·읍면동·업종)에 행이 여러 개(최대 108개)
       있으므로 합산한다. 값이 모두 같은 행도 지우지 않는다(합산해야 BC카드 업종별 합계와 맞는다).
       원본에 없는 조합(주로 외국인 관광객 소규모 지역·업종)은 행을 만들지 않고, 결합할 때 0으로 본다.
    7. [분석 1] 내비 '관광객'은 국내 내비 기록이므로 BC카드 '내국인 관광객'과 짝짓는다.
       도민은 생활권 안에서 내비 없이 다녀 도착 대비 소비가 부풀려지므로 계산하지 않는다.
       기간은 내비가 있는 달(2026-01~10)이다.
    8. [분석 2] SKT 내국인 방문객 월 합계(제주 전체 1,100만~1,400만)가 내국인 관광객 수보다 훨씬 커서
       도민이 포함되고 읍면동끼리 중복 집계된 값으로 본다. 차량 의존도는 SKT 방문객 1,000명당
       내비 관광객 도착 수로 계산하며, 지역끼리 비교하는 상대 지표로만 쓴다. 기간은 2026-01~09.
    9. [분석 3] 도민 음식점업 비중 = BC카드 도민 음식점업 소비 ÷ 도민 전체 소비(업종 5개 합) × 100.
       세부업종 구성비는 음식점 세부 합계 대비, 도민 전체 소비 대비 두 가지로 낸다(2026-01~10).
       음식점 세부 합계는 BC카드 도민 음식점업과 월마다 수십 원 이내로 같다.
    10. [분석 4] 지수는 2026-01 = 100. 같은 세부업종에 메뉴가 여러 개 연결되면(56111·56112·56113)
       세부업종 소비 값은 메뉴마다 같은 값이 반복된다. 합산하지 않는다.
       다른 시도 평균은 제주를 뺀 시도 15개의 단순 평균이다.

비율·지표 반올림: 원 단위 지표는 정수, 비중(%)은 소수 둘째 자리, 지수는 소수 첫째 자리.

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
SUB1_RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub2'

# 내비게이션 도착 (유입)
NAV_PATTERN = '내비게이션 도착 데이터_*.csv'

# sub1 원본 (BC카드 소비, SKT 유동인구)
SUB1_START = '202001'
CARD_PATTERN = '제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv'
SKT_PATTERN = 'SKT 읍면동별 유동인구 (통합)_*.csv'
RESIDENT = '도민'
DOMESTIC_TOURIST = '내국인 관광객'
CARD_VISITOR_TYPES = [RESIDENT, DOMESTIC_TOURIST, '외국인 관광객']
CARD_INDUSTRIES = ['소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업']
DINING_CARD_INDUSTRY = '음식점업'
ALL_DONGS = 'ALL'
JEJU_REGION = '제주'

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
# 내비 '관광객'은 국내 내비 기록이라 sub1 BC카드와 결합할 때는 '내국인 관광객'과 짝짓는다.
NAV_COLUMNS = {
    '도민 도착 수': '도민',
    '관광객 도착 수': '관광객',
}

# 읍면동 코드 앞 5자리 → 시군구
SIGUNGU_NAMES = {
    '39010': '제주시',
    '39020': '서귀포시',
}

# 지수 계산에서 제외할 읍면동
EXCLUDED_DONGS = {
    '추자면': '섬 지역: 차량 도착이 거의 없어 지수 왜곡',
    '우도면': '섬 지역: 차량 반입 제한으로 지수 왜곡',
}


def find_raw_file(pattern, sub_dir='', base_dir=RAW_DIR):
    directory = base_dir / sub_dir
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


def build_dong_codes(nav_rows, card_rows, skt_rows):
    """내비 8자리 코드를 기준으로 BC카드 7자리·SKT 10자리 코드와 시군구·권역을 붙인 코드표를 만든다."""
    nav_names = {}
    for row in nav_rows:
        code = row['읍면동코드'].strip()
        name = row['읍면동명'].strip()
        if nav_names.setdefault(code, name) != name:
            raise ValueError(f'읍면동코드 {code}의 이름이 둘 이상입니다: {nav_names[code]}, {name}')
    if len(set(nav_names.values())) != len(nav_names):
        raise ValueError('읍면동명 하나에 코드가 둘 이상입니다.')

    card_dongs = {}
    for row in card_rows:
        value = (row['읍면동명'].strip(), row['지역명'].strip())
        if card_dongs.setdefault(row['읍면동코드'].strip(), value) != value:
            raise ValueError(f"BC카드 읍면동코드 {row['읍면동코드']}의 이름·권역이 둘 이상입니다.")
    card_by_nav = {str(int(code) * 10): (code, name, region) for code, (name, region) in card_dongs.items()}

    skt_by_name = {}
    for row in skt_rows:
        value = (row['읍면동코드'].strip(), row['시군구명'].strip())
        if skt_by_name.setdefault(row['읍면동명'].strip(), value) != value:
            raise ValueError(f"SKT 읍면동 {row['읍면동명']}의 코드가 둘 이상입니다.")

    if set(card_by_nav) != set(nav_names) or set(skt_by_name) != set(nav_names.values()):
        raise ValueError(f'읍면동 매칭 실패: 내비 {len(nav_names)}개, 카드 {len(card_by_nav)}개, SKT {len(skt_by_name)}개 '
                         f'(카드만: {set(card_by_nav) - set(nav_names)}, SKT만: {set(skt_by_name) - set(nav_names.values())})')

    codes = []
    for code, name in sorted(nav_names.items()):
        if code[:5] not in SIGUNGU_NAMES:
            raise ValueError(f'시군구를 알 수 없는 읍면동 코드: {code} {name}')
        card_code, card_name, region_name = card_by_nav[code]
        skt_code, skt_sigungu = skt_by_name[name]
        if card_name != name or skt_sigungu != SIGUNGU_NAMES[code[:5]]:
            raise ValueError(f'읍면동 이름·시군구 불일치: {code} {name} / 카드 {card_name} / SKT {skt_sigungu}')
        codes.append({
            'dong_code': code,
            'dong_name': name,
            'sigungu_name': SIGUNGU_NAMES[code[:5]],
            'region_name': region_name,
            'card_dong_code': card_code,
            'skt_dong_code': skt_code,
            'exclude_reason': EXCLUDED_DONGS.get(name, ''),
        })
    return codes


def build_nav_arrival(nav_rows):
    """목적지 단위 내비 도착을 월 × 읍면동 × 방문객 유형으로 합산한다.

    도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다.
    원본의 약 3% 행은 두 값을 더해도 도착건수와 맞지 않기 때문이다.
    """
    arrival = defaultdict(int)
    for row in nav_rows:
        dong_code = row['읍면동코드'].strip()
        for column, visitor_type in NAV_COLUMNS.items():
            arrival[(row['주행일자(YYYYMM)'], dong_code, visitor_type)] += int(row[column])

    return [
        {
            'year_month': year_month,
            'dong_code': dong_code,
            'visitor_type': visitor_type,
            'arrival_count': count,
        }
        for (year_month, dong_code, visitor_type), count in sorted(arrival.items())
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
    """행안부 외식물가를 월 × 시도 × 메뉴 가격과 메뉴 → 세부업종 연결표로 정리한다."""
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
        menu_industry.append({'menu_name': menu, 'menu_code': menu_codes[menu],
                              'industry_code': code, 'mapping_note': note})

    price_rows = [{k: row[k] for k in ('year_month', 'region_code', 'region_name', 'menu_name', 'price')}
                  for row in prices]
    return price_rows, menu_industry


def ratio(numerator, denominator, scale=1, digits=0):
    """denominator 가 0 이거나 없으면 빈 값. digits=0 이면 정수로 반올림한다."""
    if not denominator:
        return ''
    value = numerator / denominator * scale
    return round(value) if digits == 0 else round(value, digits)


def build_card_spend(card_rows):
    """BC카드를 월 × 읍면동(8자리) × 방문객 유형 × 업종으로 합산한다 (SUB1_START 부터)."""
    spend = defaultdict(lambda: [0, 0])
    for row in card_rows:
        if row['기준연월'] < SUB1_START:
            continue
        visitor_type = row['관광객구분'].strip()
        industry = row['업종명'].strip()
        if visitor_type not in CARD_VISITOR_TYPES:
            raise ValueError(f'알 수 없는 방문객 유형: {visitor_type}')
        if industry not in CARD_INDUSTRIES:
            raise ValueError(f'알 수 없는 업종: {industry}')
        key = (row['기준연월'], str(int(row['읍면동코드']) * 10), visitor_type, industry)
        spend[key][0] += int(row['소비금액(원)'])
        spend[key][1] += int(row['이용건수'])

    return [
        {
            'year_month': year_month,
            'dong_code': dong_code,
            'visitor_type': visitor_type,
            'industry_name': industry,
            'spend_amount': amount,
            'use_count': count,
        }
        for (year_month, dong_code, visitor_type, industry), (amount, count) in sorted(spend.items())
    ]


def build_skt_visitor(skt_rows, dong_codes):
    """SKT 유동인구를 월 × 읍면동(8자리) 내국인·외국인 방문객 수로 정리한다 (SUB1_START 부터)."""
    code_by_name = {code['dong_name']: code['dong_code'] for code in dong_codes}
    visitors = {}
    for row in skt_rows:
        if row['기준연월'] < SUB1_START:
            continue
        key = (row['기준연월'], code_by_name[row['읍면동명'].strip()])
        if key in visitors:
            raise ValueError(f'SKT 같은 월·읍면동이 둘 이상입니다: {key}')
        visitors[key] = (int(row['내국인 방문객수']), int(row['외국인 방문객수']))

    return [
        {
            'year_month': year_month,
            'dong_code': dong_code,
            'domestic_visitor_count': domestic,
            'foreign_visitor_count': foreign,
        }
        for (year_month, dong_code), (domestic, foreign) in sorted(visitors.items())
    ]


def build_inflow_spend(nav_arrival, card_spend, dong_codes):
    """[분석 1] 관광객 내비 도착과 내국인 관광객 카드 소비를 월 × 읍면동(× 업종)으로 결합한다."""
    exclude = {code['dong_code']: code['exclude_reason'] for code in dong_codes}
    arrival = {(r['year_month'], r['dong_code']): r['arrival_count']
               for r in nav_arrival if r['visitor_type'] == NAV_COLUMNS['관광객 도착 수']}
    months = sorted({year_month for year_month, _ in arrival})

    spend = defaultdict(lambda: [0, 0])
    for row in card_spend:
        if row['visitor_type'] == DOMESTIC_TOURIST and row['year_month'] in months:
            key = (row['year_month'], row['dong_code'], row['industry_name'])
            spend[key][0] += row['spend_amount']
            spend[key][1] += row['use_count']

    monthly, by_industry = [], []
    for year_month in months:
        for dong_code in sorted(exclude):
            arrival_count = arrival.get((year_month, dong_code), 0)
            usable = not exclude[dong_code]
            amounts = {industry: spend.get((year_month, dong_code, industry), [0, 0]) for industry in CARD_INDUSTRIES}
            total_amount = sum(amount for amount, _ in amounts.values())
            total_count = sum(count for _, count in amounts.values())
            monthly.append({
                'year_month': year_month,
                'dong_code': dong_code,
                'tourist_arrival_count': arrival_count,
                'tourist_spend_amount': total_amount,
                'tourist_use_count': total_count,
                'spend_per_arrival': ratio(total_amount, arrival_count) if usable else '',
                'exclude_reason': exclude[dong_code],
            })
            for industry, (amount, count) in amounts.items():
                by_industry.append({
                    'year_month': year_month,
                    'dong_code': dong_code,
                    'industry_name': industry,
                    'spend_amount': amount,
                    'use_count': count,
                    'spend_per_arrival': ratio(amount, arrival_count) if usable else '',
                    'industry_share': ratio(amount, total_amount, 100, 2),
                    'exclude_reason': exclude[dong_code],
                })
    return monthly, by_industry


def build_car_dependency(nav_arrival, skt_visitor, dong_codes):
    """[분석 2] 내비 도착과 SKT 방문객을 월 × 읍면동으로 결합한다 (두 데이터가 모두 있는 달만)."""
    exclude = {code['dong_code']: code['exclude_reason'] for code in dong_codes}
    arrival = {(r['year_month'], r['dong_code'], r['visitor_type']): r['arrival_count'] for r in nav_arrival}
    visitors = {(r['year_month'], r['dong_code']): r for r in skt_visitor}
    months = sorted({r['year_month'] for r in nav_arrival} & {r['year_month'] for r in skt_visitor})

    rows = []
    for year_month in months:
        for dong_code in sorted(exclude):
            tourist = arrival.get((year_month, dong_code, NAV_COLUMNS['관광객 도착 수']), 0)
            resident = arrival.get((year_month, dong_code, NAV_COLUMNS['도민 도착 수']), 0)
            visitor = visitors[(year_month, dong_code)]
            rows.append({
                'year_month': year_month,
                'dong_code': dong_code,
                'tourist_arrival_count': tourist,
                'resident_arrival_count': resident,
                'domestic_visitor_count': visitor['domestic_visitor_count'],
                'foreign_visitor_count': visitor['foreign_visitor_count'],
                'arrival_per_1000_visitors': '' if exclude[dong_code]
                else ratio(tourist, visitor['domestic_visitor_count'], 1000, 2),
                'exclude_reason': exclude[dong_code],
            })
    return rows


def build_resident_dining_share(card_spend):
    """[분석 3] 도민 전체 소비 중 음식점업 비중을 월 × 읍면동, 월 × 제주 전체(ALL)로 낸다."""
    totals = defaultdict(lambda: [0, 0])
    for row in card_spend:
        if row['visitor_type'] != RESIDENT:
            continue
        for dong_code in (row['dong_code'], ALL_DONGS):
            key = (row['year_month'], dong_code)
            totals[key][0] += row['spend_amount']
            if row['industry_name'] == DINING_CARD_INDUSTRY:
                totals[key][1] += row['spend_amount']

    return [
        {
            'year_month': year_month,
            'dong_code': dong_code,
            'resident_spend_amount': total,
            'dining_spend_amount': dining,
            'dining_share': ratio(dining, total, 100, 2),
        }
        for (year_month, dong_code), (total, dining) in sorted(totals.items())
    ]


def build_dining_industry_share(dining_spend, resident_share):
    """[분석 3] 음식점 세부업종별 외식 소비 구성비와 도민 전체 소비 대비 비중을 낸다."""
    resident_total = {r['year_month']: r['resident_spend_amount'] for r in resident_share if r['dong_code'] == ALL_DONGS}
    dining_total = defaultdict(int)
    for row in dining_spend:
        dining_total[row['year_month']] += row['spend_amount']

    missing = sorted(set(dining_total) - set(resident_total))
    if missing:
        raise ValueError(f'BC카드 도민 소비가 없는 달이 있습니다: {missing}')
    return [
        {
            'year_month': row['year_month'],
            'industry_code': row['industry_code'],
            'spend_amount': row['spend_amount'],
            'share_of_dining': ratio(row['spend_amount'], dining_total[row['year_month']], 100, 2),
            'share_of_resident_spend': ratio(row['spend_amount'], resident_total[row['year_month']], 100, 2),
        }
        for row in dining_spend
    ]


def build_dining_price_vs_spend(dining_price, menu_industry, dining_spend):
    """[분석 4] 메뉴별 제주 가격·다른 시도 평균과 연결 세부업종 소비를 월별로 나란히 놓고 지수를 낸다."""
    jeju_price, other_prices = {}, defaultdict(list)
    for row in dining_price:
        key = (row['year_month'], row['menu_name'])
        if row['region_name'] == JEJU_REGION:
            jeju_price[key] = row['price']
        else:
            other_prices[key].append(row['price'])
    spend = {(r['year_month'], r['industry_code']): r['spend_amount'] for r in dining_spend}
    months = sorted({year_month for year_month, _ in jeju_price} & {year_month for year_month, _ in spend})
    if not months:
        raise ValueError('외식물가와 음식점 세부가 겹치는 달이 없습니다.')
    base_month = months[0]

    rows = []
    for menu in menu_industry:
        name, code = menu['menu_name'], menu['industry_code']
        base_price = jeju_price.get((base_month, name))
        base_spend = spend.get((base_month, code))
        for year_month in months:
            price = jeju_price.get((year_month, name))
            others = other_prices.get((year_month, name), [])
            amount = spend.get((year_month, code))
            rows.append({
                'year_month': year_month,
                'menu_name': name,
                'industry_code': code,
                'jeju_price': '' if price is None else price,
                'other_region_avg_price': round(sum(others) / len(others)) if others else '',
                'other_region_count': len(others),
                'price_index': '' if price is None else ratio(price, base_price, 100, 1),
                'industry_spend_amount': '' if amount is None else amount,
                'spend_index': '' if amount is None else ratio(amount, base_spend, 100, 1),
            })
    return rows


def check_sub1_totals(card_rows, skt_rows, card_spend, skt_visitor, inflow_monthly, resident_share):
    """sub1 원본과 가공 결과의 합계가 같은지 확인한다."""
    raw_card = sum(int(r['소비금액(원)']) for r in card_rows if r['기준연월'] >= SUB1_START)
    raw_skt = sum(int(r['내국인 방문객수']) for r in skt_rows if r['기준연월'] >= SUB1_START)
    months = {r['year_month'] for r in inflow_monthly}
    tourist_card = sum(r['spend_amount'] for r in card_spend
                       if r['visitor_type'] == DOMESTIC_TOURIST and r['year_month'] in months)
    resident_card = sum(r['spend_amount'] for r in card_spend if r['visitor_type'] == RESIDENT)
    checks = [
        ('BC카드 소비 합계 (원본 → card_spend)', raw_card, sum(r['spend_amount'] for r in card_spend)),
        ('SKT 내국인 방문객 합계 (원본 → skt_visitor)', raw_skt, sum(r['domestic_visitor_count'] for r in skt_visitor)),
        ('내국인 관광객 소비 합계 (card_spend → inflow_spend)', tourist_card,
         sum(r['tourist_spend_amount'] for r in inflow_monthly)),
        ('도민 소비 합계 (card_spend → resident_dining_share ALL)', resident_card,
         sum(r['resident_spend_amount'] for r in resident_share if r['dong_code'] == ALL_DONGS)),
    ]
    for label, before, after in checks:
        if before != after:
            raise ValueError(f'{label} 불일치: {before:,} → {after:,}')
        print(f'  확인: {label} {before:,}')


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
    card_rows = read_csv(find_raw_file(CARD_PATTERN, base_dir=SUB1_RAW_DIR))
    skt_rows = read_csv(find_raw_file(SKT_PATTERN, base_dir=SUB1_RAW_DIR))
    print(f'  내비 {len(nav_rows):,}행, 음식점 세부 {len(dining_rows):,}행, 외식물가 {len(raw_prices):,}개 값, '
          f'BC카드 {len(card_rows):,}행, SKT {len(skt_rows):,}행')

    print('가공 중')
    # 기본 데이터
    dong_codes = build_dong_codes(nav_rows, card_rows, skt_rows)
    nav_arrival = build_nav_arrival(nav_rows)
    check_nav_totals(nav_rows, nav_arrival)
    card_spend = build_card_spend(card_rows)
    skt_visitor = build_skt_visitor(skt_rows, dong_codes)
    dining_industries, dining_spend = build_dining_spend(dining_rows)
    dining_price, menu_industry = build_dining_price(raw_prices, dining_industries)
    check_dining_totals(dining_rows, dining_spend)
    # 분석용 데이터
    inflow_monthly, inflow_industry = build_inflow_spend(nav_arrival, card_spend, dong_codes)   # 분석 1
    car_dependency = build_car_dependency(nav_arrival, skt_visitor, dong_codes)                 # 분석 2
    resident_share = build_resident_dining_share(card_spend)                                    # 분석 3
    industry_share = build_dining_industry_share(dining_spend, resident_share)                  # 분석 3
    price_vs_spend = build_dining_price_vs_spend(dining_price, menu_industry, dining_spend)     # 분석 4
    check_sub1_totals(card_rows, skt_rows, card_spend, skt_visitor, inflow_monthly, resident_share)

    print('저장 중')
    outputs = [
        ('dong_code.csv', dong_codes),
        ('nav_arrival_monthly.csv', nav_arrival),
        ('card_spend_monthly.csv', card_spend),
        ('skt_visitor_monthly.csv', skt_visitor),
        ('dining_industry.csv', dining_industries),
        ('dining_spend_monthly.csv', dining_spend),
        ('dining_price_monthly.csv', dining_price),
        ('dining_menu_industry.csv', menu_industry),
        ('inflow_spend_monthly.csv', inflow_monthly),
        ('inflow_spend_industry.csv', inflow_industry),
        ('car_dependency_monthly.csv', car_dependency),
        ('resident_dining_share.csv', resident_share),
        ('dining_industry_share.csv', industry_share),
        ('dining_price_vs_spend.csv', price_vs_spend),
    ]
    for name, rows in outputs:
        write_csv(name, list(rows[0]), rows)


if __name__ == '__main__':
    main()
