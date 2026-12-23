# sub2 DB 설계서 (ERD)

- 작성일: 2026-12-10 (2026-12-15 분석 6 상권 분석의 sub3 결합 4.2 추가)
- 대상: sub2 도민 외식·유입 대비 소비 (내비게이션 도착, 제주 소비 음식점 세부, 행정안전부 외식물가)
- 상위 문서: `sub2.md`(주제 설계), `00_공통설계서.md` 5.3 DB 설계 원칙
- 상태: 마이그레이션 `202612101426__sub2__create_tables.sql` 공용 DB 적용·데이터 적재 완료(2026-12-10, 8장 검증 기준 모두 통과). 팀 합의는 아직입니다. `⚠️ 확인 필요`는 확정 전 항목입니다. `preprocess.py`·`load.py`는 이 설계에 맞춰 고쳤습니다(2026-12-10).
- 이 문서의 숫자는 `data/processed/sub2/`의 가공 결과(`preprocess.py` 출력)를 직접 집계한 값입니다.

---

## 1. 목적과 범위

`sub2.md` 4장의 분석 1~4를 DB 조회로 계산할 수 있게 sub2 가공 데이터를 담을 테이블을 설계합니다.

| 분석 | 필요한 데이터 | sub2 테이블 | 함께 조회하는 테이블 |
| --- | --- | --- | --- |
| 1. 유입 대비 소비 | 월 × 읍면동 관광객 도착 수 | `sub2_nav_arrival_monthly` | `sub1_card_consumption_monthly` (내국인 관광객) |
| 2. 차량 의존도 | 〃 | `sub2_nav_arrival_monthly` | `sub1_visitors_monthly` |
| 3. 도민 외식 비중·구성 | 월 × 세부업종 도민 외식 소비 | `sub2_dining_spend_monthly` | `sub1_card_consumption_monthly` (도민) |
| 4. 외식물가 대비 소비 | 월 × 시도 × 메뉴 가격 | `sub2_dining_price_monthly`, `sub2_dining_spend_monthly` (2026-12-15 메뉴 → 업종 연결을 쓰지 않기로 해(`sub2.md` L10) `MENU_INDUSTRY` 상수도 지움) | 없음 (sub2만) |
| 6. 상권 분석 (2026-12-15) | 읍면동 관광객·도민 도착 수(스냅샷 월) | `sub2_nav_arrival_monthly` | `sub3_snapshot`, `sub3_store_count`, `sub3_industry` (음식 대분류 I2), `sub1_card_consumption_monthly` (내국인 관광객 음식점업) |

- 분석 1~3·6의 결합 결과는 테이블이나 뷰로 저장하지 않고 조회할 때 계산합니다(`sub2.md` 2.2).
- 읍면동 코드표는 만들지 않고 팀 공통 코드표 `common_region`을 참조합니다.

## 2. 가공 데이터 특성 (설계 근거)

설계 전 가공 결과(내비 8자리 코드, 시도명·메뉴명이 들어 있던 가격 파일)를 집계한 값입니다.

| 데이터 | 행 수 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- | --- |
| 읍면동 (내비 원본) | 43 | 내비 8자리 코드 43개가 `common_region.ijto_code8`과 코드·이름 모두 일치. 제주시 26 / 서귀포시 17. 제외 대상은 추자면(`39010320`)·우도면(`39010330`) 2개 | 코드표는 `common_region`으로 대체하고, 제외 지역은 `backend/app/services/sub2.py`의 상수로 둠 |
| `nav_arrival_monthly.csv` | 860 | 2026-01~10 × 43 × 2(도민·관광객), 빠진 조합 없음. 키 중복 0. 도착 수 8 ~ 99,382, 합계 15,849,557 (관광객 8,234,628 / 도민 7,614,929) | `INTEGER`, 0행 없음 → `CHECK (arrival_count >= 0)` |
| `dining_industry.csv` | 19 | 한국표준산업분류 세부업종. 코드는 5자리, 제과점업만 4자리(`5615`) | 코드를 문자열로 저장 (`VARCHAR(5)`). 코드표는 따로 두지 않고 이름을 소비 테이블에 함께 둠 (2026-12-10 변경) |
| `dining_spend_monthly.csv` | 190 | 2026-01~10 × 19, 키 중복 0. 금액 28,016,926 ~ 25,701,687,969원, 합계 778,890,278,807원 | 금액이 21억을 넘으므로 `BIGINT` |
| `dining_price_monthly.csv` | 1,440 | 2026-01~10 × 시도 16 × 메뉴 9, 키 중복 0. 가격 2,778 ~ 21,406원, 모두 정수 | `INTEGER`. 시도 코드·이름을 가격 행에 함께 둠 (16개뿐이라 반복돼도 부담이 적음) |
| `dining_menu_industry.csv` | 9 | 메뉴 9개 ↔ 메뉴 코드(`BA`~`BI`) 1:1, 업종은 5개(56111·56112·56113·56121·56191). 한 업종에 메뉴 여러 개 | 연결은 테이블 없이 `backend/app/services/sub2.py`의 `MENU_INDUSTRY` 상수로 둠, 메뉴 이름은 가격 테이블에 함께 둠 (2026-12-10 변경). 2026-12-15 메뉴 → 업종 연결을 쓰지 않기로 해(`sub2.md` L10) `MENU_INDUSTRY` 상수도 지움 |

