"""sub5 제주지역 물가지수 동향 수집 스크립트.

공공데이터포털 「제주특별자치도_제주지역물가지수동향」(데이터 ID 15051469, 파일데이터를 변환한 odcloud API)을
받아 data/raw/sub5 에 JSON 그대로 저장한다. 연 단위(소비자물가·생활물가·신선식품, 2020년=100)이다.

실행: 저장소 루트에서 python backend/collectors/sub5/collect.py
선행: 루트 .env 의 DATA_GO_KR_API_KEY (공공데이터포털 Encoding 키)
"""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

URL = ('https://api.odcloud.kr/api/15051469/v1/'
       'uddi:dbfc11d4-0e1b-4086-a80c-9a1796405bda_201811211538')
PER_PAGE = 1000
RETRY = 3

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub5'


def load_api_key():
    key = os.environ.get('DATA_GO_KR_API_KEY')
    env_path = ROOT_DIR / '.env'
    if not key and env_path.exists():
        for line in env_path.read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('DATA_GO_KR_API_KEY='):
                key = line.split('=', 1)[1].split('#', 1)[0].strip()
    if not key:
        raise SystemExit('DATA_GO_KR_API_KEY 가 프로젝트 루트 .env 에 없습니다.')
    # Encoding 키(%포함)로 들어와도 한 번 풀어서 urlencode 에서 다시 인코딩한다.
    return urllib.parse.unquote(key)


def call(api_key, page):
    query = urllib.parse.urlencode({
        'serviceKey': api_key, 'page': page, 'perPage': PER_PAGE, 'returnType': 'JSON',
    })
    last_error = None
    for attempt in range(1, RETRY + 1):
        try:
            with urllib.request.urlopen(f'{URL}?{query}', timeout=30) as res:
                return json.loads(res.read().decode('utf-8'))
        except Exception as error:  # 네트워크·파싱·API 오류 모두 재시도
            last_error = error
            time.sleep(2 * attempt)
    raise RuntimeError(f'물가지수 API 호출 실패: {last_error}')


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    api_key = load_api_key()
    rows = []
    page = 1
    while True:
        data = call(api_key, page)
        items = data.get('data') or []
        rows.extend(items)
        total = data.get('totalCount', len(rows))
        print(f'[물가지수] {page}페이지, 누적 {len(rows)}/{total}')
        if not items or len(rows) >= total:
            break
        page += 1
        time.sleep(0.1)

    path = RAW_DIR / 'price_index_api.json'
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    meta = {
        'collectedAt': datetime.now().isoformat(timespec='seconds'),
        'savedCount': len(rows),
        'url': URL,
        'dataId': '15051469',
    }
    (RAW_DIR / 'price_index_api_meta.json').write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'완료: {len(rows)}건 저장 -> {path}')


if __name__ == '__main__':
    main()
