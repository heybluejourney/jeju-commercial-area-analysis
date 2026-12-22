# sub3 DB 설계서 (ERD)

- 작성일: 2026-12-09, 수정: 2026-12-17 (12-10 공통 코드표 `common_region` 채택·중복 점포 제외·업종 구분 반영, 12-11 마이그레이션 적용·적재, 12-17 확인 필요 항목 확정 반영)
- 대상: sub3 점포·경쟁 강도 (소상공인시장진흥공단 상가(상권)정보)
- 상위 문서: `sub3.md`(주제 설계), `00_공통설계서.md` 5.3 DB 설계 원칙
- 상태: **적용 완료**. `202612110926__sub3__create_tables.sql`로 공용 DB에 테이블을 만들었고 `load.py`로 적재했습니다(`common_region`은 `202612101123__common__create_region.sql`). 선택 테이블 `sub3_store`는 만들지 않았습니다(5.5절). `⚠️ 확인 필요`는 확정 전 항목입니다.

---

## 1. 목적과 범위

화면(`frontend/pages/sub3.html`)이 보여 주는 지표를 DB에서 바로 집계할 수 있게 테이블을 설계합니다.

| 화면 요소 | 필요한 집계 |
| --- | --- |
| 점포 수 KPI, 업종별 막대 | 조건(시·군, 읍면동)별 업종 묶음·중분류 점포 수 |
| 읍면동 순위 | 읍면동별 점포 수 |
| 히트맵 | 읍면동 × 업종 묶음 점포 수 → 동네 안 비중 (분석 구분 안에서) |
| 경쟁 쏠림 지수 | 입지계수 = (동네 안 업종 비중) ÷ (제주 전체 업종 비중), **분석 구분(segment)별로 계산** |

화면은 **개별 점포를 보여 주지 않습니다.** 모든 지표가 "읍면동 × 업종"의 점포 수로 계산되므로, 점포 원본 행이 아니라 집계 테이블을 기본으로 둡니다.

## 2. 원본 데이터 특성 (설계 근거)

`data/raw/sub3/stores_jeju.jsonl`(기준월 `202609`)을 확인하고, `backend/collectors/sub3/preprocess.py`로 가공한 결과입니다.

| 항목 | 확인 결과 | 설계에 주는 영향 |
| --- | --- | --- |
| 원본 점포 수 | 59,100건 (제주시 42,347 / 서귀포시 16,753). `bizesId` 중복 없음 | `sub3_snapshot.total_count`로 보관 |
| 중복 점포 | 이름·지점명·필지·층·호·업종 소분류가 모두 같은 **412행**(마스킹 이름은 그대로 비교, `업소명없음` 53건은 판정 제외, 업종만 다른 겸업 등록은 둘 다 셈) | 집계에서만 제외하고 `sub3_snapshot.duplicate_count`로 보관. 집계 합계는 58,688(제주시 42,055 / 서귀포시 16,633) |
| 영업 상태 | 원본에 컬럼 없음 | **모든 점포를 영업 중으로 가정**(결정). 점포 수는 그 가정에서 나온 값 |
| 행정동 코드 `adongCd` | 8자리, 43개, 이름과 1:1. 앞 5자리가 시군구 코드. `common_region`의 `adm_dong_code8`와 43개 모두 코드·이름·시군구 일치 | 읍면동 코드표를 따로 만들지 않고 `common_region`을 참조 |
| 업종 계층 | 코드표 대분류 10 → 중분류 75 → 소분류 247. 점포가 있는 소분류는 245개(`I20601`, `M10499`는 점포 없음). 소분류 코드마다 중·대분류가 하나로 정해짐(충돌 0건) | 소분류만 기본 키로 두고 상위 분류를 같은 행에 둠 |
| 업종 기준 | 소상공인 업종 분류(`inds*Cd`). KSIC는 소분류와 1:1이 아니고 대분류와 달라도 정상(예: 인테리어 디자인업 ↔ 내장 목공사업) | KSIC는 집계에 쓰지 않음. 참고용으로도 DB에 넣지 않음 |
| 분석 구분 | 일반 상권형 50,158 / 분리 그룹(전문·사무서비스형) 8,530 | `sub3_industry.segment`로 구분 (3장 결정 8) |
| 집계 행 수 | (읍면동, 소분류) 조합 6,101개. 중복 제외 후에도 같음(중복 때문에 0이 된 조합 없음) | 집계 테이블이 작아 별도 인덱스·파티션 불필요 |
| 좌표 | `lon`, `lat` 결측 0건. 같은 좌표에 점포가 몰린 건물(예: 서호동 `제주유포리아` 321건)이 있고 건물당 100건 이상인 점포가 839건 | 집계는 읍면동 코드로 하므로 영향 없음. 지도용 플래그만 남김(결정 9) |
| 기준월 | 항상 최신 단일 스냅샷, 과거 시점 조회 불가 | 기준월 컬럼을 두되 기본은 단일 스냅샷 |
| 품질 플래그 | `building_coord` 839, `name_masked` 530, `placeholder_name` 53, `floor_suspect` 11, `ksic_missing` 4, `lno_main_missing` 3, `name_whitespace` 2 | 지우지 않고 표시만(결정 10). 점포 원본을 적재할 때 `quality_flags`로 보관 |

