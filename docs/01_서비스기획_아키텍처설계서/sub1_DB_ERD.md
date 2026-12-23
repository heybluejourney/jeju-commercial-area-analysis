# sub1 DB 설계서 (ERD)

- 작성일: 2026-12-10 (최종 수정 2026-12-17: 8장 적재값을 공용 DB에서 다시 확인, 변경 없음)
- 대상: sub1 지역별(읍/면/동) 도민·내국인 관광객·외국인 관광객 소비 동향 (BC카드 개인 결제 소비, SKT 방문객 추정치)
- 상위 문서: `sub1.md`(주제 설계·품질 검토·결정 Q1~Q13), `00_공통설계서.md` 5.3 DB 설계 원칙
- 상태: 마이그레이션 `202612101051__sub1__create_tables.sql`, `202612101125__sub1__use_common_region.sql` 공용 DB(`3TEAM_JEJU_Commerical`) 적용·데이터 적재 완료(2026-12-10, 8장 검증 기준 모두 통과). 이후 스키마 변경은 없습니다. API 5개(`options`·`overview`·`summary`·`insight`·`chat`)는 구현과 화면 연동을 마쳤고, 9장에 API별 조회 함수와 측정한 쿼리 수·응답 시간을 적었습니다. `⚠️ 확인 필요`는 확정 전 항목입니다.
- 이 문서의 숫자는 공용 DB에 적재된 값을 직접 집계한 결과입니다(가공 결과 `data/processed/sub1/`와 행 수·합계 일치).

---

## 1. 목적과 범위

`sub1.md`의 분석 질문 "어느 읍면동에서, 누가, 어떤 업종에, 얼마나 쓰며 어떻게 변하는가"를 DB 조회로 계산할 수 있게 sub1 가공 데이터를 담을 테이블을 설계합니다.

| 분석 | 필요한 데이터 | sub1 테이블 | 함께 조회하는 테이블 |
| --- | --- | --- | --- |
| 1. 월별 소비 추이 | 월 × 관광객구분 × 업종 소비금액 | `sub1_card_consumption_monthly` | 없음 |
| 2. 업종 구성비 | 〃 | `sub1_card_consumption_monthly` | 없음 |
| 3. 읍면동 순위·권역 비교 | 월 × 관광객구분 × 읍면동 × 업종 소비금액 | `sub1_card_consumption_monthly` | `common_region` (읍면동명·시군구·권역) |
| 4. 방문객 추이 | 월 × 읍면동 내국인·외국인 방문객 | `sub1_visitors_monthly` | `common_region` |
| 5. 방문 대비 소비 지수 | 3 + 4 | 두 테이블 모두 | `common_region` |

- 분석 결과(증감률, 구성비, 지수)는 테이블이나 뷰로 저장하지 않고 조회할 때 계산합니다.
- 읍면동 코드표는 sub1이 만들지 않고 팀 공통 코드표 `common_region`을 참조합니다(Q13).

## 2. 가공 데이터 특성 (설계 근거)

