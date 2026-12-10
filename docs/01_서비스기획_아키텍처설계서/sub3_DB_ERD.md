# sub3 DB 설계서 (ERD)

- 작성일: 2026-12-09
- 대상: sub3 점포·경쟁 강도 (소상공인시장진흥공단 상가(상권)정보)
- 상위 문서: `sub3.md`(주제 설계), `00_공통설계서.md` 5.3 DB 설계 원칙
- 상태: **제안**. 아직 마이그레이션 파일을 만들지 않았고, 팀과 합의하지 않았습니다. `⚠️ 확인 필요`는 확정 전 항목입니다.

---

## 1. 목적과 범위

화면(`frontend/pages/sub3.html`)이 보여 주는 지표를 DB에서 바로 집계할 수 있게 테이블을 설계합니다.

| 화면 요소 | 필요한 집계 |
| --- | --- |
| 점포 수 KPI, 업종별 막대 | 조건(시·군, 읍면동)별 업종 대·중분류 점포 수 |
| 읍면동 순위 | 읍면동별 점포 수 |
| 히트맵 | 읍면동 × 업종 대분류 점포 수 → 동네 안 비중 |
| 경쟁 쏠림 지수 | 입지계수 = (동네 안 업종 비중) ÷ (제주 전체 업종 비중) |

화면은 **개별 점포를 보여 주지 않습니다.** 모든 지표가 "읍면동 × 업종"의 점포 수로 계산되므로, 점포 원본 행(59,100건)이 아니라 집계 테이블을 기본으로 둡니다.

## 2. 원본 데이터 특성 (설계 근거)

`data/raw/sub3/stores_jeju.jsonl`(기준월 `202609`)을 확인한 결과입니다.

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 점포 수 | 59,100건 (제주시 42,347 / 서귀포시 16,753). `bizesId` 중복 없음 | 적재 검증 합계로 사용 |
| 행정동 코드 `adongCd` | 8자리, 43개, 이름과 1:1(이름 중복 없음). 앞 5자리가 시군구 코드(`50110` 제주시, `50130` 서귀포시) | 읍면동 코드표의 기본 키로 사용 |
| 업종 계층 | 대분류 10 → 중분류 74 → 소분류 245. 소분류 코드마다 중·대분류가 하나로 정해짐(충돌 0건) | 소분류만 기본 키로 두고 상위 분류를 같은 행에 둠 |
| 집계 행 수 | (읍면동, 소분류) 조합 6,101개, (읍면동, 중분류) 조합 2,570개 | 집계 테이블이 작아 별도 인덱스·파티션 불필요 |
| 좌표 | `lon`, `lat` 결측 0건 | 점포 원본을 적재한다면 지도 표시 가능 |
| 기준월 | 항상 최신 단일 스냅샷, 과거 시점 조회 불가 | 기준월 컬럼을 두되 기본은 단일 스냅샷 |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 집계 테이블 `sub3_store_count`(읍면동 × 소분류)를 중심으로 한다 | 화면 지표가 모두 이 단위의 합으로 계산됨. 중분류·대분류는 합산으로 구함 |
| 2 | 읍면동·업종 코드표를 분리한다 | 이름·상위 분류를 집계 행마다 반복 저장하지 않고, 다른 주제와 코드로 결합하기 위함 |
| 3 | 기준월(`year_month`)을 키에 포함한다 | 매월 수집해 누적하면 추이로 확장 가능. 단일 스냅샷으로 시작해도 구조는 바뀌지 않음 |
| 4 | 점포 개별 행(`sub3_store`)은 **선택** 테이블로 분리한다 | 지금 화면에 필요 없고, 상호·주소를 적재하는 부담이 있음. 지도 기능을 넣을 때 추가 |
| 5 | 점포가 0개인 조합은 행을 만들지 않는다 | 6,101행이면 충분. 비중 계산 시 없는 행은 0으로 취급 |
| 6 | 소분류 코드표는 상위 분류를 비정규화해 한 테이블로 둔다 | 계층이 완전히 일관되고(충돌 0건) 245행뿐이라 조인이 단순해짐 |

## 4. ERD

