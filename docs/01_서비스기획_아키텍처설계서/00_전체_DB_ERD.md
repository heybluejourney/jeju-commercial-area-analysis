# 팀 전체 DB 설계서 (ERD)

- 작성일: 2026-12-17 (같은 날 수정: DB 주석 3곳을 새 마이그레이션 `202612171637__common__update_stale_comments.sql`로 고침)
- 대상: 팀 공용 PostgreSQL의 `public` 스키마 전체(sub1~sub5 주제 테이블 12개, 공통 2개(코드표 `common_region`, AI 인사이트 저장 `common_insight`), 관리용 2개, 모두 16개. 관리용 `alembic_version`은 2026-12-22 Alembic 전환으로, `common_insight`는 2026-12-23 추가)
- 기준: 2026-12-17 공용 DB를 직접 조회해 테이블·컬럼·기본 키·외래 키·행 수·기간을 읽었습니다. 마이그레이션은 10개 모두 적용된 상태였고, 2026-12-23 11번째 리비전 `202612231534`(`common_insight` 생성)가 추가되었습니다(head).
- 주제별 자세한 설계(가공 규칙, 품질 결정, API별 쿼리)는 각 주제의 ERD 문서를 봅니다: `sub1_DB_ERD.md` ~ `sub5_DB_ERD.md`
- 그림 원본: `docs/images/전체_DB_ERD.svg`(확대해도 선명), `docs/images/전체_DB_ERD.png`

---

## 1. 한눈에 보기

![팀 전체 DB ERD](../images/전체_DB_ERD.png)

**그림 읽는 법**

| 표시 | 뜻 |
| --- | --- |
| 색이 있는 큰 틀 | 주제 묶음. 색은 화면의 주제 대표색과 같습니다(sub1 청록, sub2 주황, sub3 초록, sub4 황토, sub5 보라, 공통 남색) |
| 실선 + 까마귀 발 | DB에 걸린 외래 키 제약. 까마귀 발이 있는 쪽이 여러 행, 세로 막대 쪽이 한 행입니다 |
| 점선 화살표 | DB 제약은 없고, 백엔드 코드가 다른 주제 테이블을 읽어 결합합니다. 화살표가 가리키는 쪽이 읽히는 테이블입니다 |
| `PK` / `FK` | 기본 키 / 외래 키 컬럼 |
| 상자 머리의 숫자 | 행 수와 자료 기간(2026-12-17 기준) |

**한 줄 요약**

- 중심은 공통 읍면동 코드표 `common_region`(43곳)입니다. 읍면동이 있는 테이블 4개(sub1 2개, sub2 1개, sub3 1개)가 모두 이 표를 외래 키로 참조합니다.
- 다른 주제의 테이블을 읽는 주제는 둘입니다. **sub2**는 sub1(카드·방문객)과 sub3(음식점 수)을, **sub5**는 sub1 카드 소비를 읽기만 합니다. 읽는 쪽은 그 테이블을 적재하거나 바꾸지 않습니다.
- sub4는 다른 주제와 연결이 없는 독립 묶음입니다. 카드 이용금액과 공휴일 수는 `year_month`로 코드에서 결합합니다.

---

## 2. 테이블 목록