## 3. 설계 결정

| # | 결정 | 이유 |
| --- | --- | --- |
| 1 | 집계 테이블 `sub3_store_count`(읍면동 × 소분류)를 중심으로 한다 | 화면 지표가 모두 이 단위의 합으로 계산됨. 중분류·대분류는 합산으로 구함 |
| 2 | 읍면동 코드표는 **팀 공통 `common_region`을 쓴다**. `sub3_dong`은 만들지 않는다 (2026-12-10 결정) | sub1이 `sub1_region`을 없애고 `common_region`으로 바꾼 것과 같은 방식. sub3의 8자리 코드는 `adm_dong_code8`로 이미 연결되어 있어 변환이 필요 없음 |
| 3 | 업종 코드표 `sub3_industry`는 상위 분류를 비정규화해 한 테이블로 둔다 | 계층이 완전히 일관되고(충돌 0건) 247행뿐이라 조인이 단순해짐 |
| 4 | 기준월(`year_month`)을 키에 포함한다 | 매월 수집해 누적하면 추이로 확장 가능. 단일 스냅샷으로 시작해도 구조는 바뀌지 않음 |
| 5 | 점포 개별 행(`sub3_store`)은 **선택** 테이블로 분리한다 | 지금 화면에 필요 없고, 상호·주소를 적재하는 부담이 있음. 지도 기능을 넣을 때 추가 |
| 6 | 점포가 0개인 조합은 행을 만들지 않는다 | 6,101행이면 충분. 비중 계산 시 없는 행은 0으로 취급 |
| 7 | 중복 점포는 **집계에서만 제외**하고 원본은 지우지 않는다. 제외한 건수는 `sub3_snapshot.duplicate_count`에 보관 | 규칙 위반은 플래그만 단다는 결정과 중복은 제거한다는 결정을 함께 지킴. 검증은 `SUM(store_count) + duplicate_count = total_count` |
| 8 | 점포를 **분석 구분(segment)** 으로 나누고 쏠림 지수는 구분 안에서 계산한다 | 일반 상권형(음식·소매·숙박·수리개인·예술스포츠·교육·여행·렌터카)과 전문·사무서비스형(과학·기술, 시설관리·임대, 부동산, 보건의료)은 경쟁 개념이 다름. 섞어서 비중을 구하면 분리 그룹의 비중이 왜곡됨 |
| 9 | 화면 업종 묶음(`view_code`)을 둔다. 대분류와 같되, 여행사·자동차 대여업만 `여행·렌터카`(`N1G`)로 따로 묶는다 | 두 소분류를 일반 상권으로 옮기면서 대분류 "시설관리·임대"가 두 구분에 걸치기 때문. 묶음 하나는 구분 하나에만 속하게 하면 집계가 깔끔함 |
| 10 | 규칙 위반(마스킹 이름, 대체 이름, 건물 단위 좌표 등)은 지우지 않고 플래그만 단다 | 점포 수를 줄이는 방향이 아니라 플래그 후 판정하는 쪽을 선택(결정) |
| 11 | 건물 단위 좌표는 건물별 점포 수(`building_store_count`)만 저장하고, 지도를 만들 때 건물당 마커 1개로 묶어 표시한다 | 읍면동 집계에는 영향이 없고 좌표를 왜곡하지 않음(결정) |

## 4. ERD

