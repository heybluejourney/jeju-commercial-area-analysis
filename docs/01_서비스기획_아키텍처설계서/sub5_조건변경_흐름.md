# sub5 조회 조건 변경 시 화면 · 백엔드 · DB · AI 흐름

사용자가 sub5 화면에서 조회 조건(연도·방문객 유형·업종·지역·읍면동)을 바꿀 때 어떤 일이 일어나는지, 그중 지역 버튼(제주 전체 / 제주시 / 서귀포시)을 눌렀을 때를 예로 들어, 실행되는 함수와 요청, 그 뒤 AI 인사이트·질문하기가 만들어지는 과정을 정리한다.
전체 실행 흐름은 `sub5_실행흐름.md`, 설계는 `sub5.md`, 실행·검증은 `02_구축운영가이드/05_sub5_서버실행_검증가이드.md`를 본다. 경로는 `AICommericalAreaAnalysis/` 기준이다.

## 1. 전체 흐름

![sub5 지역 변경 시퀀스](../images/sub5_지역변경_시퀀스.png)

(벡터 원본: `docs/images/sub5_지역변경_시퀀스.svg`)

```mermaid
sequenceDiagram
    actor U as 사용자
    participant FE as 화면 (main.js)
    participant R as router (routers/sub5.py)
    participant S as service (services/sub5.py)
    participant Repo as repository (repositories/sub5.py)
    participant DB as PostgreSQL
    participant AI as AI 서버

    Note over U,FE: ① 지역 버튼 클릭
    U->>FE: 지역 버튼 클릭 (예: 제주시)
    Note over FE: region-group click 핸들러<br/>state.region = '제주시', 버튼 active·aria-pressed 변경
    Note over FE: fillDongSelect() 읍면동 목록을 그 시·군으로 교체<br/>render() summarySeq 증가

    Note over FE,DB: ② 조건에 따라 바뀌는 집계 (summary)
    FE->>R: GET /api/sub5/summary?fromYear&toYear&visitorType&industry&region&dong
    R->>S: calc_summary(session, cond)
    S->>Repo: get_complete_card_years()
    Repo->>DB: sub1 카드에서 12개월이 모두 있는 연도
    Note over S: _check_years() 없으면 404
    S->>Repo: list_regions()
    Repo->>DB: SELECT common_region (43행)
    Note over S: _resolve_filters() 없는 시·군/읍면동 404<br/>region → 그 시·군 행정동 코드 목록(dong_codes)
    S->>Repo: get_price_index()
    S->>Repo: card_yearly(전체, dong_codes)
    Repo->>DB: 연 합계 (WHERE 행정동 코드 IN dong_codes, 이상치 제외)
    Note over S: build_year_rows() 명목·물가·실질 증감
    S->>Repo: card_yearly(방문객 유형별 / 업종별, dong_codes)
    S->>Repo: card_yearly(읍면동별, dong_codes 없음)
    Repo->>DB: 그룹별 연 합계 3번
    Note over S: build_group_items() 증감률 계산·정렬
    S-->>R: SummaryResult
    R-->>FE: JSON (camelCase)
    Note over FE: renderHeadline / Kpis / YearChart / Groups, chat.reset()

    Note over FE: render() 시작 때 resetInsight() → 이전 인사이트를 지우고 「AI 인사이트 만들기」 안내 (AI 호출 없음)
    Note over U,AI: ③ AI 인사이트 (사용자가 「AI 인사이트 만들기」 버튼을 눌렀을 때만)
    U->>FE: 「AI 인사이트 만들기」 클릭
    Note over FE: loadInsight()
    FE->>R: GET /api/sub5/insight?(같은 조건)
    R->>S: get_insight() → calc_summary() + get_survey() + survey_values()
    S->>Repo: (같은 집계 조회 반복)
    Repo->>DB: 같은 쿼리 다시 실행
    Note over S: build_insight_summary() 집계값만 프롬프트용으로 축약
    S->>AI: create_insight() → build_prompt() → ai_client.generate()
    AI-->>S: {"result": "…"}
    Note over S: parse_ai_result() summary / risks / actions
    S-->>FE: InsightResult → renderInsight()
```

단계별 요약

