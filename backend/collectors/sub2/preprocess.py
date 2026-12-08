"""sub2 원본 데이터 정제·가공.

※ [sub1 담당] 표시 부분 안내
    BC카드 개인/업종별 데이터와 그 소비 분석(도민·관광객 카드 소비)은 sub1 담당이다.
    sub1 데이터가 병합되기 전에 sub2 쪽에서 미리 탐색·가공해 본 코드라 지우지 않고 남겨 둔다.
    sub1과 병합할 때 sub1 쪽 가공 결과와 비교한 뒤, 중복되면 이 부분을 정리하거나 sub1으로 옮긴다.
    [sub1 결합] 표시는 sub1 데이터(BC카드 소비)와 sub2 데이터(내비 도착)를 합친 부분이다.
    sub2 범위는 내비게이션 도착(유입, 가공 규칙 5·9), 사회조사 생활필수품(규칙 6),
    도민 외식(음식점 세부·외식물가, 규칙 7~8)이다.

입력: data/raw/sub2/
    - BC카드 개인_업종별 데이터_*.csv   [sub1 담당] 월 × 읍면동 × 도민/내국인/외국인 관광객 × 업종 카드 소비
    - 내비게이션 도착 데이터_*.csv       월 × 목적지, 관광객·도민 도착 수
    - SKT 읍면동별 유동인구 (통합)_*.csv [sub1 담당] 읍면동 10자리 코드와 시군구 확인용
    - KOSIS-2025년사회조사/생활필수품_구매장소별_이용횟수_및_비용_{이용률,이용횟수,구매비용}__*.csv
      (제주 사회조사, 응답자 그룹 × 구매 장소)
    - 제주 소비 음식점 세부_*.csv       (월 × 음식점 세부업종 도민 소비금액, 지역 구분 없음)
    - 제주 지역별 외식물가_*.csv         (월 × 메뉴 8개 가격)

출력: data/processed/sub2/
    - dong_code.csv          [공통 후보] 읍면동 코드표 (카드 7자리, 내비 8자리, SKT 10자리, 시군구, 권역)
                             sub1·sub2가 함께 쓰므로 병합 시 collectors/common/ 공통 코드표로 옮길 후보
    - card_spend_monthly.csv [sub1 담당] 월 × 읍면동 × 방문객 유형 × 업종 카드 소비
    - nav_arrival_monthly.csv 월 × 읍면동 × 방문객 유형 내비 도착 수
    - dong_visit_spend.csv   [sub1 결합] 월 × 읍면동 × 방문객 유형 도착·소비 결합, 관광객 도착 1건당 소비
    - survey_daily_goods.csv 조사연도 × 응답자 그룹 × 구매 장소 생활필수품 이용률·횟수·비용
    - dining_industry.csv    음식점 세부업종 코드표 (19개)
    - dining_spend_monthly.csv 월 × 음식점 세부업종 도민 외식 소비금액
    - dining_price_monthly.csv 월 × 메뉴 외식 가격
    - dining_menu_industry.csv 외식물가 메뉴 → 음식점 세부업종 연결표 (제안안)

가공 규칙
    1. [sub1 담당] BC카드 원본은 같은 키(월·구분·읍면동·업종)에 여러 행이 있으므로 합산한다.
       값이 모두 같은 행도 지우지 않는다. 합산해야 BC카드 업종별 합계 파일과 일치한다.
    2. [공통 후보] 읍면동은 카드 코드 × 10 = 내비 코드로 맞추고, SKT 코드는 읍면동명으로 맞춘다.
    3. [sub1 결합] 내비 '관광객'은 국내 내비 기록이므로 카드의 '내국인 관광객'과 짝짓는다.
    4. [sub1 결합] 도착 1건당 소비(spend_per_arrival)는 내국인 관광객만 계산한다.
       도민은 생활권 안에서 내비 없이 다니며 장보기·외식·쇼핑 위주로 소비하므로,
       도착 대비 소비가 부풀려진다. 도민은 업종 구성으로 분석한다.
    5. 추자면·우도면은 배로 들어가는 섬이라 내비(차량) 도착이 거의 없어 지수가 왜곡된다.
       행은 남기고 exclude_reason에 사유를 적는다.
    6. 사회조사 세 표(이용률 %, 월평균 이용횟수 회, 월평균 구매비용 만 원)를 한 테이블로 합친다.
       구매비용은 그 장소를 이용한 사람 기준 평균이라 장소끼리 그냥 더하면 안 된다.
       응답자 전체 기준 지출은 expected_cost = 이용률/100 × 구매비용(만 원)으로 따로 계산한다.
       이 값은 보고서 값이 아닌 추정치다. 원본의 '-'(해당 응답 없음)는 빈 값으로 둔다.
    7. 음식점 세부는 도민·개인 데이터만 있고 지역 컬럼이 없다. 같은 월·업종에 행이 여러 개(최대 191개)
       있으므로 월 × 세부업종으로 합산한다. 다른 구분 값(관광객, 법인 등)이 들어오면 멈춘다.
       업종코드는 원본 그대로 문자열로 둔다(제과점업은 원본이 4자리 '5615').
    8. 외식물가는 월 × 메뉴 1행이므로 그대로 쓴다. 음식점 세부업종과 비교할 수 있도록
       한국표준산업분류(KSIC) 기준으로 메뉴 → 세부업종 연결표를 만든다.
       이 연결표는 팀 확정 전 제안안이다 (CLAUDE.md 확인 필요 목록 3번).
    9. 내비게이션 도착은 목적지 단위를 월 × 읍면동 × 도민/관광객으로 합산한다.
       도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다(원본 약 3% 행은 둘의 합이 도착건수와 다름).
       내비 이용자 표본이라 실제 방문자 수가 아니며, 지역끼리 비교하는 상대 지표로 쓴다.

실행: 저장소 루트에서 python backend/collectors/sub2/preprocess.py
"""

