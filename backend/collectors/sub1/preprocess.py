"""sub1 가공 스크립트: 제주관광빅데이터플랫폼 CSV 를 DB 테이블 모양의 CSV 로 만든다.

입력: data/raw/sub1/  (사람이 내려받은 원본, 고치지 않음)
  - 제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv     월 × 관광객구분 × 읍면동(BC 7자리 코드) × 업종 5개
  - 제주 지역별 방문객(읍면동)_*.csv                    월('YYYY-MM') × '시군구 읍면동' 이름, 내국인·외국인 방문객 수 (2019-01~)
  - SKT 읍면동별 유동인구 (통합)_*.csv                   월 × 읍면동(행정동 10자리 코드), 내국인·외국인 방문객 수 (2020-01~)
  - 제주 월간 전체 소비 추이_BC카드 업종별 이용금액_*.csv  월 × 관광객구분 × 업종 합계 (검증용)
출력: data/processed/sub1/*.csv  (DB 테이블과 컬럼 이름·순서가 같다)
  - region.csv                    읍면동 코드표 43개 (행정동 코드 ↔ BC카드 코드, 시군구, 권역)
  - card_consumption_monthly.csv  월 × 관광객구분 × 읍면동 × 업종, 이용건수·소비금액 (2020-01~2026-09)
  - visitors_monthly.csv          월 × 읍면동, 내국인·외국인·총 방문객 수 (2020-01~2026-09)

가공 규칙
1. 연월은 'YYYYMM' 6자리 문자열, 코드는 문자열로 둔다(앞자리 0 보존). 금액은 원 단위 정수다.
2. 읍면동 기준 코드는 행정동 10자리 코드(adm_dong_code, 예: '5011025000')다. SKT 파일에서 가져온다.
   - BC카드 7자리 코드(bc_emd_code, 예: '3901011')와는 읍면동 이름으로 연결한다(43개 이름이 두 파일에서 같고 겹치지 않음).
   - 상가정보(sub3)의 8자리 행정동 코드(예: '50130530')는 adm_dong_code 앞 8자리와 같은 체계다.
3. BC카드 소비: 같은 (월, 관광객구분, 읍면동, 업종) 행이 여러 개다. 도민은 1행, 내국인 관광객은 최대 16행
   (출발 시도별로 보임), 외국인 관광객은 최대 108행(국적별로 보임)으로, 그 구분 컬럼만 빠진 채 나뉘어 있다.
   → 이용건수·소비금액을 합산하고, 합친 원본 행 수를 source_row_count 에 남긴다.
   - 값까지 똑같은 행(약 3,600행)도 서로 다른 시도·국적의 행이므로 지우지 않고 합산한다.
   - 원본에 없는 조합(약 3,700개, 주로 외국인 관광객)은 0 으로 채우지 않는다. 행 없음 = 원본에 없음.
4. 검증: 3의 합계를 (월, 관광객구분, 업종)으로 다시 합쳐 「월간 전체 소비 추이」와 비교한다.
   원본끼리 반올림 차이(수 원)가 있어 칸마다 ±100원까지 허용하고, 넘으면 중단한다.
5. 방문객: 「지역별 방문객」을 쓴다. 「SKT 유동인구」는 2020-01~2026-09 값이 이 파일과 모두 같아
   코드표에만 쓰고, 가공 중에 값이 같은지 다시 확인한다(다르면 중단).
   - 총 방문객 = 내국인 + 외국인.
6. 기간: 카드·방문객 모두 2020-01~2026-09 만 가공한다(START_YEAR_MONTH ~ END_YEAR_MONTH).
   두 데이터가 함께 있는 기간이다. 카드 2026-10, 방문객 2019년은 버린다(검증도 이 기간만 한다).
7. 이 가공은 다시 실행해도 같은 결과가 나온다.

실행: 저장소 루트에서 python backend/collectors/sub1/preprocess.py
"""
import csv
from collections import defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'
OUT_DIR = ROOT_DIR / 'data' / 'processed' / 'sub1'

# 원본 파일 이름 앞부분 (뒤의 기간은 내려받을 때마다 바뀌므로 glob 으로 찾는다)
CARD_PATTERN = '제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv'
VISITOR_PATTERN = '제주 지역별 방문객(읍면동)_*.csv'
SKT_PATTERN = 'SKT 읍면동별 유동인구 (통합)_*.csv'
TOTAL_PATTERN = '제주 월간 전체 소비 추이_BC카드 업종별 이용금액_*.csv'

TOTAL_TOLERANCE_WON = 100  # 규칙 4: 월간 전체 소비 추이와의 허용 오차

# 규칙 6: 가공 기간 (양 끝 포함)
START_YEAR_MONTH = '202001'
END_YEAR_MONTH = '202609'


def in_period(year_month):
    return START_YEAR_MONTH <= year_month <= END_YEAR_MONTH


def find_raw(pattern):
    paths = sorted(RAW_DIR.glob(pattern))
    if not paths:
        raise SystemExit(f'원본이 없습니다: {RAW_DIR / pattern}. 제주관광빅데이터플랫폼에서 내려받아 data/raw/sub1 에 넣으세요.')
    if len(paths) > 1:
        raise SystemExit(f'같은 종류의 원본이 여러 개입니다. 최신 파일 하나만 남기세요: {[p.name for p in paths]}')
    return paths[0]


def read_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(name, columns, rows):
    path = OUT_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    print(f'  {name}: {len(rows):,}행')