| 주제 | 테이블 | 담는 내용 | 기본 키 (한 행의 단위) | 행 수 | 기간 |
| --- | --- | --- | --- | ---: | --- |
| 공통 | `common_region` | 읍면동 코드표. 행정동 10자리 ↔ 8자리 ↔ 제주관광빅데이터플랫폼 7·8자리, 시군구·읍면동 구분·권역 | 읍면동 | 43 | - |
| 공통 | `common_insight` | AI 인사이트 저장(sub1~sub4, 2026-12-23 추가, 그림 맨 아래 「공통 · AI 인사이트 저장」). 프롬프트 해시·결과(jsonb)·만든 방법(`batch`/`on_demand`)·만든 시각. 다른 테이블과 외래 키 없음 (`00_공통설계서.md` 3.6) | 주제 × 조건 키 | 배치 후 81 이상 | - |
| sub1 | `sub1_card_consumption_monthly` | BC카드 개인 소비(원). 이용건수, 품질 표시(`outlier`) | 월 × 방문객 유형(3) × 읍면동 × 업종(5) | 48,598 | 2020-01~2026-09 (81개월) |
| sub1 | `sub1_visitors_monthly` | 읍면동 방문객 추정치(SKT, 연인원). 내국인·외국인·합계 | 월 × 읍면동 | 3,483 | 2020-01~2026-09 (81개월) |
| sub2 | `sub2_nav_arrival_monthly` | 내비게이션 도착 수(표본, 실제 방문자 수 아님) | 월 × 읍면동 × 도민/관광객 | 860 | 2026-01~2026-10 |
| sub2 | `sub2_dining_spend_monthly` | 도민·개인 외식 소비(원), 제주 전체 | 월 × 음식점 세부업종(19) | 190 | 2026-01~2026-10 |
| sub2 | `sub2_dining_price_monthly` | 외식물가 평균 가격(원) | 월 × 시도(16) × 메뉴(9) | 1,440 | 2026-01~2026-10 |
| sub3 | `sub3_snapshot` | 상가정보 수집 기준월과 검증용 건수(원본 59,100 = 점포 58,688 + 중복 412) | 기준월 | 1 | 2026-09 한 시점 |
| sub3 | `sub3_industry` | 업종 코드표(소·중·대분류), 화면 업종 묶음, 분석 구분 | 업종 소분류 | 247 | 코드표 |
| sub3 | `sub3_store_count` | 점포 수(중복 제외) | 기준월 × 읍면동 × 업종 소분류 | 6,101 | 2026-09 한 시점 |
| sub4 | `sub4_card_time_monthly` | 시간대별 카드 이용금액(**백만 원**), 제주 전체 | 월 × 시간대(5) × 이용자 유형(7) × 연령대(8) | 11,306 | 2017-01~2026-09 (117개월) |
| sub4 | `sub4_holiday_monthly` | 월별 공휴일 수, 평일 공휴일 수 | 월 | 120 | 2017-01~2026-12 |
| sub5 | `sub5_price_index_yearly` | 제주 물가지수 3종(소비자·생활·신선식품, 2020=100) | 연도 | 5 | 2020~2024 (연 단위) |
| sub5 | `sub5_consumer_survey_monthly` | 소비자동향조사 지표(세로형: 지표 × 통계종류마다 한 행) | 월 × 지표 × 지역 × 통계종류 | 2,160 | 2020-01~2026-09 (값 있는 달 45개월) |
| 관리용 | `alembic_version` | Alembic이 적용한 마지막 리비전 (2026-12-22부터) | 리비전 | 1 | - |
| 관리용 | `schema_migrations` | 예전 `database/migrate.py`의 적용 기록(버전·체크섬). 이력 보존용, 더 이상 쓰지 않음 | 버전 | 10 | - |

---

## 3. 테이블 사이 연결

### 3.1 외래 키 (DB 제약, 실선)

| 여러 행 쪽 (FK) | 한 행 쪽 (PK) | 연결 컬럼 | 뜻 |
| --- | --- | --- | --- |
| `sub1_card_consumption_monthly` | `common_region` | `adm_dong_code` | 카드 소비가 일어난 가맹점 소재 읍면동 |
| `sub1_visitors_monthly` | `common_region` | `adm_dong_code` | 방문객 추정 읍면동 |
| `sub2_nav_arrival_monthly` | `common_region` | `adm_dong_code` | 내비게이션 도착지 읍면동 |
| `sub3_store_count` | `common_region` | `adm_dong_code` | 점포가 있는 읍면동 |
| `sub3_store_count` | `sub3_snapshot` | `year_month` | 점포 수를 수집한 기준월 |
| `sub3_store_count` | `sub3_industry` | `scls_code` | 점포의 업종 소분류 |

### 3.2 코드에서 읽어 결합 (FK 없음, 점선)

