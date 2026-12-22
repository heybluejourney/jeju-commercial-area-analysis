# sub3 지역 변경 시 화면 · 백엔드 · DB 흐름

사용자가 sub3 화면에서 지역 버튼(전체 / 제주시 / 서귀포시)을 눌렀을 때 실행되는 함수와 요청을 정리한다.
전체 실행 흐름은 `sub3_실행흐름.md`, 설계는 `sub3.md`를 본다. 경로는 `AICommericalAreaAnalysis/` 기준이다.

## 1. 전체 흐름

![sub3 지역 변경 시퀀스](../images/sub3_지역변경_시퀀스.png)

(벡터 원본: `docs/images/sub3_지역변경_시퀀스.svg`)

```mermaid
sequenceDiagram
    actor U as 사용자
    participant FE as 화면 (main.js)
    participant R as router (routers/sub3.py)
    participant S as service (services/sub3.py)
    participant Repo as repository (repositories/sub3.py)
    participant DB as PostgreSQL
    participant AI as AI 서버

    U->>FE: 지역 버튼 클릭 (예: 제주시)
    Note over FE: region-group click 핸들러<br/>state.region = '제주시', 버튼 active 변경
    FE->>FE: fillDongSelect() (읍면동 목록 교체)
    FE->>FE: render() (summarySeq 증가)<br/>resetInsightIfChanged() (보이던 인사이트 지움, 자동 생성 대기)

    FE->>R: GET /api/sub3/summary?segment&region&industry&dong
    R->>S: calc_summary(session, cond)
    S->>Repo: get_latest_snapshot()
    Repo->>DB: SELECT sub3_snapshot ORDER BY year_month DESC LIMIT 1
    DB-->>Repo: 기준월(ym)
    S->>Repo: count_by_dong_view(ym, segment)
    Repo->>DB: 점포 수 집계 (store_count JOIN common_region JOIN sub3_industry)<br/>GROUP BY 읍면동, 시·군, 업종묶음 (region 조건 없음)
    DB-->>Repo: 약 300행
    S->>Repo: list_dongs(ym)
    S->>S: _validate() 후 in_region / scope 필터, 계산
    opt 업종을 골랐을 때만
        S->>Repo: count_by_dong_mcls()
    end
    S-->>R: SummaryResult
    R-->>FE: JSON (camelCase)
    FE->>FE: renderKpis / Charts / Heatmap / Rank, chat.reset()

    FE->>FE: scheduleAutoInsight() → 1초 뒤 loadInsight() (버튼 클릭 없이 자동)
    FE->>R: GET /api/sub3/insight?(같은 조건)
    R->>S: get_insight() → calc_summary() 다시 실행
    S->>DB: (같은 집계 조회 반복)
    S->>AI: create_insight(_ai_summary, _conditions)
    AI-->>S: summary / risks / actions
    S-->>FE: InsightResult → renderInsight()
```

단계별 요약

| 단계 | 내용 |
|---|---|
| ① 클릭 | `region-group` 클릭 핸들러가 `state.region`을 바꾸고 버튼 active 표시를 갱신한다. `fillDongSelect()`가 읍면동 드롭다운을 그 시·군 동네로 교체하고, 맞지 않는 선택은 '전체'로 돌린다. 이어서 `render()`를 호출한다. `render()`는 먼저 `resetInsightIfChanged()`로 보이던 인사이트를 지우고 "자동으로 만듭니다" 안내를 보여 준다. |
| ② summary | `GET /api/sub3/summary`로 KPI·차트·히트맵·쏠림 지수를 한 번에 받아 렌더링한다. `summarySeq`로 더 새로운 조회가 있으면 이전 응답을 버린다. 조건이 바뀌었으므로 `chat.reset()`으로 대화도 새로 시작한다. |
| ③ insight | 버튼을 누르지 않아도 자동으로 부른다(2026-12-22 변경). summary가 성공하면 `scheduleAutoInsight()`가 1초 뒤 `GET /api/sub3/insight`를 예약하고, 그사이 지역을 또 바꾸면 예약을 취소해 마지막 조건으로 한 번만 부른다(팀 AI 호출 한도 1분 10회 보호). 인사이트가 실패해도 차트는 유지된다. |

## 2. calc_summary 안에서 region이 쓰이는 방식

![calc_summary 흐름](../images/sub3_지역변경_calc_summary.png)

(벡터 원본: `docs/images/sub3_지역변경_calc_summary.svg`)