| 데이터 | 행 수 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- | --- |
| 읍면동 | 43 | BC카드 7자리 코드 43개 = `common_region.ijto_code7`, SKT 10자리 코드 43개 = `common_region.adm_dong_code`, 코드·이름 모두 일치 | `adm_dong_code`(10자리)로 저장, `common_region` FK |
| 카드 원본 | 595,315 (기간 내) | 같은 (월, 구분, 읍면동, 업종)이 숨은 구분(거주 시·도, 국적)으로 나뉨. 도민 1행, 내국인 관광객 최대 16행, 외국인 관광객 최대 105행 | 가공에서 합산해 키당 1행으로 저장, 합친 행 수를 `source_row_count`에 남김 (Q11) |
| `card_consumption_monthly.csv` | 48,598 | 2020-01~2026-09(81개월) × 구분 3 × 읍면동 43 × 업종 5 = 52,245칸 중 48,598칸만 있음. 빠진 칸: 도민 353, 내국인 255, 외국인 3,039 | 0으로 채우지 않음. 행 없음 = "자료 없음" (Q7) |
| 〃 금액 | | 셀 최대 486억 원(내국인 관광객), 합계 35,796,793,020,889원 | 21억을 넘으므로 `BIGINT` |
| 〃 이용건수 | | 1 ~ 725,434건. 10건 미만 2,354셀, 10~29건 2,305셀 | `BIGINT`(합계 계산 여유). 소표본 규칙은 조회 단계에서 적용 (Q8) |
| 〃 이상치 | 16 | 단발성·장기 고액 의심 셀(R14). 외국인 관광객 숙박업 10셀이 대부분, 금액 비중 0.071% | 값은 그대로 두고 `quality_flag = 'outlier'`로 표시 (Q6) |
| `visitors_monthly.csv` | 3,483 | 81개월 × 43, 빠진 조합 없음. 내국인 10,376 ~ 1,945,413, 외국인 7 ~ 91,696 | `INTEGER`. 총 방문객 = 내국인 + 외국인을 `CHECK`로 보장 |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 읍면동 기준 코드는 행정동 10자리 `adm_dong_code`이고, `common_region`을 FK로 참조한다 | 표준 코드라 sub2·sub3·sub5와 같은 키로 결합 가능 (Q13). sub1 전용 코드표 `sub1_region`은 `202612101125__sub1__use_common_region.sql`에서 지웠다 |
| 2 | 카드 원본의 숨은 구분은 합산해 키당 1행으로 둔다 | 원본에 시·도·국적 컬럼이 없어 행을 구분할 수 없음. 합친 행 수를 `source_row_count`에 남겨 반올림 오차 검증(R12)과 추적에 씀 (Q11) |
| 3 | 원본에 없는 조합은 행을 만들지 않는다 | "거래 없음"과 "비공개"가 섞여 있어 0으로 채우면 왜곡됨 (Q7) |
| 4 | 이상치는 지우지 않고 `quality_flag`로 표시한다 | 합계에는 포함하고, 순위·최고/최저·급증 문구에서만 뺌 (Q6). 다른 주제가 다른 기준을 쓸 수 있음(예: sub5는 실질 증감 계산에서 제외) |
| 5 | 관광객구분·업종은 코드표 없이 이름을 `CHECK`로 제한한다 | 3개·5개뿐이라 코드표가 필요 없음. 팀의 다른 주제와 같은 방식(이름을 월별 테이블에 둠) |
| 6 | 방문객은 카드와 다른 테이블로 둔다 | 출처(SKT)·키(관광객구분·업종 없음)가 다름. 사람 수가 아닌 연인원 추정치라 "1인당" 지표에 쓰지 않음 (Q4) |
| 7 | 날짜는 `year_month CHAR(6)`(`YYYYMM`) | sub2·sub5와 결합 키를 맞춤 |
| 8 | 소표본·빈 셀·이상치 처리는 저장하지 않고 조회 단계(서비스 계층)에서 적용한다 | 기준(10건·30건)이 바뀌어도 다시 적재할 필요가 없음 |

## 4. ERD

```mermaid
erDiagram
    common_region ||--o{ sub1_card_consumption_monthly : "읍면동 (FK)"
    common_region ||--o{ sub1_visitors_monthly : "읍면동 (FK)"

    common_region {
        char10 adm_dong_code PK "행정동 코드 (팀 공통)"
        char8 adm_dong_code8 UK "sub3 상가정보 코드"
        char7 ijto_code7 UK "BC카드 원본 코드"
        char8 ijto_code8 UK "sub2 내비 코드"
        varchar sigungu_name "시군구명"
        varchar emd_name UK "읍면동명"
        varchar emd_type "읍 / 면 / 동"
        varchar area_name "권역 (제공처 구분 6개)"
    }
    sub1_card_consumption_monthly {
        char6 year_month PK "기준연월"
        varchar visitor_type PK "도민 / 내국인 관광객 / 외국인 관광객"
        char10 adm_dong_code PK, FK "가맹점 소재 읍면동"
        varchar industry_name PK "업종 5개"
        bigint use_count "이용건수 (원본 합산)"
        bigint amount "소비금액 (원, 원본 합산)"
        int source_row_count "합친 원본 행 수"
        varchar quality_flag "outlier 또는 NULL"
    }
    sub1_visitors_monthly {
        char6 year_month PK "기준연월"
        char10 adm_dong_code PK, FK "읍면동"
        int domestic_visitors "내국인 방문객 (추정, 연인원)"
        int foreign_visitors "외국인 방문객 (추정, 연인원)"
        int total_visitors "= 내국인 + 외국인"
    }
```