```mermaid
erDiagram
    sub3_snapshot ||--o{ sub3_store_count : "기준월"
    common_region ||--o{ sub3_store_count : "읍면동"
    sub3_industry ||--o{ sub3_store_count : "업종(소분류)"

    sub3_snapshot {
        char6 year_month PK "기준연월 YYYYMM"
        timestamp collected_at "수집 시각"
        int total_count "원본 총 건수 (중복 포함)"
        int duplicate_count "중복으로 집계에서 뺀 건수"
        varchar source_endpoint "수집 엔드포인트"
    }
    common_region {
        char10 adm_dong_code PK "행정동 코드 10자리 (공통 코드표, sub3는 앞 8자리 adm_dong_code8로 연결)"
        varchar emd_name "읍면동 이름"
        varchar sigungu_name "시군구 이름"
    }
    sub3_industry {
        varchar scls_code PK "업종 소분류 코드"
        varchar scls_name "소분류 이름"
        varchar mcls_code "중분류 코드"
        varchar mcls_name "중분류 이름"
        varchar lcls_code "대분류 코드"
        varchar lcls_name "대분류 이름"
        varchar view_code "화면 업종 묶음 코드"
        varchar view_name "화면 업종 묶음 이름"
        varchar segment "분석 구분 general / specialized"
    }
    sub3_store_count {
        char6 year_month PK, FK "기준연월"
        char10 adm_dong_code PK, FK "행정동 코드 (common_region)"
        varchar scls_code PK, FK "업종 소분류 코드"
        int store_count "점포 수 (1 이상, 중복 제외)"
    }
```

`common_region`은 팀 공통 테이블이라 컬럼 일부만 그렸습니다. 전체 정의는 `202612101123__common__create_region.sql`을 봅니다.

### 4.1 선택 테이블 (지도·개별 점포 표시를 넣을 때)

```mermaid
erDiagram
    common_region ||--o{ sub3_store : "읍면동"
    sub3_industry ||--o{ sub3_store : "업종(소분류)"
    sub3_snapshot ||--o{ sub3_store : "기준월"

    sub3_store {
        char6 year_month PK, FK "기준연월"
        varchar bizes_id PK "상가업소번호"
        char10 adm_dong_code FK "행정동 코드 (common_region)"
        varchar scls_code FK "업종 소분류 코드"
        varchar bld_mng_no "건물관리번호"
        numeric lon "경도"
        numeric lat "위도"
        boolean is_duplicate "중복 점포 여부 (집계에서 제외)"
        int building_store_count "같은 건물의 점포 수 (중복 제외)"
        varchar quality_flags "품질 플래그 (; 로 구분)"
    }
```

## 5. 테이블 정의

공통 규칙: 테이블·컬럼은 스네이크케이스, 주제 접두어 `sub3_`, 기준연월은 sub5와 같은 `year_month CHAR(6)`을 씁니다. 읍면동 코드는 sub1과 같은 이름·길이(`adm_dong_code CHAR(10)`)를 씁니다.

### 5.1 `sub3_snapshot` 수집 기준월

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK | 상가정보 기준연월 (`YYYYMM`) |
| `collected_at` | TIMESTAMP | N | | 수집 시각 (`meta.json`의 `collectedAt`) |
| `total_count` | INTEGER | N | | 원본 총 건수 (`totalCount`, 중복 포함). 적재 검증에 사용 |
| `duplicate_count` | INTEGER | N | | 중복 점포로 집계에서 뺀 건수 (현재 412) |
| `source_endpoint` | VARCHAR(40) | N | | 수집 엔드포인트 (`storeListInDong`) |

### 5.2 읍면동 코드표: `common_region` (공통, sub3는 만들지 않음)

- 43행. 행정동 코드 10자리(`adm_dong_code`)가 기본 키이고, 상가정보의 `adongCd`(8자리)는 `adm_dong_code8`와 같습니다.
- `preprocess.py`가 `region.csv`로 8자리를 10자리로 바꿔 `store_count.csv`에 `adm_dong_code`로 씁니다. 코드·이름·시군구가 하나라도 다르면 가공을 멈춥니다(행정구역 개편 감지).
- 시군구·읍면동 이름이 필요한 쿼리는 `common_region`의 `sigungu_name`, `emd_name`을 씁니다.

### 5.3 `sub3_industry` 업종 코드표

