"""sub1 화면 샘플 데이터(frontend/js/sub1/sampleData.js)를 가공 결과에서 만든다.

입력: data/processed/sub1/*.csv (preprocess.py 결과), backend/collectors/common/region.csv
출력: frontend/js/sub1/sampleData.js

쓰임
- 백엔드 없이 화면을 확인할 때 샘플 어댑터(js/sub1/sampleAdapter.js)가 이 데이터로 API 와 같은 응답을 만든다.
- 샘플 어댑터와 API(/api/sub1/summary) 결과를 비교해 계산 규칙이 같은지 확인하는 기준으로도 쓴다.
  그래서 금액은 DB 와 같은 원 단위 정수로 그대로 둔다(반올림하지 않는다).

규칙
- 원본에 없는 셀은 null(자료 없음, sub1.md Q7). 0 으로 채우지 않는다.
- 이용건수는 [읍면동][유형][업종][월] 로 둔다(Q14·Q15 의 건수 기준을 월 단위로 계산하기 위해).
- 읍면동 순서는 권역 순서(AREA_ORDER) → 행정동 코드 순서. 백엔드 서비스와 같은 순서다.

실행: 저장소 루트에서 python backend/collectors/sub1/build_sample.py
"""

import csv
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
CARD_PATH = ROOT_DIR / 'data' / 'processed' / 'sub1' / 'card_consumption_monthly.csv'
VISIT_PATH = ROOT_DIR / 'data' / 'processed' / 'sub1' / 'visitors_monthly.csv'
REGION_PATH = ROOT_DIR / 'backend' / 'collectors' / 'common' / 'region.csv'
OUT_PATH = ROOT_DIR / 'frontend' / 'js' / 'sub1' / 'sampleData.js'

# 백엔드 app/models/sub1.py 의 VISITOR_TYPES·INDUSTRIES·AREA_ORDER 와 같은 순서
TYPES = ['도민', '내국인 관광객', '외국인 관광객']
INDUSTRIES = ['소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업']
AREA_ORDER = ['제주시 동지역', '제주시 동부지역', '제주시 서부지역', '서귀포시 동지역', '서귀포시 동부지역', '서귀포시 서부지역']
DOWNLOADED_AT = '2026-12-08'   # 원본을 내려받은 날 (화면 기준 표시)


def month_range(first, last):
    months = []
    year, month = int(first[:4]), int(first[4:])
    while f'{year}{month:02d}' <= last:
        months.append(f'{year}{month:02d}')
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return months


def main():
    with open(REGION_PATH, encoding='utf-8') as f:
        regions = list(csv.DictReader(f))
    regions.sort(key=lambda r: (AREA_ORDER.index(r['area_name']), r['adm_dong_code']))
    dong_index = {r['adm_dong_code']: i for i, r in enumerate(regions)}

    with open(CARD_PATH, encoding='utf-8') as f:
        card_rows = list(csv.DictReader(f))
    months = month_range(min(r['year_month'] for r in card_rows), max(r['year_month'] for r in card_rows))
    month_index = {ym: i for i, ym in enumerate(months)}

    D, T, I, M = len(regions), len(TYPES), len(INDUSTRIES), len(months)
    amount = [[[[None] * M for _ in range(I)] for _ in range(T)] for _ in range(D)]
    use_count = [[[[None] * M for _ in range(I)] for _ in range(T)] for _ in range(D)]
    outliers = []
    total = 0
    for r in card_rows:
        d, t, i, m = dong_index[r['adm_dong_code']], TYPES.index(r['visitor_type']), INDUSTRIES.index(r['industry_name']), month_index[r['year_month']]
        amount[d][t][i][m] = int(r['amount'])
        use_count[d][t][i][m] = int(r['use_count'])
        total += int(r['amount'])
        if r['quality_flag'] == 'outlier':
            outliers.append([d, t, i, m])

    visitors = [[[None] * M for _ in range(2)] for _ in range(D)]
    with open(VISIT_PATH, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['year_month'] in month_index:
                d, m = dong_index[r['adm_dong_code']], month_index[r['year_month']]
                visitors[d][0][m] = int(r['domestic_visitors'])
                visitors[d][1][m] = int(r['foreign_visitors'])

    sample = {
        'baseYm': months[-1],
        'downloadedAt': DOWNLOADED_AT,
        'months': months,
        'types': TYPES,
        'industries': INDUSTRIES,
        'areas': AREA_ORDER,
        'dongs': [{'code': r['adm_dong_code'], 'name': r['emd_name'], 'sigungu': r['sigungu_name'], 'area': r['area_name']} for r in regions],
        'amount': amount,         # [읍면동][유형][업종][월] 원, 원본에 없는 셀은 null
        'useCount': use_count,    # [읍면동][유형][업종][월] 건, 원본에 없는 셀은 null
        'outliers': outliers,     # [읍면동, 유형, 업종, 월] quality_flag = 'outlier'
        'visitors': visitors,     # [읍면동][내국인, 외국인][월] SKT 방문 추정치(명)
    }
    header = (
        '/**\n'
        ' * sub1 화면 샘플 데이터. backend/collectors/sub1/build_sample.py 가 data/processed/sub1 에서 만든다(직접 고치지 않는다).\n'
        ' * 금액은 원, 인원은 명(DB 와 같은 단위). 원본에 없는 셀은 null(자료 없음).\n'
        ' * 샘플 어댑터(sampleAdapter.js)가 이 데이터로 API(/api/sub1/options, /summary)와 같은 응답을 만든다.\n'
        ' */\n'
    )
    OUT_PATH.write_text(header + 'export const SAMPLE = ' + json.dumps(sample, ensure_ascii=False, separators=(',', ':')) + ';\n', encoding='utf-8')
    print(f'카드 {len(card_rows):,}행 · 합계 {total:,}원 · 이상치 {len(outliers)}셀 · {M}개월 → {OUT_PATH.name} {OUT_PATH.stat().st_size:,}바이트')


if __name__ == '__main__':
    main()
