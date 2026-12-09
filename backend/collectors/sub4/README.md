# sub4: 시간대·연령대별 소비 패턴

- collect_holidays.py: 공휴일 수집 (한국천문연구원 특일 정보 API) → data/raw/sub4/holidays_monthly.csv
- 시간대별 카드 이용금액: 제주데이터허브 CSV 다운로드 (2017.01~2026.09, 월별) → data/raw/sub4/
- 실행: 프로젝트 루트 .env 에 DATA_GO_KR_API_KEY 입력 후 python backend/collectors/sub4/collect_holidays.py