```mermaid
flowchart TD
    A["count_by_dong_view()<br/>구분 안의 읍면동 × 업종 점포 수<br/>(region 조건 없이 제주 전체)"] --> B["counts, sigungu, view_total, seg_total 구성"]
    B --> C{"_validate<br/>region ∈ 전체/제주시/서귀포시?<br/>dong이 그 시·군에 속하는가?"}
    C -- 아니오 --> E404["HTTP 404"]
    C -- 예 --> D["in_region = region이 전체이거나 sigungu[동]==region 인 동"]
    D --> F["scope = dong이 전체면 in_region, 아니면 [dong]"]
    F --> G["KPI: total, top_item"]
    D --> G2["KPI: top_dong (in_region 1위)"]
    F --> H["업종 차트: scope 합계 또는 세부 업종"]
    D --> I["읍면동 차트: in_region 상위 10"]
    D --> J["히트맵: in_region 상위 10개 동 × 업종"]
    F --> K["쏠림 지수: scope × 업종, 최소 점포 수 미만 제외, 상위 10"]
    L["제주 전체 비중 view_total / seg_total<br/>(region과 무관, 고정)"] -.분모.-> J
    L -.분모.-> K
```

핵심

- DB 쿼리에는 지역 조건이 없다. 항상 제주 전체를 집계해 가져오고, 지역 필터는 service(Python)에서 `in_region`, `scope`로 적용한다.
- 시·군 구분은 `common_region.sigungu_name` 컬럼을 쓴다.
- 쏠림 지수의 분모(제주 전체 업종 비중)는 지역과 무관하므로 지역을 바꿔도 변하지 않는다.
- 없는 지역이거나 선택한 동이 그 시·군에 속하지 않으면 404를 돌려준다.

## 3. 함수·동작 일람

| 계층 | 위치 | 함수 / 동작 | 역할 |
|---|---|---|---|
| 화면 | `frontend/js/sub3/main.js:329` | `region-group` click 핸들러 | `state.region` 변경, 버튼 active 갱신 |
| 화면 | `main.js:282` | `fillDongSelect()` | 시·군에 맞게 읍면동 드롭다운 교체 |
| 화면 | `main.js:299` | `render()` | summary 호출, `summarySeq`로 오래된 응답 폐기 |
| 화면 | `main.js:307-310` | `renderKpis/Charts/Heatmap/Rank` | 차트·표 갱신 |
| 화면 | `main.js:234` | `resetInsightIfChanged()` | 조건이 바뀌면 인사이트·예약을 지우고 자동 생성 대기 |
| 화면 | `main.js:247` | `scheduleAutoInsight()` | summary 성공 뒤 1초 뒤 `loadInsight()` 예약(연달아 바꾸면 마지막 한 번) |
| 화면 | `main.js:318` | `chat.reset()` | 대화 초기화 |
| 화면 | `main.js:201` | `loadInsight()` | 자동 예약 또는 버튼으로 `/insight` 호출, 실패해도 차트 유지 |
| 라우터 | `backend/app/routers/sub3.py:35` | `get_summary` | 쿼리를 `Sub3Condition`으로 받아 서비스 호출 |
| 라우터 | `routers/sub3.py:42` | `get_insight` | 서비스 `get_insight` 호출 |
| 서비스 | `services/sub3.py:68` | `calc_summary` | 집계·필터·KPI·히트맵·쏠림 지수 계산 |
| 서비스 | `services/sub3.py:207` | `_validate` | 없는 지역·업종·동은 404 |
| 서비스 | `services/sub3.py:155` | `get_insight` | `calc_summary` 후 `create_insight`로 AI 호출 |
| 리포지토리 | `repositories/sub3.py:16` | `get_latest_snapshot` | 최신 기준월 조회 |
| 리포지토리 | `repositories/sub3.py:45` | `count_by_dong_view` | 읍면동 × 업종 묶음 점포 수 (핵심 쿼리) |
| 리포지토리 | `repositories/sub3.py:21` | `list_dongs` | 점포가 있는 읍면동 목록 |
| 리포지토리 | `repositories/sub3.py:65` | `count_by_dong_mcls` | 업종 선택 시 세부 업종 집계 |
| DB | | `sub3_snapshot`, `sub3_store_count`, `sub3_industry`, `common_region` | 기준월, 점포 수, 업종 매핑, 읍면동·시·군 |

줄 번호는 화면은 2026-12-17, 나머지는 2026-12-15 기준이라 코드가 바뀌면 어긋날 수 있다.

## 4. 참고 사항

- **집계 조회 중복**: 인사이트를 만들면 `/summary`에서 이미 한 `calc_summary`를 `/insight`가 다시 실행해 같은 집계 쿼리가 한 번 더 나간다. 약 300행이라 부담은 작다.
- **`/options` 호출 시점**: 페이지 진입(`init`) 때 한 번만 호출한다. 지역 변경에서는 이미 받아 둔 `options.dongs`를 재사용한다.
