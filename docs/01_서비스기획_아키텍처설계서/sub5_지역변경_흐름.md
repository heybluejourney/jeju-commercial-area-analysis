# sub5 지역 변경 시 화면 · 백엔드 · DB 흐름

사용자가 sub5 화면에서 지역 버튼(제주 전체 / 제주시 / 서귀포시)을 눌렀을 때 실행되는 함수와 요청을 정리한다.
전체 실행 흐름은 `sub5_실행흐름.md`, 설계는 `sub5.md`를 본다. 경로는 `AICommericalAreaAnalysis/` 기준이다.

## 1. 전체 흐름

```mermaid
sequenceDiagram
    actor U as 사용자
    participant FE as 화면 (main.js)
    participant R as router (routers/sub5.py)
    participant S as service (services/sub5.py)
    participant Repo as repository (repositories/sub5.py)
    participant DB as PostgreSQL
    participant AI as AI 서버

    U->>FE: 지역 버튼 클릭 (예: 제주시)
    Note over FE: region-group click 핸들러<br/>state.region = '제주시', 버튼 active·aria-pressed 변경
    FE->>FE: fillDongSelect() (읍면동 목록을 그 시·군으로 교체)
    FE->>FE: render() (summarySeq 증가)

    FE->>R: GET /api/sub5/summary?fromYear&toYear&visitorType&industry&region&dong
    R->>S: calc_summary(session, cond)
    S->>Repo: get_complete_card_years()
    Repo->>DB: sub1 카드에서 12개월이 모두 있는 연도
    S->>S: _check_years() (없으면 404)
    S->>Repo: list_regions()
    Repo->>DB: SELECT common_region (43행)
    S->>S: _resolve_filters() (없는 시·군/읍면동 404)<br/>region → 그 시·군 행정동 코드 목록(dong_codes)
    S->>Repo: get_price_index()
    S->>Repo: card_yearly(전체, dong_codes)
    Repo->>DB: 연 합계 (WHERE 행정동 코드 IN dong_codes, 이상치 제외)
    S->>S: build_year_rows() 명목·물가·실질 증감
    S->>Repo: card_yearly(방문객 유형별 / 업종별, dong_codes)
    S->>Repo: card_yearly(읍면동별, dong_codes 없음)
    Repo->>DB: 그룹별 연 합계 3번
    S->>S: build_group_items() 증감률 계산·정렬
    S-->>R: SummaryResult
    R-->>FE: JSON (camelCase)
    FE->>FE: renderHeadline / Kpis / YearChart / Groups, chat.reset()

    FE->>FE: refreshInsight() (debounce 250ms) → loadInsight()
    FE->>R: GET /api/sub5/insight?(같은 조건)
    R->>S: get_insight() → calc_summary() + get_survey() 다시 실행
    S->>DB: (같은 집계 조회 반복)
    S->>AI: create_insight(집계값, 조건, FOCUS)
    AI-->>S: summary / risks / actions
    S-->>FE: InsightResult → renderInsight()
```

단계별 요약

| 단계 | 내용 |
|---|---|
| ① 클릭 | `region-group` 클릭 핸들러가 `state.region`을 바꾸고 버튼 active 표시를 갱신한다. `fillDongSelect()`가 읍면동 드롭다운을 그 시·군 동네로 교체하고, 맞지 않는 선택은 '전체'로 돌린다. 이어서 `render()`를 호출한다. |
| ② summary | `GET /api/sub5/summary`로 연도별 명목·물가·실질 증감, 방문객 유형·업종·읍면동별 비교를 한 번에 받아 렌더링한다. `summarySeq`로 더 새로운 조회가 있으면 이전 응답을 버린다. |
| ③ insight | summary 성공 뒤 250ms 디바운스로 `GET /api/sub5/insight`를 부른다. 인사이트가 실패해도 차트는 유지된다. 조건이 바뀌었으므로 `chat.reset()`으로 대화도 새로 시작한다. |
| (안 하는 일) | `/options`와 `/survey`는 다시 부르지 않는다. 읍면동 목록은 진입 때 받아 둔 `options.dongs`를 재사용하고, 소비자동향 차트는 지역과 무관하다. |

## 2. calc_summary 안에서 region이 쓰이는 방식

```mermaid
flowchart TD
    A["_resolve_filters()<br/>region·dong → 행정동 코드 목록 dong_codes"] --> B{"region/dong 검증<br/>region ∈ 전체/제주시/서귀포시?<br/>dong이 그 시·군에 속하는가?"}
    B -- 아니오 --> E404["HTTP 404"]
    B -- 예 --> C{"dong 선택?"}
    C -- "예" --> D1["dong_codes = [그 읍면동 코드 1개]"]
    C -- "아니오, region이 시·군" --> D2["dong_codes = 그 시·군의 읍면동 코드 전부"]
    C -- "아니오, region이 전체" --> D3["dong_codes = None (제한 없음)"]
    D1 --> M["연도별 전체 (card_yearly)<br/>→ 명목·물가·실질, KPI, 한 줄 결론"]
    D2 --> M
    D3 --> M
    D1 --> V["방문객 유형별 / 업종별 비교"]
    D2 --> V
    D3 --> V
    X["읍면동별 비교<br/>dong_codes 를 쓰지 않음<br/>항상 43개 읍면동 전체"] --> G["상위·하위 5곳 차트<br/>선택한 읍면동은 강조색"]
    P["물가지수 (제주 전체 하나)<br/>region과 무관, 고정"] -.모든 그룹에 같은 물가.-> M
    P -.-> V
    P -.-> X
```

