# sub4 방문객 유형 변경 시 화면 · 백엔드 · DB 흐름

사용자가 sub4 화면에서 방문객 유형(전체 / 도민 / 내국인 관광객 / 외국인 관광객)을 바꿨을 때 실행되는 함수와 요청을 정리한다.
전체 실행 흐름은 `sub4_실행흐름.md`, 테이블은 `sub4_DB_ERD.md`를 본다. 경로는 `AICommericalAreaAnalysis/` 기준이다.

## 1. 전체 흐름

![sub4 방문객 유형 변경 시퀀스](../images/sub4_방문객유형변경_시퀀스.png)

(벡터 원본: `docs/images/sub4_방문객유형변경_시퀀스.svg`)

> 위 그림의 마지막 인사이트 부분(버튼 클릭)은 2026-12-23 자동 생성으로 바꾸기 전 모습이다. 지금 흐름은 아래 다이어그램이 맞다.

```mermaid
sequenceDiagram
    actor U as 사용자
    participant FE as 화면 (main.js)
    participant R as router (routers/sub4.py)
    participant S as service (services/sub4.py)
    participant Repo as repository (repositories/sub4.py)
    participant DB as PostgreSQL
    participant AI as AI 서버

    U->>FE: 방문객 유형 선택 (예: 외국인 관광객)
    Note over FE: visitor-select change 핸들러<br/>state.visitorType = '외국인 관광객'
    FE->>FE: render() (loadSeq 증가, 오류 박스 숨김)<br/>resetInsight() (옛 인사이트 지움)

    FE->>R: GET /api/sub4/summary?year&visitorType
    R->>S: get_summary(session, year, visitor_type)
    S->>S: visitor_to_user_types()<br/>→ 일본, 중국, 동남아, 기타외국
    alt 없는 방문객 유형
        S-->>R: UnknownVisitorTypeError
        R-->>FE: 404 (DB 조회 없음)
    else 있는 유형
        S->>Repo: 집계 함수 5개 (months, 법인 제외, include_user_types)
        Repo->>DB: SELECT SUM(amount_million) GROUP BY ...<br/>WHERE user_type IN (고른 원본 유형)
        DB-->>Repo: 합계 행
        opt 한 유형을 골랐을 때만
            S->>Repo: sum_by_user_type() (유형으로 좁히지 않음)
            Repo->>DB: 원본 유형별 합계 (법인 제외)
            S->>S: calc_visitor_share()
        end
        S->>S: calc_summary() 비율, 정렬, KPI
        S-->>R: Sub4Summary
        R-->>FE: JSON (camelCase)
    end
    FE->>FE: paint() 패널 숨김·표시, 한 줄·KPI·차트·히트맵
    FE->>FE: chat.reset(), scheduleInsight()

    opt 1초 동안 조건이 더 바뀌지 않으면 (자동)
        FE->>R: GET /api/sub4/insight?(같은 조건)
        R->>S: get_insight() → get_summary() 다시 실행
        S->>DB: (같은 집계 조회 반복)
        opt common_insight 에 같은 프롬프트의 결과가 없을 때만(2026-12-23 DB 저장)
            S->>AI: create_insight_stored('sub4', 줄인 집계값, 조건) → 저장
            AI-->>S: summary / risks / actions
        end
        S-->>FE: InsightResult → renderInsight()
    end
```

단계별 요약

| 단계 | 내용 |
|---|---|
| ① 선택 | `visitor-select`의 `change` 핸들러가 `state.visitorType`을 바꾸고 바로 `render()`를 부른다. 고른 기간(`state.year`)은 그대로 유지한다. |
| ② summary | `GET /api/sub4/summary`로 화면 전체 값을 한 번에 받아 `paint()`가 그린다. `전체`면 `visitorType`을 보내지 않는다. `loadSeq`로 더 새로운 조회가 있으면 이전 응답을 버린다. |
| ③ 화면 정리 | 한 유형을 고르면 유형끼리 비교하는 패널 3개를 숨긴다. 보이던 인사이트는 조회를 시작할 때 지우고 "만들고 있습니다" 안내로 바꾸며, 질문하기 대화도 새로 시작한다. |
| ④ insight | 차트를 그리고 1초 뒤 **자동으로** `GET /api/sub4/insight`를 부른다. 연달아 바꾸면 마지막 조건 한 번이다. 같은 조건은 DB에 저장한 결과를 받는다(2026-12-23, 「다시 만들기」 없음). 실패해도 차트는 유지된다. |

## 2. get_summary 안에서 visitorType이 쓰이는 방식

![get_summary 흐름](../images/sub4_방문객유형변경_get_summary.png)

(벡터 원본: `docs/images/sub4_방문객유형변경_get_summary.svg`)