**시도 16개** (`region_code`, 행정안전부 지자체 코드 7자리): 서울 `6110000`, 부산 `6260000`, 대구 `6270000`, 인천 `6280000`, 광주 `6290000`, 대전 `6300000`, 울산 `6310000`, 경기 `6410000`, 강원 `6420000`, 충북 `6430000`, 충남 `6440000`, 전북 `6450000`, 전남 `6460000`, 경북 `6470000`, 경남 `6480000`, 제주 `6490000`

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 읍면동은 `common_region`을 참조하고, 컬럼은 sub1과 같은 `adm_dong_code`(10자리)를 쓴다 | 분석 1·2에서 sub1 테이블과 `adm_dong_code`로 바로 결합할 수 있음. 내비 8자리 코드는 `common_region.ijto_code8`로 찾음(43개 일치 확인) |
| 2 | sub2 전용 읍면동 코드표(`sub2_dong_code`)는 만들지 않고, 제외 지역(추자면·우도면)은 테이블 없이 `services/sub2.py`의 `EXCLUDED_DONGS` 상수로 둔다 (2026-12-10 변경: 처음 설계의 `sub2_dong_exclude` 테이블은 뺌) | 이름·시군구는 `common_region`과 중복. 제외는 sub2 지표(내비 도착을 분모로 쓰는 지표)에만 해당하는 분석 규칙이라 공통 코드표에 넣지 않음. 2행뿐이라 테이블로 둘 이유가 적음 |
| 3 | 방문객 유형은 원본 이름(`도민`, `관광객`)을 `CHECK`로 제한한다 | 2개뿐이라 코드표가 필요 없음. sub1과 결합할 때 `관광객` ↔ `내국인 관광객` 짝은 조회 쿼리에서 정함 |
| 4 | 시도·세부업종은 코드표를 따로 두지 않고 코드와 이름을 월별 테이블(`sub2_dining_price_monthly.region_name`, `sub2_dining_spend_monthly.industry_name`)에 함께 둔다 (2026-12-10 변경: 처음 설계의 `sub2_price_region`, `sub2_dining_industry`는 뺌) | 다른 주제(sub1 `industry_name`, sub4 `user_type` 등)처럼 이름을 월별 테이블에 바로 두는 팀 방식에 맞춤. 시도 16개·업종 19개뿐이라 반복돼도 부담이 적고, 조회할 때 JOIN이 필요 없음. 코드 하나에 이름 하나인지는 `preprocess.py`가 확인(외래키 대신) |
| 5 | 메뉴 이름은 가격 테이블(`sub2_dining_price_monthly.menu_name`)에 함께 두고, 메뉴 → 업종 연결은 테이블 없이 `backend/app/services/sub2.py`의 `MENU_INDUSTRY` 상수로 둔다 (2026-12-10 변경: 처음 만든 `sub2_dining_menu_industry`는 `202612101541__sub2__move_menu_industry_to_service.sql`로 삭제) | 연결표는 원본 데이터가 아니라 사람이 정한 분석 규칙이고, 분석 4에서만 씀(`EXCLUDED_DONGS`와 같은 성격). 2026-12-15 메뉴 → 업종 연결을 쓰지 않기로 해(`sub2.md` L10) `MENU_INDUSTRY` 상수도 지움(확인 필요 3번 해결). `preprocess.py`는 원본 메뉴 코드가 수집 대상 `collect_dining_price.ITEMS` 9개와 같은지만 확인 |
| 6 | 외식물가는 메뉴명이 아니라 메뉴 코드로 참조한다 | 메뉴명은 원본 표기가 바뀔 수 있음(예: "삼겹살 환산 후") |
| 7 | 분석 결과(도착 1건당 소비, 지수 등)는 저장하지 않는다 | 원본 테이블만 두고 조회할 때 계산. 느려지면 뷰로 바꿈 |
| 8 | 날짜는 sub1·sub5와 같은 `year_month CHAR(6)`(`YYYYMM`)을 쓴다 | 주제 간 결합 키를 맞춤 |

