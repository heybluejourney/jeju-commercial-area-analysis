# sub4 DB 설계서 (ERD)

- 작성일: 2026-12-16
- 대상: sub4 시간대·연령대별 소비 패턴 (제주데이터허브 「시간대별 카드 이용금액 현황」, 한국천문연구원 특일 정보)
- 상위 문서: `00_공통설계서.md` 5.3 DB 설계 원칙. 주제 설계서 `sub4.md`는 아직 없습니다(2026-12-16 기준).
- 상태: **구현 완료**. 마이그레이션 `202612101056__sub4__create_tables.sql`을 공용 DB에 적용하고 적재했습니다(2026-12-10). `⚠️ 확인 필요`는 확정 전 항목입니다.

---

## 1. 목적과 범위

화면(`frontend/pages/sub4.html`)이 보여 주는 지표를 DB에서 바로 집계할 수 있게 테이블을 둡니다.

| 화면 요소 | 필요한 집계 |
| --- | --- |
| 시간대별 소비 비율, 최다 시간대 KPI | 시간대별 금액 합계 |
| 이용자 구분별 소비 비율, 연령대별 소비 비율, 이용자 구분별 연령대 구성 | 이용자 유형 × 연령대 금액 합계 |
| 이용자 구분별 시간대 소비 비율 | 이용자 유형 × 시간대 금액 합계 |
| 연령대별 시간대 소비 비율(히트맵) | 연령대 × 시간대 금액 합계 |
| 월별 소비 추이와 공휴일 수, 평일 공휴일 수별 소비 지수 | 월별 금액 합계 + 그 달 공휴일 수 |
| 고른 방문객 유형의 전체 대비 비중 KPI | 이용자 유형별 금액 합계 |

자료는 **제주 전체 값**입니다. 지역·업종·요일 구분은 원본에 없어 다루지 않습니다.

## 2. 원본 데이터 특성 (설계 근거)

`data/raw/sub4/`의 원본을 `backend/collectors/sub4/preprocess.py`로 가공한 결과에서 확인한 값입니다.

**카드 이용금액** (`시간대별카드이용금액현황.csv` → `card_time.csv`)

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 원본 컬럼 | `base_year_month`, `time_type`, `user_type`, `age_range`, `use_amount_by_million` | 팀 기준 이름 `year_month`, `amount_million`으로 바꿈 |
| 행 수 / 기간 | 11,306행 / 2017-01 ~ 2026-09 (117개월) | 작은 테이블이라 별도 인덱스·파티션을 두지 않음 |
| 금액 합계 | 18,904,041백만원 (법인 포함) | 적재 검증 기준 |
| 기본 키 후보 | (월, 시간대, 이용자 유형, 연령대) 조합에 중복 0건 | 네 컬럼을 복합 기본 키로 사용 |
| 시간대 | 오전, 점심, 오후, 저녁, 밤 5개. 각 구간이 몇 시부터 몇 시까지인지는 ⚠️ 확인 필요 | `CHECK`로 값 제한 |
| 이용자 유형 | 제주도민, 내국인, 법인, 일본, 중국, 동남아, 기타외국 7개 | 원본 그대로 저장하고 `CHECK`로 값 제한. 3개 구분으로 묶는 일은 서비스가 함 |
| 연령대 | 10대 ~ 60대, 70대 이상, 알수없음 8개 | 외국인 4개 유형과 법인은 모두 `알수없음` |
| 금액 0인 행 | 307행 | 지우지 않고 저장 (`amount_million >= 0`) |
| 행이 없는 조합 | 원본에 없는 조합은 행이 없음. 외국인 4개 유형은 **2023-05, 2023-06 행이 없음** | 0으로 채우지 않음. 이유는 ⚠️ 확인 필요 |