| 컬럼 | 타입 | NULL | 키 | 원본 필드 | 설명 |
| --- | --- | --- | --- | --- | --- |
| `scls_code` | VARCHAR(10) | N | PK | `indsSclsCd` | 소분류 코드 (예: `G21502`) |
| `scls_name` | VARCHAR(40) | N | | `indsSclsNm` | 소분류 이름 |
| `mcls_code` | VARCHAR(10) | N | | `indsMclsCd` | 중분류 코드 (예: `G215`) |
| `mcls_name` | VARCHAR(40) | N | | `indsMclsNm` | 중분류 이름 |
| `lcls_code` | VARCHAR(10) | N | | `indsLclsCd` | 대분류 코드 (예: `G2`) |
| `lcls_name` | VARCHAR(20) | N | | `indsLclsNm` | 대분류 이름 (음식, 소매, 숙박 등 10개) |
| `view_code` | VARCHAR(10) | N | | 가공에서 생성 | 화면 업종 묶음 코드. 대분류 코드와 같고, 여행사(`N10501`)·자동차 대여업(`N10901`)만 `N1G` |
| `view_name` | VARCHAR(20) | N | | 가공에서 생성 | 화면 업종 묶음 이름. 대분류 이름과 같고, `N1G`만 `여행·렌터카` |
| `segment` | VARCHAR(12) | N | | 가공에서 생성 | 분석 구분. `general`(일반 상권형) 또는 `specialized`(전문·사무서비스형) |

- 247행(코드표 전체). 점포가 있는 소분류는 245개이고 `I20601`(분류 안된 외국식 음식점)·`M10499`(기타 회계 관련 서비스업)는 점포가 없습니다. 코드표는 `collect.py`가 저장한 `smallUpjongList.json`에서 만들므로 점포 없는 업종도 남습니다(결정: 코드표 전체 사용).
- 구분 기준: 대분류 음식·소매·숙박·수리개인·예술스포츠·교육은 `general`, 과학·기술·시설관리·임대·부동산·보건의료는 `specialized`. 예외로 `N10501`, `N10901`은 `general`입니다.
- **`view_code` 하나는 `segment` 하나에만 속해야 합니다**(적재 검증). 그래서 같은 화면 묶음이 두 구분에 걸치는 일이 없습니다.
- `기타 운송장비 대여업`(`N10999`, 215건)은 일반 상권으로 옮기지 않고 분리 그룹에 둡니다(2026-12-17 확정). 옮기려면 `GENERAL_SMALL_EXCEPTIONS`에 추가하고 `view_code`를 `N1G`로 묶습니다.

### 5.4 `sub3_store_count` 읍면동 × 업종 점포 수 (중심 테이블)

| 컬럼 | 타입 | NULL | 키 | 설명 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK, FK → `sub3_snapshot` | 기준연월 |
| `adm_dong_code` | CHAR(10) | N | PK, FK → `common_region` | 행정동 코드 |
| `scls_code` | VARCHAR(10) | N | PK, FK → `sub3_industry` | 업종 소분류 코드 |
| `store_count` | INTEGER | N | | 중복을 뺀 점포 수. `CHECK (store_count > 0)` |

- 현재 6,101행, `store_count` 합계 58,688(원본 59,100 − 중복 412).
- 기본 키가 `(year_month, adm_dong_code, scls_code)`라서 읍면동별 조회는 기본 키 인덱스를 씁니다. 업종별로 동네 순위를 볼 때를 위해 `(year_month, scls_code, adm_dong_code)` 인덱스를 추가합니다(행 수가 적어 필수는 아님).

### 5.5 `sub3_store` 점포 원본 (선택)

| 컬럼 | 타입 | NULL | 키 | 원본 필드 |
| --- | --- | --- | --- | --- |
| `year_month` | CHAR(6) | N | PK, FK → `sub3_snapshot` | 기준연월 |
| `bizes_id` | VARCHAR(30) | N | PK | `bizesId` |
| `adm_dong_code` | CHAR(10) | N | FK → `common_region` | `adongCd`를 10자리로 변환 |
| `scls_code` | VARCHAR(10) | N | FK → `sub3_industry` | `indsSclsCd` |
| `bld_mng_no` | VARCHAR(30) | N | | `bldMngNo` |
| `lon`, `lat` | NUMERIC(10,7) | N | | `lon`, `lat` |
| `is_duplicate` | BOOLEAN | N | | 중복 점포 여부(집계에서 제외된 행) |
| `building_store_count` | INTEGER | N | | 같은 건물(`bld_mng_no`)의 점포 수(중복 제외) |
| `quality_flags` | VARCHAR(200) | Y | | 품질 플래그를 `;`로 이은 값. 없으면 NULL |

