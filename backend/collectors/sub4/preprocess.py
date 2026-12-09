import pandas as pd
from pathlib import Path

RAW_DIR = Path('data/raw/sub4')
OUT_DIR = Path('data/processed/sub4')
OUT_DIR.mkdir(parents=True, exist_ok=True)

TIME_ORDER = ['오전', '점심', '오후', '저녁', '밤']
USER_TYPES = ['제주도민', '내국인', '법인', '일본', '중국', '동남아', '기타외국']


def read_csv(path):
    try:
        return pd.read_csv(path, encoding='utf-8-sig')
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding='cp949')


# ---------- 1. 카드 이용금액 ----------
card = read_csv(RAW_DIR / '시간대별카드이용금액현황.csv')
card = card.rename(columns={
    'base_year_month': 'ym',
    'use_amount_by_million': 'amount_million',
})

# 값 점검: 모르는 값이 섞이면 멈춤 (값을 바꾸지는 않음)
assert set(card['time_type']) <= set(TIME_ORDER), '모르는 시간대가 있어요'
unknown = set(card['user_type']) - set(USER_TYPES)
assert not unknown, f'모르는 이용자 구분: {unknown}'

card = card[['ym', 'time_type', 'user_type', 'age_range', 'amount_million']]
card.to_csv(OUT_DIR / 'card_time.csv', index=False, encoding='utf-8-sig')
print('카드:', len(card), '줄 저장 /', card['ym'].min(), '~', card['ym'].max())

# ---------- 2. 공휴일 ----------
hol = read_csv(RAW_DIR / 'holidays_raw.csv')
hol = hol[hol['isHoliday'] == 'Y']
hol = hol.drop_duplicates(subset='locdate')           # 같은 날짜 중복 제거
hol['ym'] = hol['locdate'].astype(str).str[:6].astype(int)
monthly = hol.groupby('ym').size().rename('holiday_count')

# 공휴일 없는 달도 0으로 채우기
all_months = pd.period_range('2017-01', '2026-12', freq='M').strftime('%Y%m').astype(int)
monthly = monthly.reindex(all_months, fill_value=0).rename_axis('ym').reset_index()
monthly.to_csv(OUT_DIR / 'holidays_monthly.csv', index=False, encoding='utf-8-sig')
print('공휴일:', len(monthly), '달 저장 / 2017년 10월 =',
      monthly.loc[monthly['ym'] == 201710, 'holiday_count'].item(), '일')