| 읽는 주제 | 읽히는 테이블 | 결합 방법 | 쓰는 곳 |
| --- | --- | --- | --- |
| sub2 | `sub1_card_consumption_monthly`, `sub1_visitors_monthly` | `adm_dong_code` + `year_month`. 내비 「관광객」은 카드 「내국인 관광객」과 짝지음 | 유입(내비 도착) 대비 소비 비교 (`repositories/sub2.py`) |
| sub2 | `sub3_store_count`, `sub3_industry`, `sub3_snapshot` | `adm_dong_code`, 업종 대분류 「음식」(`lcls_code = 'I2'`) 합계, 최신 기준월 | 읍면동별 음식점 수 (`repositories/sub2.py`) |
| sub5 | `sub1_card_consumption_monthly` | `year_month` 앞 4자리(연도) ↔ `sub5_price_index_yearly.year`. `outlier` 행은 뺌 | 실질 소비 = 명목 카드 소비 ÷ 소비자물가지수 (`repositories/sub5.py`) |
| sub4 (주제 안) | `sub4_holiday_monthly` | `year_month` | 월별 카드 이용금액과 공휴일 수 비교 |

- 읽는 쪽은 상대 주제의 테이블을 **읽기만** 합니다. 적재·수정은 그 테이블을 만든 주제만 합니다(`load.py`는 자기 주제 테이블만 비우고 다시 채움).
- sub2의 외식물가(메뉴)와 외식 소비(세부업종)는 DB에서 서로 연결하지 않습니다. 메뉴 가격과 업종 소비의 관계는 분석에서 뺐습니다(`services/sub2.py`).

### 3.3 읍면동 코드가 하나로 모이는 방식

원본마다 읍면동 코드 형식이 달라서, 가공 단계에서 모두 행정동 10자리(`adm_dong_code`)로 바꿔 저장합니다. 그래서 DB 안에서는 모든 주제가 같은 키로 만납니다.

| 원본 | 원본 코드 | `common_region`에서 찾는 컬럼 | 저장 |
| --- | --- | --- | --- |
| sub1 SKT 방문객 | 행정동 10자리 | `adm_dong_code` | 그대로 |
| sub1 BC카드 소비 | 플랫폼 7자리 | `ijto_code7` | 10자리로 바꿈 |
| sub2 내비게이션 도착 | 플랫폼 8자리 | `ijto_code8` | 10자리로 바꿈 |
| sub3 상가(상권)정보 | 행정동 8자리 | `adm_dong_code8` | 10자리로 바꿈 |

---

## 4. 주제별 상세

그림은 GitHub·VS Code 미리보기에서 바로 보입니다(Mermaid). 컬럼 설명은 DB에 저장된 컬럼 주석을 줄인 것입니다.

### 4.1 공통 + sub1 + sub5 (카드 소비와 물가)

```mermaid
erDiagram
    common_region ||--o{ sub1_card_consumption_monthly : "읍면동"
    common_region ||--o{ sub1_visitors_monthly : "읍면동"
    sub1_card_consumption_monthly }o..o{ sub5_price_index_yearly : "sub5가 연도로 결합(읽기만)"

    common_region {
        char10 adm_dong_code PK "행정동 10자리"
        char8 adm_dong_code8 "행정동 앞 8자리 (sub3)"
        char7 ijto_code7 "플랫폼 7자리 (sub1 카드)"
        char8 ijto_code8 "플랫폼 8자리 (sub2 내비)"
        char5 sigungu_code "시군구 코드"
        varchar sigungu_name "제주시, 서귀포시"
        varchar emd_name "읍면동명"
        varchar emd_type "읍, 면, 동"
        varchar area_name "권역 6개"
    }
    sub1_card_consumption_monthly {
        char6 year_month PK "YYYYMM"
        varchar visitor_type PK "도민, 내국인 관광객, 외국인 관광객"
        char10 adm_dong_code PK, FK "가맹점 읍면동"
        varchar industry_name PK "업종 5개"
        bigint use_count "이용건수"
        bigint amount "소비금액 (원)"
        int source_row_count "합친 원본 행 수"
        varchar quality_flag "outlier 표시"
    }
    sub1_visitors_monthly {
        char6 year_month PK
        char10 adm_dong_code PK, FK
        int domestic_visitors "내국인 (연인원)"
        int foreign_visitors "외국인 (연인원)"
        int total_visitors "합계"
    }
    sub5_price_index_yearly {
        char4 year PK "YYYY"
        numeric consumer_price "소비자물가지수"
        numeric living_price "생활물가지수"
        numeric fresh_food_price "신선식품지수"
        varchar base_note "2020년=100"
        date data_date "데이터 기준 일자"
    }
    sub5_consumer_survey_monthly {
        char6 year_month PK
        varchar category "지표 분류"
        varchar indicator PK "예: 소비자심리지수"
        varchar region PK "제주"
        varchar stat_type PK "원자료, 전기대비증감, 전기대비증감률"
        numeric value "값"
    }
```

