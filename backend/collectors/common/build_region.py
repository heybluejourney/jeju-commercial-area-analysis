"""팀 공통 읍면동 코드표(common_region)의 원본 CSV 를 만든다.

출력: backend/collectors/common/region.csv  (43행, git 에 커밋한다. data/ 는 git 제외라 팀원에게 전달되지 않으므로)
DB:   database/migrations/{버전}__common__create_region.sql 이 이 CSV 의 43행을 INSERT 한다.
      팀원은 원본 데이터 없이 python database/migrate.py up 만 하면 코드표가 생긴다.
      코드표를 바꿀 일이 생기면 이 스크립트로 CSV 를 다시 만들고, 바뀐 행을 반영하는 새 마이그레이션을 추가한다.

입력 (sub1 원본, data/raw/sub1/):
  - SKT 읍면동별 유동인구 (통합)_*.csv            행정동 10자리 코드, 시군구명, 읍면동명
  - 제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv 제주관광빅데이터플랫폼 7자리 코드, 읍면동명, 지역명(권역)

규칙
1. 기준 코드는 행정안전부 행정동 10자리 코드(adm_dong_code)다.
2. 두 원본은 읍면동 이름으로 연결한다. 43개 이름이 두 파일에서 같고 겹치지 않아야 하며, 아니면 멈춘다.
3. 파생 코드
   - adm_dong_code8 = adm_dong_code 앞 8자리 (상가정보 sub3 의 adongCd)
   - sigungu_code   = adm_dong_code 앞 5자리 (50110 제주시, 50130 서귀포시)
   - ijto_code8     = ijto_code7 뒤에 '0' (내비게이션 sub2 의 8자리 코드. sub2 가 43개 일치 확인, 2026-12-10)
4. emd_type 은 읍면동명 끝 글자(읍·면·동)다.
5. area_name 은 원본 지역명(권역 6개, 제공처 구분)이다.

실행: 저장소 루트에서 python backend/collectors/common/build_region.py
"""
import csv
from pathlib import Path

COMMON_DIR = Path(__file__).resolve().parent
ROOT_DIR = COMMON_DIR.parents[2]
SUB1_RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'
OUT_PATH = COMMON_DIR / 'region.csv'

SKT_PATTERN = 'SKT 읍면동별 유동인구 (통합)_*.csv'
CARD_PATTERN = '제주 지역별 소비_BC카드 개인_업종별 데이터_*.csv'

COLUMNS = ['adm_dong_code', 'adm_dong_code8', 'ijto_code7', 'ijto_code8',
           'sigungu_code', 'sigungu_name', 'emd_name', 'emd_type', 'area_name']
SIGUNGU = {'50110': '제주시', '50130': '서귀포시'}
EXPECTED_COUNT = 43


def find_raw(pattern):
    paths = sorted(SUB1_RAW_DIR.glob(pattern))
    if len(paths) != 1:
        raise SystemExit(f'{SUB1_RAW_DIR} 에서 {pattern} 파일을 1개 찾아야 하는데 {len(paths)}개입니다.')
    return paths[0]


def read_pairs(path, code_column, extra_column):
    """읍면동명 → (코드, 추가 값). 이름 하나에 코드가 여럿이면 멈춘다."""
    pairs = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            value = (row[code_column], row[extra_column])
            if pairs.setdefault(row['읍면동명'], value) != value:
                raise SystemExit(f'{path.name}: {row["읍면동명"]} 의 코드가 둘 이상입니다: {pairs[row["읍면동명"]]}, {value}')
    return pairs


def build_rows():
    adm = read_pairs(find_raw(SKT_PATTERN), '읍면동코드', '시군구명')
    ijto = read_pairs(find_raw(CARD_PATTERN), '읍면동코드', '지역명')
    if set(adm) != set(ijto):
        raise SystemExit(f'두 원본의 읍면동 이름이 다릅니다: {sorted(set(adm) ^ set(ijto))}')
    if len(adm) != EXPECTED_COUNT:
        raise SystemExit(f'읍면동이 {len(adm)}개입니다 (예상 {EXPECTED_COUNT}개). 행정구역 개편 여부를 확인하세요.')

    rows = []
    for emd_name, (adm_code, sigungu_name) in adm.items():
        ijto_code, area_name = ijto[emd_name]
        sigungu_code = adm_code[:5]
        if SIGUNGU.get(sigungu_code) != sigungu_name:
            raise SystemExit(f'{emd_name}: 시군구 코드 {sigungu_code} 와 이름 {sigungu_name} 이 맞지 않습니다.')
        if not area_name.startswith(sigungu_name):
            raise SystemExit(f'{emd_name}: 권역 {area_name} 이 시군구 {sigungu_name} 와 맞지 않습니다.')
        rows.append({
            'adm_dong_code': adm_code,
            'adm_dong_code8': adm_code[:8],
            'ijto_code7': ijto_code,
            'ijto_code8': ijto_code + '0',
            'sigungu_code': sigungu_code,
            'sigungu_name': sigungu_name,
            'emd_name': emd_name,
            'emd_type': emd_name[-1],
            'area_name': area_name,
        })
    rows.sort(key=lambda r: r['adm_dong_code'])
    for column in ('adm_dong_code8', 'ijto_code7', 'ijto_code8'):
        if len({r[column] for r in rows}) != len(rows):
            raise SystemExit(f'{column} 이 겹칩니다.')
    return rows


def main():
    rows = build_rows()
    with open(OUT_PATH, 'w', encoding='utf-8', newline='\n') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(f'저장: {OUT_PATH.relative_to(ROOT_DIR)} ({len(rows)}행)')


if __name__ == '__main__':
    main()