## 4. ERD

```mermaid
erDiagram
    common_region ||--o{ sub2_nav_arrival_monthly : "읍면동"

    common_region {
        char10 adm_dong_code PK "행정동 코드 (팀 공통)"
        char8 ijto_code8 UK "내비 도착 코드"
        char7 ijto_code7 UK "BC카드 코드"
        varchar emd_name "읍면동명"
        varchar sigungu_name "시군구명"
        varchar area_name "권역"
    }
    sub2_nav_arrival_monthly {
        char6 year_month PK "기준연월"
        char10 adm_dong_code PK, FK "행정동 코드"
        varchar visitor_type PK "도민 / 관광객"
        int arrival_count "도착 수"
    }
    sub2_dining_spend_monthly {
        char6 year_month PK "기준연월"
        varchar industry_code PK "세부업종 코드"
        varchar industry_name "세부업종명"
        bigint spend_amount "도민 외식 소비 (원)"
    }
    sub2_dining_price_monthly {
        char6 year_month PK "기준연월"
        char7 region_code PK "시도 코드"
        varchar region_name "시도명"
        char2 menu_code PK "메뉴 코드 BA~BI"
        varchar menu_name "메뉴명"
        int price "평균 가격 (원)"
    }
```

### 4.1 sub1 테이블과의 결합 (조회 단계)

sub1 테이블에 FK를 걸지 않습니다. 같은 `common_region.adm_dong_code`를 참조하므로 조회할 때 `adm_dong_code`와 `year_month`로 결합합니다.

```mermaid
erDiagram
    common_region ||--o{ sub2_nav_arrival_monthly : "adm_dong_code"
    common_region ||--o{ sub1_card_consumption_monthly : "adm_dong_code"
    common_region ||--o{ sub1_visitors_monthly : "adm_dong_code"

    sub2_nav_arrival_monthly {
        char6 year_month
        char10 adm_dong_code
        varchar visitor_type "관광객 ↔ 내국인 관광객"
    }
    sub1_card_consumption_monthly {
        char6 year_month
        char10 adm_dong_code
        varchar visitor_type "도민 / 내국인 관광객 / 외국인 관광객"
        varchar industry_name "업종 5개"
        bigint amount
        varchar quality_flag "outlier"
    }
    sub1_visitors_monthly {
        char6 year_month
        char10 adm_dong_code
        int domestic_visitors
    }
```

| 분석 | 결합 조건 | 기간 |
| --- | --- | --- |
| 1 | `nav.visitor_type = '관광객'` ↔ `card.visitor_type = '내국인 관광객'`, 같은 `year_month`·`adm_dong_code` | 2026-01 ~ 09 (sub1 적재 범위) |
| 2 | `nav.visitor_type = '관광객'` ↔ `visitors.domestic_visitors` | 2026-01 ~ 09 |
| 3 | `sub2_dining_spend_monthly` 월 합계 ↔ `card.visitor_type = '도민'` 월 합계 (읍면동 없음) | 2026-01 ~ 09 |

### 4.2 sub3 테이블과의 결합 (조회 단계, 2026-12-15)

sub3 테이블도 FK 없이 읽기만 합니다. sub3에 가공·테이블을 더하지 않고, 음식점 세부업종 19개 ↔ sub3 소분류 연결표도 만들지 않습니다.

```mermaid
erDiagram
    common_region ||--o{ sub3_store_count : "adm_dong_code"
    sub3_snapshot ||--o{ sub3_store_count : "year_month"
    sub3_industry ||--o{ sub3_store_count : "scls_code"

    sub3_store_count {
        char6 year_month "스냅샷 기준월 (지금 202609)"
        char10 adm_dong_code
        varchar scls_code
        int store_count
    }
    sub3_industry {
        varchar scls_code
        varchar mcls_code "업종 칩 묶음 (I201 한식 등)"
        varchar lcls_code "I2 = 음식"
    }
```

| 결합 | 조건 | 기간 |
| --- | --- | --- |
| 음식점 수 | `sub3_industry.lcls_code = 'I2'`인 점포 수를 읍면동별로 합산, `adm_dong_code`로 내비 도착과 연결 | `sub3_snapshot`의 가장 최근 `year_month` 한 달 |
| 관광객 음식점 소비 | 같은 월 `card.visitor_type = '내국인 관광객'`, `industry_name = '음식점업'` | 〃 (내비·sub1 카드에 그 월이 없으면 상권 분석은 `available: false`) |

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `sub2_`, 기준연월은 `year_month CHAR(6)`.

### 5.1 지표 제외 읍면동 (테이블 없음)