```mermaid
flowchart TD
    A["visitor_to_user_types(visitorType)"] --> B{"값이 무엇인가?"}
    B -- "비움 또는 전체" --> N["include = None<br/>(유형 조건 없음)"]
    B -- "도민 / 내국인 관광객 / 외국인 관광객" --> I["include = 원본 유형 목록"]
    B -- "그 밖 (예: 법인)" --> E404["HTTP 404"]
    N --> Q["집계 쿼리 5개<br/>법인은 항상 제외"]
    I --> Q
    Q --> D{"시간대 합계 행이 있는가?"}
    D -- 아니오 --> E404
    D -- 예 --> C["calc_summary()"]
    I --> T["sum_by_user_type()<br/>법인 제외 전체"]
    T --> V["visitorShare = 고른 유형 합계 ÷ 법인 제외 전체"]
    V --> C
    C --> H["hourly, userAge 비율<br/>분모: 조회한 범위의 합계"]
    C --> UT["userTime 비율<br/>분모: 그 구분 합계"]
    C --> AT["ageTime 비율<br/>분모: 그 연령대 합계, 알수없음 제외"]
    C --> K["KPI: 유형을 고르면<br/>residentRatio = null, visitorShare 사용"]
```

핵심

- **유형 필터는 SQL에서 적용한다.** sub3의 지역 필터는 파이썬에서 거르지만, sub4는 `_filter()`가 `WHERE user_type IN (...)`을 붙인다.
- **화면 이름과 DB 값이 다르다.** `도민` → `제주도민`, `내국인 관광객` → `내국인`, `외국인 관광객` → `일본, 중국, 동남아, 기타외국`이다(`USER_GROUP_MAP`).
- **한 유형을 고르면 비율의 분모가 그 유형 합계로 바뀐다.** 그래서 같은 시간대라도 `전체`일 때와 뜻이 다르다. 전체에서 차지하는 비중은 `kpi.visitorShare`로 따로 준다.
- **쿼리 수는 `전체`일 때 5개, 한 유형일 때 6개다.** 비중을 구하려고 유형으로 좁히지 않은 합계를 한 번 더 조회한다.
- **법인은 고를 수 없다.** 선택지에 없고, API로 직접 보내면 404다.

### 유형별 화면 차이 (전체 기간 기준)

| 항목 | 전체 | 도민 | 내국인 관광객 | 외국인 관광객 |
|---|---|---|---|---|
| 합계(백만원) | 13,566,435 | 7,567,979 | 5,616,532 | 381,924 |
| 가장 많이 쓰는 시간대 | 저녁 28.16% | 저녁 28.83% | 오후 29.30% | 점심 23.71% |
| 두 번째 시간대 | 오후 27.94% ("거의 비슷") | 오후 27.18% | 저녁 28.19% | 오후 22.76% ("거의 비슷") |
| 가장 많이 쓰는 연령대 | 50대 25.71% | 50대 28.83% | 40대 24.80% | 없음(연령 정보 없음) |
| 세 번째 KPI | 도민 소비 비중 55.78% | 도민 소비 비중 55.78% | 내국인 관광객 소비 비중 41.40% | 외국인 관광객 소비 비중 2.82% |
| 공휴일 지수 차이 | +0.8p ("거의 비슷") | +1.9p | −0.9p ("거의 비슷") | +22.5p (주의 문구 표시) |
| 비교 패널 3개 (c2, c4, c7) | 보임 | 숨김 | 숨김 | 숨김 |
| 연령대 차트·히트맵 | 보임 | 보임 | 보임 | 숨기고 "연령 정보가 없습니다" 안내 |

값은 화면 샘플(`sampleData.js`)에서 옮겼다. 이 샘플이 가공 CSV 계산 결과와 같은지는 `test_matches_frontend_sample`이 전체 기간·2025년·2026년의 전체·도민·외국인 관광객 조합에서 확인한다. "거의 비슷"은 차이가 1p보다 작을 때 화면이 붙이는 표시다.

## 3. 함수·동작 일람

