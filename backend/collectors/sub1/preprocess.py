"""sub1 가공 스크립트: 제주관광빅데이터플랫폼 CSV 를 DB 테이블 모양의 CSV 로 만든다.

입력: data/raw/sub1/  (사람이 내려받은 원본, 고치지 않음. 바로 아래 파일만 읽고 하위 폴더는 읽지 않는다)
  - 제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv     월 × 관광객구분 × 읍면동(BC 7자리 코드) × 업종 5개
  - 제주 지역별 방문객(읍면동)_*.csv                    월('YYYY-MM') × '시군구 읍면동' 이름, 내국인·외국인 방문객 수 (2019-01~)
  - SKT 읍면동별 유동인구 (통합)_*.csv                   월 × 읍면동(행정동 10자리 코드), 내국인·외국인 방문객 수 (2020-01~)
  - 제주 월간 전체 소비 추이_BC카드 업종별 이용금액_*.csv  월 × 관광객구분 × 업종 합계 (검증용)
코드표: backend/collectors/common/region.csv  (팀 공통 읍면동 코드표 43개, DB 의 common_region 과 같은 값)
출력: data/processed/sub1/*.csv  (DB 테이블과 컬럼 이름·순서가 같다)
  - card_consumption_monthly.csv  월 × 관광객구분 × 읍면동 × 업종, 이용건수·소비금액·품질 표시 (2020-01~2026-09)
  - visitors_monthly.csv          월 × 읍면동, 내국인·외국인·총 방문객 수 (2020-01~2026-09)

가공 규칙 (결정 근거는 docs/01_서비스기획_아키텍처설계서/sub1.md 의 Q번호)
1. 연월은 'YYYYMM' 6자리 문자열, 코드는 문자열로 둔다(앞자리 0 보존). 금액은 원 단위 정수다.
2. 읍면동 기준 코드는 행정동 10자리 코드(adm_dong_code, 예: '5011025000')다. (Q13)
   - 코드는 팀 공통 코드표(common/region.csv)에서 가져온다. BC카드 7자리 코드는 ijto_code7 로,
     방문객의 '시군구 읍면동' 이름은 sigungu_name + emd_name 으로 행정동 코드에 연결한다.
   - 원본의 (코드, 읍면동명) 조합이 코드표와 하나라도 다르면 멈춘다(행정구역 개편·제공처 코드 변경 감지).
   - 코드표 자체는 backend/collectors/common/build_region.py 가 만든다.
3. BC카드 소비: 같은 (월, 관광객구분, 읍면동, 업종) 행이 여러 개다. 도민은 1행, 내국인 관광객은 최대 16행
   (거주 시·도별로 보임: 17개 시·도 - 제주), 외국인 관광객은 최대 105행(국적별로 보임)으로, 그 구분 컬럼만
   빠진 채 나뉘어 있다. 키 안의 행은 이용건수 오름차순이라 행 순서로 시·도·국적을 알 수 없다. (Q11)
   → 이용건수·소비금액을 합산하고, 합친 원본 행 수를 source_row_count 에 남긴다.
   - 값까지 똑같은 행(약 3,500행)도 서로 다른 시·도·국적의 행이므로 지우지 않고 합산한다.
   - 원본에 없는 조합(약 3,600개, 주로 외국인 관광객)은 0 으로 채우지 않는다. 행 없음 = 원본에 없음. (Q7)
4. 검증(R12): 3의 합계를 (월, 관광객구분, 업종)으로 다시 합쳐 「월간 전체 소비 추이」와 비교한다. (Q9)
   원본 행마다 원 단위로 반올림돼 있어, 칸마다 |차이| ≤ 0.5원 × 그 칸에 합친 원본 행 수 까지 허용하고 넘으면 중단한다.
5. 방문객: 「지역별 방문객」을 쓴다. 「SKT 유동인구」는 2020-01~2026-09 값이 이 파일과 모두 같아
   코드표에만 쓰고, 가공 중에 값이 같은지 다시 확인한다(다르면 중단).
   - 총 방문객 = 내국인 + 외국인. 방문객 수는 연인원(읍면동 간 중복 포함) 추정치다. (Q4)
6. 기간: 카드·방문객 모두 2020-01~2026-09 만 가공한다(START_YEAR_MONTH ~ END_YEAR_MONTH).
   두 데이터가 함께 있는 기간이다. 카드 2026-10, 방문객 2019년은 버린다(검증도 이 기간만 한다). (Q10)
7. 소액 경고(R10): 건당 금액이 MIN_UNIT_AMOUNT(100원) 미만인 원본 행은 지우지 않고 행 수만 경고로 출력한다.
   합계 영향이 사실상 0이고, 지우면 4의 합계 검증이 어긋난다. (Q5)
8. 이상치 표시(R14): 합산한 셀(관광객구분 × 읍면동 × 업종 시계열)마다
   - 고액 달: 값 ≥ 1억 원이고, 그 시계열 전체 기간 중앙값의 10배 초과.
   - 후보: 고액 달 중 직전 12개월 중앙값의 10배도 넘는 달. 직전 12개월 중앙값은 고액 달을 빼고
     값이 있는 달이 3개 이상일 때만 계산한다(앞선 고액 달이 기준선을 끌어올리지 않게).
   - 후보가 앞뒤 달과 이어지지 않은 단발이거나, 4개월 이상 이어지면 quality_flag = 'outlier'.
     2 ~ 3개월 이어지는 후보는 추세(성수기·성장)로 보고 표시하지 않는다.
   - 두 기준을 함께 쓰는 이유: 전체 중앙값만 쓰면 코로나기(2020-02~2022)에 눌린 시계열에서 코로나 전·회복기 값이
     모두 걸리고, 직전 12개월만 쓰면 코로나기의 낮은 기준선 때문에 2021년 회복기가 장기 급등으로 걸린다.
   - 값은 바꾸지 않는다. 화면·인사이트에서 순위·최고/최저·급증 문구를 계산할 때만 뺀다. (Q6)
9. 정정 추적: 출력 전에 직전 가공 결과(card_consumption_monthly.csv)가 있으면 (월, 관광객구분, 업종) 합계를
   비교해 REVISION_ALERT_PCT(1%)를 넘게 바뀐 칸을 출력한다. 원본은 매번 전체 기간이 와서 과거 월 정정이
   그대로 반영되므로, 무엇이 바뀌었는지 남기기 위함이다. 이전 원본은 data/raw/sub1/archive/{내려받은 날짜}/ 에 옮겨 둔다. (Q10)
10. 이 가공은 다시 실행해도 같은 결과가 나온다.

실행: 저장소 루트에서 python backend/collectors/sub1/preprocess.py
"""
import csv
import statistics
from collections import defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'
OUT_DIR = ROOT_DIR / 'data' / 'processed' / 'sub1'
REGION_PATH = BACKEND_DIR / 'collectors' / 'common' / 'region.csv'  # 팀 공통 읍면동 코드표

