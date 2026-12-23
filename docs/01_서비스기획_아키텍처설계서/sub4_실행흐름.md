# sub4(시간대·연령대별 소비 패턴) 실행 흐름

사용자 ↔ 프론트엔드 ↔ 백엔드 ↔ DB 사이에서 어떤 파일이 어떤 순서로 실행되는지 정리한다.
경로는 모두 `AICommericalAreaAnalysis/` 기준이다. 작성일은 2026-12-16이다.

## 1. 전체 구조 한눈에 보기

```
사용자(브라우저)
   │  http://localhost:8000/pages/sub4.html  (127.0.0.1:8000 도 가능)
   ▼
[프론트엔드]  frontend/pages/sub4.html → js/sub4/main.js → js/common/{layout,api,chat,utils}.js
   │  fetch  GET /api/sub4/summary | /insight,  POST /api/sub4/chat
   ▼
[백엔드]  main.py → routers/sub4.py → services/sub4.py ─┬→ repositories/sub4.py → models/sub4.py ─→ [DB] PostgreSQL
                                                         └→ common/insight.py · chat.py · prompt.py → ai_client.py ─→ [AI 서버]
```

| 계층 | 파일 | 역할 |
|---|---|---|
| 화면 | `frontend/pages/sub4.html`, `frontend/css/sub4.css`, `frontend/css/style.css` | 뼈대·스타일 |
| 화면 로직 | `frontend/js/sub4/main.js` | 조건 상태 관리, API 호출, 핵심 한 줄·KPI·차트·히트맵 렌더링 |
| 화면 샘플 | `frontend/js/sub4/sampleData.js` | 백엔드 없이 화면을 볼 때 쓰는 값. 지금은 `USE_SAMPLE = false`라 표시에 쓰지 않지만 `main.js`가 import 하므로 함께 내려받는다 |
| 화면 공통 | `js/common/layout.js` · `api.js` · `chat.js` · `utils.js` | 헤더/푸터, fetch 래퍼, 질문하기 컴포넌트, 숫자 포맷·인사이트 렌더 |
| 진입점 | `backend/app/main.py` | FastAPI 앱, 라우터 등록, 프론트 정적 파일 서빙 |
| 라우터 | `backend/app/routers/sub4.py` | URL 매핑, 요청 검증, 세션 주입, 데이터 없음 → 404 |
| 스키마 | `backend/app/schemas/sub4.py`, `schemas/common.py` | 요청·응답 형식(Pydantic, camelCase 변환) |
| 서비스 | `backend/app/services/sub4.py` | 이용자 구분 묶기, 비율·KPI 계산, 프롬프트용 집계값 |
| 리포지토리 | `backend/app/repositories/sub4.py` | ORM 쿼리(합계까지만, 비율 계산 안 함) |
| 모델 | `backend/app/models/sub4.py`, `models/base.py` | 테이블 ↔ 클래스 매핑 |
| 코어 | `backend/app/core/config.py`, `core/database.py` | .env 설정, DB 엔진·세션 |
| AI 공통 | `backend/app/common/insight.py`, `chat.py`, `prompt.py`, `ai_client.py` | 프롬프트 생성, AI 서버 호출, 응답 파싱 |
| DB | `database/alembic/versions/202612101056_sub4_create_tables.py` | 테이블 2개 생성(Alembic 리비전. `database/migrations/`의 같은 번호 SQL을 실행) |

차트는 Chart.js로 그리고, 연령대 × 시간대 히트맵만 ECharts(5.6.0)로 그린다. 둘 다 CDN에서 받는다.

## 2. 서버 시작 시 (사용자 요청 이전)

1. `uvicorn app.main:app` 실행 → `backend/app/main.py` 로드
2. `core/config.py` 가 `.env`(DATABASE_URL, AI_SERVER_URL, AI_TEAM_TOKEN 등)를 읽음
3. `main.py` 가 `routers/sub1~sub5` 를 import 하고 `include_router` 로 등록 (sub4 는 `/api/sub4` 라우터)
4. `lifespan` → `core/database.py: open_pool()` 이 SQLAlchemy 엔진(`SessionLocal`)과 psycopg 풀을 생성 (DB 가 꺼져 있어도 서버는 뜨고, DB 를 쓰는 API 만 503)
5. 맨 마지막에 `StaticFiles` 로 `frontend/` 를 `/` 에 마운트 → 화면과 API 가 같은 출처(8000 포트)

