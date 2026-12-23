# sub3(점포·경쟁 강도) 실행 흐름

사용자 ↔ 프론트엔드 ↔ 백엔드 ↔ DB 사이에서 어떤 파일이 어떤 순서로 실행되는지 정리한다.
경로는 모두 `AICommericalAreaAnalysis/` 기준이다.

## 1. 전체 구조 한눈에 보기

```
사용자(브라우저)
   │  http://localhost:8000/pages/sub3.html  (127.0.0.1:8000 도 가능)
   ▼
[프론트엔드]  frontend/pages/sub3.html → js/sub3/main.js → js/common/{layout,api,chat,utils}.js
   │  fetch  GET /api/sub3/options | /summary | /insight,  POST /api/sub3/chat
   ▼
[백엔드]  main.py → routers/sub3.py → services/sub3.py ─┬→ repositories/sub3.py → models/sub3.py ─→ [DB] PostgreSQL
                                                         └→ common/insight.py · chat.py · prompt.py → ai_client.py ─→ [AI 서버]
```

| 계층 | 파일 | 역할 |
|---|---|---|
| 화면 | `frontend/pages/sub3.html`, `frontend/css/sub3.css`, `frontend/css/style.css` | 뼈대·스타일 |
| 화면 로직 | `frontend/js/sub3/main.js` | 조건 상태 관리, API 호출, KPI·차트·히트맵·순위 렌더링 |
| 화면 공통 | `js/common/layout.js` · `api.js` · `chat.js` · `utils.js` | 헤더/푸터, fetch 래퍼, 질문하기 컴포넌트, 숫자 포맷·인사이트 렌더 |
| 진입점 | `backend/app/main.py` | FastAPI 앱, 라우터 등록, 프론트 정적 파일 서빙 |
| 라우터 | `backend/app/routers/sub3.py` | URL 매핑, 요청 검증, 세션 주입 |
| 스키마 | `backend/app/schemas/sub3.py`, `schemas/common.py` | 요청·응답 형식(Pydantic, camelCase 변환) |
| 서비스 | `backend/app/services/sub3.py` | 비중·쏠림 지수 계산, 404 검증, AI 입력 구성 |
| 리포지토리 | `backend/app/repositories/sub3.py` | ORM 쿼리(집계까지만, 계산 안 함) |
| 모델 | `backend/app/models/sub3.py`, `models/common.py`, `models/base.py` | 테이블 ↔ 클래스 매핑 |
| 코어 | `backend/app/core/config.py`, `core/database.py` | .env 설정, DB 엔진·세션 |
| AI 공통 | `backend/app/common/insight.py`, `chat.py`, `prompt.py`, `ai_client.py` | 프롬프트 생성, AI 서버 호출 |
| DB | `database/migrations/202612110926__sub3__create_tables.sql` | 테이블 3개 생성 |

## 2. 서버 시작 시 (사용자 요청 이전)

1. `uvicorn app.main:app` 실행 → `backend/app/main.py` 로드
2. `core/config.py` 가 `.env`(DATABASE_URL, AI_SERVER_URL, AI_TEAM_TOKEN 등)를 읽음
3. `main.py` 가 `routers/sub1~sub5` 를 import 하고 `include_router` 로 등록 (sub3 는 `routers/sub3.py` 의 `/api/sub3` 라우터)
4. `lifespan` → `core/database.py: open_pool()` 이 SQLAlchemy 엔진(`SessionLocal`)과 psycopg 풀을 생성 (DB 가 꺼져 있어도 서버는 뜸)
5. 맨 마지막에 `StaticFiles` 로 `frontend/` 를 `/` 에 마운트 → 화면과 API 가 같은 출처(8000 포트)
   - 프론트의 `api.js` 도 API 주소를 접속한 주소(`location.origin`)로 잡기 때문에 `localhost` 와 `127.0.0.1` 어느 쪽으로 열어도 CORS 없이 동작한다 (아래 "API 주소 결정 방식" 참고)

## 3. 시나리오 ① 페이지 접속

```
브라우저 → GET /pages/sub3.html          (main.py 의 StaticFiles 가 frontend/pages/sub3.html 응답)
        → css/style.css, css/sub3.css, Chart.js(CDN)
        → <script type="module"> js/sub3/main.js
```

`main.js` 의 `init()` 실행 순서:

1. `initLayout('sub3')` (`common/layout.js`) — 헤더·푸터 그림, 주제 탭 활성화
2. `api.get('/api/sub3/options')` (`common/api.js` → fetch)
3. 응답으로 `fillSegment()`, `fillIndustrySelect()`, `fillDongSelect()` — 선택 상자 채움
4. `bindEvents()` — 버튼·셀렉트 이벤트 연결
5. `render()` — 시나리오 ②로 이어짐

### API 주소 결정 방식 (`js/common/api.js`)

```
API_BASE = window.API_BASE                       ← 지정돼 있으면 최우선 (프론트를 다른 서버로 띄울 때)
        || location.origin                       ← http(s) 로 열었으면 접속한 주소 그대로 (기본)
        || 'http://localhost:8000'               ← file:// 로 열어 origin 을 못 쓸 때만
```