- 지도 표시 같은 기능이 생길 때만 만듭니다. 만들면 `sub3_store_count`는 이 테이블에서 `is_duplicate = false`인 행의 집계와 항상 같아야 합니다(적재 검증 항목).
- 현재 `stores_quality.csv`에는 상호명·지점명·도로명주소가 없습니다. 개별 점포 정보를 화면에 보여 주려면 `preprocess.py`의 출력에 컬럼을 추가해야 합니다.
- 지도에서는 건물(`bld_mng_no`)당 마커 1개로 묶어 점포 수를 크기로 표현합니다(결정 11). 건물 단위로 볼 기준(`BUILDING_MIN_STORES`, 초기값 100)은 지도를 만들 때 분포를 보고 조정합니다.

## 6. DDL

아래는 `202612110926__sub3__create_tables.sql`의 핵심 내용입니다(`migrate.py`로 만들어 적용, 2026-12-22부터 Alembic 리비전 `202612110926`이 실행). 전체 COMMENT는 실제 파일을 봅니다. `common_region`은 `202612101123__common__create_region.sql`에서 먼저 만들어지므로 그 뒤에 적용됩니다. 적용된 파일은 수정하지 않고 새 파일을 추가합니다.

```sql
-- [sub3] 상가(상권)정보 점포 수 (읍면동 × 업종). 소상공인시장진흥공단, 공공데이터포털 15012005
-- 읍면동 코드표는 팀 공통 common_region 을 쓴다 (202612101123__common__create_region.sql).
-- 데이터는 backend/collectors/sub3/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).

CREATE TABLE sub3_snapshot (
    year_month       CHAR(6)      PRIMARY KEY CHECK (year_month ~ '^[0-9]{6}$'),
    collected_at     TIMESTAMP    NOT NULL,
    total_count      INTEGER      NOT NULL CHECK (total_count >= 0),
    duplicate_count  INTEGER      NOT NULL CHECK (duplicate_count >= 0),
    source_endpoint  VARCHAR(40)  NOT NULL,
    CHECK (duplicate_count <= total_count)
);

CREATE TABLE sub3_industry (
    scls_code  VARCHAR(10) PRIMARY KEY,
    scls_name  VARCHAR(40) NOT NULL,
    mcls_code  VARCHAR(10) NOT NULL,
    mcls_name  VARCHAR(40) NOT NULL,
    lcls_code  VARCHAR(10) NOT NULL,
    lcls_name  VARCHAR(20) NOT NULL,
    view_code  VARCHAR(10) NOT NULL,
    view_name  VARCHAR(20) NOT NULL,
    segment    VARCHAR(12) NOT NULL CHECK (segment IN ('general', 'specialized'))
);

CREATE TABLE sub3_store_count (
    year_month     CHAR(6)     NOT NULL REFERENCES sub3_snapshot (year_month),
    adm_dong_code  CHAR(10)    NOT NULL REFERENCES common_region (adm_dong_code),
    scls_code      VARCHAR(10) NOT NULL REFERENCES sub3_industry (scls_code),
    store_count    INTEGER     NOT NULL CHECK (store_count > 0),
    PRIMARY KEY (year_month, adm_dong_code, scls_code)
);

CREATE INDEX idx_sub3_store_count_scls ON sub3_store_count (year_month, scls_code, adm_dong_code);

COMMENT ON TABLE sub3_store_count IS '상가(상권)정보 점포 수: 기준월 × 읍면동 × 업종 소분류. 중복 점포는 뺐고, 점포가 없는 조합은 행이 없다';
COMMENT ON COLUMN sub3_store_count.year_month IS '상가정보 기준연월 (YYYYMM)';
COMMENT ON COLUMN sub3_store_count.adm_dong_code IS '읍면동 행정동 코드 10자리 (common_region)';
COMMENT ON COLUMN sub3_store_count.scls_code IS '업종 소분류 코드';
COMMENT ON COLUMN sub3_store_count.store_count IS '점포 수 (1 이상, 중복 점포 제외)';
COMMENT ON COLUMN sub3_snapshot.total_count IS '원본 총 건수 (중복 포함)';
COMMENT ON COLUMN sub3_snapshot.duplicate_count IS '중복 점포로 집계에서 뺀 건수. SUM(store_count) + duplicate_count = total_count';
COMMENT ON COLUMN sub3_industry.view_code IS '화면 업종 묶음 코드: 대분류 코드와 같고, 여행사·자동차 대여업만 N1G';
COMMENT ON COLUMN sub3_industry.segment IS '분석 구분: general 일반 상권형, specialized 전문·사무서비스형. 쏠림 지수는 구분 안에서 계산';
-- 나머지 테이블·컬럼 COMMENT 도 sub5 마이그레이션처럼 한국어로 추가한다.
```