```mermaid
erDiagram
    sub3_snapshot ||--o{ sub3_store_count : "기준월"
    sub3_dong ||--o{ sub3_store_count : "읍면동"
    sub3_industry ||--o{ sub3_store_count : "업종(소분류)"

    sub3_snapshot {
        char6 year_month PK "기준연월 YYYYMM"
        timestamp collected_at "수집 시각"
        int total_count "원본 총 건수 (검증용)"
        varchar source_endpoint "수집 엔드포인트"
    }
    sub3_dong {
        char8 adong_code PK "행정동 코드"
        varchar adong_name "읍면동 이름"
        char5 signgu_code "시군구 코드"
        varchar signgu_name "시군구 이름"
    }
    sub3_industry {
        varchar scls_code PK "업종 소분류 코드"
        varchar scls_name "소분류 이름"
        varchar mcls_code "중분류 코드"
        varchar mcls_name "중분류 이름"
        varchar lcls_code "대분류 코드"
        varchar lcls_name "대분류 이름"
    }
    sub3_store_count {
        char6 year_month PK, FK "기준연월"
        char8 adong_code PK, FK "행정동 코드"
        varchar scls_code PK, FK "업종 소분류 코드"
        int store_count "점포 수 (1 이상)"
    }
```

### 4.1 선택 테이블 (지도·개별 점포 표시를 넣을 때)

```mermaid
erDiagram
    sub3_dong ||--o{ sub3_store : "읍면동"
    sub3_industry ||--o{ sub3_store : "업종(소분류)"
    sub3_snapshot ||--o{ sub3_store : "기준월"

    sub3_store {
        char6 year_month PK, FK "기준연월"
        varchar bizes_id PK "상가업소번호"
        varchar bizes_name "상호명"
        varchar branch_name "지점명"
        char8 adong_code FK "행정동 코드"
        varchar scls_code FK "업종 소분류 코드"
        varchar road_address "도로명주소"
        numeric lon "경도"
        numeric lat "위도"
    }
```

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `sub3_`, 기준연월은 sub5와 같은 `year_month CHAR(6)`을 씁니다.

### 5.1 `sub3_snapshot` 수집 기준월

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 상가정보 기준연월 (`YYYYMM`) |
| `collected_at` | TIMESTAMP | N | | 수집 시각 (`meta.json`의 `collectedAt`) |
| `total_count` | INTEGER | N | | 원본 총 건수 (`totalCount`). 적재 검증에 사용 |
| `source_endpoint` | VARCHAR(40) | N | | 수집 엔드포인트 (`storeListInDong`) |

### 5.2 `sub3_dong` 읍면동 코드표

| 컬럼 | 타입 | NULL | 키 | 원본 필드 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `adong_code` | CHAR(8) | N | PK | `adongCd` | 행정동 코드 (예: `50130530`) |
| `adong_name` | VARCHAR(20) | N | | `adongNm` | 읍면동 이름 |
| `signgu_code` | CHAR(5) | N | | `signguCd` | 시군구 코드 (`50110` 제주시, `50130` 서귀포시) |
| `signgu_name` | VARCHAR(10) | N | | `signguNm` | 시군구 이름 |

- 43행. `adong_name`은 현재 데이터에서 유일하지만 키로 쓰지 않습니다(행정동 개편 시 중복될 수 있음).

### 5.3 `sub3_industry` 업종 코드표

| 컬럼 | 타입 | NULL | 키 | 원본 필드 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `scls_code` | VARCHAR(10) | N | PK | `indsSclsCd` | 소분류 코드 (예: `G21502`) |
| `scls_name` | VARCHAR(40) | N | | `indsSclsNm` | 소분류 이름 |
| `mcls_code` | VARCHAR(10) | N | | `indsMclsCd` | 중분류 코드 (예: `G215`) |
| `mcls_name` | VARCHAR(40) | N | | `indsMclsNm` | 중분류 이름 |
| `lcls_code` | VARCHAR(10) | N | | `indsLclsCd` | 대분류 코드 (예: `G2`) |
| `lcls_name` | VARCHAR(20) | N | | `indsLclsNm` | 대분류 이름 (음식, 소매, 숙박 등 10개) |