**공휴일** (`holidays_raw.csv` → `holidays_monthly.csv`)

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 원본 | `isHoliday = Y` 187건, 날짜 기준 185일 | 같은 날짜에 이름이 둘인 날(2017-10-03, 2025-05-05)을 1일로 셈 |
| 기간 | 2017-01 ~ 2026-12 (120개월) | 카드(117개월)보다 3개월 깁니다. 화면에는 카드가 있는 달만 나옴 |
| 공휴일 없는 달 | 원본에 행이 없음 | 가공에서 0으로 채워 월마다 한 행을 둠 |
| 평일 공휴일 | 전체 185일 중 월~금 142일 | `weekday_holiday_count`로 따로 저장 |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 원본과 같은 단위(월 × 시간대 × 이용자 유형 × 연령대)로 한 테이블에 저장한다 | 화면 지표가 모두 이 단위의 합으로 계산됨 |
| 2 | 이용자 유형은 **원본 7개를 그대로** 저장한다 | 팀 합의 전에 묶으면 되돌리기 어려움. 묶는 기준이 바뀌어도 다시 적재하지 않아도 됨 |
| 3 | 팀 공통 3개 구분(도민, 내국인 관광객, 외국인 관광객)과 법인 제외는 **서비스 계층**에서 처리한다 | `services/sub4.py`의 `USER_GROUP_MAP`, `EXCLUDED_USER_TYPES` 한 곳에서 관리 |
| 4 | 금액은 원본 단위인 백만원 정수로 저장한다 | 단위를 바꾸지 않아 원본과 바로 대조할 수 있음. 컬럼 이름에 단위(`_million`)를 적음 |
| 5 | 공휴일은 별도 테이블로 두고 `year_month`로 조인한다 | 카드와 출처·갱신 주기가 다름 |
| 6 | 두 테이블 사이에 외래 키를 두지 않는다 | 적용된 DDL에 외래 키가 없음. 조인은 내부 조인이므로 공휴일 행이 없는 달은 추이에서 빠짐(현재는 120개월이 모두 있어 해당 없음) |
| 7 | 공휴일 없는 달도 0으로 행을 만든다 | 결정 6의 내부 조인에서 달이 빠지지 않게 함 |
| 8 | 읍면동 코드표(`common_region`)를 참조하지 않는다 | 원본에 지역 구분이 없음 |

## 4. ERD

```mermaid
erDiagram
    sub4_holiday_monthly ||..o{ sub4_card_time_monthly : "year_month로 조인 (외래 키 없음)"

    sub4_card_time_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        varchar time_type PK "시간대 5개"
        varchar user_type PK "이용자 유형 7개 (원본 그대로)"
        varchar age_range PK "연령대 8개 (알수없음 포함)"
        int amount_million "카드 이용금액 (백만원)"
    }
    sub4_holiday_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        smallint holiday_count "공휴일 수"
        smallint weekday_holiday_count "평일(월~금) 공휴일 수"
    }
```

점선은 외래 키가 아니라 조회할 때의 조인 관계입니다.

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `sub4_`, 기준연월은 `year_month CHAR(6)`을 씁니다.

### 5.1 `sub4_card_time_monthly` 시간대별 카드 이용금액 (중심 테이블)

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월. `CHECK (year_month ~ '^[0-9]{6}$')` |
| `time_type` | VARCHAR(5) | N | PK | 시간대. `CHECK`: 오전, 점심, 오후, 저녁, 밤 |
| `user_type` | VARCHAR(10) | N | PK | 이용자 유형. `CHECK`: 제주도민, 내국인, 법인, 일본, 중국, 동남아, 기타외국 |
| `age_range` | VARCHAR(10) | N | PK | 연령대. 10대 ~ 60대, 70대 이상, 알수없음 (`CHECK` 없음) |
| `amount_million` | INTEGER | N | | 카드 이용금액(백만원). `CHECK (amount_million >= 0)` |

**이용자 유형별 행 수와 합계**

| `user_type` (DB) | 화면 구분 | 행 수 | 합계(백만원) |
| --- | --- | --- | --- |
| 제주도민 | 도민 | 4,101 | 7,567,979 |
| 내국인 | 내국인 관광객 | 4,330 | 5,616,532 |
| 중국 | 외국인 관광객 | 575 | 101,732 |
| 동남아 | 외국인 관광객 | 575 | 82,318 |
| 일본 | 외국인 관광객 | 565 | 18,903 |
| 기타외국 | 외국인 관광객 | 575 | 178,971 |
| 법인 | (제외) | 585 | 5,337,606 |

### 5.2 `sub4_holiday_monthly` 월별 공휴일 수

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월. `CHECK (year_month ~ '^[0-9]{6}$')` |
| `holiday_count` | SMALLINT | N | | 공휴일 수. 같은 날짜에 이름이 여러 개여도 1일. `CHECK (holiday_count >= 0)` |
| `weekday_holiday_count` | SMALLINT | N | | 월~금에 해당하는 공휴일 수. `CHECK (weekday_holiday_count >= 0)` |