- 예전에는 `http://localhost:8000` 으로 고정돼 있어, `127.0.0.1:8000` 으로 접속하면 다른 출처로 간주돼 CORS 에 막히고 헤더에 "백엔드 연결 안 됨"이 표시됐다 (`docs/03_트러블슈팅보고서/sub3_트러블슈팅보고서.md` S3-01).
- `layout.js: renderServerStatus()` 가 `api.health()` (`GET /api/health`) 로 DB·AI 상태 배지를 그리고, 실패하면 "백엔드 연결 안 됨"을 표시한다.
- `api.js` 같은 공통 JS 를 고친 뒤에는 브라우저 캐시 때문에 반영이 안 보일 수 있으니 캐시를 비우고 확인한다.

### 백엔드: `/api/sub3/options`

```
routers/sub3.py: get_options()
  └ Depends(get_session)            core/database.py (요청당 ORM 세션 생성)
  └ services/sub3.py: get_options()
       ├ repositories/sub3.py: get_latest_snapshot()   → sub3_snapshot
       ├ repositories/sub3.py: list_view_groups()      → sub3_store_count ⋈ sub3_industry
       └ repositories/sub3.py: list_dongs()            → common_region (점포 있는 읍면동)
  └ OptionsResult(schemas/sub3.py) → JSON(camelCase) 응답
```

## 4. 시나리오 ② 조회 조건 선택 → 차트 표시 (`/api/sub3/summary`)

사용자가 분석 구분 / 시·군 / 업종 / 읍면동을 바꾸면 `main.js` 의 이벤트 핸들러가 `state` 를 갱신하고 `render()` 호출.

```
[사용자 클릭]
 → main.js: bindEvents() 핸들러 → state 변경 → render()
 → resetInsightIfChanged()   조건이 바뀌었으면 보이던 인사이트·예약을 지우고 "자동으로 만듭니다" 안내, insightPending = true
 → api.get('/api/sub3/summary', {segment, region, industry, dong})     common/api.js
 ═══════════════ HTTP GET ═══════════════
 → routers/sub3.py: get_summary(cond: Sub3Condition)                   쿼리 파라미터 검증(schemas/sub3.py)
 → services/sub3.py: calc_summary(session, cond)
      ├ repo.get_latest_snapshot()        → SELECT sub3_snapshot (최신 기준월)
      ├ repo.count_by_dong_view()         → SELECT 읍면동×업종묶음 SUM(store_count)   ← 계산의 기본 단위
      ├ _validate()                       → 없는 시·군/업종/읍면동이면 HTTPException 404
      ├ repo.list_dongs()                 → 전체 읍면동 (순위 계산용)
      ├ (업종 선택 시) _detail_counts() → repo.count_by_dong_mcls()  → 세부 업종(중분류) 집계
      └ 파이썬에서 계산: KPI, 업종 차트, 읍면동 Top10, 히트맵, 쏠림 지수(입지계수) Top10
 → SummaryResult 반환 (JSON)
 ═══════════════ HTTP 응답 ═══════════════
 → main.js: renderKpis → renderCharts(Chart.js) → renderHeatmap → renderRank → 푸터 출처 갱신
 → scheduleAutoInsight()  조건이 바뀌어 대기 중이면 1초 뒤 loadInsight() 예약 (시나리오 ③)
 → chat.reset()  (대화 초기화)
```

- 비중·쏠림 지수 = (동네 안 업종 비중) ÷ (같은 구분 안 제주 전체 업종 비중)
- 점포가 너무 적은 칸은 `core/config.py` 의 `SUB3_MIN_STORES_*` 기준으로 쏠림 지수에서 제외
- 페이지 접속 때 `layout.js` 가 `GET /api/health` 도 한 번 호출해 DB·AI 상태 배지를 그린다 (`main.py: health()` → `database.py: check_db()`, `ai_client.health()`).
- 실패(404/503/연결 불가) 시 `api.js` 가 `ApiError` 를 던지고 `main.js: showSummaryError()` 가 오류 박스 표시

### DB 접근 경로 (ORM)

```
repositories/sub3.py (select(...))
   → models/sub3.py: Sub3Snapshot / Sub3Industry / Sub3StoreCount
   → models/common.py: CommonRegion (읍면동 이름·시군구)
   → core/database.py 세션 → PostgreSQL 테이블
        sub3_snapshot, sub3_industry, sub3_store_count, common_region
```

## 5. 시나리오 ③ AI 인사이트 (`/api/sub3/insight`)

차트와 **별도 요청**이다. AI 가 느리거나 실패(502)해도 차트는 이미 표시된 상태를 유지하기 위함.
버튼을 누르지 않아도 **자동으로** 부른다(2026-12-22 변경). 처음 열 때와 조건이 바뀔 때, 차트 조회가 성공하고 1초(`AUTO_INSIGHT_DELAY_MS`) 동안 조건이 더 바뀌지 않으면 부른다.
조건을 연달아 바꾸면 이전 예약을 취소해 마지막 조건으로 한 번만 부르고, 같은 조건으로 「조회」만 다시 누르거나 차트 조회가 실패하면 부르지 않는다(팀 AI 호출 한도 1분 10회 보호).
오류 시 「다시 시도」는 같은 조건으로 바로 다시 부른다(실패는 저장하지 않으므로 AI로 새로 만듦). 「AI 인사이트 만들기」/「다시 만들기」 버튼은 2026-12-23에 없앴다(`00_공통설계서.md` 3.6 결정 D3).