### 4.2 sub2 (외식·유입)

```mermaid
erDiagram
    common_region ||--o{ sub2_nav_arrival_monthly : "도착 읍면동"

    sub2_nav_arrival_monthly {
        char6 year_month PK
        char10 adm_dong_code PK, FK "도착지 읍면동"
        varchar visitor_type PK "도민, 관광객"
        int arrival_count "도착 수 (표본)"
    }
    sub2_dining_spend_monthly {
        char6 year_month PK
        varchar industry_code PK "음식점 세부업종 19개"
        varchar industry_name "세부업종명"
        bigint spend_amount "소비금액 (원)"
    }
    sub2_dining_price_monthly {
        char6 year_month PK
        char7 region_code PK "시도 16개"
        varchar region_name "시도명"
        char2 menu_code PK "메뉴 9개 (BA~BI)"
        int price "평균 가격 (원)"
        varchar menu_name "메뉴명"
    }
    common_region {
        char10 adm_dong_code PK
    }
```

- sub2는 이 밖에 sub1 카드·방문객과 sub3 음식점 수를 코드에서 읽습니다(3.2).

### 4.3 sub3 (점포·경쟁 강도)

```mermaid
erDiagram
    sub3_snapshot ||--o{ sub3_store_count : "기준월"
    common_region ||--o{ sub3_store_count : "읍면동"
    sub3_industry ||--o{ sub3_store_count : "업종 소분류"

    sub3_snapshot {
        char6 year_month PK "기준월"
        timestamp collected_at "수집 시각"
        int total_count "원본 총 건수"
        int duplicate_count "중복으로 뺀 건수"
        varchar source_endpoint "storeListInDong"
    }
    sub3_industry {
        varchar scls_code PK "소분류 코드"
        varchar scls_name "소분류명"
        varchar mcls_code "중분류 코드"
        varchar mcls_name "중분류명"
        varchar lcls_code "대분류 코드"
        varchar lcls_name "대분류명 10개"
        varchar view_code "화면 업종 묶음"
        varchar view_name "묶음 이름"
        varchar segment "general, specialized"
    }
    sub3_store_count {
        char6 year_month PK, FK
        char10 adm_dong_code PK, FK
        varchar scls_code PK, FK
        int store_count "점포 수 (1 이상)"
    }
    common_region {
        char10 adm_dong_code PK
    }
```

### 4.4 sub4 (시간대·연령대 소비)

```mermaid
erDiagram
    sub4_card_time_monthly }o..|| sub4_holiday_monthly : "year_month로 결합 (FK 없음)"

    sub4_card_time_monthly {
        char6 year_month PK
        varchar time_type PK "오전, 점심, 오후, 저녁, 밤"
        varchar user_type PK "이용자 유형 7개"
        varchar age_range PK "연령대 8개"
        int amount_million "이용금액 (백만 원)"
    }
    sub4_holiday_monthly {
        char6 year_month PK
        smallint holiday_count "공휴일 수"
        smallint weekday_holiday_count "평일 공휴일 수"
    }
```

### 4.5 공통 · AI 인사이트 저장 (2026-12-23 추가)

다른 테이블과 외래 키가 없습니다. sub1~sub4 백엔드(`common/insight.py`의 `DbInsightStore`)와 하루 1회 배치(`backend/jobs/generate_insights.py`)가 읽고 씁니다. sub5는 AI를 쓰지 않는 고정 요약이라 행이 없습니다. 규칙은 `00_공통설계서.md` 3.6.

```mermaid
erDiagram
    common_insight {
        bigserial id PK "일련번호"
        varchar topic "sub1~sub4 (topic + condition_key UNIQUE)"
        text condition_key "기본값을 채운 조회 조건, 키 이름순 JSON"
        char64 prompt_hash "프롬프트 SHA-256, 같을 때만 다시 씀"
        jsonb result "수치 검증을 마친 summary, risks, actions, parsed"
        integer removed_count "수치 검증에서 뺀 문장·항목 수"
        varchar source "batch(하루 1회 배치) / on_demand(첫 요청)"
        timestamptz generated_at "AI로 만든 시각"
    }
```

