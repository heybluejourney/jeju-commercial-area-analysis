"""sub3 상가(상권)정보 수집 스크립트.

소상공인시장진흥공단_상가(상권)정보 API에서 제주특별자치도(시도코드 50) 전체 상가와
업종 분류표(대/중/소)를 받아 data/raw/sub3 에 저장한다.

실행: python -m collectors.sub3.collect   (backend 폴더에서)
옵션: --max-pages N  (테스트용으로 N페이지만 수집)
"""
import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_URL = 'http://apis.data.go.kr/B553077/api/open/sdsc2/'
JEJU_CTPRVN_CD = '50'
NUM_OF_ROWS = 1000
RETRY = 3

BACKEND_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BACKEND_DIR.parent / 'data' / 'raw' / 'sub3'


def load_api_key():
    key = os.environ.get('DATA_GO_KR_API_KEY')
    env_path = BACKEND_DIR.parent / '.env'
    if not key and env_path.exists():
        for line in env_path.read_text(encoding='utf-8').splitlines():
            if line.startswith('DATA_GO_KR_API_KEY='):
                key = line.split('=', 1)[1].strip()
    if not key:
        raise SystemExit('DATA_GO_KR_API_KEY 가 프로젝트 루트 .env 에 없습니다.')
    # Encoding 키(%포함)로 들어와도 한 번 풀어서 urlencode 에서 다시 인코딩한다.
    return urllib.parse.unquote(key)


def call(api_key, endpoint, **params):
    query = urllib.parse.urlencode({'serviceKey': api_key, 'type': 'json', **params})
    url = f'{BASE_URL}{endpoint}?{query}'
    last_error = None
    for attempt in range(1, RETRY + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as res:
                data = json.loads(res.read().decode('utf-8'))
            code = data['header']['resultCode']
            if code != '00':
                raise RuntimeError(f"API 오류 {code}: {data['header'].get('resultMsg')}")
            return data
        except Exception as error:  # 네트워크·파싱·API 오류 모두 재시도
            last_error = error
            time.sleep(2 * attempt)
    raise RuntimeError(f'{endpoint} 호출 실패: {last_error}')


def collect_codes(api_key):
    """업종 대/중/소분류 코드표를 저장한다."""
    for name in ('largeUpjongList', 'middleUpjongList', 'smallUpjongList'):
        data = call(api_key, name, pageNo=1, numOfRows=2000)
        items = data['body']['items']
        path = RAW_DIR / f'{name}.json'
        path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding='utf-8')
        print(f'[코드표] {name}: {len(items)}건 -> {path.name}')


def collect_stores(api_key, max_pages):
    """제주 전체 상가를 JSON Lines 로 저장한다."""
    path = RAW_DIR / 'stores_jeju.jsonl'
    page = 1
    saved = 0
    total = None
    stdr_ym = None
    with path.open('w', encoding='utf-8') as out:
        while True:
            data = call(api_key, 'storeListInDong', pageNo=page, numOfRows=NUM_OF_ROWS,
                        divId='ctprvnCd', key=JEJU_CTPRVN_CD)
            body = data['body']
            total = int(body['totalCount'])
            stdr_ym = data['header'].get('stdrYm')
            items = body['items'] or []
            for item in items:
                out.write(json.dumps(item, ensure_ascii=False) + '\n')
            saved += len(items)
            print(f'[상가] {page}페이지, 누적 {saved}/{total}')
            if not items or saved >= total or (max_pages and page >= max_pages):
                break
            page += 1
            time.sleep(0.1)
    meta = {
        'collectedAt': datetime.now().isoformat(timespec='seconds'),
        'stdrYm': stdr_ym,
        'totalCount': total,
        'savedCount': saved,
        'endpoint': 'storeListInDong',
        'ctprvnCd': JEJU_CTPRVN_CD,
    }
    (RAW_DIR / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'완료: {saved}건 저장 (기준월 {stdr_ym}) -> {path}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--max-pages', type=int, default=0, help='테스트용 최대 페이지 수 (0이면 전체)')
    args = parser.parse_args()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    api_key = load_api_key()
    collect_codes(api_key)
    collect_stores(api_key, args.max_pages)


if __name__ == '__main__':
    main()