def build_region(skt_rows, card_rows):
    """규칙 2: 행정동 코드(SKT) ↔ BC카드 코드를 읍면동 이름으로 연결한 코드표."""
    adm = {}
    for r in skt_rows:
        adm.setdefault(r['읍면동명'], (r['읍면동코드'], r['시군구명']))
    bc = {}
    for r in card_rows:
        bc.setdefault(r['읍면동명'], (r['읍면동코드'], r['지역명']))

    if set(adm) != set(bc):
        raise SystemExit(f'읍면동 이름이 파일마다 다릅니다: {sorted(set(adm) ^ set(bc))}')
    if len({code for code, _ in adm.values()}) != len(adm) or len({code for code, _ in bc.values()}) != len(bc):
        raise SystemExit('읍면동 이름 하나에 코드가 여러 개입니다. 코드표를 다시 확인하세요.')

    rows = []
    for emd_name in adm:
        adm_code, sigungu = adm[emd_name]
        bc_code, area = bc[emd_name]
        rows.append([adm_code, bc_code, sigungu, emd_name, area])
    rows.sort(key=lambda r: r[0])
    write_csv('region.csv', ['adm_dong_code', 'bc_emd_code', 'sigungu_name', 'emd_name', 'area_name'], rows)
    return {r[1]: r[0] for r in rows}, {f'{r[2]} {r[3]}': r[0] for r in rows}


def build_card(card_rows, bc_to_adm, total_rows):
    """규칙 3·4: 숨은 구분(시도·국적)으로 나뉜 행을 합산하고 월간 합계와 대조한다."""
    sums = defaultdict(lambda: [0, 0, 0])  # 이용건수, 소비금액, 원본 행 수
    for r in card_rows:
        if not in_period(r['기준연월']):
            continue
        key = (r['기준연월'], r['관광객구분'], bc_to_adm[r['읍면동코드']], r['업종명'])
        acc = sums[key]
        acc[0] += int(r['이용건수'])
        acc[1] += int(r['소비금액(원)'])
        acc[2] += 1

    rows = [[*key, *values] for key, values in sorted(sums.items())]

    # 규칙 4: 월간 전체 소비 추이와 비교
    by_total_key = defaultdict(int)
    for year_month, visitor_type, _, industry, _, amount, _ in rows:
        by_total_key[(year_month, visitor_type, industry)] += amount
    expected = {(r['기준연월'], r['소비주체 구분'], r['업종명']): int(r['소비금액(원)'])
                for r in total_rows if in_period(r['기준연월'])}
    if set(expected) != set(by_total_key):
        raise SystemExit(f'월간 전체 소비 추이와 (월, 관광객구분, 업종) 조합이 다릅니다: {sorted(set(expected) ^ set(by_total_key))[:5]}')
    worst = max(abs(by_total_key[k] - v) for k, v in expected.items())
    if worst > TOTAL_TOLERANCE_WON:
        raise SystemExit(f'월간 전체 소비 추이와 합계가 {worst:,}원 차이 납니다 (허용 {TOTAL_TOLERANCE_WON}원).')
    print(f'  검증: 월간 전체 소비 추이 {len(expected):,}칸과 합계 일치 (최대 차이 {worst}원)')

    write_csv('card_consumption_monthly.csv',
              ['year_month', 'visitor_type', 'adm_dong_code', 'industry_name', 'use_count', 'amount', 'source_row_count'],
              rows)


def build_visitors(visitor_rows, skt_rows, name_to_adm):
    """규칙 5: 지역별 방문객을 행정동 코드로 바꾸고 SKT 값과 같은지 확인한다."""
    rows = []
    seen = set()
    for r in visitor_rows:
        year_month = r['month'].replace('-', '')
        if not in_period(year_month):
            continue
        adm_code = name_to_adm.get(r['item'])
        if adm_code is None:
            raise SystemExit(f'코드표에 없는 읍면동입니다: {r["item"]!r}')
        if (year_month, adm_code) in seen:
            raise SystemExit(f'방문객 원본에 같은 월·읍면동이 두 번 있습니다: {year_month} {r["item"]}')
        seen.add((year_month, adm_code))
        domestic, foreign = int(r['domestic']), int(r['foreign'])
        rows.append([year_month, adm_code, domestic, foreign, domestic + foreign])
    rows.sort(key=lambda r: (r[0], r[1]))

    by_key = {(r[0], r[1]): r for r in rows}
    mismatch = 0
    for s in skt_rows:
        if not in_period(s['기준연월']):
            continue
        row = by_key.get((s['기준연월'], s['읍면동코드']))
        if row is None or row[2] != int(s['내국인 방문객수']) or row[3] != int(s['외국인 방문객수']):
            mismatch += 1
    if mismatch:
        raise SystemExit(f'지역별 방문객과 SKT 유동인구 값이 {mismatch:,}행 다릅니다. 두 원본의 기간·버전을 확인하세요.')
    print(f'  검증: SKT 유동인구 {len(skt_rows):,}행과 값 일치')

    write_csv('visitors_monthly.csv',
              ['year_month', 'adm_dong_code', 'domestic_visitors', 'foreign_visitors', 'total_visitors'], rows)


def main():
    card_path, visitor_path, skt_path, total_path = (
        find_raw(p) for p in (CARD_PATTERN, VISITOR_PATTERN, SKT_PATTERN, TOTAL_PATTERN))
    print('sub1 가공:')
    card_rows = read_rows(card_path)
    skt_rows = read_rows(skt_path)
    bc_to_adm, name_to_adm = build_region(skt_rows, card_rows)
    build_card(card_rows, bc_to_adm, read_rows(total_path))
    build_visitors(read_rows(visitor_path), skt_rows, name_to_adm)
    print('완료')


if __name__ == '__main__':
    main()