- 한 행 = 주제 × 조건 키. `prompt_hash`가 지금 프롬프트와 같을 때만 저장값을 다시 쓰므로, 데이터를 다시 적재하거나 프롬프트를 고치면 저절로 새로 만듭니다.
- 수치 검증을 마치고 `parsed: true`인 결과만 저장합니다. `on_demand` 행은 만든 지 7일이 지나면 배치가 지웁니다. 주제별 `load.py`는 이 테이블을 비우지 않습니다.

---

## 5. 함께 쓸 때 주의할 점

| 항목 | 내용 |
| --- | --- |
| 금액 단위 | sub1·sub2는 **원**, sub4는 **백만 원**입니다. 주제를 섞어 비교할 때 단위를 먼저 맞춥니다 |
| 기간 | 주제마다 다릅니다. sub1 81개월(2020-01~2026-09), sub2 10개월(2026-01~10), sub3 한 시점(2026-09), sub4 117개월(2017-01~2026-09), sub5 물가는 연 단위 5년(2020~2024). 겹치는 기간만 결합합니다 |
| 시점 단위 | 대부분 월(`year_month CHAR(6)`, YYYYMM)인데 sub5 물가지수만 연도(`year CHAR(4)`)입니다 |
| 방문객 유형 이름 | sub1은 「도민·내국인 관광객·외국인 관광객」, sub2 내비는 「도민·관광객」, sub4는 「제주도민·내국인·법인·일본·중국·동남아·기타외국」으로 서로 다릅니다 |
| 업종 체계 | sub1 업종 5개(제공처 대분류), sub2 음식점 세부업종 19개(한국표준산업분류), sub3 소상공인 업종 분류(소분류 247개)로 서로 다릅니다. 연결표가 없는 곳은 대분류 수준에서만 맞춥니다 |
| 이상치 | sub1 `quality_flag = 'outlier'` 행은 sub1 합계에는 포함하고, sub5 실질 소비 계산에서는 뺍니다. 같은 조건이어도 금액이 조금 다를 수 있습니다 |
| DB 주석 정리 (2026-12-17) | 지금 결정과 달랐던 주석 3곳을 새 마이그레이션 `202612171637__common__update_stale_comments.sql`(주석만 바꿈, 구조·데이터 그대로)로 고쳤습니다. `common_region.ijto_code8`: 「sub2 확인 필요」 → 43개 일치 확인(2026-12-10). `sub2_dining_price_monthly.menu_code`: 없어진 `MENU_INDUSTRY` 언급 → 메뉴와 세부업종은 연결하지 않음. `sub4_card_time_monthly`: 「sub5 도 조회」 → sub4 전용(sub5는 2026-12-14 범위에서 제외) |
| 관리용 테이블 | `alembic_version`은 Alembic만 씁니다. `schema_migrations`는 이력으로만 남깁니다. 둘 다 손으로 고치지 않습니다 |

---

## 6. 다시 만들기

- 테이블은 Alembic 리비전 11개(`database/migrations/`의 SQL 10개를 감싼 리비전 + 2026-12-23 `common_insight` 리비전)를 `alembic upgrade head`로 적용하면 같은 구조로 다시 만들어집니다. 데이터는 각 주제의 `backend/collectors/subN/load.py`로 채우고, `common_insight`는 인사이트 배치(`python backend/jobs/generate_insights.py`)와 화면 첫 요청이 채웁니다.
- 스키마가 바뀌면(새 마이그레이션 추가) 이 문서의 2~4장과 그림을 함께 고칩니다. 그림 원본 SVG는 스크립트 없이 직접 고친 파일이라, 상자를 더할 때는 기존 상자 마크업을 복사해 좌표만 바꾸고 PNG는 Chrome 헤드리스로 1.5배 캡처합니다(2026-12-23 `common_insight` 추가 때 사용). 행 수·기간은 적재를 다시 하면 달라질 수 있습니다.