| 단계 | 내용 |
|---|---|
| ① 클릭 | `region-group` 클릭 핸들러가 `state.region`을 바꾸고 버튼 active 표시를 갱신한다. `fillDongSelect()`가 읍면동 드롭다운을 그 시·군 동네로 교체하고, 맞지 않는 선택은 '전체'로 돌린다. 이어서 `render()`를 호출한다. |
| ② summary | `GET /api/sub5/summary`로 연도별 명목·물가·실질 증감, 방문객 유형·업종·읍면동별 비교를 한 번에 받아 렌더링한다. `summarySeq`로 더 새로운 조회가 있으면 이전 응답을 버린다. 실패(404/422/503)하면 오류 박스와 「다시 시도」를 보이고 인사이트는 부르지 않는다. |
| ③ insight | 조건이 바뀌면 `render()` 시작에서 `resetInsight()`가 이전 인사이트를 지우고 안내만 보인다(**AI는 부르지 않는다**). 사용자가 「AI 인사이트 만들기」를 누르면 `GET /api/sub5/insight`를 부르고, 만드는 중에는 버튼을 막으며, 끝나면 "기준: 기간 · 지역 · 방문객 유형 · 업종"을 같이 보인다. 그사이 조건이 바뀌면 `insightSeq`로 이전 응답을 버린다. 실패해도 차트는 유지된다. summary가 성공하면 `chat.reset()`으로 대화도 새로 시작한다. |
| (안 하는 일) | `/options`와 `/survey`는 다시 부르지 않는다. 읍면동 목록은 진입 때 받아 둔 `options.dongs`를 재사용하고, 소비자동향 차트는 지역과 무관하다. |

## 2. calc_summary 안에서 region이 쓰이는 방식

![calc_summary 흐름](../images/sub5_지역변경_calc_summary.png)

(벡터 원본: `docs/images/sub5_지역변경_calc_summary.svg`)

```mermaid
flowchart TD
    A["_resolve_filters()<br/>region·dong → 행정동 코드 목록 dong_codes"] --> B{"region·dong 검증"}
    B -- "없는 시·군, 또는<br/>그 시·군에 없는 읍면동" --> E404["HTTP 404"]
    B -- 통과 --> C{"dong 선택?"}
    C -- "예" --> D1["dong_codes = 그 읍면동 코드 1개"]
    C -- "아니오 + region이 시·군" --> D2["dong_codes = 그 시·군의 읍면동 코드 전부"]
    C -- "아니오 + region이 전체" --> D3["dong_codes = None (제한 없음)"]
    D1 --> M["연도별 전체<br/>명목·물가·실질, KPI, 한 줄 결론"]
    D2 --> M
    D3 --> M
    D1 --> V["방문객 유형별 · 업종별 비교"]
    D2 --> V
    D3 --> V
    A -.dong_codes 를 넘기지 않음.-> X["읍면동별 비교<br/>항상 43개 읍면동 전체<br/>상위·하위 5곳, 선택한 읍면동은 강조색"]
    P["물가지수: 제주 전체 하나<br/>region과 무관, 모든 그룹에 같은 물가"] -.-> M
    P -.-> V
    P -.-> X
```

핵심

- **지역 필터는 SQL에서 적용한다.** sub3는 제주 전체를 가져와 파이썬에서 거르지만, sub5는 `card_yearly(..., dong_codes)`가 `WHERE adm_dong_code IN (...)`로 행을 줄인다. 시·군 구분은 `common_region.sigungu_name`으로 행정동 코드 목록을 만들어 쓴다.
- **연도별 차트·KPI·한 줄 결론·방문객 유형별·업종별 비교는 지역에 따라 바뀐다.**
- **읍면동별 비교 차트는 지역을 바꿔도 43개 전체의 상위·하위 5곳이 그대로다.** 순위를 시·군 안으로 좁히지 않는 것은 의도한 동작이다(`calc_summary`에서 읍면동 비교에는 `dong_codes`를 넘기지 않음). 선택한 읍면동만 강조색으로 보인다.
- **물가지수는 지역과 무관하다.** 제주 전체 하나뿐이라 어떤 지역을 골라도 같은 물가가 적용된다. 그래서 같은 조건 안에서 그룹 사이의 실질 증감 순위는 명목 순위와 같다.
- 없는 시·군이거나 선택한 읍면동이 그 시·군에 속하지 않으면 404를 돌려주고, 화면은 오류 박스와 「다시 시도」 버튼을 보여 준다.