### 4.1 카드 ↔ 방문객 결합 (조회 단계)

두 테이블 사이에는 FK를 걸지 않습니다. 같은 `common_region.adm_dong_code`를 참조하므로 조회할 때 `adm_dong_code`와 `year_month`로 결합합니다.

| 카드 `visitor_type` | 방문객 컬럼 | 비고 |
| --- | --- | --- |
| 내국인 관광객 | `domestic_visitors` | SKT 내국인에 도민이 섞였을 수 있어 지수(상대값)로만 비교 (Q4) |
| 외국인 관광객 | `foreign_visitors` | 숙박업 제외, 2023년 이후만 (Q1·Q3·Q4) |
| 도민 | (짝 없음) | 방문 대비 지수를 계산하지 않음 |

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `sub1_`, 기준연월은 `year_month CHAR(6)`.

### 5.1 읍면동 코드표: `common_region` (공통, sub1은 만들지 않음)

- 마이그레이션 `202612101123__common__create_region.sql`이 43행을 바로 넣습니다. 원본 값은 `backend/collectors/common/region.csv`(생성: `build_region.py`, sub1 원본 SKT·BC에서 만듦).
- sub1 `preprocess.py`는 이 CSV로 BC 7자리 코드(`ijto_code7`)와 방문객 파일의 "시군구 읍면동" 이름을 `adm_dong_code`로 바꾸고, 원본의 코드·이름이 코드표와 다르면 가공을 멈춥니다.
- sub1 `load.py`는 `common_region`을 비우거나 채우지 않고, 43행이 있는지만 확인합니다.

### 5.2 `sub1_card_consumption_monthly` BC카드 소비 (중심 테이블)

| 컬럼 | 타입 | NULL | 키 | 가공 컬럼 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | `year_month` | 기준연월 (`YYYYMM`, 2020-01~2026-09) |
| `visitor_type` | VARCHAR(10) | N | PK | `visitor_type` | `도민` / `내국인 관광객` / `외국인 관광객` (제공처 정의) |
| `adm_dong_code` | CHAR(10) | N | PK, FK → `common_region` | `adm_dong_code` (원본 BC 7자리를 가공에서 변환) | 가맹점 소재 읍면동 |
| `industry_name` | VARCHAR(20) | N | PK | `industry_name` | `소매업` / `음식점업` / `숙박업` / `기타서비스업` / `예술스포츠여가업` |
| `use_count` | BIGINT | N | | `use_count` | 이용건수 (원본 행 합산, ≥ 1) |
| `amount` | BIGINT | N | | `amount` | 소비금액 (원, 원본 행 합산, ≥ 1) |
| `source_row_count` | INTEGER | N | | `source_row_count` | 합친 원본 행 수 (도민 1, 내국인 최대 16, 외국인 최대 105) |
| `quality_flag` | VARCHAR(10) | Y | | `quality_flag` | `outlier` = 단발성·장기 고액 의심(R14). 그 외 NULL |

- 48,598행. 기본 키 `(year_month, visitor_type, adm_dong_code, industry_name)`는 월 범위 조회(추이·구성비)에 쓰입니다.
- 읍면동 단위 조회(읍면동 상세, 순위)를 위해 `sub1_card_consumption_monthly_region_idx (adm_dong_code, year_month)` 인덱스를 둡니다.

### 5.3 `sub1_visitors_monthly` 읍면동 방문객

| 컬럼 | 타입 | NULL | 키 | 가공 컬럼 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | `year_month` | 기준연월 (원본 `YYYY-MM`을 가공에서 변환) |
| `adm_dong_code` | CHAR(10) | N | PK, FK → `common_region` | `adm_dong_code` (원본 "시군구 읍면동" 이름을 가공에서 변환) | 읍면동 |
| `domestic_visitors` | INTEGER | N | | `domestic_visitors` | 내국인 방문객 추정치 (≥ 1) |
| `foreign_visitors` | INTEGER | N | | `foreign_visitors` | 외국인 방문객 추정치 (≥ 0) |
| `total_visitors` | INTEGER | N | | `total_visitors` | 총 방문객 = 내국인 + 외국인 (`CHECK`) |

