# sub5(제주지역 물가지수 동향) 실행 흐름

사용자 ↔ 프론트엔드 ↔ 백엔드 ↔ DB 사이에서 어떤 파일이 어떤 순서로 실행되는지 정리한다.
경로는 모두 `AICommericalAreaAnalysis/` 기준이다. 줄 번호는 작성 시점(2026-12-15) 기준이라 코드가 바뀌면 어긋날 수 있다.

## 1. 전체 구조 한눈에 보기

```
사용자(브라우저)
   │  http://localhost:8000/pages/sub5.html  (127.0.0.1:8000 도 가능)
   ▼
[프론트엔드]  frontend/pages/sub5.html → js/sub5/main.js → js/common/{layout,api,chat,utils}.js
   │  fetch  GET /api/sub5/options | /summary | /survey | /insight,  POST /api/sub5/chat
   ▼
[백엔드]  main.py → routers/sub5.py → services/sub5.py ─┬→ repositories/sub5.py ─┬→ models/sub5.py ─→ [DB] sub5_* 테이블
                                                         │                        ├→ models/common.py ─→ [DB] common_region
                                                         │                        └→ 테이블 정의(CARD) ─→ [DB] sub1_card_consumption_monthly (읽기만)
                                                         └→ common/insight.py · chat.py · prompt.py → ai_client.py ─→ [AI 서버]
```

sub3와 다른 점 세 가지

- 카드 소비는 **sub1이 적재한 테이블을 읽기만** 한다. ORM 모델이 아니라 `repositories/sub5.py`의 가벼운 테이블 정의(`CARD`)로 조회한다(같은 테이블을 두 번 매핑하는 충돌을 피하려고).
- 화면 조회가 두 갈래다. 조건에 따라 바뀌는 `/summary`(연도별 증감·그룹 비교)와, 조건과 무관하게 페이지 진입 때 한 번만 부르는 `/survey`(소비자동향과 도민 소비)가 있다.
- 계산의 핵심은 `실질 = 명목 ÷ (소비자물가지수/100)`이다. 물가지수가 연 단위·제주 전체 하나뿐이라 모든 그룹에 같은 물가를 적용한다.

| 계층 | 파일 | 역할 |
|---|---|---|
| 화면 | `frontend/pages/sub5.html`, `frontend/css/sub5.css`, `frontend/css/style.css` | 뼈대·스타일 |
| 화면 로직 | `frontend/js/sub5/main.js` | 조건 상태 관리, API 호출, 한 줄 결론·KPI 3개·차트 렌더링 |
| 화면 공통 | `js/common/layout.js` · `api.js` · `chat.js` · `utils.js` | 헤더/푸터, fetch 래퍼, 질문하기 컴포넌트, 숫자 포맷·인사이트 렌더 |
| 진입점 | `backend/app/main.py` | FastAPI 앱, 라우터 등록, 프론트 정적 파일 서빙 |
| 라우터 | `backend/app/routers/sub5.py` | URL 매핑, 요청 검증, 세션 주입 |
| 스키마 | `backend/app/schemas/sub5.py`, `schemas/common.py` | 요청·응답 형식(Pydantic, camelCase 변환) |
| 서비스 | `backend/app/services/sub5.py` | 명목·물가·실질 증감 계산, 상관, 404 검증, AI 입력 구성 |
| 리포지토리 | `backend/app/repositories/sub5.py` | 조회 쿼리(집계까지만, 증감률 계산 안 함) |
| 모델 | `backend/app/models/sub5.py`, `models/common.py`, `models/base.py` | 물가·소비자동향·읍면동 테이블 ↔ 클래스 매핑 |
| 코어 | `backend/app/core/config.py`, `core/database.py` | .env 설정, DB 엔진·세션 |
| AI 공통 | `backend/app/common/insight.py`, `chat.py`, `prompt.py`, `ai_client.py` | 프롬프트 생성, AI 서버 호출 |
| DB | `database/migrations/202612091117__sub5__create_tables.sql` | 테이블 2개 생성(물가 연 단위, 소비자동향 월 단위) |