## 3. AI 인사이트 · 질문하기 프롬프트 흐름

![sub5 AI 프롬프트 흐름](../images/sub5_AI_프롬프트_흐름.png)

(벡터 원본: `docs/images/sub5_AI_프롬프트_흐름.svg`)

```mermaid
flowchart TD
    A["GET /api/sub5/insight<br/>get_insight()"] --> P["근거 집계 (같은 조건)<br/>calc_summary + get_survey<br/>+ survey_values('소비자심리지수')"]
    B["POST /api/sub5/chat<br/>get_chat()"] --> P
    P --> DB[("PostgreSQL")]
    P --> S["build_insight_summary()<br/>연도별·그룹별 증감, 소비자심리 연도별 평균,<br/>상관, 한계 (집계값만, 한 줄 문장으로 압축)"]
    S --> D["근거 + _conditions()"]
    D -- 인사이트 --> BP["create_insight() → build_prompt()<br/>ROLE · TOPIC · FOCUS 8줄"]
    D -- 질문하기 --> CP["create_chat_answer() → build_chat_prompt()<br/>근거 + 대화 전체"]
    BP --> L{"프롬프트 3800자 이하?"}
    CP --> L
    L -- "아니오: 질문하기는 오래된 대화부터 덜어냄<br/>(fit_chat_messages)" --> CP
    L -- 예 --> G["ai_client.generate()<br/>X-Team-Token"]
    G -. 실패 .-> E["502 (detail 한국어)"]
    G -- 인사이트 --> PR["parse_ai_result()<br/>parsed true/false"] --> FE1["renderInsight()"]
    G -- 질문하기 --> ANS["ChatResult { answer }"] --> FE2["말풍선"]
```

핵심

- **근거는 조건 하나로 만든다**: 인사이트와 질문하기 모두 `calc_summary`(조건에 따른 연도별·그룹별 증감) + `get_survey`(도민 소비와 소비자동향 상관) + 소비자심리지수 월별 값으로 같은 근거(`build_insight_summary`)를 만든다. 화면이 이미 부른 집계가 한 번 더 계산된다.
- **집계값만 보낸다**: 원본 행은 보내지 않는다. 금액은 억 원, 증감률은 %로 줄이고, 읍면동은 실질 증감률 상위·하위 각 3곳만 넣는다.
- **소비자심리는 연도별 평균으로만 보낸다**: 값이 있는 달이 6개월 미만인 해는 평균을 내지 않고 "평균을 내지 않음"이라고 적어 보낸다(`MIN_SENTIMENT_MONTHS`). 최근 값 한 달만 보내면 시점이 달라 오해를 부르기 때문이다(S5-09).
- **기준 문구는 고정이다**: `FOCUS`(물가를 빼면 결론이 달라지는 해를 먼저 짚기, 상관은 원인으로 단정하지 않기 등)와 `LIMITS`(이상치 제외, 물가는 제주 전체 하나, BC카드 금액 등)가 늘 프롬프트에 들어간다.
- **실패 처리**: 토큰 없음·401·429·400·연결 실패·시간 초과는 모두 502로 바꾸고 `detail`에 한국어로 담는다. 프론트는 인사이트가 실패해도 차트를 그대로 둔다. 지금은 팀 토큰이 `.env`에 비어 있어 질문하기는 502이고, 인사이트는 502 대신 `get_insight()`가 `build_rule_insight()`로 만든 규칙 요약(`fallback: true`)을 돌려준다(S5-10, `sub5.md` 5.5절).
- **응답이 끊기면 살린다(2026-12-17)**: AI 서버가 JSON 을 중간에 끊어 보내면 `salvage_truncated_insight()` 가 온전한 summary 와 닫힌 항목만 살려 `parsed=true` 로 돌려준다. 분량 지시도 전체 1,000자 안팎으로 줄였다(S5-13). 화면은 `**굵게**` 를 `boldInsight()` 로 `<strong>` 처리한다(S5-14).
- **프롬프트 길이는 3,800자 이하로 맞춘다**(AI 서버 한도 4,000자): 5절 참고. 압축 뒤 인사이트 약 2,260자, 질문하기 첫 질문 약 1,670자다(S5-11).