| 계층 | 위치 | 함수 / 동작 | 역할 |
|---|---|---|---|
| 화면 | `frontend/js/sub4/main.js:886` | `visitor-select` change 핸들러 | `state.visitorType` 변경 후 `render()` |
| 화면 | `main.js:856` | `render()` | summary 호출, `loadSeq`로 오래된 응답 폐기 |
| 화면 | `main.js:98` / `:111` | `fetchData()` / `conditionParams()` | API 호출, 기본값(전체)은 파라미터에서 뺌 |
| 화면 | `main.js:831` | `paint()` | 응답 하나로 화면 전체를 다시 그림 |
| 화면 | `main.js:803` | `toggleComparePanels()` | 비교 패널 3개 숨김, 남은 패널을 전체 폭으로 |
| 화면 | `main.js:817` | `renderUnits()` | 단위 문구를 "전체 이용금액 대비" ↔ "도민 합계 대비"로 변경 |
| 화면 | `main.js:279` / `:320` | `renderKpis()` / `renderHeadline()` | KPI 4개, 핵심 한 줄 |
| 화면 | `main.js:481` | `toggleNoAge()` | 연령 정보가 없으면 차트 대신 안내 표시 |
| 화면 | `main.js:410` / `:489` / `:532` | `renderHourly()` / `renderAges()` / `renderAgeTime()` | 시간대·연령대 차트, 히트맵 |
| 화면 | `main.js:423` / `:438` / `:509` | `renderUsers()` / `renderUserTime()` / `renderUserAges()` | 비교 패널. `전체`일 때만 그림 |
| 화면 | `main.js:598` / `:640` | `renderTrend()` / `renderHolidayIndex()` | 월별 추이, 공휴일 수별 지수 |
| 화면 | `main.js:761` / `:767` / `:731` | `resetInsight()` / `scheduleInsight()` / `loadInsight()` | 옛 인사이트를 지움 / 1초 뒤 마지막 조건으로 한 번 예약 / `/insight` 호출(저장된 결과가 있으면 바로, 2026-12-23 「다시 만들기」 없앰) |
| 라우터 | `backend/app/routers/sub4.py:54` | `get_summary` | 쿼리를 `Sub4Condition`으로 받아 서비스 호출, 데이터 없음은 404 |
| 라우터 | `routers/sub4.py:76` | `get_insight` | 서비스 `get_insight` 호출 |
| 서비스 | `services/sub4.py:87` | `visitor_to_user_types` | 방문객 유형 → 원본 유형 목록, 없는 유형은 예외 |
| 서비스 | `services/sub4.py:104` | `get_summary` | 조건 변환, 조회, 계산 호출 |
| 서비스 | `services/sub4.py:238` | `calc_visitor_share` | 고른 유형의 전체 대비 비중 |
| 서비스 | `services/sub4.py:302` / `:346` | `calc_summary` / `_calc_kpi` | 비율·정렬, KPI |
| 서비스 | `services/sub4.py:122` / `:154` | `get_insight` / `build_insight_summary` | 같은 집계를 줄여 AI에 전달 |
| 리포지토리 | `repositories/sub4.py:22` | `_filter` | 기간, 제외 유형, 포함 유형 조건(핵심) |
| 리포지토리 | `repositories/sub4.py:48` / `:61` / `:75` / `:89` / `:103` | `sum_by_time` / `sum_by_user_age` / `sum_by_user_time` / `sum_by_age_time` / `monthly_trend_with_holiday` | 집계 쿼리 5개 |
| 리포지토리 | `repositories/sub4.py:36` | `sum_by_user_type` | 비중 계산용 유형별 합계 |
| DB | | `sub4_card_time_monthly`, `sub4_holiday_monthly` | 카드 이용금액, 월별 공휴일 수 |

줄 번호는 작성 시점(2026-12-16, 인사이트 행만 2026-12-23) 기준이라 코드가 바뀌면 어긋날 수 있다.

## 4. 참고 사항

- **AI 자동 호출과 호출 한도**: AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓴다. 그래서 2026-12-15부터 버튼 방식이었으나 2026-12-23에 자동 생성으로 바꿨다. 1초 기다려 마지막 조건으로 한 번만 부르고, 같은 조건은 DB(`common_insight`)에 저장한 결과를 주고 44개 조합은 하루 1회 배치가 미리 만들어 화면에서는 AI를 거의 부르지 않는다(2026-12-23).
- **집계 조회 중복**: 인사이트를 만들면 `get_summary`를 다시 실행해 같은 쿼리가 한 번 더 나간다(집계는 캐시하지 않고, AI 결과만 DB에 저장). 실행 시간은 재지 않았다.
- **외국인 관광객은 해석에 주의한다**: 전체의 2.82%로 금액이 작고 연도별 변화가 커서 공휴일 지수가 크게 흔들린다(전체 기간 +22.5p, 2020년 +175.2p). 화면도 KPI 아래에 주의 문구를 붙인다.
- **외국인 관광객은 2023-05, 2023-06 자료가 없다**: 이 유형을 고르면 전체 기간은 117개월이 아니라 115개월, 2023년은 10개월로 계산된다. 2023년의 월평균(지수 기준)도 10개월 평균이다. 없는 이유는 ⚠️ 확인 필요.
- **기간 목록은 유형을 바꿔도 그대로다**: 접속할 때 받은 전체 방문객의 월 목록(`allTrend`)으로 만들고 다시 만들지 않는다.
- **조회에 실패하면 이전 유형의 차트가 남는다**: 오류 박스는 뜨지만 `paint()`가 실행되지 않으므로, 선택 상자와 차트의 유형이 다를 수 있다. 「다시 시도」로 새로 불러온다.