- 소분류 245행 중 점포가 있는 소분류는 245개 전부입니다.
- 코드표는 `collect.py`가 저장한 업종 목록 3종(`largeUpjongList.json` 등) 또는 점포 원본에서 만듭니다. 점포 원본에서 만들면 점포가 없는 업종은 빠집니다. ⚠️ 확인 필요

### 5.4 `sub3_store_count` 읍면동 × 업종 점포 수 (중심 테이블)

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK, FK → `sub3_snapshot` | 기준연월 |
| `adong_code` | CHAR(8) | N | PK, FK → `sub3_dong` | 행정동 코드 |
| `scls_code` | VARCHAR(10) | N | PK, FK → `sub3_industry` | 업종 소분류 코드 |
| `store_count` | INTEGER | N | | 점포 수. `CHECK (store_count > 0)` |

- 현재 6,101행, `store_count` 합계 59,100.
- 기본 키가 `(year_month, adong_code, scls_code)`라서 읍면동별 조회는 기본 키 인덱스를 씁니다. 업종별로 동네 순위를 볼 때를 위해 `(year_month, scls_code, adong_code)` 인덱스를 추가합니다(행 수가 적어 필수는 아님).

### 5.5 `sub3_store` 점포 원본 (선택)

| 컬럼 | 타입 | NULL | 키 | 원본 필드 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK, FK → `sub3_snapshot` | 기준연월 |
| `bizes_id` | VARCHAR(30) | N | PK | `bizesId` |
| `bizes_name` | VARCHAR(100) | N | | `bizesNm` |
| `branch_name` | VARCHAR(50) | Y | | `brchNm` (빈 문자열은 NULL) |
| `adong_code` | CHAR(8) | N | FK → `sub3_dong` | `adongCd` |
| `scls_code` | VARCHAR(10) | N | FK → `sub3_industry` | `indsSclsCd` |
| `road_address` | VARCHAR(200) | Y | | `rdnmAdr` |
| `lon`, `lat` | NUMERIC(10,7) | N | | `lon`, `lat` |

- 지도 표시 같은 기능이 생길 때만 만듭니다. 만들면 `sub3_store_count`는 이 테이블의 집계와 항상 같아야 합니다(적재 검증 항목).

## 6. DDL 초안

마이그레이션 파일은 `python database/migrate.py new sub3 create_tables`로 만들어 아래 내용을 넣습니다. 적용된 파일은 수정하지 않고 새 파일을 추가합니다.

```sql
-- [sub3] 상가(상권)정보 점포 수 (읍면동 × 업종). 소상공인시장진흥공단, 공공데이터포털 15012005
-- 데이터는 backend/collectors/sub3/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).

CREATE TABLE sub3_snapshot (
    year_month       CHAR(6)      PRIMARY KEY CHECK (year_month ~ '^[0-9]{6}$'),
    collected_at     TIMESTAMP    NOT NULL,
    total_count      INTEGER      NOT NULL CHECK (total_count >= 0),
    source_endpoint  VARCHAR(40)  NOT NULL
);

CREATE TABLE sub3_dong (
    adong_code   CHAR(8)     PRIMARY KEY CHECK (adong_code ~ '^[0-9]{8}$'),
    adong_name   VARCHAR(20) NOT NULL,
    signgu_code  CHAR(5)     NOT NULL,
    signgu_name  VARCHAR(10) NOT NULL
);

CREATE TABLE sub3_industry (
    scls_code  VARCHAR(10) PRIMARY KEY,
    scls_name  VARCHAR(40) NOT NULL,
    mcls_code  VARCHAR(10) NOT NULL,
    mcls_name  VARCHAR(40) NOT NULL,
    lcls_code  VARCHAR(10) NOT NULL,
    lcls_name  VARCHAR(20) NOT NULL
);

CREATE TABLE sub3_store_count (
    year_month   CHAR(6)     NOT NULL REFERENCES sub3_snapshot (year_month),
    adong_code   CHAR(8)     NOT NULL REFERENCES sub3_dong (adong_code),
    scls_code    VARCHAR(10) NOT NULL REFERENCES sub3_industry (scls_code),
    store_count  INTEGER     NOT NULL CHECK (store_count > 0),
    PRIMARY KEY (year_month, adong_code, scls_code)
);

CREATE INDEX idx_sub3_store_count_scls ON sub3_store_count (year_month, scls_code, adong_code);

COMMENT ON TABLE sub3_store_count IS '상가(상권)정보 점포 수: 기준월 × 읍면동 × 업종 소분류. 점포가 없는 조합은 행이 없다';
COMMENT ON COLUMN sub3_store_count.year_month IS '상가정보 기준연월 (YYYYMM)';
COMMENT ON COLUMN sub3_store_count.adong_code IS '행정동 코드 (8자리)';
COMMENT ON COLUMN sub3_store_count.scls_code IS '업종 소분류 코드';
COMMENT ON COLUMN sub3_store_count.store_count IS '점포 수 (1 이상)';
-- 나머지 테이블·컬럼 COMMENT 도 sub5 마이그레이션처럼 한국어로 추가한다.
```

