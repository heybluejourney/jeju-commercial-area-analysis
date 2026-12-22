# sub5: 제주지역 물가지수 동향

카드 소비(명목)를 물가로 나눠 실질 소비를 보는 주제입니다. sub5가 직접 수집·적재하는 자료는 2개이고, 카드 소비는 sub1이 적재한 테이블을 읽기만 합니다.

| 자료 | 출처 | 원본 위치 | 적재 테이블 |
| --- | --- | --- | --- |
| 제주지역 물가지수 동향(연 단위 2014~2024, 2020년=100) | 공공데이터포털 오픈API(제주연구원) | `data/raw/sub5/price_index_api.json` | `sub5_price_index_yearly`(분석 기간 2020~2024, 5행) |
| 소비자동향조사(한국은행, 지역별)(월), 제주 | KOSIS 통계표 다운로드(받은 xlsx를 CSV로 변환) | `data/raw/sub5/소비자 동향 조사.csv` | `sub5_consumer_survey_monthly`(세로형, 2,160행) |
| BC카드 개인 소비(읽기만) | sub1이 적재 | - | `sub1_card_consumption_monthly` |

## 실행 순서 (저장소 루트에서)

1. `python backend/collectors/sub5/collect.py`: 물가지수 API 수집 → `data/raw/sub5/` (루트 `.env`의 `DATA_GO_KR_API_KEY` 필요, Encoding 키). 소비자동향조사는 파일을 직접 내려받아 `data/raw/sub5/`에 둡니다.
2. `python backend/collectors/sub5/preprocess.py`: 가공 → `data/processed/sub5/*.csv`
3. `alembic upgrade head`: 테이블 생성(리비전 `202612091117_sub5_create_tables`, 예전 `migrate.py`는 사용 중지)
4. `python backend/collectors/sub5/load.py`: sub5 테이블만 비우고 다시 적재 + 행 수·합계 검증(트랜잭션 하나, 몇 번 실행해도 결과 같음)

## 화면·API

- 화면 `frontend/pages/sub5.html`, API `GET /api/sub5/options`·`summary`·`survey`·`insight`, `POST /api/sub5/chat`
- `insight`(조건별 요약)는 AI를 쓰지 않는 고정 문장입니다(2026-12-22). 질문하기만 AI를 부릅니다.
- 한계: 물가지수는 제주 전체 연 단위라 실질 증감은 2021~2024년만 계산합니다. 상세는 `docs/01_서비스기획_아키텍처설계서/sub5.md`.

## 테스트 (저장소 루트에서)

- `python -m pytest backend/tests/sub5`: 91개(서비스·API·ORM·길이 한도·정합성). AI는 가짜 응답, 실제 DB는 읽기만 하며 DB가 꺼져 있으면 건너뜁니다.
- `python qa/run.py sub5 test`: QA 점검 245개(가짜 DB·가짜 AI), `python qa/run.py sub5 mutate`: 변이 22개. 명세는 `docs/SPEC_sub5.md`.