처음 설계에는 `sub2_dong_exclude` 테이블이 있었으나, 커밋 전에 빼고 제외 지역을 `backend/app/services/sub2.py`의 `EXCLUDED_DONGS` 상수에 두었습니다(2026-12-10, 설계 결정 2).

| 행정동 코드 | 읍면동 | 사유 |
| --- | --- | --- |
| `5011032000` | 추자면 | 섬 지역: 차량 도착이 거의 없어 지수 왜곡 |
| `5011033000` | 우도면 | 섬 지역: 차량 반입 제한으로 지수 왜곡 |

- 도착 행 자체는 `sub2_nav_arrival_monthly`에 남기고, 도착을 분모로 쓰는 지표(분석 1·2)에서만 이 코드로 뺍니다.

### 5.2 `sub2_nav_arrival_monthly` 내비 도착 (유입)

| 컬럼 | 타입 | NULL | 키 | 가공 컬럼 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | `year_month` | 기준연월 |
| `adm_dong_code` | CHAR(10) | N | PK, FK → `common_region` | `adm_dong_code` (원본 내비 8자리를 가공에서 변환) | 도착지 행정동 코드 |
| `visitor_type` | VARCHAR(3) | N | PK | `visitor_type` | `도민` / `관광객` |
| `arrival_count` | INTEGER | N | | `arrival_count` | 도착 수 (내비 표본, 실제 방문자 수 아님) |

- 860행, `arrival_count` 합계 15,849,557.
- 기본 키가 `(year_month, adm_dong_code, visitor_type)`라서 월 범위 + 읍면동 조회는 기본 키 인덱스를 씁니다. 860행뿐이라 다른 인덱스는 두지 않습니다.

### 5.3 음식점 세부업종 코드표 (테이블 없음)

처음 설계에는 `sub2_dining_industry` 코드표가 있었으나, 커밋 전에 빼고 업종 이름을 `sub2_dining_spend_monthly.industry_name`에 함께 둡니다(설계 결정 4).

- 세부업종 19개: 한식 4(일반·면·육류·해산물), 외국식 4(중식·일식·서양식·기타), 제과점, 간이 4(피자·햄버거, 치킨, 김밥, 포장판매), 주점 4(일반 유흥·무도 유흥·생맥주·기타), 비알코올 2(커피·기타)

### 5.4 `sub2_dining_spend_monthly` 도민 외식 소비

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월 |
| `industry_code` | VARCHAR(5) | N | PK | 한국표준산업분류 코드 (예: `56111`, 제과점업은 원본 그대로 4자리 `5615`) |
| `industry_name` | VARCHAR(40) | N | | 세부업종명 (예: 한식 일반 음식점업) |
| `spend_amount` | BIGINT | N | | 도민·개인 BC카드 소비 (원, 원본 행 합산) |

- 190행, `spend_amount` 합계 778,890,278,807원. 지역 구분이 없습니다(제주 전체).

### 5.5 외식물가 메뉴 ↔ 세부업종 연결 (테이블 없음, 2026-12-15부터 사용 안 함)

> 2026-12-15 메뉴 → 업종 연결과 업종 소비 지수를 쓰지 않기로 했습니다(`sub2.md` L10, CLAUDE.md 확인 필요 3번 해결). `MENU_INDUSTRY` 상수는 지웠고, 아래 표는 당시 제안안 기록으로만 남깁니다.

처음에는 `sub2_dining_menu_industry` 테이블로 만들었으나 `202612101541__sub2__move_menu_industry_to_service.sql`로 삭제했습니다(2026-12-10, 설계 결정 5). 연결은 `backend/app/services/sub2.py`의 `MENU_INDUSTRY` 상수(메뉴 코드 → (업종 코드, 연결 근거))에 두고, 메뉴 이름은 `sub2_dining_price_monthly.menu_name`에 함께 둡니다.

| 메뉴 | 코드 | 업종 | 비고 |
| --- | --- | --- | --- |
| 냉면 | BA | 56112 한식 면요리 | |
| 비빔밥 | BB | 56111 한식 일반 | |
| 김치찌개 백반 | BC | 56111 한식 일반 | |
| 삼겹살 환산 전 | BD | 56113 한식 육류요리 | 판매 단위 그대로(100~250g) |
| 삼겹살 환산 후 | BE | 56113 한식 육류요리 | 200g 환산. 메뉴끼리 비교할 때 사용 |
| 짜장면 | BF | 56121 중식 | |
| 삼계탕 | BG | 56113 한식 육류요리 | 판단이 갈리는 연결(당시 제안) |
| 칼국수 | BH | 56112 한식 면요리 | |
| 김밥 | BI | 56191 김밥·간이 | 판단이 갈리는 연결(당시 제안). 2017-01부터 1줄 기준 |