- 3,483행 (81개월 × 43). SKT 통신 기반 연인원 추정치이며 읍면동 간 중복이 들어 있습니다. 사람 수가 아니므로 "1인당 소비"에 쓰지 않습니다(Q4).
- 가공 중에 「SKT 읍면동별 유동인구」 원본과 값이 모두 같은지 확인합니다(R21).

## 6. DDL

현재 적용된 결과를 한데 모은 것입니다. 실제 정의는 마이그레이션 2개(`202612101051__sub1__create_tables.sql` 생성, `202612101125__sub1__use_common_region.sql` FK 전환)에 있으며, 적용된 파일은 고치지 않습니다.

```sql
CREATE TABLE sub1_card_consumption_monthly (
    year_month        CHAR(6)      NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    visitor_type      VARCHAR(10)  NOT NULL CHECK (visitor_type IN ('도민', '내국인 관광객', '외국인 관광객')),
    adm_dong_code     CHAR(10)     NOT NULL,
    industry_name     VARCHAR(20)  NOT NULL CHECK (industry_name IN (
                          '소매업', '음식점업', '숙박업', '기타서비스업', '예술스포츠여가업')),
    use_count         BIGINT       NOT NULL CHECK (use_count >= 1),
    amount            BIGINT       NOT NULL CHECK (amount >= 1),
    source_row_count  INTEGER      NOT NULL CHECK (source_row_count >= 1),
    quality_flag      VARCHAR(10)  CHECK (quality_flag IN ('outlier')),
    PRIMARY KEY (year_month, visitor_type, adm_dong_code, industry_name),
    CONSTRAINT sub1_card_consumption_monthly_adm_dong_code_fkey
        FOREIGN KEY (adm_dong_code) REFERENCES common_region (adm_dong_code)
);

CREATE INDEX sub1_card_consumption_monthly_region_idx
    ON sub1_card_consumption_monthly (adm_dong_code, year_month);

CREATE TABLE sub1_visitors_monthly (
    year_month         CHAR(6)   NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    adm_dong_code      CHAR(10)  NOT NULL,
    domestic_visitors  INTEGER   NOT NULL CHECK (domestic_visitors >= 1),
    foreign_visitors   INTEGER   NOT NULL CHECK (foreign_visitors >= 0),
    total_visitors     INTEGER   NOT NULL,
    PRIMARY KEY (year_month, adm_dong_code),
    CHECK (total_visitors = domestic_visitors + foreign_visitors),
    CONSTRAINT sub1_visitors_monthly_adm_dong_code_fkey
        FOREIGN KEY (adm_dong_code) REFERENCES common_region (adm_dong_code)
);
```

- 테이블·컬럼마다 한글 `COMMENT`가 달려 있습니다(마이그레이션 참고).

## 7. 적재 흐름

```
data/raw/sub1/  ──preprocess.py──▶  data/processed/sub1/*.csv  ──load.py──▶  PostgreSQL
                      ▲
     backend/collectors/common/region.csv (공통 읍면동 코드표)
```

**가공** (`backend/collectors/sub1/preprocess.py`, 규칙 1~10은 파일 맨 위 docstring)
1. 기간 2020-01~2026-09만 사용 (Q10).
2. 카드: 숨은 구분으로 나뉜 행을 합산하고, 「월간 전체 소비 추이」와 1,215칸을 대조. 허용 오차는 0.5원 × 합친 행 수이며, 넘으면 중단 (R12, Q9).
3. 이상치 16셀에 `quality_flag = 'outlier'` (R14, Q6).
4. 직전 가공 결과와 비교해 1% 넘게 바뀐 칸을 출력 (과거 월 정정 추적, Q10).
5. 방문객: SKT 원본과 값 일치 확인 (R21).

**적재** (`backend/collectors/sub1/load.py`, 트랜잭션 하나)
1. `common_region`(43행)과 sub1 테이블 2개가 있는지 확인. 없으면 `migrate.py up` 안내 후 종료.
2. `TRUNCATE sub1_card_consumption_monthly, sub1_visitors_monthly`.
3. CSV `COPY` (빈 `quality_flag`는 NULL).
4. 테이블마다 행 수·합계·`outlier` 표시 수를 CSV와 비교. 다르면 롤백.