import csv
from collections import defaultdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub2'
PROCESSED_DIR = ROOT_DIR / 'data' / 'processed' / 'sub2'

# [sub1 담당] BC카드·SKT 데이터. sub1 병합 전 탐색용으로 남겨 둔다.
CARD_PATTERN = 'BC카드 개인_업종별 데이터_*.csv'
SKT_PATTERN = 'SKT 읍면동별 유동인구 (통합)_*.csv'

# 내비게이션 도착 (유입)
NAV_PATTERN = '내비게이션 도착 데이터_*.csv'

# 사회조사 파일 이름에는 세 파일 모두 '이용횟수'가 들어 있으므로 '_지표명__'까지 붙여 찾는다.
SURVEY_DIR = 'KOSIS-2025년사회조사'
SURVEY_PATTERNS = {
    'usage_rate': '생활필수품_*_이용률__*.csv',
    'visit_count': '생활필수품_*_이용횟수__*.csv',
    'purchase_cost': '생활필수품_*_구매비용__*.csv',
}

# 도민 외식
DINING_SPEND_PATTERN = '제주 소비 음식점 세부_*.csv'
DINING_PRICE_PATTERN = '제주 지역별 외식물가_*.csv'
DINING_USER_TYPE = '개인'
DINING_VISITOR_TYPE = '도민'

# 외식물가 메뉴 → 음식점 세부업종 코드 (KSIC 기준 제안안, 팀 확정 전)
MENU_INDUSTRY = {
    '김밥': ('56191', '김밥 전문점은 간이 음식점업으로 분류'),
    '비빔밥': ('56111', ''),
    '김치찌개': ('56111', ''),
    '냉면': ('56112', ''),
    '칼국수': ('56112', ''),
    '삼겹살': ('56113', ''),
    '삼계탕': ('56113', '삼계탕 전문점은 육류요리 전문점으로 분류'),
    '짜장면': ('56121', ''),
}

# 방문객 유형 (내비·카드 공통 이름)
RESIDENT = '도민'
DOMESTIC_TOURIST = '내국인 관광객'
FOREIGN_TOURIST = '외국인 관광객'

# [sub1 담당] BC카드 방문객 유형·업종
VISITOR_TYPES = [RESIDENT, DOMESTIC_TOURIST, FOREIGN_TOURIST]
INDUSTRIES = ['소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업']