## 2. 서버 시작 시 (사용자 요청 이전)

1. `uvicorn app.main:app` 실행 → `backend/app/main.py` 로드
2. `core/config.py` 가 `.env`(DATABASE_URL, AI_SERVER_URL, AI_TEAM_TOKEN 등)를 읽음
3. `main.py` 가 `routers/sub1~sub5` 를 import 하고 `include_router` 로 등록 (sub5 는 `/api/sub5` 라우터)
4. `lifespan` → `core/database.py: open_pool()` 이 SQLAlchemy 엔진과 psycopg 풀을 생성 (DB 가 꺼져 있어도 서버는 뜸)
5. 맨 마지막에 `StaticFiles` 로 `frontend/` 를 `/` 에 마운트 → 화면과 API 가 같은 출처(8000 포트)
   - 그래서 `file://` 로 열거나 Live Server(5500)로 열면 화면이 안 뜨거나 API 호출이 막힌다(`docs/03_트러블슈팅보고서/sub5_트러블슈팅보고서.md` S5-07).
   - `AI_TEAM_TOKEN` 이 비어 있으면 서버는 뜨지만 `/chat` 은 502, `/insight` 는 규칙 요약(`fallback: true`)이 된다(S5-10).

## 3. 시나리오 ① 페이지 접속

```
브라우저 → GET /pages/sub5.html          (main.py 의 StaticFiles 가 frontend/pages/sub5.html 응답)
        → css/style.css, css/sub5.css, Chart.js(CDN)
        → <script type="module"> js/sub5/main.js
```

`main.js` 의 `init()`(줄 461) 실행 순서:

1. `initLayout('sub5')` (`common/layout.js`) — 헤더·푸터 그림, 주제 탭 활성화, `GET /api/health` 로 DB·AI 상태 배지 표시
2. `api.get('/api/sub5/options')` — 실패하면 `showSummaryError()` 로 오류 박스를 띄우고 중단
3. 응답의 `defaultFromYear`·`defaultToYear` 를 `state` 에 넣고 `fillYearSelects()`, `fillSelect()`(방문객 유형·업종), `fillDongSelect()` 로 선택 상자를 채움
4. `bindEvents()` — 선택 상자·지역 버튼·재시도 버튼 이벤트 연결
5. `render()` — 시나리오 ②로 이어짐
6. `loadSurvey()` — 시나리오 ③ (조건과 무관, 이때 한 번만)

### 백엔드: `/api/sub5/options`

```
routers/sub5.py: get_options()                          (줄 22)
  └ Depends(get_session)            core/database.py (요청당 ORM 세션 생성)
  └ services/sub5.py: get_options()                     (줄 201)
       ├ repositories/sub5.py: get_complete_card_years()  → sub1 카드에서 12개월이 모두 있는 연도 (2020~2025)
       ├ repositories/sub5.py: get_price_index()          → sub5_price_index_yearly (물가가 있는 연도 2020~2024)
       ├ repositories/sub5.py: list_visitor_types()       → 방문객 유형 3개
       ├ repositories/sub5.py: list_industries()          → 업종 5개
       ├ repositories/sub5.py: list_regions()             → common_region 43개 읍면동
       └ repositories/sub5.py: get_latest_card_month()    → 카드 최신 월 (2026-09)
  └ OptionsResult(schemas/sub5.py) → JSON(camelCase) 응답
```

- 화면은 `priceYears` 에 없는 연도 옆에 "(물가 없음)"을 붙여 보여 준다(`yearOption`).
- 기본 조건은 2021~2024년이다(`DEFAULT_FROM_YEAR`, `DEFAULT_TO_YEAR`). 전년 대비 실질 증감이 나오는 구간이 2021~2024년이기 때문이다.

## 4. 시나리오 ② 조회 조건 선택 → 차트 표시 (`/api/sub5/summary`)