# 원본 파일 이름 앞부분 (뒤의 기간은 내려받을 때마다 바뀌므로 glob 으로 찾는다)
CARD_PATTERN = '제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv'
VISITOR_PATTERN = '제주 지역별 방문객(읍면동)_*.csv'
SKT_PATTERN = 'SKT 읍면동별 유동인구 (통합)_*.csv'
TOTAL_PATTERN = '제주 월간 전체 소비 추이_BC카드 업종별 이용금액_*.csv'

CARD_FILE = 'card_consumption_monthly.csv'
CARD_COLUMNS = ['year_month', 'visitor_type', 'adm_dong_code', 'industry_name',
                'use_count', 'amount', 'source_row_count', 'quality_flag']

# 규칙 6: 가공 기간 (양 끝 포함)
START_YEAR_MONTH = '202001'
END_YEAR_MONTH = '202609'

ROUNDING_PER_ROW_WON = 0.5     # 규칙 4: 원본 행 하나의 최대 반올림 오차
MIN_UNIT_AMOUNT = 100          # 규칙 7: 건당 최소 금액(원)

OUTLIER_MIN_AMOUNT = 100_000_000  # 규칙 8: 1억 원
OUTLIER_RATIO = 10                # 규칙 8: 전체 중앙값·직전 중앙값의 몇 배 초과
OUTLIER_WINDOW = 12               # 규칙 8: 직전 몇 개월
OUTLIER_MIN_HISTORY = 3           # 규칙 8: 직전 기간에 (고액 달을 뺀) 값이 있는 달이 최소 몇 개
OUTLIER_LONG_RUN = 3              # 규칙 8: 이 개월 수를 넘게 이어지면 추세가 아닌 검토 대상
OUTLIER_FLAG = 'outlier'

REVISION_ALERT_PCT = 1.0          # 규칙 9: 직전 가공 결과 대비 변화율(%) 경고 기준


def in_period(year_month):
    return START_YEAR_MONTH <= year_month <= END_YEAR_MONTH


def month_index(year_month):
    return int(year_month[:4]) * 12 + int(year_month[4:]) - 1


def find_raw(pattern):
    paths = sorted(RAW_DIR.glob(pattern))
    if not paths:
        raise SystemExit(f'원본이 없습니다: {RAW_DIR / pattern}. 제주관광빅데이터플랫폼에서 내려받아 data/raw/sub1 에 넣으세요.')
    if len(paths) > 1:
        raise SystemExit(f'같은 종류의 원본이 여러 개입니다. 최신 파일 하나만 남기고 나머지는 archive/ 로 옮기세요: {[p.name for p in paths]}')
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