# 내비 컬럼 → 방문객 유형 (내비 '관광객'은 카드의 '내국인 관광객'과 짝지음)
NAV_COLUMNS = {
    '도민 도착 수': RESIDENT,
    '관광객 도착 수': DOMESTIC_TOURIST,
}

# 지수 계산에서 제외할 읍면동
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


def build_dong_codes(card_rows, nav_rows, skt_rows):
    """[공통 후보] 카드·내비·SKT의 읍면동 코드를 하나의 코드표로 묶는다.

    sub1(카드)과 sub2(내비)가 같은 읍면동 단위를 쓰므로 병합 시 collectors/common/ 공통 코드표로 옮길 후보다.
    """
    card_dongs = {}
    for row in card_rows:
        card_dongs[row['읍면동코드']] = (row['읍면동명'], row['지역명'])

    nav_names = {}
    for row in nav_rows:
        nav_names[row['읍면동코드']] = row['읍면동명']

    skt_by_name = {}
    for row in skt_rows:
        skt_by_name[row['읍면동명']] = (row['읍면동코드'], row['시군구명'])

    codes = []
    for card_code, (dong_name, region_name) in sorted(card_dongs.items()):
        nav_code = str(int(card_code) * 10)
        if nav_names.get(nav_code) != dong_name:
            raise ValueError(f'내비 코드 매칭 실패: {dong_name} 카드 {card_code} → 내비 {nav_code}')
        if dong_name not in skt_by_name:
            raise ValueError(f'SKT 읍면동명 매칭 실패: {dong_name}')
        skt_code, sigungu_name = skt_by_name[dong_name]
        codes.append({
            'dong_code': card_code,
            'dong_name': dong_name,
            'nav_dong_code': nav_code,
            'skt_dong_code': skt_code,
            'sigungu_name': sigungu_name,
            'region_name': region_name,
            'exclude_reason': EXCLUDED_DONGS.get(dong_name, ''),
        })

    if len(codes) != len(nav_names) or len(codes) != len(skt_by_name):
        raise ValueError(f'읍면동 수 불일치: 카드 {len(codes)}, 내비 {len(nav_names)}, SKT {len(skt_by_name)}')
    return codes


def build_card_spend(card_rows):
    """[sub1 담당] 월 × 읍면동 × 방문객 유형 × 업종으로 카드 소비를 합산한다."""
    spend = defaultdict(lambda: [0, 0])
    for row in card_rows:
        visitor_type = row['관광객구분']
        industry = row['업종명']
        if visitor_type not in VISITOR_TYPES:
            raise ValueError(f'알 수 없는 방문객 유형: {visitor_type}')
        if industry not in INDUSTRIES:
            raise ValueError(f'알 수 없는 업종: {industry}')
        key = (row['기준연월'], row['읍면동코드'], visitor_type, industry)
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