- 연결은 확정하지 않은 제안안이었고, 2026-12-15 쓰지 않기로 했습니다. 한 업종에 메뉴가 여러 개 연결되므로(56111·56112·56113) 업종 소비를 메뉴별로 합산하면 중복 집계됩니다.

### 5.6 외식물가 시도 코드표 (테이블 없음)

처음 설계에는 `sub2_price_region` 코드표가 있었으나, 커밋 전에 빼고 시도 이름을 `sub2_dining_price_monthly.region_name`에 함께 둡니다(설계 결정 4).

- 시도 16개. 제주와 "다른 시도 평균"은 `region_code = '6490000'` 여부로 나눕니다.

### 5.7 `sub2_dining_price_monthly` 외식물가

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월 |
| `region_code` | CHAR(7) | N | PK | 행정안전부 지자체 코드 7자리 (제주 `6490000`) |
| `region_name` | VARCHAR(20) | N | | 시도명. 원본의 `전남광주(광주)`·`전남광주(전남)`은 `광주`·`전남`으로 바꿔 씀 (`preprocess.py` `PRICE_REGION_RENAMES`) |
| `menu_code` | CHAR(2) | N | PK | 행정안전부 메뉴 코드 (`BA`~`BI`) |
| `menu_name` | VARCHAR(20) | N | | 메뉴명 (원본 그대로, 예: 삼겹살 환산 후) |
| `price` | INTEGER | N | | 평균 가격 (원) |

- 1,440행(10개월 × 16 × 9), 제주 90행.

## 6. DDL

> 아래 `create_tables` 적용 후 `202612101541__sub2__move_menu_industry_to_service.sql`로 `sub2_dining_menu_industry`를 지우고 `sub2_dining_price_monthly.menu_name`을 추가했습니다(기존 행은 연결표의 메뉴 이름으로 채움). 현재 sub2 테이블은 3개입니다.

`202612101426__sub2__create_tables.sql`로 공용 DB에 적용한 내용 그대로입니다 (처음 설계의 `sub2_dong_exclude`·`sub2_dining_industry`·`sub2_price_region`은 커밋 전에 정리해 이 파일 하나로 합침, 2026-12-10). `common_region`(`202612101123__common__create_region.sql`)이 먼저 적용되어 있어야 합니다.