def load_region(skt_rows, card_rows):
    """규칙 2: 팀 공통 코드표를 읽고, 원본의 (코드, 읍면동명)이 코드표와 같은지 확인한다."""
    if not REGION_PATH.exists():
        raise SystemExit(f'공통 코드표가 없습니다: {REGION_PATH}. git pull 로 받거나 common/build_region.py 로 만드세요.')
    with open(REGION_PATH, encoding='utf-8', newline='') as f:
        region = list(csv.DictReader(f))

    expected_adm = {(r['adm_dong_code'], r['emd_name']) for r in region}
    expected_bc = {(r['ijto_code7'], r['emd_name']) for r in region}
    found_adm = {(r['읍면동코드'], r['읍면동명']) for r in skt_rows}
    found_bc = {(r['읍면동코드'], r['읍면동명']) for r in card_rows}
    for label, found, expected in (('SKT 유동인구', found_adm, expected_adm), ('BC카드 소비', found_bc, expected_bc)):
        if found != expected:
            raise SystemExit(f'{label} 원본의 읍면동 코드·이름이 공통 코드표와 다릅니다: {sorted(found ^ expected)}')
    print(f'  코드표: 공통 읍면동 {len(region)}개와 원본 코드·이름 일치')

    bc_to_adm = {r['ijto_code7']: r['adm_dong_code'] for r in region}
    name_to_adm = {f"{r['sigungu_name']} {r['emd_name']}": r['adm_dong_code'] for r in region}
    adm_to_name = {r['adm_dong_code']: r['emd_name'] for r in region}
    return bc_to_adm, name_to_adm, adm_to_name


def check_totals(rows, total_rows):
    """규칙 4 (R12): 합산 결과를 월간 전체 소비 추이와 반올림 상한 안에서 대조한다."""
    amount = defaultdict(int)
    source_rows = defaultdict(int)
    for year_month, visitor_type, _, industry, _, amt, n_rows, _ in rows:
        key = (year_month, visitor_type, industry)
        amount[key] += amt
        source_rows[key] += n_rows
    expected = {(r['기준연월'], r['소비주체 구분'], r['업종명']): int(r['소비금액(원)'])
                for r in total_rows if in_period(r['기준연월'])}
    if set(expected) != set(amount):
        raise SystemExit(f'월간 전체 소비 추이와 (월, 관광객구분, 업종) 조합이 다릅니다: {sorted(set(expected) ^ set(amount))[:5]}')

    worst_diff, worst_ratio = 0, 0.0
    for key, value in expected.items():
        diff = abs(amount[key] - value)
        limit = ROUNDING_PER_ROW_WON * source_rows[key]
        if diff > limit:
            raise SystemExit(f'월간 전체 소비 추이와 {key} 합계가 {diff:,}원 차이 납니다 '
                             f'(반올림 상한 {limit:,.1f}원 = 0.5원 × 원본 {source_rows[key]:,}행). 원본 버전·누락을 확인하세요.')
        worst_diff = max(worst_diff, diff)
        worst_ratio = max(worst_ratio, diff / limit if limit else 0.0)
    print(f'  검증(R12): 월간 전체 소비 추이 {len(expected):,}칸 합계 일치 '
          f'(최대 차이 {worst_diff}원, 반올림 상한 대비 최대 {worst_ratio:.0%})')


def flag_outliers(rows, adm_to_name):
    """규칙 8 (R14): 셀 시계열에서 단발성·장기 고액 구간에 'outlier' 를 표시한다. rows 를 그 자리에서 고친다."""
    series = defaultdict(dict)  # (구분, 읍면동, 업종) → {월 순번: 행}
    for row in rows:
        series[(row[1], row[2], row[3])][month_index(row[0])] = row

    flagged = []
    for key, by_month in series.items():
        full_median = statistics.median(row[5] for row in by_month.values())
        high = {idx for idx, row in by_month.items()
                if row[5] >= OUTLIER_MIN_AMOUNT and full_median > 0 and row[5] > OUTLIER_RATIO * full_median}
        candidates = set()
        for idx in high:
            history = [by_month[i][5] for i in range(idx - OUTLIER_WINDOW, idx) if i in by_month and i not in high]
            if len(history) < OUTLIER_MIN_HISTORY:
                continue
            median = statistics.median(history)
            if median > 0 and by_month[idx][5] > OUTLIER_RATIO * median:
                candidates.add(idx)

        # 이어진 달끼리 묶어 길이로 판단한다.
        for idx in sorted(candidates):
            if idx - 1 in candidates:
                continue  # 구간의 첫 달에서만 처리
            run = [idx]
            while run[-1] + 1 in candidates:
                run.append(run[-1] + 1)
            if len(run) == 1 or len(run) > OUTLIER_LONG_RUN:
                for i in run:
                    by_month[i][7] = OUTLIER_FLAG
                    flagged.append(by_month[i])

    print(f'  이상치 표시(R14): {len(flagged)}셀에 quality_flag={OUTLIER_FLAG!r}')
    for row in sorted(flagged, key=lambda r: (r[1], r[2], r[3], r[0])):
        print(f'    {row[0]} {row[1]} {adm_to_name[row[2]]} {row[3]} {row[5] / 1e8:,.1f}억 원')