def build_nav_arrival(nav_rows):
    """목적지 단위 내비 도착을 월 × 읍면동 × 방문객 유형으로 합산한다.

    도착건수 컬럼 대신 관광객·도민 도착 수 컬럼을 쓴다.
    원본의 약 3% 행은 두 값을 더해도 도착건수와 맞지 않기 때문이다.
    """
    arrival = defaultdict(int)
    for row in nav_rows:
        dong_code = str(int(row['읍면동코드']) // 10)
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


def build_visit_spend(card_spend, nav_arrival, dong_codes):
    """[sub1 결합] 내비 도착(sub2)과 BC카드 소비(sub1)를 월 × 읍면동 × 방문객 유형으로 결합한다."""
    spend = defaultdict(lambda: [0, 0])
    for row in card_spend:
        key = (row['year_month'], row['dong_code'], row['visitor_type'])
        spend[key][0] += row['spend_amount']
        spend[key][1] += row['use_count']

    arrival = {
        (row['year_month'], row['dong_code'], row['visitor_type']): row['arrival_count']
        for row in nav_arrival
    }

    exclude = {code['dong_code']: code['exclude_reason'] for code in dong_codes}
    rows = []
    for key in sorted(set(spend) | set(arrival)):
        year_month, dong_code, visitor_type = key
        amount, count = spend.get(key, [0, 0])
        arrival_count = arrival.get(key)
        spend_per_arrival = ''
        if visitor_type == DOMESTIC_TOURIST and arrival_count:
            spend_per_arrival = round(amount / arrival_count)
        rows.append({
            'year_month': year_month,
            'dong_code': dong_code,
            'visitor_type': visitor_type,
            'arrival_count': '' if arrival_count is None else arrival_count,
            'spend_amount': amount,
            'use_count': count,
            'spend_per_arrival': spend_per_arrival,
            'exclude_reason': exclude[dong_code],
        })
    return rows


def read_survey_table(path):
    """KOSIS 표를 {(그룹 구분, 그룹명, 장소): 값}으로 읽는다.

    1행은 조사연도, 2행은 구매 장소, 3행부터 '구분(1), 구분(2), 장소별 값'이다.
    """
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f))
    years = set(rows[0][2:])
    if len(years) != 1:
        raise ValueError(f'{path.name}: 조사연도가 하나가 아닙니다 {years}')
    places = rows[1][2:]

    values = {}
    for row in rows[2:]:
        if not row:
            continue
        group_type, group_name = row[0], row[1]
        for place, value in zip(places, row[2:]):
            values[(group_type, group_name, place)] = None if value.strip() == '-' else float(value)
    return years.pop(), places, values


def build_survey_daily_goods():
    """사회조사 생활필수품 이용률·이용횟수·구매비용 세 표를 한 테이블로 합친다."""
    tables = {}
    for metric, pattern in SURVEY_PATTERNS.items():
        tables[metric] = read_survey_table(find_raw_file(pattern, SURVEY_DIR))

    survey_year, places, _ = tables['usage_rate']
    keys = list(tables['usage_rate'][2])
    for metric, (year, metric_places, values) in tables.items():
        if year != survey_year or metric_places != places or set(values) != set(keys):
            raise ValueError(f'사회조사 {metric} 표의 연도·장소·그룹이 이용률 표와 다릅니다.')

    rows = []
    for key in keys:
        group_type, group_name, place = key
        usage_rate = tables['usage_rate'][2][key]
        purchase_cost = tables['purchase_cost'][2][key]
        expected_cost = ''
        if usage_rate is not None and purchase_cost is not None:
            expected_cost = round(usage_rate / 100 * purchase_cost, 2)
        rows.append({
            'survey_year': survey_year,
            'group_type': group_type,
            'group_name': group_name,
            'place_name': place,
            'usage_rate': '' if usage_rate is None else usage_rate,
            'visit_count': '' if tables['visit_count'][2][key] is None else tables['visit_count'][2][key],
            'purchase_cost': '' if purchase_cost is None else purchase_cost,
            'expected_cost': expected_cost,
        })
    return rows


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


def build_dining_price(price_rows, industries):
    """외식물가를 월 × 메뉴 가격과 메뉴 → 세부업종 연결표로 정리한다."""
    prices = {}
    for row in price_rows:
        key = (row['기준월(YYYYMM)'], row['메뉴'].strip())
        if key in prices:
            raise ValueError(f'외식물가에 같은 월·메뉴가 두 번 있습니다: {key}')
        prices[key] = {
            'year_month': key[0],
            'region_name': row['지역'].strip(),
            'menu_name': key[1],
            'price': int(row['가격']),
        }

    menus = {menu for _, menu in prices}
    if menus != set(MENU_INDUSTRY):
        raise ValueError(f'연결표와 외식물가 메뉴가 다릅니다. 연결표에 없음: {menus - set(MENU_INDUSTRY)}, '
                         f'원본에 없음: {set(MENU_INDUSTRY) - menus}')
    industry_codes = {row['industry_code'] for row in industries}
    menu_industry = []
    for menu, (code, note) in sorted(MENU_INDUSTRY.items()):
        if code not in industry_codes:
            raise ValueError(f'메뉴 {menu}의 업종코드 {code}가 음식점 세부 데이터에 없습니다.')
        menu_industry.append({'menu_name': menu, 'industry_code': code, 'mapping_note': note})

    return [prices[key] for key in sorted(prices)], menu_industry