```sql
-- [sub2] 도민 외식·유입 대비 소비: 내비 도착, 음식점 세부 소비, 행정안전부 외식물가
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
-- 읍면동은 common_region 을 참조한다 (202612101123__common__create_region.sql 이 먼저 적용됨).
-- 데이터는 backend/collectors/sub2/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).
-- 시도·세부업종은 코드표를 따로 두지 않고, 다른 주제처럼 코드와 이름을 월별 테이블에 함께 둔다.
--   코드 하나에 이름 하나인지는 preprocess.py 가 가공할 때 확인한다.
-- 지표에서 뺄 읍면동(추자면·우도면)은 테이블 없이 backend/app/services/sub2.py 의 EXCLUDED_DONGS 로 둔다.


CREATE TABLE sub2_nav_arrival_monthly (
    year_month     CHAR(6)     NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    adm_dong_code  CHAR(10)    NOT NULL REFERENCES common_region (adm_dong_code),
    visitor_type   VARCHAR(3)  NOT NULL CHECK (visitor_type IN ('도민', '관광객')),
    arrival_count  INTEGER     NOT NULL CHECK (arrival_count >= 0),
    PRIMARY KEY (year_month, adm_dong_code, visitor_type)
);

CREATE TABLE sub2_dining_spend_monthly (
    year_month     CHAR(6)      NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    industry_code  VARCHAR(5)   NOT NULL CHECK (industry_code ~ '^56[0-9]{2,3}$'),
    industry_name  VARCHAR(40)  NOT NULL,
    spend_amount   BIGINT       NOT NULL CHECK (spend_amount >= 0),
    PRIMARY KEY (year_month, industry_code)
);

CREATE TABLE sub2_dining_menu_industry (
    menu_code      CHAR(2)       PRIMARY KEY CHECK (menu_code ~ '^B[A-Z]$'),
    menu_name      VARCHAR(20)   NOT NULL UNIQUE,
    industry_code  VARCHAR(5)    NOT NULL CHECK (industry_code ~ '^56[0-9]{2,3}$'),
    mapping_note   VARCHAR(200)
);

CREATE TABLE sub2_dining_price_monthly (
    year_month   CHAR(6)      NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    region_code  CHAR(7)      NOT NULL CHECK (region_code ~ '^6[0-9]{6}$'),
    region_name  VARCHAR(20)  NOT NULL,
    menu_code    CHAR(2)      NOT NULL REFERENCES sub2_dining_menu_industry (menu_code),
    price        INTEGER      NOT NULL CHECK (price > 0),
    PRIMARY KEY (year_month, region_code, menu_code)
);


COMMENT ON TABLE sub2_nav_arrival_monthly IS '내비게이션 도착 수: 월 × 읍면동 × 도민/관광객. 제주관광빅데이터플랫폼, 내비 이용자 표본이라 실제 방문자 수가 아님. 2026-01 ~ 2026-10';
COMMENT ON COLUMN sub2_nav_arrival_monthly.adm_dong_code IS '도착지 행정동 코드 (common_region). 원본 내비 8자리 코드 = common_region.ijto_code8. 추자면·우도면은 행을 남기고, 도착을 분모로 쓰는 지표에서는 services/sub2.py 의 EXCLUDED_DONGS 로 뺀다';
COMMENT ON COLUMN sub2_nav_arrival_monthly.visitor_type IS '도민 / 관광객. sub1 BC카드와 결합할 때 관광객은 내국인 관광객과 짝지음';
COMMENT ON COLUMN sub2_nav_arrival_monthly.arrival_count IS '도착 수 (원본 관광객·도민 도착 수 컬럼, 도착건수 컬럼은 쓰지 않음)';

COMMENT ON TABLE sub2_dining_spend_monthly IS '도민·개인 BC카드 외식 소비: 월 × 세부업종, 지역 구분 없음(제주 전체). 2026-01 ~ 2026-10';
COMMENT ON COLUMN sub2_dining_spend_monthly.industry_code IS '음식점 세부업종 코드 (한국표준산업분류, 19개. 제과점업은 원본 그대로 4자리 5615)';
COMMENT ON COLUMN sub2_dining_spend_monthly.industry_name IS '음식점 세부업종명';
COMMENT ON COLUMN sub2_dining_spend_monthly.spend_amount IS '소비금액 (원, 원본 행 합산)';

COMMENT ON TABLE sub2_dining_menu_industry IS '행정안전부 외식물가 메뉴 9개 → 음식점 세부업종 연결표 (팀 확정 전 제안안)';
COMMENT ON COLUMN sub2_dining_menu_industry.industry_code IS '연결 세부업종 코드 (sub2_dining_spend_monthly.industry_code 와 같은 값, 외래키 없음)';
COMMENT ON COLUMN sub2_dining_menu_industry.mapping_note IS '연결 근거와 주의 (판단이 갈리는 메뉴만)';

COMMENT ON TABLE sub2_dining_price_monthly IS '외식물가 평균 가격: 월 × 시도 × 메뉴. 행정안전부 지방물가정보, 원출처 국가데이터처. 2026-01 ~ 2026-10';
COMMENT ON COLUMN sub2_dining_price_monthly.region_code IS '시도 코드 (행정안전부 지자체 코드 7자리, 16개)';
COMMENT ON COLUMN sub2_dining_price_monthly.region_name IS '시도명. 원본 전남광주(광주)·전남광주(전남)은 광주·전남으로 바꿔 씀';
COMMENT ON COLUMN sub2_dining_price_monthly.price IS '평균 가격 (원)';
```

## 7. 적재 흐름

```
data/raw/sub2/  ──preprocess.py──▶  data/processed/sub2/*.csv  ──load.py──▶  PostgreSQL
```

`load.py`는 CSV 헤더를 그대로 컬럼 목록으로 `COPY`하므로, CSV 컬럼이 테이블 컬럼과 같아야 합니다. 이 설계에 맞춰 아래와 같이 고쳤습니다(2026-12-10).

| 대상 | 이전 | 변경 후 |
| --- | --- | --- |
| `preprocess.py` 읍면동 | `dong_code.csv`(코드표 4컬럼), 내비 `dong_code`(8자리) | `backend/collectors/common/region.csv`에서 `ijto_code8 → adm_dong_code`로 바꿔 내비 CSV에 `adm_dong_code`를 씀(제외 지역 파일은 만들지 않음, 5.1). 코드표에 없거나 읍면동명이 다르면 가공 중단 |
| `preprocess.py` 외식물가 | `dining_price_monthly.csv`에 `region_name`, `menu_name` 포함 | 가격 CSV는 `year_month, region_code, region_name, menu_code, menu_name, price`(시도 코드표 파일 없음). 소비 CSV는 `year_month, industry_code, industry_name, spend_amount`(업종 코드표 파일 없음). 가격 CSV에 `menu_name`도 넣고, 메뉴 → 업종 연결 파일은 만들지 않음 |
| `load.py` `TABLES` | `sub2_dong_code` 포함 6개 | 아래 순서의 3개. 적재 전에 `common_region`과 sub2 테이블 3개가 모두 있는지 확인 |