## 3. 시나리오 ① 페이지 접속

```
브라우저 → GET /pages/sub4.html          (main.py 의 StaticFiles 가 frontend/pages/sub4.html 응답)
        → css/style.css, css/sub4.css, Chart.js(CDN), ECharts(CDN)
        → <script type="module"> js/sub4/main.js
```

`main.js` 실행 순서:

1. `initChat()` (`common/chat.js`) — 질문하기 영역을 그림
2. 이벤트 연결 — 기간·방문객 유형 선택 상자, 「조회」, 「다시 시도」(인사이트 「다시 만들기」는 2026-12-23에 없앰)
3. `initLayout('sub4')` (`common/layout.js`) — 헤더·푸터, 주제 탭, 서버 상태 배지(`GET /api/health`)
4. `init()` → `fetchData('', '전체')` → `GET /api/sub4/summary` (조건 없음 = 전체 기간·전체 방문객)
5. 응답의 `trend`를 `allTrend`에 보관 → `renderBasis()`(데이터 기준월), `fillYearSelect()`(기간 목록), `fillVisitorSelect()`(방문객 유형 목록)
6. 같은 응답으로 `paint()` — 시나리오 ②의 그리기와 같음

**sub3·sub5와 다른 점: `/options` API가 없다.** 기간 목록은 첫 `summary` 응답의 월 목록에서 만들고, 방문객 유형 목록은 `main.js`의 `VISITOR_TYPES` 상수(백엔드 `VISITOR_TYPES`와 같은 값)를 쓴다. 그래서 접속할 때 sub4 API는 한 번만 부른다.

## 4. 시나리오 ② 조회 조건 선택 → 차트 표시 (`/api/sub4/summary`)

기간이나 방문객 유형을 바꾸면 선택 상자의 `change` 이벤트가 `state`를 갱신하고 바로 `render()`를 부른다. 「조회」 버튼은 같은 조건으로 다시 불러온다.

```
[사용자 선택]
 → main.js: change 핸들러 → state 변경 → render() (loadSeq 증가)
 → resetInsight()  (옛 인사이트를 지우고 "만들고 있습니다" 안내)
 → api.get('/api/sub4/summary', {year, visitorType})     기본값(전체)은 보내지 않음
 ═══════════════ HTTP GET ═══════════════
 → routers/sub4.py: get_summary(cond: Sub4Condition)      year 는 4자리 숫자만 허용(아니면 422)
 → services/sub4.py: get_summary(session, year, visitor_type)
      ├ visitor_to_user_types()               → 방문객 유형을 원본 유형 목록으로. 없는 유형이면 404
      ├ year_to_months()                      → '2025' 를 202501~202512 로
      ├ repo.sum_by_time()                    → 시간대별 합계
      ├ repo.sum_by_user_age()                → 이용자 유형 × 연령대 합계
      ├ repo.monthly_trend_with_holiday()     → 월별 합계 + 공휴일 수
      ├ repo.sum_by_user_time()               → 이용자 유형 × 시간대 합계
      ├ repo.sum_by_age_time()                → 연령대 × 시간대 합계
      ├ (행이 없으면) NoDataError             → 404
      ├ (유형을 골랐을 때만) repo.sum_by_user_type() → calc_visitor_share()
      └ calc_summary()                        → 3개 구분으로 묶기, 비율, 정렬, KPI
 → Sub4Summary 반환 (JSON)
 ═══════════════ HTTP 응답 ═══════════════
 → main.js: paint() → toView() → 패널 숨김·표시 → 핵심 한 줄 → KPI → 차트·히트맵
 → chat.reset()  (대화 초기화)  +  scheduleInsight()  (1초 뒤 인사이트 자동 생성, 시나리오 ③)
```

- 법인 카드는 DB 조회 단계에서 모든 값에서 뺀다.
- 비율의 분모는 자료마다 다르다.

  | 응답 | 분모 |
  |---|---|
  | `hourly`, `userAge`, `kpi.topTime`, `kpi.topAge` | 조회한 범위의 합계(법인 제외, 방문객 유형을 고르면 그 유형 합계) |
  | `userTime` | 그 이용자 구분 합계 (구분마다 합 100%) |
  | `ageTime` | 그 연령대 합계 (연령대마다 합 100%, `알수없음` 제외) |
  | `kpi.visitorShare` | 같은 기간의 법인 제외 전체 합계 |