def report_revisions(rows):
    """규칙 9: 직전 가공 결과와 (월, 관광객구분, 업종) 합계를 비교해 바뀐 칸을 출력한다."""
    previous_path = OUT_DIR / CARD_FILE
    if not previous_path.exists():
        print('  정정 추적: 직전 가공 결과가 없어 비교하지 않음')
        return

    def totals(items):
        out = defaultdict(int)
        for year_month, visitor_type, industry, amount in items:
            out[(year_month, visitor_type, industry)] += amount
        return out

    with open(previous_path, encoding='utf-8', newline='') as f:
        before = totals((r['year_month'], r['visitor_type'], r['industry_name'], int(r['amount'])) for r in csv.DictReader(f))
    after = totals((r[0], r[1], r[3], r[5]) for r in rows)

    common = set(before) & set(after)
    changed = []
    for key in sorted(common):
        if before[key] and abs(after[key] - before[key]) / before[key] * 100 > REVISION_ALERT_PCT:
            changed.append((key, before[key], after[key]))
    added, removed = len(set(after) - set(before)), len(set(before) - set(after))
    print(f'  정정 추적: 직전 결과와 공통 {len(common):,}칸 중 {REVISION_ALERT_PCT}% 넘게 바뀐 칸 {len(changed)}개'
          f', 새로 생긴 칸 {added}개, 없어진 칸 {removed}개')
    for (year_month, visitor_type, industry), old, new in changed:
        print(f'    {year_month} {visitor_type} {industry}: {old:,} → {new:,} ({(new - old) / old:+.1%})')


def build_card(card_rows, bc_to_adm, total_rows, adm_to_name):
    """규칙 3·4·7·8·9: 숨은 구분(시·도·국적)으로 나뉜 행을 합산하고 검증·표시한다."""
    sums = defaultdict(lambda: [0, 0, 0])  # 이용건수, 소비금액, 원본 행 수
    low_unit_rows = 0
    for r in card_rows:
        if not in_period(r['기준연월']):
            continue
        count, amount = int(r['이용건수']), int(r['소비금액(원)'])
        if amount < MIN_UNIT_AMOUNT * count:
            low_unit_rows += 1
        key = (r['기준연월'], r['관광객구분'], bc_to_adm[r['읍면동코드']], r['업종명'])
        acc = sums[key]
        acc[0] += count
        acc[1] += amount
        acc[2] += 1

    rows = [[*key, *values, ''] for key, values in sorted(sums.items())]
    print(f'  소액 경고(R10): 건당 {MIN_UNIT_AMOUNT}원 미만 원본 행 {low_unit_rows}개 (지우지 않고 합산)')

    check_totals(rows, total_rows)
    flag_outliers(rows, adm_to_name)
    report_revisions(rows)
    write_csv(CARD_FILE, CARD_COLUMNS, rows)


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
    checked = mismatch = 0
    for s in skt_rows:
        if not in_period(s['기준연월']):
            continue
        checked += 1
        row = by_key.get((s['기준연월'], s['읍면동코드']))
        if row is None or row[2] != int(s['내국인 방문객수']) or row[3] != int(s['외국인 방문객수']):
            mismatch += 1
    if mismatch:
        raise SystemExit(f'지역별 방문객과 SKT 유동인구 값이 {mismatch:,}행 다릅니다. 두 원본의 기간·버전을 확인하세요.')
    print(f'  검증: SKT 유동인구 {checked:,}행과 값 일치')

    write_csv('visitors_monthly.csv',
              ['year_month', 'adm_dong_code', 'domestic_visitors', 'foreign_visitors', 'total_visitors'], rows)


def main():
    card_path, visitor_path, skt_path, total_path = (
        find_raw(p) for p in (CARD_PATTERN, VISITOR_PATTERN, SKT_PATTERN, TOTAL_PATTERN))
    print('sub1 가공:')
    card_rows = read_rows(card_path)
    skt_rows = read_rows(skt_path)
    bc_to_adm, name_to_adm, adm_to_name = load_region(skt_rows, card_rows)
    build_card(card_rows, bc_to_adm, read_rows(total_path), adm_to_name)
    build_visitors(read_rows(visitor_path), skt_rows, name_to_adm)
    print('완료')


if __name__ == '__main__':
    main()