## 7. 적재 흐름

```
data/raw/sub3/stores_jeju.jsonl  ──preprocess.py──▶  data/processed/sub3/*.csv  ──load.py──▶  PostgreSQL
```

| 단계 | 처리 |
| --- | --- |
| `preprocess.py` | 점포 원본을 (`adongCd`, `indsSclsCd`)로 묶어 개수를 센다. 코드표 두 개(읍면동, 업종)와 `meta.json`을 기준월 행으로 변환 |
| `load.py` | 코드표 → 기준월 → 점포 수 순서로 적재(외래 키 순서). 자기 주제 테이블을 비운 뒤 다시 채운다 |
| 검증 | 아래 8장 기준으로 행 수·합계를 확인하고 어긋나면 실패 처리 |

**누적 정책**: 기본은 단일 스냅샷입니다. 비우기 규칙(`load.py`는 자기 주제 테이블을 비우고 다시 채움)에 따라 매번 전부 교체합니다. 월별 추이를 보려면 비우는 대신 해당 `year_month` 행만 지우고 다시 넣는 방식으로 바꿔야 합니다. ⚠️ 확인 필요

## 8. 적재 검증 기준 (2026-09 스냅샷, 실제 원본으로 확인한 값)

| 검증 | 기대값 |
| --- | --- |
| `sub3_store_count` 행 수 | 6,101 |
| `sub3_store_count.store_count` 합계 | 59,100 (= `sub3_snapshot.total_count`) |
| 시군구별 합계 | 제주시 42,347 / 서귀포시 16,753 |
| `sub3_dong` 행 수 | 43 |
| `sub3_industry` 행 수 / 점포가 있는 소분류 수 | 245 / 245 |
| 대분류별 합계 | 음식 19,368 / 소매 12,497 / 숙박 7,700 / 수리·개인 5,124 / 과학·기술 4,295 / 시설관리·임대 3,222 / 교육 2,930 / 예술·스포츠 1,899 / 부동산 1,684 / 보건의료 381 |

## 9. 조회 쿼리와 API 대응

| API(`sub3.md` 5.1) | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub3/options` | 시군구·읍면동 목록, 업종 대분류 목록 | `sub3_dong`, `sub3_industry` |
| `GET /api/sub3/summary` | 업종 구성, 읍면동 순위, 히트맵, 쏠림 지수 | `sub3_store_count` + 코드표 |
| `GET /api/sub3/insight`, `POST /api/sub3/chat` | `summary`와 같은 집계값(`calc_summary`)을 프롬프트에 넣음 | 위와 동일 |

**업종 대분류별 점포 수** (조건: 시군구, 읍면동은 `WHERE`에 추가)
```sql
SELECT i.lcls_name, SUM(c.store_count) AS stores
FROM sub3_store_count c
JOIN sub3_industry i ON i.scls_code = c.scls_code
JOIN sub3_dong d ON d.adong_code = c.adong_code
WHERE c.year_month = :ym
  AND (:signgu IS NULL OR d.signgu_name = :signgu)