- 공휴일 지수는 각 달 금액을 그 해 월평균 = 100으로 바꾼 뒤, 평일 공휴일 2일 이상인 달과 0일인 달의 평균을 비교한다. 명절·휴가철 영향이 섞여 있어 공휴일 효과로 단정하지 않는다.
- 두 값의 차이가 1p보다 작으면 화면이 "거의 비슷"을 붙인다(`SIMILAR_THRESHOLD_P`).
- 실패(404/422/503/연결 불가) 시 `api.js`가 던진 오류를 `showDataError()`가 오류 박스로 보여 주고 「다시 시도」를 제공한다. 이때 이전에 그린 차트는 지우지 않는다.

### DB 접근 경로 (ORM)

```
repositories/sub4.py (select(...))
   → models/sub4.py: Sub4CardTimeMonthly / Sub4HolidayMonthly
   → core/database.py 세션 → PostgreSQL 테이블
        sub4_card_time_monthly, sub4_holiday_monthly
```

## 5. 시나리오 ③ AI 인사이트 (`/api/sub4/insight`)

차트와 **별도 요청**이고, 화면을 열거나 조건을 바꾸면 차트를 그린 뒤 **1초(`INSIGHT_WAIT_MS`) 뒤 자동으로** 부른다(2026-12-23 변경, sub1·sub2와 같은 방식). AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓰므로, 연달아 바꾸면 마지막 조건으로 한 번만 부르고, 같은 조건은 DB(`common_insight`)에 저장한 결과를 준다(2026-12-23). sub4 조합 44개는 모두 하루 1회 배치가 미리 만든다. 「다시 만들기」 버튼과 `refresh`는 없다.

```
[자동] main.js: paint() → scheduleInsight(insightSeq) → 1초 뒤 loadInsight()
[오류 시 「다시 시도」] main.js: loadInsight()
 → loadInsight(): insightSeq 증가
 → api.getInsight('/api/sub4/insight', 조건)        (타임아웃 40초)
 ═══════════════ HTTP GET ═══════════════
 → routers/sub4.py: get_insight()  (async)
 → services/sub4.py: get_insight()
      ├ _prompt_data()
      │    ├ get_summary()                 ← 시나리오 ②와 동일(DB 조회 포함)
      │    └ build_insight_summary()       집계값을 '이름 값 / 이름 값' 한 줄 문자열로 줄임
      └ common/insight.py: create_insight_stored('sub4', ROLE, TOPIC, data, conditions, FOCUS)
           ├ common/prompt.py: build_prompt()        프롬프트 조립, prompt_hash 계산
           ├ common_insight 에서 (sub4, 조건 키) 행 조회 → prompt_hash 가 같으면 AI 를 부르지 않고 바로 반환
           ├ common/ai_client.py: generate()         POST {AI_SERVER_URL}/ai/generate  (X-Team-Token 헤더)
           ├ common/prompt.py: parse_ai_result()     JSON 파싱 → summary / risks / actions / parsed
           └ verify_insight() 뒤 parsed=true 면 common_insight 에 저장(덮어씀)
 ═══════════════ HTTP 응답 ═══════════════
 → utils.js: renderInsight(insightArea, {state:'done', data})   인사이트 아래에 「… 생성」(generatedAt)
```

- AI 서버 실패는 모두 `ai_client._bad_gateway()` 에서 **502** 로 변환된다. 화면은 `#insight-error`와 「다시 시도」를 보이고 차트는 그대로 둔다.
- 응답이 JSON 으로 해석되지 않으면 오류가 아니라 200 이며, 원문이 `summary`에 들어가고 `parsed`가 `false`다.
- 만드는 중에 조건을 바꾸면 `insightSeq`가 달라져 늦게 온 응답을 버린다. 1초를 기다리는 중에 바꾸면 옛 예약도 같은 번호로 걸러 실행하지 않는다.
- 차트 조회가 실패하면 자동으로 만들지 않고 안내만 보인다(`showInsightSkipped()`).
- 토큰은 백엔드 `.env` 에만 있고 브라우저는 AI 서버를 직접 호출하지 않는다.

**프롬프트 길이**: AI 서버는 4,000자까지만 받는다. 2026-12-15에 실제 DB 값으로 44개 조건(전체 기간과 2017~2026년, 11가지 × 방문객 유형 4가지)을 잰 결과다(담당자 측정).