**가공 출력 3개** (`data/processed/sub2/`): `nav_arrival_monthly.csv`(860), `dining_spend_monthly.csv`(190), `dining_price_monthly.csv`(1,440). 다시 실행해 내비·외식 소비 합계가 이전과 같은 것을 확인했습니다. 마이그레이션 적용 후 2026-12-10 공용 DB에 적재했습니다.

**적재 순서** (외래 키 순서): `sub2_nav_arrival_monthly` → `sub2_dining_spend_monthly` → `sub2_dining_price_monthly`. 비울 때는 반대 순서(또는 한 번의 `TRUNCATE ... ` 문)로 비웁니다. `common_region`은 sub2가 비우거나 채우지 않습니다.

**갱신**: 내비·음식점 세부는 새 달 파일을 받으면, 외식물가는 매월 15일 무렵 `collect_dining_price.py`로 받은 뒤 `preprocess.py` → `load.py`를 다시 실행해 전부 교체합니다.

## 8. 적재 검증 기준 (2026-01 ~ 10, 가공 결과로 확인한 값)

| 검증 | 기대값 |
| --- | --- |
| `sub2_nav_arrival_monthly` 행 수 | 860 (= 개월 수 × 43 × 2) |
| `arrival_count` 합계 | 15,849,557 (관광객 8,234,628 / 도민 7,614,929) |
| 월별 도착 합계 | 1월 1,637,708 / 2월 1,421,551 / 3월 1,492,786 / 4월 1,496,415 / 5월 1,608,710 / 6월 1,460,079 / 7월 1,673,024 / 8월 1,931,044 / 9월 1,418,951 / 10월 1,709,289 |
| 내비 읍면동 수 | 43 (모두 `common_region`에 있음) |
| `sub2_dining_spend_monthly` 행 수 / 합계 | 190 / 778,890,278,807원 |
| 메뉴 수 | 9 (`menu_code`·`menu_name` 1:1, 수집 대상 `collect_dining_price.ITEMS`와 일치) |
| `sub2_dining_price_monthly` 행 수 / 제주 행 수 | 1,440 / 90 |
| 결합 확인 (분석 3) | 월별 `sub2_dining_spend_monthly` 합계와 sub1 도민 음식점업 합계 차이가 월 수십 원 이내 |

- `EXCLUDED_DONGS`의 추자면·우도면 행정동 코드는 `backend/collectors/common/region.csv`에서 `ijto_code8` `39010320`·`39010330`으로 찾은 값입니다.

## 9. 조회 쿼리와 API 대응

| API (`sub2.md` 6.1) | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub2/options` | 기간 범위, 시·읍면동 목록, 메뉴 목록 | `common_region`, `sub2_nav_arrival_monthly`, `sub2_dining_price_monthly`(메뉴 코드·이름) |
| `GET /api/sub2/summary` | 분석 1~4 | sub2 테이블 + `sub1_card_consumption_monthly`, `sub1_visitors_monthly` |
| `GET /api/sub2/insight`, `POST /api/sub2/chat` | `summary`와 같은 집계값(`calc_summary`)을 프롬프트에 넣음 | 위와 동일 |

**분석 1. 관광객 도착 1건당 소비** (제외 지역 빼고, sub1 `outlier`는 순위에서 뺌)
```sql
WITH nav AS (
    SELECT adm_dong_code, SUM(arrival_count) AS arrivals
    FROM sub2_nav_arrival_monthly
    WHERE visitor_type = '관광객'
      AND year_month BETWEEN :ym_from AND :ym_to
    GROUP BY adm_dong_code
),
card AS (
    SELECT adm_dong_code,
           SUM(amount) AS amount,
           SUM(use_count) AS use_count,
           BOOL_OR(quality_flag = 'outlier') AS has_outlier
    FROM sub1_card_consumption_monthly
    WHERE visitor_type = '내국인 관광객'
      AND year_month BETWEEN :ym_from AND :ym_to
    GROUP BY adm_dong_code
)
SELECT r.emd_name, r.sigungu_name, nav.arrivals, card.amount,
       ROUND(card.amount::numeric / NULLIF(nav.arrivals, 0)) AS spend_per_arrival,
       card.use_count, card.has_outlier
FROM nav
JOIN common_region r ON r.adm_dong_code = nav.adm_dong_code
LEFT JOIN card ON card.adm_dong_code = nav.adm_dong_code
WHERE nav.adm_dong_code <> ALL(:excluded_codes)   -- services/sub2.py EXCLUDED_DONGS 의 키
  AND (:sigungu IS NULL OR r.sigungu_name = :sigungu)