사용자가 시작·끝 연도 / 방문객 유형 / 업종 / 시·군 / 읍면동을 바꾸면 `main.js` 의 이벤트 핸들러가 `state` 를 갱신하고 `render()`(줄 415)를 호출한다.

```
[사용자 클릭]
 → main.js: bindEvents() 핸들러(줄 436~) → state 변경 → render()
 → api.get('/api/sub5/summary', {fromYear, toYear, visitorType, industry, region, dong})     common/api.js
 ═══════════════ HTTP GET ═══════════════
 → routers/sub5.py: get_summary(cond: Sub5Condition)                   쿼리 파라미터 검증(schemas/sub5.py, 시작>끝이면 두 값을 서로 바꿈)
 → services/sub5.py: calc_summary(session, cond)                       (줄 220)
      ├ repo.get_complete_card_years()    → 12개월 자료가 있는 연도 집합
      ├ _check_years()                    → 시작·끝 연도가 그 집합에 없으면 404
      ├ repo.list_regions()               → 읍면동 43개
      ├ _resolve_filters()                → 없는 방문객 유형·업종·시·군·읍면동이면 404, 시·군/읍면동은 행정동 코드 목록으로 변환
      ├ repo.get_price_index()            → 연도별 소비자물가지수
      ├ repo.card_yearly(전체)            → 연도 × 금액 합계 (시작 연도 −1 ~ 끝 연도, 이상치 제외, 조건 적용)
      ├ build_year_rows()                 → 연도별 명목·물가·실질 증감률 (파이썬 계산)
      ├ repo.card_yearly(visitorType)     → 방문객 유형별 (끝 연도, 끝 연도 −1)
      ├ repo.card_yearly(industry)        → 업종별
      ├ repo.card_yearly(dong)            → 읍면동별 (시·군·읍면동 조건은 적용하지 않음)
      └ build_group_items()               → 그룹별 증감률 계산 후 실질 증감이 큰 순으로 정렬
 → SummaryResult 반환 (JSON)
 ═══════════════ HTTP 응답 ═══════════════
 → main.js: renderHeadline → renderKpis → renderYearChart → renderGroups → 푸터 출처·유의사항 갱신
 → refreshInsight()  (시나리오 ④)  +  chat.reset()  (대화 초기화)
```

- 실질 증감 = `(명목 ÷ 물가지수 × 100)`의 전년 대비 증감률. 물가지수가 없는 연도(2025)나 전년 자료가 없는 연도(2020)는 `null` 이고, 그룹 차트는 명목 증감으로 대신 그린다(`nominalOnly`).
- 이상치(`quality_flag='outlier'`) 행은 모든 카드 조회에서 제외한다(`_NOT_OUTLIER`). sub1 화면과 금액이 조금 다를 수 있다.
- 끝 연도 자료가 12개월 모두 있지 않으면(예: 2026) 404 이고, 화면은 오류 박스와 "다시 시도" 버튼을 보여 준다(`showSummaryError`).
- 화면은 `summarySeq` 로 더 새로운 조회가 있으면 이전 응답을 버린다. 응답이 성공했을 때만 인사이트를 요청하고 대화를 초기화한다.

### DB 접근 경로

```
repositories/sub5.py (select(...))
   ├ models/sub5.py: Sub5PriceIndexYearly / Sub5ConsumerSurveyMonthly   → sub5_price_index_yearly, sub5_consumer_survey_monthly
   ├ models/common.py: CommonRegion                                       → common_region (읍면동 이름·시군구·행정동 코드)
   └ CARD (table() 정의, ORM 모델 아님)                                   → sub1_card_consumption_monthly  ※ 읽기만, 적재는 sub1 담당
   → core/database.py 세션 → PostgreSQL
```

## 5. 시나리오 ③ 소비자동향과 도민 소비 (`/api/sub5/survey`)

조회 조건과 무관한 자료라서 **페이지 진입 때 한 번만** 부른다. 조건을 바꿔도 다시 부르지 않는다(실패했을 때 "다시 시도" 버튼으로만 재요청).