**갱신**: 제주관광빅데이터플랫폼에서 새 파일을 받으면 이전 원본을 `data/raw/sub1/archive/{날짜}/`로 옮기고 `preprocess.py` → `load.py`를 다시 실행해 전부 교체합니다. 월별 자동 갱신은 보류 중입니다(기간 2026-09 고정).

## 8. 적재 검증 기준 (2020-01 ~ 2026-09, 공용 DB에서 확인한 값)

| 검증 | 기대값 |
| --- | --- |
| `sub1_card_consumption_monthly` 행 수 | 48,598 (도민 17,062 / 내국인 관광객 17,160 / 외국인 관광객 14,376) |
| `amount` 합계 | 35,796,793,020,889원 (도민 17,561,154,172,253 / 내국인 16,100,406,503,657 / 외국인 2,135,232,344,979) |
| `use_count` 합계 | 1,169,203,730 |
| `source_row_count` 합계 | 595,315 (= 기간 내 원본 행 수) |
| `quality_flag = 'outlier'` | 16행 (외국인 숙박업 10, 외국인 기타서비스업 1, 외국인 예술스포츠여가업 1, 내국인 예술스포츠여가업 2, 도민 숙박업 2) |
| 기간 / 읍면동 수 | 81개월(202001~202609) / 43 |
| 연도별 `amount` 합계 (조 원) | 2020 4.69 / 2021 5.10 / 2022 5.68 / 2023 5.53 / 2024 5.56 / 2025 5.26 / 2026(1~9월) 3.98 |
| `sub1_visitors_monthly` 행 수 | 3,483 (= 81 × 43) |
| 방문객 합계 | 내국인 1,008,167,249 / 외국인 9,641,754 / 총 1,017,809,003 |

- 가공 단계의 교차 검증: 「월간 전체 소비 추이」와 최대 차이 58원(허용 상한의 29%).
- 2026-12-17 중간 제출 전 재확인(읽기 전용 조회): 카드 48,598행 · 금액 35,796,793,020,889원 · 이용건수 1,169,203,730 · 원본 행 595,315 · 이상치 16 · 202001~202609, 방문객 3,483행 · 내국인 1,008,167,249 · 외국인 9,641,754, `common_region` 43. 위 표와 모두 같아 다시 적재하지 않았다. `migrate.py up`은 "최신 상태"(적용 9개).

## 9. 조회 쿼리와 API 대응

API는 구현을 마쳤습니다(2026-12-11, 2026-12-14 분석 기간 전체 중심으로 개편). 조회는 `backend/app/repositories/sub1.py`의 SQLAlchemy ORM 함수로 하고, 증감률·구성비·지수 계산과 아래 규칙 적용은 `backend/app/services/sub1.py`에서 합니다. 요청부터 DB·AI까지의 함수 흐름은 `sub1_실행흐름.md`에 그림으로 정리했습니다.

| API | 서비스 함수 | 주요 조회 함수 (repository) | 사용 테이블 |
| --- | --- | --- | --- |
| `GET /api/sub1/options` | `get_options` | `list_regions`, `list_year_months`, `latest_year_month` | `common_region`, `sub1_card_consumption_monthly` |
| `GET /api/sub1/overview` | `calc_overview` (분석 기간 전체 또는 한 해의 연도별 추이·유형별 상위 읍면동·지도) | `find_dong_codes`, `sum_card`, `sum_card_by_dong`, `list_outlier_cells` | 카드 + `common_region` |
| `GET /api/sub1/summary` | `calc_summary` (고른 연도 상세: 월별 추이·업종 구성·읍면동 순위·방문객·방문 대비 소비 지수) | 위 함수 + `sum_visitors` | sub1 테이블 2개 + `common_region` |
| `GET /api/sub1/insight` | `get_insight` → `calc_summary` + `calc_overview` 집계값을 프롬프트로 | 위와 동일 | 위와 동일 |
| `POST /api/sub1/chat` | `get_chat` → 인사이트와 같은 집계값 + 대화 기록 (`fit_chat_messages`로 입력 3,800자 안에 맞춤, 답변도 3,800자 이내) | 위와 동일 | 위와 동일 |