GROUP BY i.lcls_name
ORDER BY stores DESC;
```

**경쟁 쏠림 지수(입지계수) 상위** (전체 업종 기준, 점포 100개 미만 제외)
```sql
WITH cell AS (
    SELECT c.adong_code, i.lcls_name, SUM(c.store_count) AS n
    FROM sub3_store_count c
    JOIN sub3_industry i ON i.scls_code = c.scls_code
    WHERE c.year_month = :ym
    GROUP BY c.adong_code, i.lcls_name
),
dong_total AS (SELECT adong_code, SUM(n) AS n FROM cell GROUP BY adong_code),
ind_total  AS (SELECT lcls_name,  SUM(n) AS n FROM cell GROUP BY lcls_name),
grand      AS (SELECT SUM(n) AS n FROM cell)
SELECT d.adong_name, cell.lcls_name, cell.n,
       ROUND((cell.n * 1.0 / dt.n) / (it.n * 1.0 / g.n), 2) AS lq
FROM cell
JOIN dong_total dt ON dt.adong_code = cell.adong_code
JOIN ind_total  it ON it.lcls_name  = cell.lcls_name
JOIN sub3_dong  d  ON d.adong_code  = cell.adong_code
CROSS JOIN grand g
WHERE cell.n >= :min_n
ORDER BY lq DESC
LIMIT 8;
```
- 실제 원본을 집계한 표로 실행해 확인했습니다(전체 업종, `:min_n = 100`): 도두동 시설관리·임대 3.22, 한경면 숙박 3.20, 대륜동 과학·기술 3.19, 구좌읍 숙박 3.05, 용담2동 시설관리·임대 2.91. 화면 시안의 값과 같고, 노형동 음식은 0.90입니다.
- 제주 전체 지수를 비교 기준으로 쓰므로 `ind_total`, `grand`는 시·군 필터와 상관없이 **제주 전체**에서 구합니다(시·군을 골라도 기준은 제주 평균). 필터를 적용하려면 `dong_total`과 최종 `JOIN`에만 시군구 조건을 추가합니다.
- 업종을 고르면 `min_n`을 30으로 낮추고 해당 대분류만 남깁니다.

**히트맵(동네 안 업종 비중)** 은 위 `cell`과 `dong_total`로 `n / dong_total.n`을 구합니다. 점포가 없는 칸은 행이 없으므로 서비스 계층에서 0으로 채웁니다.

## 10. 다른 주제와의 연계

| 주제 | 연계 방법 | 문제 |
| --- | --- | --- |
| sub1·sub2 | 읍면동 **매핑표**로 결합 (결정) | sub1·sub2의 읍면동 코드 체계와 `adong_code`(행정동 코드)가 다를 수 있어 매핑표를 만든다. 이름 기준 초안 + 수동 보정. 매핑표를 둘 테이블·위치는 아래 확인 필요 1번 |
| 공통 코드표 | `sub3_dong`을 공통 읍면동 코드표 후보로 검토 | 공통설계서 5.3은 `sub2_dong_code`를 후보로 적고 있음. 한 곳으로 합칠지 결정 필요 ⚠️ |

## 11. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | 읍면동 코드 매핑표의 위치 | 매핑은 하기로 결정. 대응표를 `sub3_dong`에 컬럼으로 둘지, 별도 공통 코드표로 둘지 |
| 2 | 점포 원본(`sub3_store`) 적재 여부 | 지도·개별 점포 표시를 넣을 때만 필요 |
| 3 | 누적 정책 | 단일 스냅샷 교체(기본) vs 월별 누적. 2주 일정에서는 단일 스냅샷을 권장 |
| 4 | 업종 코드표 출처 | 업종 목록 3종 vs 점포 원본(점포 없는 업종 누락 여부) |
| 5 | 행정동 개편 대응 | 기준월마다 행정동 코드가 바뀌면 코드표에 이력이 필요. 단일 스냅샷에서는 무관 |
| 6 | ✅ 쏠림 지수 제외 기준(100/30개)은 설정 값으로 분리 | 쿼리의 `:min_n`은 설정에서 읽은 값을 바인딩한다. 상세는 `sub3.md` 3.2 |