테이블 제약으로 `CHECK (weekday_holiday_count <= holiday_count)`가 있습니다.

## 6. DDL (적용된 마이그레이션)

`database/migrations/202612101056__sub4__create_tables.sql`의 내용입니다(주석·`COMMENT` 생략). 지금은 같은 번호의 Alembic 리비전(`database/alembic/versions/202612101056_sub4_create_tables.py`)이 이 SQL을 실행하며, 적용은 `alembic upgrade head`로 합니다. 적용된 파일은 수정하지 않고, 바꿀 때는 `python database/new_migration.py sub4 설명`으로 새 리비전을 추가합니다.

```sql
CREATE TABLE sub4_card_time_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    time_type       VARCHAR(5)  NOT NULL CHECK (time_type IN ('오전', '점심', '오후', '저녁', '밤')),
    user_type       VARCHAR(10) NOT NULL CHECK (user_type IN ('제주도민', '내국인', '법인', '일본', '중국', '동남아', '기타외국')),
    age_range       VARCHAR(10) NOT NULL,
    amount_million  INTEGER     NOT NULL CHECK (amount_million >= 0),
    PRIMARY KEY (year_month, time_type, user_type, age_range)
);

CREATE TABLE sub4_holiday_monthly (
    year_month             CHAR(6)  PRIMARY KEY CHECK (year_month ~ '^[0-9]{6}$'),
    holiday_count          SMALLINT NOT NULL CHECK (holiday_count >= 0),
    weekday_holiday_count  SMALLINT NOT NULL CHECK (weekday_holiday_count >= 0),
    CHECK (weekday_holiday_count <= holiday_count)
);
```

ORM 모델은 `backend/app/models/sub4.py`의 `Sub4CardTimeMonthly`, `Sub4HolidayMonthly`입니다. 모델은 테이블 매핑용이며 테이블을 만들지 않습니다.

## 7. 적재 흐름

```
data/raw/sub4/시간대별카드이용금액현황.csv ─┐
                                            ├─preprocess.py─▶ data/processed/sub4/*.csv ─load.py─▶ PostgreSQL
data/raw/sub4/holidays_raw.csv ─────────────┘
   ▲ collect_holidays.py (특일 정보 API)
```

| 단계 | 처리 |
| --- | --- |
| 카드 CSV 내려받기 | 제주데이터허브에서 사람이 받아 `data/raw/sub4/`에 둠 |
| `collect_holidays.py` | 2017 ~ 2026년 특일 정보를 API로 받아 `holidays_raw.csv`로 저장. 함께 만드는 `data/raw/sub4/holidays_monthly.csv`는 적재에 쓰지 않음 |
| `preprocess.py` | 컬럼 이름 변경, 모르는 시간대·이용자 유형이 있으면 중단. 공휴일은 날짜 중복 제거, 평일 수 계산, 없는 달은 0. 출력 `card_time.csv`(11,306행), `holidays_monthly.csv`(120행) |
| `load.py` | 트랜잭션 하나에서 sub4 테이블 2개를 `TRUNCATE`하고 `COPY`로 다시 채움. 행 수와 합계가 CSV와 다르면 전체 취소 |

## 8. 적재 검증 기준 (2026-09 자료)

| 검증 | 기대값 | `load.py`가 확인 |
| --- | --- | --- |
| `sub4_card_time_monthly` 행 수 | 11,306 | O |
| `amount_million` 합계 | 18,904,041 | O |
| `sub4_holiday_monthly` 행 수 | 120 | O |
| `holiday_count` 합계 | 185 | O |
| `weekday_holiday_count` 합계 | 142 | X (가공 CSV에서 계산한 값) |
| 법인 제외 금액 합계 | 18,904,041 − 5,337,606 = 13,566,435 | X (`test_db_total_and_latest_month`가 확인) |
| 카드 최근 월 | `202609` | X (같은 테스트가 확인) |

`load.py`는 고정된 숫자가 아니라 **가공 CSV와 DB**를 비교합니다. 자료를 갱신하면 위 기대값과 테스트의 고정 값(`EXPECTED_TOTAL`, `EXPECTED_LATEST`)도 함께 바꿔야 합니다.