- 조회 조건: 지역(`sigungu` → `area` → `dong`, `find_dong_codes`가 행정동 코드 목록으로 바꿈), 연도(`year`), 업종(`industry`).
- 인사이트는 공통 테이블 `common_insight`(topic = 'sub1')에 저장합니다(2026-12-23, `00_공통설계서.md` 3.6). 화면을 열거나 조건을 바꾸면 자동으로 부르고(2026-12-22, 전에는 버튼), 저장된 결과의 프롬프트 해시가 같으면 다시 씁니다. 대표 조건 21개(지역 전체·제주시·서귀포시 × 연도 7)는 하루 1회 배치가 미리 만듭니다. 질문 답변은 저장하지 않습니다.

**측정한 조회 비용** (공용 DB, 2026-12-15, AI 호출 제외, 중앙값)

| API | 쿼리 수 | 응답 시간 |
| --- | --- | --- |
| `options` | 3 | 8 ms |
| `overview` | 전체 기간 10 / 한 해 7 | 73 ms / 27 ms |
| `summary` | 14 | 37 ms |
| `insight`, `chat` (AI 호출 전까지) | 24 | 약 104 ms |

- `insight`·`chat`은 `overview`·`summary`와 같은 집계를 다시 하지만 약 0.1초로 AI 응답(약 10초)의 1% 수준이라 캐시나 집계 뷰를 두지 않았습니다.

**조회 단계에서 적용하는 sub1 규칙** (서비스 계층)

| 규칙 | 적용 | 근거 |
| --- | --- | --- |
| 이상치 | 합계·추이에는 포함, 순위·최고/최저·급증 문구에서 제외 | Q6 |
| 소표본 | 이용건수 10건 미만: 건당 금액·증감률 `null` / 30건 미만: 순위에서 제외 | Q8 |
| 빈 셀 | 비교하는 두 달 중 하나라도 행이 없으면 증감률 `null` | Q7 |
| 외국인 숙박업 | 외국인 지표는 숙박업 포함/제외 두 값, 외국인 읍면동 순위는 제외가 기본 | Q1·Q3 |

아래 SQL은 설계 단계에서 쓴 **참고용**입니다. 실제 조회는 위 repository의 ORM 함수가 같은 조건(기간·읍면동·업종·관광객구분)으로 만들고, 소표본·이상치 제외와 지수 계산은 서비스 계층에서 합니다.

**분석 1. 월별 소비 추이** (관광객구분별)
```sql
SELECT year_month, visitor_type,
       SUM(amount) AS amount,
       BOOL_OR(quality_flag IS NOT NULL) AS has_outlier   -- 차트 점 표시용 (NULL 비교 대신 IS NOT NULL)
FROM sub1_card_consumption_monthly
WHERE year_month BETWEEN :ym_from AND :ym_to
  AND (:industry IS NULL OR industry_name = :industry)
GROUP BY year_month, visitor_type
ORDER BY year_month, visitor_type;
```

**분석 3. 읍면동 순위** (이상치·소표본 제외, 외국인은 숙박업 제외 기본)
```sql
SELECT r.emd_name, r.sigungu_name, r.area_name,
       SUM(c.amount) AS amount, SUM(c.use_count) AS use_count
FROM sub1_card_consumption_monthly c
JOIN common_region r ON r.adm_dong_code = c.adm_dong_code
WHERE c.year_month BETWEEN :ym_from AND :ym_to
  AND c.visitor_type = :visitor_type
  AND c.quality_flag IS DISTINCT FROM 'outlier'
  AND NOT (:exclude_lodging AND c.industry_name = '숙박업')
GROUP BY r.emd_name, r.sigungu_name, r.area_name
HAVING SUM(c.use_count) >= 30
ORDER BY amount DESC
LIMIT 10;
```

**분석 3-2. 권역 비교** (합계와 관광객구분 구성비)
```sql
SELECT r.area_name, c.visitor_type, SUM(c.amount) AS amount,
       ROUND(100.0 * SUM(c.amount) / SUM(SUM(c.amount)) OVER (PARTITION BY r.area_name), 1) AS share_pct
FROM sub1_card_consumption_monthly c
JOIN common_region r ON r.adm_dong_code = c.adm_dong_code
WHERE c.year_month BETWEEN :ym_from AND :ym_to
GROUP BY r.area_name, c.visitor_type
ORDER BY r.area_name, c.visitor_type;
```