def check_dining_totals(dining_rows, dining_spend):
    raw_total = sum(int(row['소비금액']) for row in dining_rows)
    processed_total = sum(row['spend_amount'] for row in dining_spend)
    if raw_total != processed_total:
        raise ValueError(f'음식점 세부 소비 합계 불일치: {raw_total:,} → {processed_total:,}')
    print(f'  확인: 음식점 세부 소비 합계 (원본 → dining_spend) {raw_total:,}')


def check_totals(card_rows, nav_rows, card_spend, nav_arrival, visit_spend):
    """카드([sub1 담당])·내비 데이터의 가공 전후 합계가 같은지 확인한다."""
    raw_spend = sum(int(row['소비금액(원)']) for row in card_rows)
    raw_arrival = sum(int(row[column]) for row in nav_rows for column in NAV_COLUMNS)
    checks = [
        ('카드 소비 합계 (원본 → card_spend)', raw_spend, sum(r['spend_amount'] for r in card_spend)),
        ('카드 소비 합계 (원본 → visit_spend)', raw_spend, sum(r['spend_amount'] for r in visit_spend)),
        ('내비 도착 합계 (원본 → nav_arrival)', raw_arrival, sum(r['arrival_count'] for r in nav_arrival)),
    ]
    for label, before, after in checks:
        if before != after:
            raise ValueError(f'{label} 불일치: {before:,} → {after:,}')
        print(f'  확인: {label} {before:,}')


def main():
    card_path = find_raw_file(CARD_PATTERN)
    nav_path = find_raw_file(NAV_PATTERN)
    skt_path = find_raw_file(SKT_PATTERN)
    print('원본 읽는 중')
    card_rows = read_csv(card_path)
    nav_rows = read_csv(nav_path)
    skt_rows = read_csv(skt_path)
    dining_rows = read_csv(find_raw_file(DINING_SPEND_PATTERN))
    price_rows = read_csv(find_raw_file(DINING_PRICE_PATTERN))
    print(f'  카드 {len(card_rows):,}행, 내비 {len(nav_rows):,}행, SKT {len(skt_rows):,}행, '
          f'음식점 세부 {len(dining_rows):,}행, 외식물가 {len(price_rows):,}행')

    print('가공 중')
    dong_codes = build_dong_codes(card_rows, nav_rows, skt_rows)      # [공통 후보]
    card_spend = build_card_spend(card_rows)                           # [sub1 담당]
    nav_arrival = build_nav_arrival(nav_rows)                          # sub2 내비 도착
    visit_spend = build_visit_spend(card_spend, nav_arrival, dong_codes)  # [sub1 결합]
    check_totals(card_rows, nav_rows, card_spend, nav_arrival, visit_spend)
    # sub2: 사회조사 생활필수품, 도민 외식
    survey_daily_goods = build_survey_daily_goods()
    dining_industries, dining_spend = build_dining_spend(dining_rows)
    dining_price, menu_industry = build_dining_price(price_rows, dining_industries)
    check_dining_totals(dining_rows, dining_spend)

    print('저장 중')
    write_csv('dong_code.csv', list(dong_codes[0]), dong_codes)
    write_csv('card_spend_monthly.csv', list(card_spend[0]), card_spend)
    write_csv('nav_arrival_monthly.csv', list(nav_arrival[0]), nav_arrival)
    write_csv('dong_visit_spend.csv', list(visit_spend[0]), visit_spend)
    write_csv('survey_daily_goods.csv', list(survey_daily_goods[0]), survey_daily_goods)
    write_csv('dining_industry.csv', list(dining_industries[0]), dining_industries)
    write_csv('dining_spend_monthly.csv', list(dining_spend[0]), dining_spend)
    write_csv('dining_price_monthly.csv', list(dining_price[0]), dining_price)
    write_csv('dining_menu_industry.csv', list(menu_industry[0]), menu_industry)


if __name__ == '__main__':
    main()
