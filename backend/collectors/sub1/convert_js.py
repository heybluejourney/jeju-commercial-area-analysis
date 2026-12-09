"""sub1 JSON 을 브라우저에서 <script> 로 불러 쓸 수 있는 JS 파일로 변환한다.

입력: data/raw/sub1/*.json  (convert_json.py 결과)
출력: data/raw/sub1/<같은 이름>.js

생성되는 JS 형태
    window.SUB1_DATA = window.SUB1_DATA || {};
    window.SUB1_DATA['visitors'] = [ ...JSON 배열 그대로... ];

- 여러 파일을 함께 불러도 전역 변수가 겹치지 않도록 window.SUB1_DATA 아래에 키별로 넣는다.
- 키는 파일 이름으로 정한다 (DATASET_KEYS). 맞는 키가 없으면 파일 이름을 그대로 쓴다.
- JSON 은 그대로 JS 식이므로 내용을 다시 파싱하지 않고 스트리밍으로 복사한다 (큰 파일도 메모리를 적게 씀).

사용 예 (HTML)
    <script src="/data/sub1/제주 지역별 방문객(읍면동)_2019.01~2026.09.js"></script>
    <script> const rows = window.SUB1_DATA.visitors; </script>

실행: 저장소 루트에서
    python backend/collectors/sub1/convert_js.py               # data/raw/sub1 전체
    python backend/collectors/sub1/convert_js.py 파일.json ...  # 일부만
"""

import json
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub1'

# 파일 이름에 들어 있는 문구 → window.SUB1_DATA 의 키
DATASET_KEYS = [
    ('SKT 읍면동별 유동인구', 'floatingPopulation'),
    ('월간 전체 소비 추이', 'monthlyTotal'),
    ('지역별 방문객', 'visitors'),
    ('지역별 소비_BC카드', 'cardByRegion'),
]


def dataset_key(path):
    for keyword, key in DATASET_KEYS:
        if keyword in path.name:
            return key
    return path.stem


def convert(json_path):
    js_path = json_path.with_suffix('.js')
    key = dataset_key(json_path)
    with open(json_path, encoding='utf-8') as src, open(js_path, 'w', encoding='utf-8', newline='\n') as dst:
        dst.write('// 자동 생성 파일: backend/collectors/sub1/convert_js.py\n')
        dst.write(f'// 원본: {json_path.name}\n')
        dst.write('window.SUB1_DATA = window.SUB1_DATA || {};\n')
        dst.write(f'window.SUB1_DATA[{json.dumps(key)}] = ')
        shutil.copyfileobj(src, dst, 1024 * 1024)
        dst.write(';\n')
    return js_path, key


def main(args):
    paths = [Path(arg).resolve() for arg in args] if args else sorted(RAW_DIR.glob('*.json'))
    if not paths:
        raise SystemExit(f'변환할 JSON 이 없습니다: {RAW_DIR} (먼저 convert_json.py 실행)')

    for json_path in paths:
        js_path, key = convert(json_path)
        size_mb = js_path.stat().st_size / 1024 / 1024
        print(f'{json_path.name}\n  → {js_path.name} (window.SUB1_DATA.{key}, {size_mb:,.1f}MB)')
    print('완료')


if __name__ == '__main__':
    main(sys.argv[1:])