## 9. 조회 쿼리와 API 대응

| API | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub4/summary` | 아래 5개. 방문객 유형을 하나 고르면 6개 | 두 테이블 |
| `GET /api/sub4/insight`, `POST /api/sub4/chat` | `summary`와 같은 집계를 다시 실행해 줄인 값을 프롬프트에 넣음 | 두 테이블 |

| repository 함수 | 묶는 기준 | 쓰는 응답 |
| --- | --- | --- |
| `sum_by_time` | 시간대 | `hourly`, 최다 시간대 KPI |
| `sum_by_user_age` | 이용자 유형, 연령대 | `userAge`, 최다 연령대·도민 비중 KPI |
| `monthly_trend_with_holiday` | 월 (공휴일 조인) | `trend`, 공휴일 지수 KPI |
| `sum_by_user_time` | 이용자 유형, 시간대 | `userTime` |
| `sum_by_age_time` | 연령대, 시간대 | `ageTime` |
| `sum_by_user_type` (유형을 골랐을 때만) | 이용자 유형 | `kpi.visitorShare` |

`latest_year_month` 함수도 있지만 현재 API에서는 쓰지 않습니다.

모든 쿼리에 같은 조건(`_filter`)이 붙습니다. 실제로는 ORM으로 만들며, SQL로 쓰면 아래와 같습니다.

**시간대별 합계** (예: 2025년, 외국인 관광객)
```sql
SELECT time_type, SUM(amount_million) AS amount_million
FROM sub4_card_time_monthly
WHERE year_month IN ('202501', '202502', /* ... */ '202512')     -- 연도를 비우면 이 조건 없음
  AND user_type NOT IN ('법인')                                  -- 항상
  AND user_type IN ('일본', '중국', '동남아', '기타외국')        -- 방문객 유형이 '전체'면 이 조건 없음
GROUP BY time_type;
```

**월별 추이와 공휴일**
```sql
SELECT c.year_month, SUM(c.amount_million) AS amount_million,
       h.holiday_count, h.weekday_holiday_count
FROM sub4_card_time_monthly c
JOIN sub4_holiday_monthly h ON h.year_month = c.year_month
WHERE c.user_type NOT IN ('법인')
GROUP BY c.year_month, h.holiday_count, h.weekday_holiday_count
ORDER BY c.year_month;
```

비율, 정렬, KPI, 공휴일 지수는 SQL이 아니라 `services/sub4.py`의 `calc_summary`가 계산합니다.

## 10. 다른 주제와의 연계

| 주제 | 연계 | 비고 |
| --- | --- | --- |
| sub5 물가지수 | 현재 조회하지 않음 | sub5가 sub1 BC카드를 쓰기로 하고 sub4 결합을 범위에서 제외함(2026-12-14). 마이그레이션 주석의 "sub5 도 조회한다"는 그 전에 쓴 설명이며, 적용된 파일이라 고치지 않음 |
| sub1 BC카드 | 직접 조인하지 않음 | 이용자 구분 이름 3개는 같지만 원천 자료가 다르므로 금액을 서로 비교하지 않음 |
| 공통 코드표 | 참조하지 않음 | 지역 구분이 없음 |

## 11. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | ✅ 이용자 구분 3개로 묶고 법인 제외 | 2026-12-14 커밋 `d8e06a6`에서 반영. 저장은 원본 7개 그대로 |
| 2 | 시간대 5개 구간의 실제 시각 | 저장소에 정의가 없음. 제주데이터허브 설명 확인 필요 |
| 3 | 외국인 유형의 2023-05, 2023-06 행이 없는 이유 | 원본 누락인지 확인 필요. 외국인 관광객을 고르면 2023년은 10개월로 계산됨 |
| 4 | 카드 자료의 범위(특정 카드사인지 여부) | 저장소에 기록이 없음. 확인 전에는 "제주에서 결제된 카드 이용금액"으로만 적음 |
| 5 | **앞으로 할 일**: 2027년 공휴일 범위 늘리기 | `collect_holidays.py`는 2026년까지, `preprocess.py`는 2026-12까지로 고정. 2027년 카드 자료를 넣기 전에 범위를 늘려야 내부 조인에서 빠지지 않음 |