## 4. 함수·동작 일람

| 계층 | 위치 | 함수 / 동작 | 역할 |
|---|---|---|---|
| 화면 | `frontend/js/sub5/main.js` | `region-group` click 핸들러 | `state.region` 변경, 버튼 active·`aria-pressed` 갱신 |
| 화면 | `main.js` | `fillDongSelect()` | 시·군에 맞게 읍면동 드롭다운 교체, 맞지 않는 선택은 '전체' |
| 화면 | `main.js` `render()` | `render()` | 시작에서 `resetInsight()`(AI 호출 없음), summary 호출, `summarySeq`로 오래된 응답 폐기, 성공하면 `chat.reset()` |
| 화면 | `main.js` | `renderHeadline` / `renderKpis` / `renderYearChart` | 한 줄 결론, KPI 3개, 연도별 차트 |
| 화면 | `main.js` | `renderGroups()` | 방문객·업종·읍면동 그룹 차트(물가 없으면 명목 증감으로 대체) |
| 화면 | `main.js` | `loadInsight()` / `resetInsight()` | 버튼을 눌렀을 때만 `/insight` 호출, `insightSeq`로 옛 응답 폐기, 만든 조건(기준) 표시, 실패해도 차트 유지. 조건이 바뀌면 `resetInsight()`가 안내로 되돌림 |
| 화면 | `main.js` | `initChat()` | 질문하기 연결 (`endpoint: '/api/sub5/chat'`) |
| 공통(프론트) | `frontend/js/common/api.js` | `api.get` / `api.post` / `api.getInsight` | 백엔드 호출(인사이트·질문 40초), 상태 코드별 안내 |
| 공통(프론트) | `frontend/js/common/chat.js` | `send()` | 대화 전체를 보내고 말풍선 추가 |
| 라우터 | `backend/app/routers/sub5.py` | `get_summary` | 쿼리를 `Sub5Condition`으로 받아 서비스 호출 |
| 라우터 | `routers/sub5.py` | `get_insight` | 서비스 `get_insight` 호출 |
| 라우터 | `routers/sub5.py` | `post_chat` | 서비스 `get_chat` 호출 |
| 서비스 | `services/sub5.py` | `calc_summary` | 집계·필터·증감 계산·그룹 비교 |
| 서비스 | `services/sub5.py` | `_resolve_filters` / `_check_years` | 없는 이름·연도는 404, 시·군/읍면동 → 행정동 코드 목록 |
| 서비스 | `services/sub5.py` | `build_year_rows` / `build_group_items` | 명목·물가·실질 증감률 계산 |
| 서비스 | `services/sub5.py` | `get_survey` | 도민 카드 전년 동월 대비와 소비자동향 상관 |
| 서비스 | `services/sub5.py` | `sentiment_yearly()` / `build_insight_summary()` | 소비자심리 연도별 평균, 프롬프트용 집계값 |
| 서비스 | `services/sub5.py` | `_conditions` | 프롬프트에 적을 조회 조건 |
| 서비스 | `services/sub5.py` | `get_insight()` / `get_chat()` | 근거를 만든 뒤 공통 AI 함수 호출 |
| 공통(백엔드) | `app/common/insight.py` | `create_insight()` | `build_prompt()` → `generate()` → `parse_ai_result()` |
| 공통(백엔드) | `app/common/prompt.py` | `build_prompt()` / `parse_ai_result()` | 프롬프트 생성, JSON 파싱(실패면 `parsed=false`) |
| 공통(백엔드) | `app/common/chat.py` | `build_chat_prompt()` / `create_chat_answer()` | 질문하기 프롬프트, 답변 |
| 공통(백엔드) | `app/common/ai_client.py` | `generate()` | AI 서버 호출, 실패는 502 |
| 리포지토리 | `repositories/sub5.py` | `card_yearly` | 카드 연 합계(핵심 쿼리, `dong_codes`로 지역 제한) |
| 리포지토리 | `repositories/sub5.py` | `get_complete_card_years` | 12개월이 모두 있는 연도 |
| 리포지토리 | `repositories/sub5.py` | `get_price_index` / `list_regions` | 연도별 물가, 읍면동 43개 |
| DB | | `sub1_card_consumption_monthly`(읽기만), `sub5_price_index_yearly`, `sub5_consumer_survey_monthly`, `common_region` | 카드 소비, 물가지수, 소비자동향, 읍면동·시·군 |