```
[render() 의 차트 조회 성공 → scheduleAutoInsight() → 1초 뒤]  또는  [오류 시 「다시 시도」]
 → main.js: loadInsight()   예약 취소, 겹쳐 부르지 않게 막음, "생성하고 있습니다" 표시
 → api.getInsight('/api/sub3/insight', 조건)        (타임아웃 40초)
 ═══════════════ HTTP GET ═══════════════
 → routers/sub3.py: get_insight()  (async)
 → services/sub3.py: get_insight()
      ├ calc_summary()                    ← 시나리오 ②와 동일(DB 조회 포함)
      ├ _ai_summary() / _conditions()     집계값을 AI 입력용 dict 로 축약
      └ common/insight.py: create_insight_stored()   common_insight 에 같은 prompt_hash 가 있으면 바로 반환(AI 미호출), 없으면 아래로 만들고 저장(parsed true 만, 2026-12-23)
           ├ common/prompt.py: build_prompt()        프롬프트 조립
           ├ common/ai_client.py: generate()         POST {AI_SERVER_URL}/ai/generate  (X-Team-Token 헤더)
           └ common/prompt.py: parse_ai_result()     JSON 파싱 → summary / risks / actions
 ═══════════════ HTTP 응답 ═══════════════
 → utils.js: renderInsight(insightArea, {state:'done', data}) → "기준: 구분 · 지역 · 업종" 표시, 아래에 「… 생성」 시각
   (그사이 조건이 바뀌었으면 insightSeq 가 달라 응답을 버린다)
```

- AI 서버 실패는 모두 `ai_client._bad_gateway()` 에서 **502** 로 변환 → 프론트는 `#insight-error` 와 "다시 시도" 버튼 표시
- 토큰은 백엔드 `.env` 에만 있고 브라우저는 AI 서버를 직접 호출하지 않는다.

## 6. 시나리오 ④ AI에게 질문하기 (`POST /api/sub3/chat`)

```
사용자가 질문 입력 → js/common/chat.js: initChat() 의 submit 핸들러
 → api.post('/api/sub3/chat', { ...getContext()(=조회 조건), messages: [...대화 전체] })
 ═══════════════ HTTP POST ═══════════════
 → routers/sub3.py: post_chat(Sub3ChatRequest)
 → services/sub3.py: get_chat()
      ├ calc_summary()                    ← 조건의 집계값을 근거로 다시 계산(DB 조회)
      └ common/chat.py: create_chat_answer()
           ├ build_chat_prompt()          집계값 + 대화 전체를 프롬프트로 (AI 서버는 대화를 기억 못 함)
           └ ai_client.generate()         → AI 서버
 → ChatResult(answer=...) JSON
 ═══════════════ HTTP 응답 ═══════════════
 → chat.js 가 대화 로그에 답변 표시
```

## 7. 사전 단계: DB 에 데이터가 들어가는 흐름 (서비스 실행 전 1회)

사용자 요청과 무관한 오프라인 파이프라인이다.

```
1) alembic upgrade head
     └ 리비전 202612110926 → migrations/202612110926__sub3__create_tables.sql   → sub3_snapshot, sub3_industry, sub3_store_count 생성
        (공통 지역: 202612101123__common__create_region.sql → common_region)
2) backend/collectors/sub3/collect.py     공공데이터 수집 → data/raw/sub3/ (원본, meta.json)
3) backend/collectors/sub3/preprocess.py  가공 → data/processed/sub3/ (industry.csv, store_count.csv, stores_quality.csv)
4) backend/collectors/sub3/load.py        CSV → PostgreSQL 적재 (TRUNCATE 후 트랜잭션 1개, 합계 검증)
```

## 8. 요약: 요청 1건이 지나가는 파일 (summary 기준)

```
사용자 → sub3.html → js/sub3/main.js → js/common/api.js
      → [HTTP] → main.py → routers/sub3.py → schemas/sub3.py(검증)
      → core/database.py(세션) → services/sub3.py → repositories/sub3.py → models/sub3.py·common.py
      → [DB] PostgreSQL → (역순) 서비스 계산 → schemas/sub3.py(응답 변환)
      → [HTTP] → api.js → main.js 렌더링 → 사용자 화면
```

## 9. 관련 문서

- 설계: `docs/01_서비스기획_아키텍처설계서/sub3.md`, `sub3_DB_ERD.md`
- 문제 기록: `docs/03_트러블슈팅보고서/sub3_트러블슈팅보고서.md`
- 실행·검증: `docs/02_구축운영가이드/03_sub3_서버실행_검증가이드.md`