| 프롬프트 | 최장 | 조건 |
|---|---|---|
| 인사이트, 압축 전 | 3,938자 | 2018년 · 전체 |
| 인사이트, 압축 후(현재) | 2,193자 | 2017년 · 전체 |
| 질문하기, 500자 질문 1개 | 2,274자 | 2017년 · 전체 |
| 질문하기, 최대 길이 대화 | 3,799자 | 2017년 · 전체 |

압축 전에도 한도를 넘어 실패한 적은 없다. 62자만 남은 상태에서 지시문을 더하거나 대화 기록이 붙으면 넘을 상황이라 미리 줄였다(`sub4_트러블슈팅보고서.md` S4-03).
`test_prompts_within_ai_limit`이 같은 44개 조건에서 4,000자를 넘지 않는지 확인한다.

## 6. 시나리오 ④ AI에게 질문하기 (`POST /api/sub4/chat`)

```
사용자가 질문 입력 → js/common/chat.js: initChat() 의 submit 핸들러
 → api.post('/api/sub4/chat', { ...getContext()(=조회 조건), messages: [...대화 전체] })
 ═══════════════ HTTP POST ═══════════════
 → routers/sub4.py: post_chat(Sub4ChatRequest)         마지막 메시지가 사용자 질문이 아니면 422
 → services/sub4.py: get_chat()
      ├ _prompt_data()                    ← 인사이트와 같은 줄인 집계값(DB 조회)
      ├ fit_chat_messages()               4,000자를 넘으면 오래된 대화부터 덜어냄(마지막 질문은 유지)
      └ common/chat.py: create_chat_answer()
           ├ build_chat_prompt()          집계값 + 대화를 프롬프트로 (AI 서버는 대화를 기억 못 함)
           └ ai_client.generate()         → AI 서버
 → ChatResult(answer=...) JSON
 ═══════════════ HTTP 응답 ═══════════════
 → chat.js 가 대화 로그에 답변 표시
```

- 2026-12-15에 있던 질문하기 502(공통 `chat.py` 문구가 AI 서버 필터에 걸림)는 해결됐고, 2026-12-17에 실제 AI 서버에서 200을 확인했다(`sub4_트러블슈팅보고서.md` S4-06).
- 공통 스키마(`schemas/common.py`)는 대화를 21개, 메시지 하나를 500자까지만 받는다. 넘으면 AI를 부르기 전에 422다.

## 7. 사전 단계: DB 에 데이터가 들어가는 흐름 (서비스 실행 전 1회)

사용자 요청과 무관한 오프라인 파이프라인이다. 저장소 루트에서 실행한다.

```
1) alembic upgrade head        (예전 database/migrate.py 는 2026-12-22 부터 쓰지 않음)
     └ alembic/versions/202612101056_sub4_create_tables.py → sub4_card_time_monthly, sub4_holiday_monthly 생성
2) 제주데이터허브에서 카드 CSV 내려받기                    → data/raw/sub4/시간대별카드이용금액현황.csv
3) backend/collectors/sub4/collect_holidays.py  특일 API  → data/raw/sub4/holidays_raw.csv
4) backend/collectors/sub4/preprocess.py  가공            → data/processed/sub4/ (card_time.csv, holidays_monthly.csv)
5) backend/collectors/sub4/load.py        CSV → PostgreSQL 적재 (TRUNCATE 후 트랜잭션 1개, 행 수·합계 검증)
```

## 8. 요약: 요청 1건이 지나가는 파일 (summary 기준)

```
사용자 → sub4.html → js/sub4/main.js → js/common/api.js
      → [HTTP] → main.py → routers/sub4.py → schemas/sub4.py(검증)
      → core/database.py(세션) → services/sub4.py → repositories/sub4.py → models/sub4.py
      → [DB] PostgreSQL → (역순) 서비스 계산 → schemas/sub4.py(응답 변환)
      → [HTTP] → api.js → main.js 렌더링 → 사용자 화면
```

## 9. 관련 문서

- DB 설계: `docs/01_서비스기획_아키텍처설계서/sub4_DB_ERD.md`
- 방문객 유형을 바꿀 때의 상세 흐름: `docs/01_서비스기획_아키텍처설계서/sub4_방문객유형변경_흐름.md`
- 실행·검증: `docs/02_구축운영가이드/07_sub4_서버실행_검증가이드.md`
- 문제 기록: `docs/03_트러블슈팅보고서/sub4_트러블슈팅보고서.md`
- 주제 설계서: `docs/01_서비스기획_아키텍처설계서/sub4.md`
