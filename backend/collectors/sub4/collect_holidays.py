import os
import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv('.env')                                            # 프로젝트 루트의 .env 읽기 (저장소 루트에서 실행)
KEY = os.getenv("DATA_GO_KR_API_KEY")                # 인증키 꺼내기
URL = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo"

rows = []
for year in range(2017, 2027):                   # 2017~2026년
    res = requests.get(URL, params={
        "serviceKey": KEY,
        "solYear": year,                         # 연도 (월은 빼면 1년치)
        "numOfRows": 100,                        # 한 번에 받을 개수
        "_type": "json",                         # JSON으로 받기
    }, timeout=10)                               # 10초 넘으면 실패 처리
    res.raise_for_status()                       # 오류면 여기서 멈춤

    items = res.json()["response"]["body"]["items"]
    if not items:                                # 그 해 공휴일이 없으면 건너뜀
        continue
    item = items["item"]
    rows += item if isinstance(item, list) else [item]   # 1개면 리스트로 감싸기
    print(year, "완료")

# 받은 원본 저장 (raw)
df = pd.DataFrame(rows)
df.to_csv("data/raw/sub4/holidays_raw.csv", index=False, encoding="utf-8-sig")

# 월별 공휴일 수로 바꾸기 → 내 데이터 ym과 연결용
df = df[df["isHoliday"] == "Y"]                  # 실제 쉬는 날만
df["ym"] = df["locdate"].astype(str).str[:6]     # 20260925 → 202609
monthly = df.groupby("ym")["locdate"].nunique().reset_index(name="holiday_count")   # 같은 날짜는 1일로 셈
monthly.to_csv("data/raw/sub4/holidays_monthly.csv", index=False, encoding="utf-8-sig")

print(monthly.tail())                            # 최근 5개월 확인