줄 번호는 코드를 고칠 때마다 밀려서 적지 않고, 파일과 함수 이름으로만 표시한다(2026-12-16 정리).

## 5. 참고 사항

- **집계 조회 중복 (캐시하지 않음)**: 지역을 한 번 바꾸면 `/summary`와 `/insight`가 각각 `calc_summary`를 실행해 같은 카드 집계 쿼리가 나가고, 인사이트는 `get_survey`와 소비자심리 조회까지 더한다. 실제 DB를 읽기 전용으로 재 본 값(2026-12-15, 5회 중앙값, AI 호출은 가짜 함수로 대체)은 아래와 같다. 연 단위로 줄인 집계라 부담은 작고, 실제 병목은 AI 응답이다.

  | 요청 | 시간 | DB 쿼리 |
  |---|---|---|
  | `/options` | 26ms | 6 |
  | `/summary` (기본 / 제주시 / 서귀포시·음식점업·도민) | 73ms / 65ms / 49ms | 7 / 7 / 9 |
  | `/survey` | 9ms | 3 |
  | `/insight` (집계만) | 약 91~99ms | 11 |
  | `/chat` (집계만) | 약 84ms | 11 |

- **프롬프트 길이는 3,800자 이하로 맞췄다(2026-12-16)**: AI 서버는 프롬프트를 4000자까지만 받는다(넘으면 400, 백엔드는 502). 압축 전에는 인사이트가 4,020~4,447자, 질문하기가 3,635자였다. 집계 데이터를 한 줄 문장으로 줄이고 `PROMPT_MAX_CHARS`·`OUTPUT_MAX_CHARS`(3,800자)를 두어 고쳤다(트러블슈팅 S5-11).

  | 조건 | 압축 전 | 압축 후 |
  |---|---|---|
  | 기본(2021~2024년, 전체) | 4,020자 | 2,206자 |
  | 2020~2025년 | 4,442자 | 2,254자 |
  | 지역 3 × 방문객 유형 4, 2020~2025년 중 최대 | 4,447자 | 2,262자 |
  | 질문하기(질문 1개, 기본 조건) | 3,635자 | 1,667자 |

  질문하기는 대화가 길어지면 `fit_chat_messages()`가 오래된 대화부터 덜어내고 마지막 질문은 남긴다. AI 응답이 상한을 넘으면 `fit_insight_output()`·`_cut()`이 자른다. 테스트 `test_sub5_ai.py`가 24개 조건 조합과 꽉 찬 대화를 확인한다. 실제 AI 서버로는 아직 호출하지 못해(토큰 없음) 응답 길이는 확인하지 못했다.
- **인사이트는 버튼을 눌렀을 때만 만든다(2026-12-16)**: AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓴다. 전에는 summary가 성공하면 250ms 디바운스 뒤 자동으로 불렀지만, sub1·sub4처럼 「AI 인사이트 만들기」 버튼을 누를 때만 부르도록 바꿨다(S5-12).
- **`/options` 호출 시점**: 페이지 진입 때 한 번만 부른다. 지역 변경에서는 이미 받아 둔 `options.dongs`를 재사용한다.
- **`/survey`는 지역과 무관**: 소비자동향조사는 제주 전체 설문이고 도민 카드 소비도 지역을 구분하지 않고 합쳐 비교하므로, 지역을 바꿔도 이 차트는 변하지 않는다.
- **연도 선택과 지역 선택의 독립성**: 연도 상자는 시작≤끝만 고를 수 있게 `fillYearSelects()`가 막는다(API를 직접 부를 때 거꾸로 주면 백엔드가 두 값을 바꿔 처리). 지역 변경은 연도를 건드리지 않는다.
- 읍면동 하나까지 좁히면 카드 이용 건수가 적어 증감률이 크게 흔들릴 수 있다. 이용건수 기준(30건 미만 순위 제외, 10건 미만 증감률 생략)을 적용했다(2026-12-16, `sub5.md` 5.6절). 지역을 좁힐수록 "건수 적음"으로 순위에서 빠지는 읍면동이 늘 수 있다.