핵심

- **지역 필터는 SQL에서 적용한다.** sub3는 제주 전체를 가져와 파이썬에서 거르지만, sub5는 `card_yearly(..., dong_codes)`가 `WHERE adm_dong_code IN (...)`로 행을 줄인다. 시·군 구분은 `common_region.sigungu_name`으로 행정동 코드 목록을 만들어 쓴다.
- **연도별 차트·KPI·한 줄 결론·방문객 유형별·업종별 비교는 지역에 따라 바뀐다.**
- **읍면동별 비교 차트는 지역을 바꿔도 43개 전체의 상위·하위 5곳이 그대로다.** 순위를 시·군 안으로 좁히지 않는 것은 의도한 동작이다(`calc_summary`에서 읍면동 비교에는 `dong_codes`를 넘기지 않음). 선택한 읍면동만 강조색으로 보인다.
- **물가지수는 지역과 무관하다.** 제주 전체 하나뿐이라 어떤 지역을 골라도 같은 물가가 적용된다. 그래서 같은 조건 안에서 그룹 사이의 실질 증감 순위는 명목 순위와 같다.
- 없는 시·군이거나 선택한 읍면동이 그 시·군에 속하지 않으면 404를 돌려주고, 화면은 오류 박스와 "다시 시도" 버튼을 보여 준다.

## 3. 함수·동작 일람

| 계층 | 위치 | 함수 / 동작 | 역할 |
|---|---|---|---|
| 화면 | `frontend/js/sub5/main.js:441` | `region-group` click 핸들러 | `state.region` 변경, 버튼 active·`aria-pressed` 갱신 |
| 화면 | `main.js:399` | `fillDongSelect()` | 시·군에 맞게 읍면동 드롭다운 교체, 맞지 않는 선택은 '전체' |
| 화면 | `main.js:415` | `render()` | summary 호출, `summarySeq`로 오래된 응답 폐기 |
| 화면 | `main.js:68-121` | `renderHeadline` / `renderKpis` / `renderYearChart` | 한 줄 결론, KPI 3개, 연도별 차트 |
| 화면 | `main.js:212` | `renderGroups()` | 방문객·업종·읍면동 그룹 차트(물가 없으면 명목 증감으로 대체) |
| 화면 | `main.js:370`, `main.js:356` | `refreshInsight()`, `loadInsight()` | 인사이트 재요청(디바운스 250ms), 실패해도 차트 유지 |
| 화면 | `main.js:415` 안 | `chat.reset()` | 대화 초기화 |
| 라우터 | `backend/app/routers/sub5.py:29` | `get_summary` | 쿼리를 `Sub5Condition`으로 받아 서비스 호출 |
| 라우터 | `routers/sub5.py:43` | `get_insight` | 서비스 `get_insight` 호출 |
| 서비스 | `services/sub5.py:220` | `calc_summary` | 집계·필터·증감 계산·그룹 비교 |
| 서비스 | `services/sub5.py:168` | `_resolve_filters` | 없는 이름은 404, 시·군/읍면동 → 행정동 코드 목록 |
| 서비스 | `services/sub5.py:162` | `_check_years` | 12개월 자료가 없는 연도는 404 |
| 서비스 | `services/sub5.py:96`, `116` | `build_year_rows`, `build_group_items` | 명목·물가·실질 증감률 계산 |
| 서비스 | `services/sub5.py:398` | `get_insight` | `calc_summary`·`get_survey` 후 `create_insight`로 AI 호출 |
| 리포지토리 | `repositories/sub5.py:68` | `card_yearly` | 카드 연 합계(핵심 쿼리, `dong_codes`로 지역 제한) |
| 리포지토리 | `repositories/sub5.py:42` | `get_complete_card_years` | 12개월이 모두 있는 연도 |
| 리포지토리 | `repositories/sub5.py:36`, `63` | `get_price_index`, `list_regions` | 연도별 물가, 읍면동 43개 |
| DB | | `sub1_card_consumption_monthly`(읽기만), `sub5_price_index_yearly`, `common_region` | 카드 소비, 물가지수, 읍면동·시·군 |

## 4. 참고 사항

- **집계 조회 중복**: 지역을 한 번 바꾸면 `/summary`와 `/insight`가 각각 `calc_summary`를 실행해 같은 카드 집계 쿼리가 나간다. 인사이트는 여기에 `get_survey`(월별 도민 카드·소비자동향)까지 더한다. 연 단위로 줄인 집계라 부담은 작다.
- **`/survey`는 지역과 무관**: 소비자동향조사는 제주 전체 설문이고 도민 카드 소비도 지역을 구분하지 않고 합쳐 비교하므로, 지역을 바꿔도 이 차트는 변하지 않는다.
- **연도 선택과 지역 선택의 독립성**: 연도 상자는 시작≤끝만 고를 수 있게 `fillYearSelects()`가 막는다. 지역 변경은 연도를 건드리지 않는다.
- 읍면동 하나까지 좁히면 카드 이용 건수가 적어 증감률이 크게 흔들릴 수 있다. 현재 이용건수 기준(30건·10건)은 적용하지 않는다(`sub5.md` 확인 필요 #9).
