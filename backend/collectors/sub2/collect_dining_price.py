"""sub2 외식물가(행정안전부 지방물가정보, 개인서비스 외식비) 원본 수집 스크립트.

행안부 누리집(https://www.mois.go.kr/frt/sub/a02/lpid020101/screen.do)이 iframe 으로 띄우는
하모니시스템 화면의 조회 요청(getIndvSrcvEatoutCstList.do)을 그대로 보내 JSON 을 받는다.
출처는 국가데이터처이고, 예전에 쓰던 제주관광빅데이터플랫폼 '제주 지역별 외식물가' CSV 와 값이 같다.

- 품목 9개 × 시도 16개(세종은 충남에 포함) × 월. 2011-09 부터, 매월 15일 무렵 전월 값이 올라온다.
- 한 번에 최대 12개월만 조회되므로 12개월씩 나눠서 요청한다.
- 원본 응답(JSON)은 data/raw/sub2/mois_dining_price 에 그대로 저장한다.
  가공은 preprocess.py 가 read_raw_prices() 로 원본을 읽어 dining_price_monthly.csv 를 만든다.

매월 갱신 (backend 폴더에서):
    python -m collectors.sub2.collect_dining_price   # 최근 12개월 다시 받기
    python collectors/sub2/preprocess.py             # 가공
    python collectors/sub2/load.py                   # DB 적재
옵션: --full                       2011-01 부터 전체 다시 받기
      --start 202401 --end 202610  기간 직접 지정
"""
import argparse
import json
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

URL = 'https://hamoni.mois.go.kr/portal/lcpr/getIndvSrcvEatoutCstList.do'
FIRST_YM = '201101'
MAX_MONTHS = 12
RETRY = 3
REQUEST_INTERVAL = 0.5

# 화면의 품목 체크박스 값 → 이름 (단위: 1인분, 김밥 1줄('16.12까지 1인분), 삼겹살 환산 전 100~250g·환산 후 200g)
ITEMS = {
    'BA': '냉면',
    'BB': '비빔밥',
    'BC': '김치찌개 백반',
    'BD': '삼겹살 환산 전',
    'BE': '삼겹살 환산 후',
    'BF': '짜장면',
    'BG': '삼계탕',
    'BH': '칼국수',
    'BI': '김밥',
}

ROOT_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT_DIR / 'data' / 'raw' / 'sub2' / 'mois_dining_price'


def add_months(ym, months):
    index = int(ym[:4]) * 12 + int(ym[4:]) - 1 + months
    return f'{index // 12:04d}{index % 12 + 1:02d}'


def latest_ym():
    """화면 기본값과 같은 규칙: 15일부터는 전월, 그 전에는 전전월까지 공개된다."""
    today = date.today()
    return add_months(today.strftime('%Y%m'), -1 if today.day > 14 else -2)


def windows(start, end):
    while start <= end:
        stop = min(add_months(start, MAX_MONTHS - 1), end)
        yield start, stop
        start = add_months(stop, 1)


def fetch(item_code, start, end):
    """시도 전체(searchCtpv 빈 값)의 한 품목·기간 응답 원문을 돌려준다."""
    body = urllib.parse.urlencode({
        'searchItemNo': item_code,
        'searchCtpv': '',
        'searchBgngYm': start,
        'searchEndYm': end,
    }).encode('utf-8')
    request = urllib.request.Request(URL, data=body, headers={'User-Agent': 'Mozilla/5.0'})
    last_error = None
    for attempt in range(1, RETRY + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as res:
                raw = res.read()
            parse_response(raw)  # 형식이 바뀌었으면 여기서 실패해 재시도·중단된다.
            return raw
        except Exception as error:  # 네트워크·파싱 오류 모두 재시도
            last_error = error
            time.sleep(2 * attempt)
    raise RuntimeError(f'{item_code} {start}~{end} 조회 실패: {last_error}')


def parse_response(raw):
    """응답은 JSON 안에 목록이 다시 JSON 문자열로 들어 있다."""
    data = json.loads(raw.decode('utf-8'))
    months = [label.replace('.', '') for label in json.loads(data['colNmList'])]
    rows = json.loads(data['indvSrcvEatoutCstList'])
    return months, rows


def collect(start, end):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for bgng, stop in windows(start, end):
        for item_code, item_name in ITEMS.items():
            raw = fetch(item_code, bgng, stop)
            path = RAW_DIR / f'{item_code}_{bgng}_{stop}.json'
            path.write_bytes(raw)
            _, rows = parse_response(raw)
            print(f'[수집] {bgng}~{stop} {item_name}: 시도 {len(rows)}개 -> {path.name}')
            time.sleep(REQUEST_INTERVAL)


def read_raw_prices():
    """저장된 원본을 모두 읽어 (월, 시도코드, 품목코드) → 값 dict 로 돌려준다.

    여러 번 받은 기간이 겹치면 나중에 수집한 파일 값을 쓴다(값이 고쳐졌을 때 반영).
    값이 없는 월(None, '-')은 건너뛴다.
    """
    files = sorted(RAW_DIR.glob('*.json'), key=lambda p: p.stat().st_mtime)
    if not files:
        raise FileNotFoundError(f'{RAW_DIR}에 원본이 없습니다. collect_dining_price.py 를 먼저 실행하세요.')
    prices = {}
    for path in files:
        item_code = path.name.split('_')[0]
        if item_code not in ITEMS:
            raise ValueError(f'알 수 없는 품목 코드 파일입니다: {path.name}')
        months, rows = parse_response(path.read_bytes())
        for row in rows:
            for index, ym in enumerate(months):
                value = row.get(f'col{index}')
                if value in (None, '', '-'):
                    continue
                prices[(ym, row['ctpvNo'], item_code)] = {
                    'year_month': ym,
                    'region_code': row['ctpvNo'],
                    'region_name': row['ctpvNm'],
                    'menu_code': item_code,
                    'menu_name': ITEMS[item_code],
                    'price': int(value.replace(',', '')),
                }
    return prices


def main():
    parser = argparse.ArgumentParser(description='행안부 외식비(개인서비스) 원본 수집')
    parser.add_argument('--start', help='조회 시작월 YYYYMM (기본: 최근 12개월)')
    parser.add_argument('--end', help='조회 종료월 YYYYMM (기본: 공개된 최신월)')
    parser.add_argument('--full', action='store_true', help=f'{FIRST_YM}부터 전체 수집')
    args = parser.parse_args()

    end = args.end or latest_ym()
    start = FIRST_YM if args.full else (args.start or add_months(end, -(MAX_MONTHS - 1)))
    collect(start, end)

    prices = read_raw_prices()
    last = max(key[0] for key in prices)
    print(f'완료: 원본 전체 {len(prices):,}개 값, 최신월 {last}. 다음으로 preprocess.py 를 실행하세요.')
    for row in sorted(prices.values(), key=lambda r: r['menu_code']):
        if row['region_name'] == '제주' and row['year_month'] == last:
            print(f"  제주 {last} {row['menu_name']}: {row['price']:,}원")


if __name__ == '__main__':
    main()