**분석 5. 방문 대비 소비 지수** (내국인 관광객, 제주 평균 = 100)
```sql
WITH card AS (
    SELECT adm_dong_code, SUM(amount) AS amount
    FROM sub1_card_consumption_monthly
    WHERE visitor_type = '내국인 관광객'
      AND year_month BETWEEN :ym_from AND :ym_to
    GROUP BY adm_dong_code
),
vis AS (
    SELECT adm_dong_code, SUM(domestic_visitors) AS visitors
    FROM sub1_visitors_monthly
    WHERE year_month BETWEEN :ym_from AND :ym_to
    GROUP BY adm_dong_code
)
SELECT r.emd_name,
       ROUND(100.0 * (card.amount / SUM(card.amount) OVER ())
                   / (vis.visitors::numeric / SUM(vis.visitors) OVER ()), 1) AS spend_visit_index
FROM vis
JOIN card ON card.adm_dong_code = vis.adm_dong_code
JOIN common_region r ON r.adm_dong_code = vis.adm_dong_code
ORDER BY spend_visit_index DESC;
```
- 외국인은 `visitor_type = '외국인 관광객'`, `industry_name <> '숙박업'`, `foreign_visitors`, `ym_from >= '202301'`로 바꿉니다.
- 분석 2(업종 구성비)는 분석 1에 `industry_name`을 GROUP BY에 더해 구성비를 계산합니다.

## 10. 다른 주제와의 연계

다른 주제는 sub1 테이블에 FK를 걸지 않고, `common_region.adm_dong_code` + `year_month`로 조회할 때 결합합니다.

| 주제 | 연계 방법 | 비고 |
| --- | --- | --- |
| 공통 | `common_region`을 읍면동 코드표로 사용 | sub1 원본(SKT·BC)에서 만든 코드표. 팀 전체가 참조 |
| sub2 | 내비 도착(관광객) ↔ 카드 내국인 관광객, 내비 ↔ `sub1_visitors_monthly`, 음식점 세부 ↔ 카드 도민 | 내비 8자리 = `ijto_code8` 43개 일치를 sub2가 확인(2026-12-10). sub1 품질 규칙(Q6·Q7·Q8) 적용 (`sub2_DB_ERD.md` 4.1) |
| sub3 | 점포 수 ↔ 읍면동 소비 (`common_region.adm_dong_code8`) | 지금 분석에서는 쓰지 않음. 점포당 소비 같은 확장 후보 |
| sub5 | 물가지수(연) × 카드 연 합계 → 실질 증감, 소비자심리 × 도민 소비 | sub5는 **실질 증감 계산에서 `outlier` 16행을 제외**(sub1은 합계 포함). 같은 기간이라도 두 화면의 증감률이 다를 수 있음 (`sub5_DB_ERD.md` Part 1) |
| sub4 | 결합하지 않음 | sub4 시간대별 카드(제주데이터허브)는 sub1 BC카드와 다른 시리즈라 섞지 않음 |

## 11. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | ✅ sub1 API 경로·응답 형식 | API 5개 구현 완료(9장). 응답 형식은 `backend/app/schemas/sub1.py`와 Swagger 기준 |
| 2 | 이상치 기준 차이(sub1 포함, sub5 제외)의 화면 문구 | sub5 담당자와 문구 맞춤 |
| 3 | ✅ 조회 성능 | 조회할 때 계산하는 방식 유지. 가장 무거운 `insight`·`chat`도 AI 호출 전까지 약 0.1초라 집계 뷰·캐시 불필요(9장 측정값, 2026-12-15) |
| 4 | 제공처 문의 6건 (외국인·도민 정의, 숙박업 분류, 방문객 집계 단위, 빈 조합의 의미, 거주지·국적 데이터) | `sub1.md` 5.5. 답에 따라 주석·규칙 수정 |
| 5 | 월별 자동 갱신 | 보류 중. 재개하면 정정 추적 로그를 함께 검토 |