## 7. 적재 흐름

```
data/raw/sub3/stores_jeju.jsonl  ──preprocess.py──▶  data/processed/sub3/*.csv  ──load.py──▶  PostgreSQL
```

| 단계 | 처리 |
| --- | --- |
| `preprocess.py` (작성·실행 완료) | 읍면동 코드·이름을 `common/region.csv`와 대조 → 중복 점포 표시 → (`adm_dong_code`, `scls_code`)로 묶어 점포 수 계산. 출력 `store_count.csv`(6,101행), `industry.csv`(247행), `stores_quality.csv`(59,100행) |
| `load.py` (작성·적재 완료, 2026-12-11) | 기준월 → 업종 코드표 → 점포 수 순서로 적재(외래 키 순서). 자기 주제 테이블을 비운 뒤 다시 채운다. 읍면동 코드표는 `common_region`이 이미 있으므로 적재하지 않는다 |
| 검증 | 아래 8장 기준으로 행 수·합계를 확인하고 어긋나면 실패 처리(`load.py`가 수행) |

**누적 정책**: 기본은 단일 스냅샷입니다. 비우기 규칙(`load.py`는 자기 주제 테이블을 비우고 다시 채움)에 따라 매번 전부 교체합니다. 월별 추이를 보려면 비우는 대신 해당 `year_month` 행만 지우고 다시 넣는 방식으로 바꿔야 합니다(2026-12-17 단일 스냅샷 교체로 확정).

## 8. 적재 검증 기준 (2026-09 스냅샷, 가공 결과로 확인한 값)

| 검증 | 기대값 |
| --- | --- |
| `sub3_store_count` 행 수 | 6,101 |
| `store_count` 합계 | 58,688 |
| 합계 + `duplicate_count` | 58,688 + 412 = 59,100 (= `sub3_snapshot.total_count`) |
| 시군구별 합계 | 제주시 42,055 / 서귀포시 16,633 (중복 제외 후) |
| `common_region` 행 수 | 43 (sub3 집계에 쓰인 읍면동도 43) |
| `sub3_industry` 행 수 / 점포가 있는 소분류 수 | 247 / 245 |
| 구분별 합계 | `general` 50,158 / `specialized` 8,530 |
| `view_code` 하나가 `segment` 하나에만 속함 | `SELECT view_code FROM sub3_industry GROUP BY view_code HAVING COUNT(DISTINCT segment) > 1` 결과 0행 |

**업종 묶음별 합계** (중복 제외)

| 구분 | 업종 묶음 (`view_name`) | 점포 수 |
| --- | --- | --- |
| general | 음식 | 19,232 |
| general | 소매 | 12,399 |
| general | 숙박 | 7,630 |
| general | 수리·개인 | 5,105 |
| general | 교육 | 2,924 |
| general | 예술·스포츠 | 1,879 |
| general | 여행·렌터카 | 989 |
| specialized | 과학·기술 | 4,246 |
| specialized | 시설관리·임대(여행·렌터카 제외) | 2,225 |
| specialized | 부동산 | 1,679 |
| specialized | 보건의료 | 380 |

## 9. 조회 쿼리와 API 대응

| API(`sub3.md` 5.1) | 쿼리 | 사용 테이블 |
| --- | --- | --- |
| `GET /api/sub3/options` | 시군구·읍면동 목록, 업종 묶음·구분 목록 | `common_region`, `sub3_industry` |
| `GET /api/sub3/summary` | 업종 구성, 읍면동 순위, 히트맵, 쏠림 지수. **분석 구분(`segment`)을 조건으로 받음**(기본 `general`) | `sub3_store_count` + 코드표 |
| `GET /api/sub3/insight`, `POST /api/sub3/chat` | `summary`와 같은 집계값(`calc_summary`)을 프롬프트에 넣음 | 위와 동일 |

