# sub5 DB 설계서 (ERD): sub1 결합 + sub4 결합

- 아래 **Part 1**은 sub1 BC카드와 결합, **Part 2**는 sub4 시간대별 카드와 결합한 설계입니다(**이번 범위에서 제외, 향후 확장 참고용**). 두 문서를 그대로 이어 붙인 한 페이지입니다.
- 바로가기: [Part 1 sub1 결합](#part-1-sub5--sub1-결합-db-설계서-erd) · [Part 2 sub4 결합](#part-2-sub5--sub4-결합-db-설계서-erd)

---

## Part 1. sub5 × sub1 결합 DB 설계서 (ERD)

- 작성일: 2026-12-10
- 대상: sub5 자료(물가지수, 소비자동향조사)를 **sub1 BC카드 소비**(지역별·방문객 유형별)와 결합해 만드는 인사이트
- 상위 문서: `sub5.md`, `sub1.md`, `00_공통설계서.md` 5.3 DB 설계 원칙, `sub3_DB_ERD.md`(같은 형식)
- 상태(2026-12-10): 사용하는 테이블 4개(sub5 2개, sub1 1개, common 1개)는 **공유 DB `3TEAM_JEJU_Commerical`에 적용·적재가 끝났습니다**(`sub5_price_index_yearly` 5행, `sub5_consumer_survey_monthly` 2,160행, `sub1_card_consumption_monthly` 48,598행, `common_region` 43행). 결합은 이후 백엔드(`backend/app/repositories/sub5.py`, `services/sub5.py`)로 구현했고(2026-12-11), 이 문서의 SQL은 **설계 초안**입니다. 구현은 연·그룹별 합계만 SQLAlchemy로 조회한 뒤 증감률·실질 계산을 파이썬(`build_year_rows`)에서 하며, 결과는 ORM 테스트와 API 점검(2021~2024 실질 +5.7 / +5.4 / -5.6 / -1.5)으로 확인했습니다. `⚠️ 확인 필요`는 확정 전 항목입니다.
- **결정**: sub5의 도민·관광객·업종·읍면동 비교와 소비자심리 비교는 **sub1(BC카드)과의 결합을 주력**으로 하고, sub4 결합(Part 2)은 2026-12-14에 이번 범위에서 제외하고 향후 확장 참고용으로만 남깁니다. 도민 소비 기준 원본은 sub1 BC카드입니다. 두 시리즈는 섞지 않습니다.

---

## 1. 목적과 범위

sub1은 "누가(도민·내국인 관광객·외국인 관광객), 어디서(읍면동), 어떤 업종에" 썼는지를 보여 줍니다. 여기에 sub5의 물가·소비자심리를 붙여 **금액 증가가 물가 때문인지**, **심리와 함께 움직이는지**를 봅니다.

| # | 인사이트 | 사용 테이블 | 가능 기간 |
| --- | --- | --- | --- |
| C1 | 방문객 유형(도민·내국인 관광객·외국인 관광객)별 명목 → 실질 증감 | `sub5_price_index_yearly` × `sub1_card_consumption_monthly` | 2021~2024 |
| C2 | 업종(5개)별 실질 증감 | 위와 동일 | 2021~2024 |
| C3 | 읍면동별 실질 증감 (제주 전체 물가를 똑같이 적용한 근사치) | 위 + `common_region` | 2021~2024 |
| D | 소비자심리와 **도민** 소비(전년 동월 대비)의 관계 | `sub5_consumer_survey_monthly` × `sub1_card_consumption_monthly` | 값이 있는 달 중 전년 동월이 있는 달 |

- **D는 도민만 씁니다.** 소비자동향조사는 제주 거주자 설문이라 관광객 소비와는 맞지 않습니다.
- 읍면동·업종별 물가는 없습니다. C2·C3의 차이는 물가 차이가 아니라 **명목 금액 차이**에서 나옵니다. 화면에 근사치라고 표시합니다.
- `sub1_visitors_monthly`(방문객 수)는 쓰지 않습니다. 연인원 추정치라 "1인당 소비"에 맞지 않고 물가와 직접 연결되지 않습니다.
- 결합은 **조회 시 JOIN**입니다. 결합 결과를 저장하는 테이블은 만들지 않습니다.

## 2. 원본 데이터 특성 (설계 근거)

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 물가지수 | 2020~2024 연 단위 5행, 소비자물가·생활물가·신선식품(2020년=100), 제주 전체 | `year CHAR(4)`. 월 단위 카드와 `LEFT(year_month, 4)`로 연결 |
| 소비자동향조사 | 제주, 값이 있는 달 45개월, 월 48행(지표 16 × 통계종류 3), 2,160행, 결측 달은 행 없음 | 세로형. 조인 때 `indicator`·`stat_type`·`region` 고정 필수 |
| sub1 BC카드 | 2020-01~2026-09, 월 × 관광객구분(3) × 읍면동(43) × 업종(5), 금액 단위 **원** | 2020-01이 시작이라 **2020년 전년 대비 불가**. 2026은 9월까지라 부분 연도 |
| 물가 범위 | 2024까지 | 2025~2026은 명목만 표시 |
| 품질 표시 | `quality_flag = 'outlier'` 행 16건(금액 비중 0.07%, 외국인 관광객 숙박업이 대부분) | sub1 규칙은 합계에 포함이지만, sub5 **실질 증감 계산은 제외**한다(7.1~7.3, 확인 필요 2번). 작은 단위에서 증감률이 크게 달라지기 때문 |
| 이용건수 | 30건 미만은 순위 제외, 10건 미만은 건당 금액·증감률 미표시 | 읍면동·업종 단위 증감률도 같은 기준 적용 (적용 완료, 2026-12-16, 아래 확인 필요 3번) |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 테이블 사이에 **외래 키를 걸지 않고** 논리 조인한다 | 물가는 연, 카드·소비자동향은 월 단위이고 주제별로 따로 재적재(TRUNCATE)하므로 FK가 재적재를 막음 |
| 2 | 연 ↔ 월은 `LEFT(year_month, 4) = year` | 두 컬럼 모두 문자열이라 형 변환 불필요 |
| 3 | 물가가 없는 연도는 LEFT JOIN으로 명목 행 유지 | 2025~2026 명목은 보여 주고 실질만 비움 |
| 4 | 12개월이 모두 있는 연도만 연 증감률 계산 | 2026은 9월까지라 합계가 작아 증감률이 왜곡됨 |
| 5 | 소비자동향은 세로형 그대로, 월별 비교는 INNER JOIN | 결측 달을 0·보간으로 채우지 않음. 짝이 있는 달만 사용 |
| 6 | 읍면동 코드는 `common_region`(팀 공통)을 쓴다 | sub1이 이미 참조 중 |
| 7 | 방문객 유형 3개를 합친 값과 유형별 값을 둘 다 계산 가능하게 둔다 | 합계는 BC카드 전체, 유형별은 C1 비교용 |

## 4. ERD

실선은 외래 키가 있는 관계, 점선은 **외래 키 없이 조회 시 조인**하는 논리 관계입니다.

```mermaid
erDiagram
    common_region ||--o{ sub1_card_consumption_monthly : "읍면동(FK)"
    sub5_price_index_yearly ||..o{ sub1_card_consumption_monthly : "연도 = LEFT(year_month,4)"
    sub5_consumer_survey_monthly }o..o{ sub1_card_consumption_monthly : "year_month (짝이 있는 달만, 도민)"

    sub5_price_index_yearly {
        char4 year PK "연도 YYYY"
        numeric consumer_price "소비자물가지수 (2020=100)"
        numeric living_price "생활물가지수"
        numeric fresh_food_price "신선식품지수"
        varchar base_note "기준 표기"
        date data_date "데이터 기준 일자"
    }
    sub5_consumer_survey_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        varchar indicator PK "지표명"
        varchar region PK "지역 (제주)"
        varchar stat_type PK "원자료/전기대비증감/전기대비증감률"
        varchar category "지표 분류"
        numeric value "값"
    }
    sub1_card_consumption_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        varchar visitor_type PK "도민/내국인 관광객/외국인 관광객"
        char10 adm_dong_code PK, FK "행정동 코드"
        varchar industry_name PK "업종 5개"
        bigint use_count "이용건수"
        bigint amount "소비금액 원"
        int source_row_count "합친 원본 행 수"
        varchar quality_flag "outlier 표시"
    }
    common_region {
        char10 adm_dong_code PK "행정동 코드 10자리"
        varchar sigungu_name "시군구"
        varchar emd_name "읍면동명"
        varchar emd_type "읍/면/동"
        varchar area_name "권역"
    }
```

`common_region`은 이 결합에 필요한 컬럼만 그렸습니다(전체 컬럼은 마이그레이션 참고).

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `subN_`, 기준연월은 `year_month CHAR(6)`.

### 5.1 `sub5_price_index_yearly` 물가지수 (연) — sub5 소유

마이그레이션: `202612091117__sub5__create_tables.sql`

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year` | CHAR(4) | N | PK | 연도 (`CHECK year ~ '^[0-9]{4}$'`) |
| `consumer_price` | NUMERIC(12,5) | N | | 소비자물가지수. 실질 계산의 기본 지수 |
| `living_price` | NUMERIC(12,5) | N | | 생활물가지수. 결과 비교용 |
| `fresh_food_price` | NUMERIC(12,5) | N | | 신선식품지수 |
| `base_note` | VARCHAR(20) | N | | 기준 표기 (`2020년=100%`) |
| `data_date` | DATE | N | | 데이터 기준 일자 |

### 5.2 `sub5_consumer_survey_monthly` 소비자동향조사 (월, 세로형) — sub5 소유

마이그레이션: `202612091117__sub5__create_tables.sql`

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월 |
| `category` | VARCHAR(40) | N | | 지표 분류 |
| `indicator` | VARCHAR(40) | N | PK | 지표명 (예: `소비자심리지수`, `소비지출전망CSI`) |
| `region` | VARCHAR(10) | N | PK | 지역 (`제주`) |
| `stat_type` | VARCHAR(20) | N | PK | `원자료` / `전기대비증감` / `전기대비증감률` |
| `value` | NUMERIC(10,2) | N | | 값 (CSI는 100 기준, 증감률은 %) |

- 2,160행. 값이 없는 달은 행이 없습니다.

### 5.3 `sub1_card_consumption_monthly` BC카드 소비 (월) — sub1 소유

마이그레이션: `202612101051__sub1__create_tables.sql`, FK 전환 `202612101125__sub1__use_common_region.sql`. 결합에 쓰는 컬럼만 적습니다(전체는 `sub1.md`).

| 컬럼 | 타입 | 설명 | 결합에서의 용도 |
| --- | --- | --- | --- |
| `year_month` | CHAR(6) | 기준연월 (2020-01~2026-09) | 연도 추출, 월 조인 |
| `visitor_type` | VARCHAR(10) | 도민 / 내국인 관광객 / 외국인 관광객 | C1 그룹, D의 도민 필터 |
| `adm_dong_code` | CHAR(10) | 행정동 코드 → `common_region` | C3 읍면동 |
| `industry_name` | VARCHAR(20) | 업종 5개(소매업, 음식점업, 숙박업, 기타서비스업, 예술스포츠여가업) | C2 그룹 |
| `use_count` | BIGINT | 이용건수 | 표본 부족 판정(30건·10건 기준) |
| `amount` | BIGINT | 소비금액(원) | 명목 금액. 물가지수로 나눔 |
| `quality_flag` | VARCHAR(10) | `outlier` 또는 NULL | sub1 규칙은 순위·최고/최저·급증 문구에서만 제외하지만, sub5는 **실질 증감 계산에서도 제외**(7.1~7.3, 확인 필요 2번) |

### 5.4 `common_region` 읍면동 코드표 — 팀 공통

마이그레이션: `202612101123__common__create_region.sql`. 43행. C3에서 읍면동 이름·시군구·권역을 붙일 때만 조인합니다.

## 6. 결합 규칙 (조인 키와 주의)

| 결합 | 조인 조건 | 주의 |
| --- | --- | --- |
| 물가 × sub1 | `p.year = LEFT(c.year_month, 4)` (카드를 연 합계로 먼저 묶음) | 12개월 있는 연도만, 물가 없는 연도는 LEFT JOIN |
| 소비자동향 × sub1 도민 | `s.year_month = c.year_month`, `indicator`·`stat_type='원자료'`·`region='제주'` 고정 | 수준값이 아니라 **전년 동월 대비 증감률**로 비교 |
| sub1 × common_region | `c.adm_dong_code = r.adm_dong_code` | FK가 있어 누락 없음 |

- 금액 단위는 **원**입니다. 비율(증감률)은 단위가 상쇄되므로 실질 증감률에는 영향이 없습니다.
- **sub4 카드와 섞지 않습니다.** sub1(연 약 5.56조)과 sub4(연 약 1.91조)는 서로 다른 시리즈입니다. sub4와의 결합은 이 문서의 Part 2(이번 범위 제외)에서 따로 다룹니다.
- 상관은 인과가 아닙니다. 소비자심리를 도민 소비 변화의 원인으로 단정하지 않습니다.

## 7. 조회 쿼리와 API 대응

| API(제안) | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub5/summary` 중 sub1 결합 항목 | 7.1, 7.2 | `sub5_price_index_yearly` + `sub1_card_consumption_monthly` (+ `common_region`) |
| `GET /api/sub5/survey` 중 도민 비교 | 7.3 | `sub5_consumer_survey_monthly` + `sub1_card_consumption_monthly` |
| `GET /api/sub5/insight`, `POST /api/sub5/chat` | 위 집계값(`calc_summary`)을 프롬프트에 넣음 | 위와 동일 |

아래 쿼리는 **설계 초안**입니다. 실제 구현은 같은 필터(이상치 제외, 12개월 있는 연도)로 연·그룹별 합계를 SQLAlchemy로 조회하고 증감 계산은 서비스에서 합니다. 초안 SQL을 그대로 실행한 것은 아닙니다.

### 7.1 방문객 유형별 · 업종별 실질 증감 (C1, C2)

`<grp>`는 `visitor_type` 또는 `industry_name`. 서비스 계층에서 허용 목록으로 검증한 뒤 컬럼명을 치환하고, 사용자 입력을 그대로 넣지 않습니다.

```sql
WITH card AS (
    SELECT LEFT(year_month, 4) AS year, <grp> AS grp, SUM(amount) AS amt
    FROM sub1_card_consumption_monthly
    WHERE quality_flag IS DISTINCT FROM 'outlier'     -- 이상치 제외 (확인 필요 2번)
    GROUP BY LEFT(year_month, 4), <grp>
    HAVING COUNT(DISTINCT year_month) = 12            -- 부분 연도(2026) 제외
),
y AS (
    SELECT c.year, c.grp, c.amt AS nominal,
           c.amt * 100.0 / p.consumer_price AS real_amt
    FROM card c
    JOIN sub5_price_index_yearly p ON p.year = c.year   -- 물가가 있는 연도만
)
SELECT year, grp,
       ROUND(nominal * 100.0 / LAG(nominal) OVER w - 100, 1) AS nominal_pct,
       ROUND(real_amt * 100.0 / LAG(real_amt) OVER w - 100, 1) AS real_pct
FROM y
WINDOW w AS (PARTITION BY grp ORDER BY year)
ORDER BY grp, year;
```
- 2020년은 전년(2019) 자료가 없어 증감률이 NULL입니다. 결과는 2021~2024입니다.
- 방문객 유형 합계(전체)는 `GROUP BY` 없이 `SUM(amount)`로 같은 식을 씁니다.
- `LAG`는 연속 연도를 전제로 하므로 중간 연도가 빠지면 틀립니다. 서비스 계층에서 연속성을 확인합니다.

### 7.2 읍면동별 실질 증감 (C3)

```sql
WITH card AS (
    SELECT LEFT(year_month, 4) AS year, adm_dong_code, SUM(amount) AS amt
    FROM sub1_card_consumption_monthly
    WHERE quality_flag IS DISTINCT FROM 'outlier'     -- 이상치 제외 (확인 필요 2번)
    GROUP BY LEFT(year_month, 4), adm_dong_code
    HAVING COUNT(DISTINCT year_month) = 12
),
y AS (
    SELECT c.year, c.adm_dong_code,
           c.amt * 100.0 / p.consumer_price AS real_amt
    FROM card c
    JOIN sub5_price_index_yearly p ON p.year = c.year
)
SELECT y.year, r.emd_name, r.sigungu_name,
       ROUND(y.real_amt * 100.0 / LAG(y.real_amt) OVER (PARTITION BY y.adm_dong_code ORDER BY y.year) - 100, 1) AS real_pct
FROM y
JOIN common_region r ON r.adm_dong_code = y.adm_dong_code
ORDER BY y.year, real_pct DESC;
```
- 같은 물가로 나누기 때문에 읍면동 간 순위는 **명목 증감 순위와 같습니다**(물가 효과가 모든 동네에 동일). 읍면동 비교에서 물가의 역할은 "전체 평균 증감이 물가를 넘었는가"를 보여 주는 정도입니다.

### 7.3 소비자심리 vs 도민 소비 전년 동월 대비 증감률 (D)

```sql
WITH m AS (
    SELECT year_month, SUM(amount) AS amt
    FROM sub1_card_consumption_monthly
    WHERE visitor_type = '도민'
      AND quality_flag IS DISTINCT FROM 'outlier'     -- 이상치 제외 (확인 필요 2번)
    GROUP BY year_month
),
yoy AS (
    SELECT a.year_month, ROUND(a.amt * 100.0 / b.amt - 100, 1) AS card_yoy_pct
    FROM m a
    JOIN m b ON b.year_month = to_char(to_date(a.year_month, 'YYYYMM') - INTERVAL '1 year', 'YYYYMM')
)
SELECT y.year_month, y.card_yoy_pct, s.value AS csi
FROM yoy y
JOIN sub5_consumer_survey_monthly s
  ON s.year_month = y.year_month
 AND s.indicator  = '소비자심리지수'
 AND s.stat_type  = '원자료'
 AND s.region     = '제주'
ORDER BY y.year_month;
```
- INNER JOIN이라 소비자동향이 없는 달과, 전년 동월이 없는 달(sub1은 2020년 전체)은 빠집니다. 차트에서 끊김(null)으로 보이려면 서비스 계층에서 월 목록을 만들어 빈 달을 null로 채웁니다.
- 상관계수는 짝이 있는 달만으로 서비스 계층에서 계산합니다. `sub5.md`의 옛 참고값(소비자심리지수 약 0.57, 소비지출전망 약 0.68)은 **sub4 카드 전체 기준**입니다. **sub1 도민 기준으로 구현해 계산한 값**은 소비자심리지수 -0.39(33개월, 코로나 제외 -0.33, 21개월), 소비지출전망 +0.10(제외 +0.19)입니다. 짝이 10개월 미만이면 계산하지 않습니다.

## 8. 적재 순서와 검증

sub5 테이블에는 외래 키가 없어 적재 순서 제약이 없습니다. 결합 쿼리를 쓰려면 아래가 적재되어 있어야 합니다.

| 순서 | 대상 | 담당 | 현재 상태 |
| --- | --- | --- | --- |
| 1 | `common_region` | 공통 | 마이그레이션에서 바로 입력(43행) |
| 2 | `sub1_card_consumption_monthly` | sub1 | `load.py` 완료, 공유 DB에 48,598행 적재 |
| 3 | `sub5_price_index_yearly`, `sub5_consumer_survey_monthly` | sub5 | `load.py` 완료, 공유 DB에 적재·검증(2026-12-10) |

| 검증 | 기대값 |
| --- | --- |
| `sub5_price_index_yearly` 행 수 | 5 (2020~2024) |
| `sub5_consumer_survey_monthly` 행 수 | 2,160 (45개월 × 48행) |
| 7.1 결과 연도 | 2021~2024 (2020은 NULL, 2025~는 물가 없어 제외) |
| 7.1 방문객 유형 합산 | 유형별 `nominal` 합이 `SUM(amount)` 연 합계와 같음 |
| 7.3 결과 월 | 소비자동향 45개월 중 전년 동월이 있는 달만, 빈 달 행 없음 |

## 9. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | ✅ 도민 소비 기준 원본: **sub1 BC카드로 결정** | sub4(제주데이터허브)와 시리즈가 달라 섞지 않음. sub4 결합은 이번 범위에서 제외 (`sub5.md` 확인 필요 6번) |
| 2 | ✅ `outlier` 행을 실질 증감 계산에서 **제외**(sub5 결정) | 전체 합계는 차이가 작지만(16행, 금액 0.07%, 2022 전체 실질 포함 +5.08 / 제외 +5.44) 작은 단위에서 크게 달라짐: 외국인 관광객 2022 포함 +55.0 / 제외 +97.1, 2021 +27.0 / +3.5, 남원읍 2021 +26.0 / +6.1, 2022 -12.3 / +7.5. sub1 규칙(합계 포함)과 다르므로 sub1 담당자와 확인해 sub1 자료를 그대로 쓰기로 했으며(2026-12-16), 화면에는 "이상치 제외" 문구를 표시. 7.1~7.3 쿼리에 제외 조건 적용 |
| 3 | 읍면동·업종 단위에서 이용건수 30건 미만(순위 제외), 10건 미만(증감률 미표시) 기준 적용 | ✅ **적용 완료**(2026-12-16). 30건 미만은 순위·AI 프롬프트에서 제외하고 "건수 적음" 표시, 10건 미만은 증감률 null (`sub5.md` 5.6절) |
| 4 | ✅ 인사이트 C·D를 sub5 화면에 넣을지 | sub5 화면과 `/api/sub5/summary`·`survey`에 구현 완료 |
| 5 | 월별 제주 소비자물가지수 확보 여부 | 있으면 `sub5_price_index_monthly` 추가로 월 단위 실질 소비 가능 (공통 확인 필요 15번) |
| 6 | ✅ 소비자동향 지표명 정확한 문자열 | DB에서 확인: `소비자심리지수`, `소비지출전망CSI`(서비스 상수로 사용) |
| 7 | ✅ 마이그레이션 적용과 `DATABASE_URL` | 공유 DB에 적용·적재 완료 |


---

## Part 2. sub5 × sub4 결합 DB 설계서 (ERD) — 이번 범위 제외, 향후 확장 참고용

> **이번 범위에서 제외했습니다(2026-12-14 결정).** 아래 내용은 구현하지 않고 향후 확장(`sub5.md` 3.4)을 위해 남겨 둔 설계입니다. 화면·API에는 쓰이지 않습니다.

- 작성일: 2026-12-10
- 대상: sub5 자료(물가지수, 소비자동향조사)를 **sub4 시간대별 카드 이용금액**(이용자 유형·연령대·시간대별)과 결합해 만드는 인사이트
- 상위 문서: `sub5.md`, `00_공통설계서.md` 5.3 DB 설계 원칙, `sub3_DB_ERD.md`(같은 형식)
- 상태: sub5 두 테이블은 공유 DB에 적용·적재가 끝났습니다(위 Part 1 상태 참고). sub4는 마이그레이션(`202612101056__sub4__create_tables.sql`)과 `backend/collectors/sub4/load.py`가 저장소에 있고 **공유 DB의 `sub4_card_time_monthly`에 11,306행이 적재돼 있습니다**(5.3은 이 테이블 구조 기준). 결합 쿼리는 이 문서의 SQL 그대로 실행하지는 않았고, 같은 계산을 가공 CSV로 따로 해서 `sub5.md` 표와 맞는 것만 확인했습니다(7.1). `⚠️ 확인 필요`는 확정 전 항목입니다.

---

## 1. 목적과 범위

sub4 카드 자료는 제주 전체를 이용자 유형·연령대·시간대로 나눕니다. 지역·업종 구분은 없지만 **2017.01부터 월별로 길게** 있어, 물가·소비자심리와 비교하기에 가장 안정적인 자료입니다. 이 문서는 sub5의 두 자료를 이 카드 테이블에 붙이는 방법을 정리합니다.

| # | 인사이트 | 사용 테이블 | 가능 기간 |
| --- | --- | --- | --- |
| A | 제주 카드 소비 증가가 물가 때문인지 실제 소비 증가인지 (명목 → 물가 효과 + 실질) | `sub5_price_index_yearly` × sub4 카드 | 2021~2024 (2019 물가 포함 시 2020도) |
| B | 이용자 유형·연령대·시간대별 실질 증감 (어느 그룹이 실제로 늘었나) | 위와 동일, 그룹 컬럼으로 묶음 | 2021~2024 |
| E | 소비자심리와 카드 소비(전년 동월 대비)의 관계 | `sub5_consumer_survey_monthly` × sub4 카드 | 소비자동향이 있는 45개월 |

- 2017년 이후 장기 추이와 소비자동향 월별 짝(45개월)이 더 많다는 점이 장점이지만, 화면·API는 Part 1(sub1 결합)만 구현했고 이 결합은 이번 범위에서 제외했습니다(`sub5.md` 3.4).
- 읍면동·업종은 sub4에 없어서 비교하지 않습니다. 지역·업종 단위는 위 Part 1(sub1 결합)에서 다룹니다.
- 결합은 **조회 시 JOIN**입니다. 결합 결과를 저장하는 테이블은 만들지 않습니다.

## 2. 원본 데이터 특성 (설계 근거)

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 물가지수 | 2020~2024 연 단위 5행, 소비자물가·생활물가·신선식품(2020년=100), 제주 전체 | `year CHAR(4)`. 월 단위 카드와 `LEFT(year_month, 4)`로 연결 |
| 소비자동향조사 | 제주, 값이 있는 달 45개월, 월 48행(지표 16 × 통계종류 3), 2,160행, 결측 달은 행 없음 | 세로형. 조인 때 `indicator`·`stat_type`·`region` 고정 필수 |
| sub4 카드 (원본) | `data/raw/sub4/시간대별카드이용금액현황.csv`, **2017.01~2026.09**, 제주 전체, 단위 **백만원** | 지역·업종 구분은 없음 |
| sub4 카드 (가공) | `data/processed/sub4/card_time.csv`(`backend/collectors/sub4/preprocess.py`가 생성). **11,306행**, 117개월, 열 5개 `year_month`·`time_type`·`user_type`·`age_range`·`amount_million`(원본의 `base_year_month`, `use_amount_by_million`을 이름만 바꿈) | 적재 대상은 이 CSV. 가공 때 시간대·이용자 유형에 모르는 값이 있으면 멈추도록 점검함 |
| sub4 카드 값 구성 | 시간대 5 · 이용자 유형 7 · 연령대 8, 키 중복 0건, 결측 0건, 음수 0건, **값이 0인 행 307건** | 이론상 월 280행이지만 실제 월 75~103행(75행인 달 2개, 나머지는 94~103행)이라 **모든 조합이 있지는 않음**. 없는 조합은 행이 없고 금액 0과 같게 취급(합계에 영향 없음) |
| sub4 공휴일 | `data/processed/sub4/holidays_monthly.csv`(`year_month`, `holiday_count`, `weekday_holiday_count`), 2017-01~2026-12 120행 | 이 문서의 인사이트에는 쓰지 않음(sub4 설계서 영역) |
| 물가 범위 | 2024까지 | 2025~2026은 명목만 표시. sub4는 2019 이전도 있어 2019 물가만 있으면 2020 증감 가능 |
| 카드 금액의 의미 | 제주에서 결제된 카드 금액(현금·계좌이체·도외 결제 제외), 관광객·법인 포함 | 소비자물가 하나로 나눈 **근사치**임을 화면에 표시 |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | sub5는 카드 테이블을 **따로 만들지 않고** sub4 테이블을 조회한다 | 같은 원본이라 중복 적재를 피함. sub5 카드 테이블(`sub5_card_amount_monthly`)은 마이그레이션 `202612091518`로 삭제함 |
| 2 | 테이블 사이에 **외래 키를 걸지 않고** 논리 조인한다 | 물가는 연, 카드·소비자동향은 월 단위이고 주제별로 따로 재적재하므로 FK가 재적재를 막음 |
| 3 | 연 ↔ 월은 `LEFT(year_month, 4) = year` | 문자열이라 형 변환 불필요. sub4 연월 컬럼도 `CHAR(6)`이어야 함 |
| 4 | 물가가 없는 연도는 LEFT JOIN으로 명목 행 유지 | 2025~2026 명목은 보여 주고 실질만 비움 |
| 5 | 12개월이 모두 있는 연도만 연 증감률 계산 | 2026은 9월까지라 합계가 작아 증감률이 왜곡됨 |
| 6 | 그룹별(B)은 **그룹 컬럼 하나씩** 따로 계산한다 | 이용자 × 연령 × 시간대를 한꺼번에 나누면 값이 0인 칸이 많고 해석이 어려움 |
| 7 | 소비자동향은 세로형 그대로, 월별 비교는 INNER JOIN | 결측 달을 0·보간으로 채우지 않음. 짝이 있는 달만 사용 |

## 4. ERD

실선은 외래 키가 있는 관계, 점선은 **외래 키 없이 조회 시 조인**하는 논리 관계입니다.

```mermaid
erDiagram
    sub5_price_index_yearly ||..o{ sub4_card_time_monthly : "연도 = LEFT(year_month,4)"
    sub5_consumer_survey_monthly }o..o{ sub4_card_time_monthly : "year_month (짝이 있는 달만)"

    sub5_price_index_yearly {
        char4 year PK "연도 YYYY"
        numeric consumer_price "소비자물가지수 (2020=100)"
        numeric living_price "생활물가지수"
        numeric fresh_food_price "신선식품지수"
        varchar base_note "기준 표기"
        date data_date "데이터 기준 일자"
    }
    sub5_consumer_survey_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        varchar indicator PK "지표명"
        varchar region PK "지역 (제주)"
        varchar stat_type PK "원자료/전기대비증감/전기대비증감률"
        varchar category "지표 분류"
        numeric value "값"
    }
    sub4_card_time_monthly {
        char6 year_month PK "기준연월 YYYYMM"
        varchar time_type PK "시간대 5개"
        varchar user_type PK "이용자 유형 7개"
        varchar age_range PK "연령대 8개"
        int amount_million "이용금액 백만원"
    }
```

- `sub4_card_time_monthly`는 sub4 마이그레이션(`202612101056__sub4__create_tables.sql`)으로 확정된 테이블입니다(확인 필요 1번). 컬럼은 `data/processed/sub4/card_time.csv`와 같습니다.
- 세 테이블 사이에 외래 키는 없습니다. 이 관계는 쿼리의 JOIN 조건으로만 존재합니다.

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `subN_`, 기준연월은 `year_month CHAR(6)`.

### 5.1 `sub5_price_index_yearly` 물가지수 (연) — sub5 소유

마이그레이션: `202612091117__sub5__create_tables.sql`

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year` | CHAR(4) | N | PK | 연도 (`CHECK year ~ '^[0-9]{4}$'`) |
| `consumer_price` | NUMERIC(12,5) | N | | 소비자물가지수. 실질 계산의 기본 지수 |
| `living_price` | NUMERIC(12,5) | N | | 생활물가지수. 결과 비교용(소비자물가와 결과가 비슷함) |
| `fresh_food_price` | NUMERIC(12,5) | N | | 신선식품지수 |
| `base_note` | VARCHAR(20) | N | | 기준 표기 (`2020년=100%`) |
| `data_date` | DATE | N | | 데이터 기준 일자 |

- 2019년 물가를 포함하면 2020년 실질 증감까지 계산할 수 있습니다(확인 필요 3번).

### 5.2 `sub5_consumer_survey_monthly` 소비자동향조사 (월, 세로형) — sub5 소유

마이그레이션: `202612091117__sub5__create_tables.sql`

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월 |
| `category` | VARCHAR(40) | N | | 지표 분류 |
| `indicator` | VARCHAR(40) | N | PK | 지표명 (예: `소비자심리지수`, `소비지출전망CSI`) |
| `region` | VARCHAR(10) | N | PK | 지역 (`제주`) |
| `stat_type` | VARCHAR(20) | N | PK | `원자료` / `전기대비증감` / `전기대비증감률` |
| `value` | NUMERIC(10,2) | N | | 값 (CSI는 100 기준, 증감률은 %) |

- 2,160행. 값이 없는 달은 행이 없습니다. 월별 비교에서는 `원자료`를 씁니다(전기대비 열 사용 안 함).

### 5.3 `sub4_card_time_monthly` 시간대별 카드 이용금액 (월) — sub4 소유

적재 원본: `data/processed/sub4/card_time.csv`. 원본 CSV의 `base_year_month` → `year_month`, `use_amount_by_million` → `amount_million`으로 가공 단계에서 이미 이름이 바뀌어 있습니다. 삭제한 `sub5_card_amount_monthly`와 같은 모양입니다.

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 기준연월 (2017.01~2026.09) |
| `time_type` | VARCHAR(10) | N | PK | 시간대 (오전, 점심, 오후, 저녁, 밤) |
| `user_type` | VARCHAR(10) | N | PK | 이용자 유형 (제주도민, 내국인, 법인, 중국, 일본, 동남아, 기타외국) |
| `age_range` | VARCHAR(10) | N | PK | 연령대 (10대~70대 이상, 알수없음) |
| `amount_million` | INTEGER | N | | 이용금액 (백만원). 공유 DB의 실제 테이블 기준 |

- 값이 0인 행이 307건 있습니다. 합계에는 영향이 없고, 그룹별 증감률에서는 분모가 0이 될 수 있어 NULL 처리가 필요합니다.
- 월 280행(5×7×8)이 모두 채워져 있지 않습니다. 그룹 합계는 행이 없는 조합을 0으로 보고 더하면 되지만, "그 조합의 값이 0인지 원본에 없는지"는 구분하지 못합니다(원본 제공처 기준).
- 가공 CSV의 `year_month`는 숫자(예: `201701`)로 저장되어 있습니다. `CHAR(6)`에 `COPY`하면 같은 6자리 문자열이 되므로 조인에 문제가 없고, 적재 때 앞자리 0이 없는 값(2000년대 이전)도 없습니다.

## 6. 결합 규칙 (조인 키와 주의)

| 결합 | 조인 조건 | 주의 |
| --- | --- | --- |
| 물가 × sub4 | `p.year = LEFT(c.year_month, 4)` (카드를 연 합계로 먼저 묶음) | 12개월 있는 연도만, 물가 없는 연도는 LEFT JOIN |
| 소비자동향 × sub4 | `s.year_month = c.year_month`, `indicator`·`stat_type='원자료'`·`region='제주'` 고정 | 수준값이 아니라 **전년 동월 대비 증감률**로 비교. 고정하지 않으면 한 달에 48행이 붙음 |

- 금액 단위는 **백만원**입니다. 비율(증감률)은 단위가 상쇄되므로 실질 증감률에는 영향이 없습니다.
- **sub1 카드와 섞지 않습니다.** sub1(연 약 5.56조)과 sub4(연 약 1.91조)는 서로 다른 시리즈입니다. sub1과의 결합은 이 문서의 Part 1에서 따로 다룹니다.
- 소비자물가 하나로 나누므로 이용자 유형별 실질 증감은 **명목 증감에서 같은 물가를 뺀 값**입니다. 외국인·법인의 체감 물가와는 다릅니다.
- 상관은 인과가 아닙니다. 소비자심리를 카드 소비 변화의 원인으로 단정하지 않습니다.

## 7. 조회 쿼리와 API 대응

| API(`sub5.md` 5.1) | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub5/summary` | 7.1(연도별 명목·물가·실질), 7.2(그룹별) | `sub5_price_index_yearly` + sub4 카드 |
| `GET /api/sub5/survey` | 7.3(월별 소비자심리 vs 카드 증감률) | `sub5_consumer_survey_monthly` + sub4 카드 |
| `GET /api/sub5/insight`, `POST /api/sub5/chat` | 위 집계값(`calc_summary`)을 프롬프트에 넣음 | 위와 동일 |

아래 쿼리는 **초안**입니다. sub4 테이블은 적재돼 있지만 이번 범위에서 쓰지 않아 이 SQL은 실행해 보지 않았습니다.

### 7.1 연도별 명목·물가·실질 증감 (A)

```sql
WITH card AS (
    SELECT LEFT(year_month, 4) AS year, SUM(amount_million) AS amt
    FROM sub4_card_time_monthly
    GROUP BY LEFT(year_month, 4)
    HAVING COUNT(DISTINCT year_month) = 12            -- 부분 연도(2026) 제외
),
y AS (
    SELECT c.year, c.amt, p.consumer_price,
           c.amt * 100.0 / p.consumer_price AS real_amt   -- 물가 없는 연도는 NULL
    FROM card c
    LEFT JOIN sub5_price_index_yearly p ON p.year = c.year
)
SELECT year,
       ROUND(amt * 100.0 / LAG(amt) OVER w - 100, 1)                        AS nominal_pct,
       ROUND(consumer_price * 100.0 / LAG(consumer_price) OVER w - 100, 1)  AS price_pct,
       ROUND(real_amt * 100.0 / LAG(real_amt) OVER w - 100, 1)              AS real_pct
FROM y
WINDOW w AS (ORDER BY year)
ORDER BY year;
```
- 기대값(`sub5.md` 3.2, 카드 합계 ÷ 소비자물가): 실질 증감 2021 +2.0%, 2022 +7.8%, 2023 -7.5%, 2024 -6.2%(명목은 +4.6, +14.2, -4.8, -4.2%). 2020년 값은 2019년 물가 포함 여부에 따라 달라집니다.
- `LAG`는 연속 연도를 전제로 하므로 중간 연도가 빠지면 틀립니다. 서비스 계층에서 연도 연속성을 확인합니다.

### 7.2 그룹별 실질 증감 (B)

`<grp>`는 `user_type`, `age_range`, `time_type` 중 하나. 서비스 계층에서 허용 목록으로 검증한 뒤 컬럼명을 치환하고, 사용자 입력을 그대로 넣지 않습니다.

```sql
WITH card AS (
    SELECT LEFT(year_month, 4) AS year, <grp> AS grp, SUM(amount_million) AS amt
    FROM sub4_card_time_monthly
    GROUP BY LEFT(year_month, 4), <grp>
    HAVING COUNT(DISTINCT year_month) = 12
),
y AS (
    SELECT c.year, c.grp, c.amt AS nominal,
           c.amt * 100.0 / p.consumer_price AS real_amt
    FROM card c
    JOIN sub5_price_index_yearly p ON p.year = c.year    -- 물가가 있는 연도만
)
SELECT year, grp,
       ROUND(nominal * 100.0 / NULLIF(LAG(nominal) OVER w, 0) - 100, 1)  AS nominal_pct,
       ROUND(real_amt * 100.0 / NULLIF(LAG(real_amt) OVER w, 0) - 100, 1) AS real_pct
FROM y
WINDOW w AS (PARTITION BY grp ORDER BY year)
ORDER BY grp, year;
```

### 7.3 월별 소비자심리 vs 카드 전년 동월 대비 증감률 (E)

```sql
WITH m AS (
    SELECT year_month, SUM(amount_million) AS amt
    FROM sub4_card_time_monthly
    GROUP BY year_month
),
yoy AS (
    SELECT a.year_month, ROUND(a.amt * 100.0 / b.amt - 100, 1) AS card_yoy_pct
    FROM m a
    JOIN m b ON b.year_month = to_char(to_date(a.year_month, 'YYYYMM') - INTERVAL '1 year', 'YYYYMM')
)
SELECT y.year_month, y.card_yoy_pct, s.value AS csi
FROM yoy y
JOIN sub5_consumer_survey_monthly s
  ON s.year_month = y.year_month
 AND s.indicator  = '소비자심리지수'
 AND s.stat_type  = '원자료'
 AND s.region     = '제주'
ORDER BY y.year_month;
```
- INNER JOIN이라 소비자동향이 없는 달은 빠집니다. 차트에서 끊김(null)으로 보이려면 서비스 계층에서 월 목록을 만들어 빈 달을 null로 채웁니다.
- 상관계수는 짝이 있는 달만으로 서비스 계층에서 계산합니다. 참고값은 소비자심리지수 약 0.57, 소비지출전망 약 0.68(`sub5.md`)이며 표본이 작고 코로나 구간의 영향이 있어 참고용입니다.
- 소비지출전망으로 바꾸려면 `indicator`를 `소비지출전망CSI`로 바꿉니다(정확한 문자열은 확인 필요 5번).

## 8. 적재 순서와 검증

sub5 테이블에는 외래 키가 없어 적재 순서 제약이 없습니다. 결합 쿼리를 쓰려면 아래가 적재되어 있어야 합니다.

| 순서 | 대상 | 담당 | 현재 상태 |
| --- | --- | --- | --- |
| 1 | `sub5_price_index_yearly`, `sub5_consumer_survey_monthly` | sub5 | `load.py`로 적재·검증 완료(물가 5행, 소비자동향 2,160행) |
| 2 | `sub4_card_time_monthly` | sub4 | 마이그레이션·`load.py`가 저장소에 있고 공유 DB에 11,306행 적재 완료. 이번 범위에서는 쓰지 않음(향후 확장 참고용) |

| 검증 | 기대값 |
| --- | --- |
| `sub5_price_index_yearly` 행 수 | 5 (2020~2024) |
| `sub5_consumer_survey_monthly` 행 수 | 2,160 (45개월 × 48행) |
| `sub4_card_time_monthly` 행 수 | 11,306 (`card_time.csv` 행 수, 117개월, 값이 0인 행 307건) |
| `sub4_card_time_monthly` 연 합계(백만원) | 2017 1,982,217 / 2018 1,999,770 / 2019 2,012,192 / 2020 1,748,212 / 2021 1,829,391 / 2022 2,089,631 / 2023 1,990,198 / 2024 1,907,129 / 2025 1,867,698 / 2026(9개월) 1,477,603 |
| 7.1 실질 증감 | 2021 +2.0, 2022 +7.8, 2023 -7.5, 2024 -6.2와 일치(가공 CSV로 재계산해 확인함), 2025~2026은 물가 없어 제외 |
| 7.2 그룹 합계 | 그룹별 `amt`의 합이 7.1의 연 합계 `amt`와 같음 |
| 7.3 결과 월 | 소비자동향 45개월 안의 달만, 빈 달 행 없음 |
| 재실행 | `load.py`를 두 번 실행해도 행 수 동일 (TRUNCATE 후 COPY) |

## 9. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | sub4 카드 테이블의 이름과 연월 컬럼의 형 | ✅ sub4 마이그레이션으로 확정: 이름 `sub4_card_time_monthly`, 연월 `year_month` CHAR(6), 금액 `amount_million` INTEGER(백만원) (`sub5.md` 확인 필요 5번) |
| 2 | ✅ 도민 소비 기준 원본: **sub1 BC카드로 결정** | 도민 소비를 따로 볼 때는 sub1(`visitor_type = '도민'`)만 씀. sub4 제주도민 값은 참고로만 보고 섞지 않음 (`sub5.md` 확인 필요 6번). 이 결합(Part 2)의 `user_type = '제주도민'`은 쓰지 않음 |
| 3 | 2019년 물가지수 포함 여부 | 포함하면 sub4 기준 2020년 실질 증감 가능(sub4는 2017년부터 있음) |
| 4 | 월별 제주 소비자물가지수 확보 여부 | 있으면 `sub5_price_index_monthly` 추가로 월 단위 실질 소비 가능 (공통 확인 필요 15번) |
| 5 | 소비자동향 지표명 정확한 문자열 | 7.3의 `'소비자심리지수'`, `'소비지출전망CSI'`는 마이그레이션 주석 예시 값. DB에서 확인 후 설정 값으로 분리 |
| 6 | 마이그레이션 적용과 `DATABASE_URL` | 적용 전까지 `load.py`와 쿼리는 검증하지 못함 |