```
main.js: loadSurvey()                                                  (줄 344)
 → api.get('/api/sub5/survey')
 ═══════════════ HTTP GET ═══════════════
 → routers/sub5.py: get_survey()                                       (줄 36)
 → services/sub5.py: get_survey()                                      (줄 291)
      ├ repo.card_monthly('도민')         → 월별 도민 카드 금액 (이상치 제외)
      ├ 파이썬: 전년 동월 대비 증감률(yoy) 계산
      ├ repo.survey_values('소비자심리지수') / ('소비지출전망CSI')     → 월 → 값 (값이 없는 달은 키가 없음)
      └ 파이썬: pearson() 으로 상관 4개 (지표 2 × 전체 기간·코로나 제외), 두 값이 모두 있는 달이 10개 미만이면 null
 → SurveyResult(points, correlations, notes) JSON
 ═══════════════ HTTP 응답 ═══════════════
 → main.js: renderSurvey() → 월별 이중 축 차트(왼쪽 0%·오른쪽 100 맞춤), 값이 없는 달 안내(gapNotice), 상관 표
```

- 소비자동향조사는 제주 거주자 설문이라 관광객이 섞인 카드 전체가 아니라 **도민** 카드와 비교한다.
- 상관은 표본이 작은 참고값이며 인과가 아니다.

## 6. 시나리오 ④ AI 인사이트 (`/api/sub5/insight`)

차트와 **별도 요청**이다. AI 가 느리거나 실패(502)해도 차트는 이미 표시된 상태를 유지하기 위함.

```
main.js: 「AI 인사이트 만들기」 버튼 클릭 → loadInsight()   (조건 변경 때는 resetInsight() 가 안내만 보이고 AI 는 부르지 않음)
 → api.getInsight('/api/sub5/insight', 조건)        (타임아웃 40초)
 ═══════════════ HTTP GET ═══════════════
 → routers/sub5.py: get_insight()  (async)                               (줄 43)
 → services/sub5.py: get_insight()                                       (줄 398)
      ├ calc_summary()                    ← 시나리오 ②와 동일(DB 조회 포함)
      ├ get_survey()                      ← 시나리오 ③과 동일(상관 근거)
      ├ repo.survey_values('소비자심리지수') → 연도별 평균 계산용 (값이 있는 달이 6개월 이상인 해만)
      ├ build_insight_summary()           집계값만 AI 입력용 dict 로 축약 (한 줄 문장으로 압축, 원본 행은 보내지 않음)
      └ common/insight.py: create_insight(ROLE, TOPIC, summary, 조건, FOCUS)
           ├ common/prompt.py: build_prompt()        프롬프트 조립
           ├ common/ai_client.py: generate()         POST {AI_SERVER_URL}/ai/generate  (X-Team-Token 헤더)
           └ common/prompt.py: parse_ai_result()     JSON 파싱 → summary / risks / actions
      ├ salvage_truncated_insight()       AI 가 JSON 을 중간에 끊어 파싱이 실패하면 온전한 summary·항목만 살려 parsed=true (S5-13)
      └ fit_insight_output()              응답이 3,800자를 넘으면 자름 (프롬프트도 3,800자 이하로 압축해 보냄)
 ═══════════════ HTTP 응답 ═══════════════
 → utils.js: renderInsight(insightArea, {state:'done', data})
 → sub5/main.js: boldInsight(insightArea)   **굵게** 를 <strong> 으로 바꿈(S5-14)
```