ORDER BY spend_per_arrival DESC NULLS LAST;
```
- `ym_to`는 sub1 적재 범위(2026-09)를 넘지 않게 서비스 계층에서 자릅니다. 이용건수 30건 미만·`outlier` 셀은 서비스 계층에서 순위 대상에서 뺍니다(sub1 Q6·Q8).

**분석 2. 차량 의존도** (SKT 내국인 방문객 1,000명당 관광객 도착)
```sql
SELECT r.emd_name,
       ROUND(SUM(n.arrival_count) * 1000.0 / NULLIF(SUM(v.domestic_visitors), 0), 1) AS arrivals_per_1000
FROM sub2_nav_arrival_monthly n
JOIN sub1_visitors_monthly v
  ON v.year_month = n.year_month AND v.adm_dong_code = n.adm_dong_code
JOIN common_region r ON r.adm_dong_code = n.adm_dong_code
WHERE n.visitor_type = '관광객'
  AND n.year_month BETWEEN :ym_from AND :ym_to
  AND n.adm_dong_code <> ALL(:excluded_codes)
GROUP BY r.emd_name
ORDER BY arrivals_per_1000 DESC;
```

**분석 4. 메뉴 가격 지수와 연결 업종 소비 지수** (2026-01 = 100, 제주) — 2026-12-15부터 쓰지 않음(당시 설계 기록)
```sql
WITH price AS (
    SELECT year_month, price,
           FIRST_VALUE(price) OVER (ORDER BY year_month) AS base_price
    FROM sub2_dining_price_monthly
    WHERE region_code = '6490000' AND menu_code = :menu_code
),
spend AS (
    SELECT s.year_month, s.spend_amount,
           FIRST_VALUE(s.spend_amount) OVER (ORDER BY s.year_month) AS base_spend
    FROM sub2_dining_spend_monthly s
    WHERE s.industry_code = :industry_code   -- services/sub2.py MENU_INDUSTRY[:menu_code] 의 업종 코드
)
SELECT p.year_month,
       ROUND(p.price * 100.0 / p.base_price, 1)          AS price_index,
       ROUND(s.spend_amount * 100.0 / s.base_spend, 1)   AS spend_index
FROM price p
JOIN spend s ON s.year_month = p.year_month
ORDER BY p.year_month;
```
- 다른 시도 평균은 같은 메뉴에서 `region_code <> '6490000'`인 15개 시도의 단순 평균(`AVG(price)`)으로 구합니다.
- 분석 3(도민 외식 비중·구성)은 `sub2_dining_spend_monthly`를 월별로 합하고, `sub1_card_consumption_monthly`의 `visitor_type = '도민'` 월 합계로 나눕니다.

## 10. 다른 주제와의 연계

| 주제 | 연계 방법 | 비고 |
| --- | --- | --- |
| 공통 | `common_region`을 읍면동 코드표로 사용 | 내비 8자리 = `ijto_code8` 43개 일치 확인(2026-12-10). 마이그레이션 주석의 "⚠️ sub2 자료로 확인 필요"는 해결됨 |
| sub1 | `adm_dong_code` + `year_month`로 조회 결합 (FK 없음) | sub1 품질 규칙(Q6·Q7·Q8) 적용 |
| sub3 | 같은 `common_region`(`adm_dong_code8`)으로 연결 가능 | 지금 분석에서는 쓰지 않음. 점포 수 대비 유입 같은 확장 후보 |
| sub5 | 외식물가는 sub2만 적재 | sub5가 외식물가를 쓰려면 `sub2_dining_price_monthly`를 조회 (CLAUDE.md 확인 필요 3번의 사용 범위 조율) |

## 11. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | `common_region` 참조와 `sub2_dong_code` 대체를 팀이 받아들일지 | 3장 결정 1·2. `preprocess.py`·`load.py`는 이 설계로 먼저 바꿔 둠(7장) |
| 2 | ✅ 메뉴 ↔ 세부업종 연결표 확정 (삼계탕·김밥) | 2026-12-15 연결표를 쓰지 않기로 결정(CLAUDE.md 확인 필요 3번), `MENU_INDUSTRY` 상수 삭제 |
| 3 | 외식물가 적재 기간 | 지금은 2026-01부터. sub5가 긴 기간(2011-09~)을 원하면 `DINING_PRICE_START`를 앞당김 |
| 4 | 2026-10 도민 도착 급증 표시 방법 | 데이터는 그대로 적재. 표시는 화면·프롬프트에서 (`sub2.md` 3.1) |
| 5 | 결합 분석이 느릴 때 뷰로 바꿀지 | sub2 테이블은 모두 1,500행 이하라 우선 조회할 때 계산. sub1 소비 테이블 쪽 실행 시간을 적재 후 확인 |