`segment` 조건은 API(`sub3.md` 5.1)에 반영되어 있습니다(기본 `general`).

**업종 묶음별 점포 수** (조건: 구분, 시군구. 읍면동은 `WHERE`에 추가)
```sql
SELECT i.view_name, SUM(c.store_count) AS stores
FROM sub3_store_count c
JOIN sub3_industry i ON i.scls_code = c.scls_code
JOIN common_region r ON r.adm_dong_code = c.adm_dong_code
WHERE c.year_month = :ym
  AND i.segment = :segment
  AND (:sigungu IS NULL OR r.sigungu_name = :sigungu)
GROUP BY i.view_name
ORDER BY stores DESC;
```

**경쟁 쏠림 지수(입지계수) 상위**: 분모를 **선택한 구분 안에서만** 구합니다.
```sql
WITH cell AS (
    SELECT c.adm_dong_code, i.view_code, i.view_name, SUM(c.store_count) AS n
    FROM sub3_store_count c
    JOIN sub3_industry i ON i.scls_code = c.scls_code
    WHERE c.year_month = :ym
      AND i.segment = :segment
    GROUP BY c.adm_dong_code, i.view_code, i.view_name
),
dong_total AS (SELECT adm_dong_code, SUM(n) AS n FROM cell GROUP BY adm_dong_code),
view_total AS (SELECT view_code,     SUM(n) AS n FROM cell GROUP BY view_code),
grand      AS (SELECT SUM(n) AS n FROM cell)
SELECT r.emd_name, cell.view_name, cell.n,
       ROUND((cell.n * 1.0 / dt.n) / (vt.n * 1.0 / g.n), 2) AS lq
FROM cell
JOIN dong_total dt ON dt.adm_dong_code = cell.adm_dong_code
JOIN view_total vt ON vt.view_code     = cell.view_code
JOIN common_region r ON r.adm_dong_code = cell.adm_dong_code
CROSS JOIN grand g
WHERE cell.n >= :min_n
ORDER BY lq DESC
LIMIT 10;
```
- 같은 정의로 가공 결과(`data/processed/sub3/*.csv`)를 계산한 값입니다. DB 적재(2026-12-11)는 `load.py`가 행 수, 합계(58,688 + 412 = 59,100), 구분별 점포 수(`general` 50,158, `specialized` 8,530)를 확인했습니다. 아래 쏠림 지수 1위 값은 API `summary`의 `concentration[0]`과 같음을 확인했습니다(일반 상권형 용담2동 5.41, 전문·사무서비스형 우도면 3.67, 2026-12-17).
  - 일반 상권형(`:min_n = 100`): 용담2동 여행·렌터카 5.41, 연동 여행·렌터카 3.05, 한경면 숙박 3.00, 구좌읍 숙박 2.85, 일도1동 소매 2.58. 노형동 음식은 37.0% ÷ 38.3% = 0.96입니다.
  - 전문·사무서비스형(`:min_n = 30`): 우도면 시설관리·임대 3.67(44건), 노형동 보건의료 2.49(94건), 도두동 시설관리·임대 1.95(31건), 용담2동 시설관리·임대 1.84, 용담1동 시설관리·임대 1.76.
  - 초기 문서·화면 시안의 값(도두동 시설관리·임대 3.22, 노형동 음식 0.90 등)은 전체 업종을 한 분모로 계산한 값이라 위 값으로 바뀌었고, `sub3.md`와 화면(API 연동)에도 반영했습니다.
- 제주 전체 지수를 비교 기준으로 쓰므로 `view_total`, `grand`는 시·군 필터와 상관없이 **제주 전체(선택한 구분 안)** 에서 구합니다(시·군을 골라도 기준은 제주 평균). 필터를 적용하려면 `dong_total`과 최종 `JOIN`에만 시군구 조건을 추가합니다.
- **제외 기준(`:min_n`)은 구분별로 다르게 둡니다**: 점포 수가 적은 분리 그룹은 같은 기준을 쓰면 대부분 빠지기 때문입니다. 읍면동 × 업종 묶음 칸 기준으로 보면 다음과 같습니다.