- 프롬프트는 3,800자 이하다(압축 뒤 인사이트 약 2,260자). 질문하기는 `fit_chat_messages()` 가 오래된 대화부터 덜어낸다.
- AI 서버 실패는 모두 `ai_client` 에서 **502** 로 변환된다. `/insight` 는 이 502 를 받으면 `build_rule_insight()` 가 집계값으로 만든 규칙 요약(`fallback: true`)을 200 으로 돌려주고, 프론트는 "AI 분석이 아님" 안내를 붙여 보여 준다. `/chat` 은 그대로 502 → 프론트 오류 안내
- AI 는 분량을 1,000자 안팎으로 짧게 쓰도록 지시받는다(서버가 긴 답을 끊을 수 있음). 그래도 끊기면 `salvage_truncated_insight()` 가 온전한 부분만 살린다.
- 토큰은 백엔드 `.env` 에만 있고 브라우저는 AI 서버를 직접 호출하지 않는다.
- 인사이트는 저장하지 않고 요청마다 새로 만든다. 같은 조건이어도 문구가 달라질 수 있다.

## 7. 시나리오 ⑤ AI에게 질문하기 (`POST /api/sub5/chat`)

```
사용자가 질문 입력 → js/common/chat.js: initChat() 의 submit 핸들러
 → api.post('/api/sub5/chat', { ...getContext()(=조회 조건), messages: [...대화 전체] })
 ═══════════════ HTTP POST ═══════════════
 → routers/sub5.py: post_chat(Sub5ChatRequest)                           (줄 49)
 → services/sub5.py: get_chat()                                          (줄 405)
      ├ calc_summary() + get_survey() + survey_values()   ← 인사이트와 같은 집계를 근거로 다시 계산(DB 조회)
      └ common/chat.py: create_chat_answer()
           ├ build_chat_prompt()          집계값 + 대화 전체를 프롬프트로 (AI 서버는 대화를 기억 못 함)
           └ ai_client.generate()         → AI 서버
 → ChatResult(answer=...) JSON
 ═══════════════ HTTP 응답 ═══════════════
 → chat.js 가 대화 로그에 답변 표시
```

## 8. 사전 단계: DB 에 데이터가 들어가는 흐름 (서비스 실행 전 1회)

사용자 요청과 무관한 오프라인 파이프라인이다.

```
1) database/migrate.py up
     └ migrations/202612091117__sub5__create_tables.sql   → sub5_price_index_yearly, sub5_consumer_survey_monthly 생성
        (202612091518__sub5__drop_card_amount_monthly.sql 은 쓰지 않기로 한 카드 테이블을 지움)
        (공통 지역: 202612101123__common__create_region.sql → common_region)
2) backend/collectors/sub5/collect.py     물가지수 API 수집 → data/raw/sub5/price_index_api.json
   (소비자동향조사는 KOSIS 에서 직접 받아 data/raw/sub5/소비자 동향 조사.csv 로 변환해 둠)
3) backend/collectors/sub5/preprocess.py  가공 → data/processed/sub5/ (price_index_yearly.csv, consumer_survey_monthly.csv)
4) backend/collectors/sub5/load.py        CSV → PostgreSQL 적재 (sub5 테이블 2개만 TRUNCATE, 트랜잭션 1개, 행 수·합계 검증)
```

- 카드 소비는 sub1 이 `backend/collectors/sub1/load.py` 로 적재한다. sub5 는 가공·적재하지 않는다.

## 9. 요약: 요청 1건이 지나가는 파일 (summary 기준)

```
사용자 → sub5.html → js/sub5/main.js → js/common/api.js
      → [HTTP] → main.py → routers/sub5.py → schemas/sub5.py(검증)
      → core/database.py(세션) → services/sub5.py → repositories/sub5.py → models/sub5.py·common.py · CARD(sub1 테이블)
      → [DB] PostgreSQL → (역순) 서비스 계산 → schemas/sub5.py(응답 변환)
      → [HTTP] → api.js → main.js 렌더링 → 사용자 화면
```

## 10. 관련 문서

- 조건 변경 시 흐름 상세: `sub5_지역변경_흐름.md`
- 설계: `docs/01_서비스기획_아키텍처설계서/sub5.md`, `sub5_DB_ERD.md`
- 문제 기록: `docs/03_트러블슈팅보고서/sub5_트러블슈팅보고서.md`
- 실행·검증: `docs/02_구축운영가이드/05_sub5_서버실행_검증가이드.md`