| 구분 | 전체 업종 보기 | 업종을 고른 경우 | 근거(칸 수, 가공 결과) |
| --- | --- | --- | --- |
| general | 100개 (초기값 유지) | 30개 (초기값 유지) | 298칸 중 100 이상 120칸(40%), 30 이상 216칸(72%) |
| specialized | **30개** | **10개** | 165칸 중 100 이상 20칸(12%), 30 이상 77칸(47%), 10 이상 128칸(78%) |

- 위 네 값은 설정 값으로 분리합니다(`sub3.md` 3.2). 보건의료는 점포 380건이라 30 이상인 칸이 2개뿐이므로, 업종을 골랐을 때(10개 기준)도 해석에 주의합니다.

**히트맵(동네 안 업종 비중)** 은 위 `cell`과 `dong_total`로 `n / dong_total.n`을 구합니다(구분 안에서의 비중). 점포가 없는 칸은 행이 없으므로 서비스 계층에서 0으로 채웁니다.

## 10. 다른 주제와의 연계

| 주제 | 연계 방법 | 비고 |
| --- | --- | --- |
| sub1 SKT 방문객 | `sub1_visitors_monthly.adm_dong_code`(10자리, FK → `common_region`)로 직접 조인 | 변환 불필요. 읍면동 43개 코드·이름이 sub3와 모두 같음. 3,483행(2020-01~2026-09) |
| sub1 BC카드 소비 | `sub1_card_consumption_monthly.adm_dong_code`(10자리, FK → `common_region`)로 직접 조인 | 원본 7자리 코드는 sub1 `preprocess.py`가 `common_region.ijto_code7`로 10자리로 바꿔 적재. 48,598행(2020-01~2026-09). sub5도 이 테이블을 읽기만 함 |
| sub2 내비게이션 | `common_region.ijto_code8` | 내비 8자리 코드 43개와 일치 확인(sub2, 2026-12-10) |
| 공통 코드표 | `common_region`(결정). `sub3_dong`은 만들지 않음 | `CLAUDE.md` 확인 필요 18번과 같은 방향 |

## 11. 확인 필요 목록

| # | 항목 | 비고 |
| --- | --- | --- |
| 1 | ✅ 읍면동 코드표는 `common_region` 사용 | `sub3_dong`은 만들지 않고 `sub3_store_count`가 `common_region`을 FK로 참조 |
| 2 | ✅ 점포 원본(`sub3_store`) 적재 여부 | 지도를 만들지 않으므로 적재하지 않음(2026-12-17 확정). 만든다면 건물당 마커 1개로 묶어 표시 |
| 3 | ✅ 누적 정책 | 단일 스냅샷 교체로 확정(2026-12-17) |
| 4 | ✅ 업종 코드표 출처 | 코드표 전체(247행) 사용. 점포가 없는 소분류 2개도 남음 |
| 5 | 행정동 개편 대응 | 기준월마다 행정동 코드가 바뀌면 `common_region`에 이력이 필요. 단일 스냅샷에서는 무관. 가공은 코드·이름이 코드표와 다르면 멈춤 |
| 6 | ✅ 쏠림 지수 제외 기준은 설정 값으로 분리 | 쿼리의 `:min_n`은 설정에서 읽은 값을 바인딩. 구분별로 다름(general 100/30, specialized 30/10). 상세는 9장, `sub3.md` 3.2 |
| 7 | ✅ 쏠림 지수·히트맵·API의 구분(`segment`) 반영 | `sub3.md` 3.2·5.1, 화면, `calc_summary` 모두 구분 단위로 반영 완료(2026-12-11). 화면은 구분 선택 상자로 구현 |
| 8 | ✅ 화면 라벨 | 분리 그룹에는 "시설관리·임대(여행·렌터카 제외)", 일반 상권에는 "여행·렌터카"로 표기(추천안 반영). `view_name`을 그대로 쓰면 됨 |
| 9 | ✅ `기타 운송장비 대여업`(215건) 구분 | 분리 그룹 유지(2026-12-17 확정) |
| 10 | ✅ `미정` 이름 2건 | 중복 판정에 그대로 둠(2026-12-17 확정) |
| 11 | ✅ 건물 단위 좌표 기준(`BUILDING_MIN_STORES` = 100) | 현재 839건이 `building_coord`. 지도는 만들지 않으며, 만든다면 이 기준 사용(2026-12-17 확정) |
