-- sub3 테이블 정의 (마이그레이션): 상가(상권)정보 점포 수 (읍면동 × 업종)
-- 소상공인시장진흥공단 상가(상권)정보, 공공데이터포털 15012005. 설계: docs/01_서비스기획_아키텍처설계서/sub3_DB_ERD.md
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
-- python database/migrate.py up 으로 적용한다.
-- 데이터는 backend/collectors/sub3/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).
--
-- 읍면동 코드표는 만들지 않고 팀 공통 common_region 을 참조한다 (202612101123__common__create_region.sql).
-- 상가정보의 adongCd(8자리)는 common_region.adm_dong_code8 이고, 가공 단계에서 10자리 adm_dong_code 로 바꿔 둔다.
-- 점포 원본(sub3_store)은 지도·개별 점포 표시를 넣을 때 새 마이그레이션으로 추가한다.


-- [sub3] 수집 기준월 ------------------------------------------------------------
CREATE TABLE sub3_snapshot (
    year_month       CHAR(6)      PRIMARY KEY CHECK (year_month ~ '^[0-9]{6}$'),
    collected_at     TIMESTAMP    NOT NULL,
    total_count      INTEGER      NOT NULL CHECK (total_count >= 0),
    duplicate_count  INTEGER      NOT NULL CHECK (duplicate_count >= 0),
    source_endpoint  VARCHAR(40)  NOT NULL,
    CHECK (duplicate_count <= total_count)
);

COMMENT ON TABLE sub3_snapshot IS '상가(상권)정보 수집 기준월. 기준월은 항상 최신 단일 스냅샷이며 과거 시점은 조회할 수 없다';
COMMENT ON COLUMN sub3_snapshot.year_month IS '상가정보 기준연월 (YYYYMM, 기본 키)';
COMMENT ON COLUMN sub3_snapshot.collected_at IS '수집 시각 (meta.json 의 collectedAt)';
COMMENT ON COLUMN sub3_snapshot.total_count IS '원본 총 건수 (중복 포함). 적재 검증에 사용';
COMMENT ON COLUMN sub3_snapshot.duplicate_count IS '중복 점포로 집계에서 뺀 건수. SUM(store_count) + duplicate_count = total_count';
COMMENT ON COLUMN sub3_snapshot.source_endpoint IS '수집 엔드포인트 (storeListInDong)';


-- [sub3] 업종 코드표 ------------------------------------------------------------
-- 소분류를 기본 키로 두고 중·대분류와 화면 묶음, 분석 구분을 같은 행에 둔다 (247행, 비정규화).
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

COMMENT ON TABLE sub3_industry IS '업종 코드표: 소상공인 업종 분류(소분류·중분류·대분류) + 화면 업종 묶음 + 분석 구분. 점포가 없는 소분류도 포함 (247행)';
COMMENT ON COLUMN sub3_industry.scls_code IS '업종 소분류 코드 (indsSclsCd, 기본 키). 예: G21502';
COMMENT ON COLUMN sub3_industry.scls_name IS '업종 소분류 이름 (indsSclsNm)';
COMMENT ON COLUMN sub3_industry.mcls_code IS '업종 중분류 코드 (indsMclsCd). 예: G215';
COMMENT ON COLUMN sub3_industry.mcls_name IS '업종 중분류 이름 (indsMclsNm)';
COMMENT ON COLUMN sub3_industry.lcls_code IS '업종 대분류 코드 (indsLclsCd). 예: G2';
COMMENT ON COLUMN sub3_industry.lcls_name IS '업종 대분류 이름 (indsLclsNm). 음식, 소매, 숙박 등 10개';
COMMENT ON COLUMN sub3_industry.view_code IS '화면 업종 묶음 코드: 대분류 코드와 같고, 여행사(N10501)·자동차 대여업(N10901)만 N1G';
COMMENT ON COLUMN sub3_industry.view_name IS '화면 업종 묶음 이름: 대분류 이름과 같고, N1G 만 여행·렌터카';
COMMENT ON COLUMN sub3_industry.segment IS '분석 구분: general 일반 상권형, specialized 전문·사무서비스형. 쏠림 지수는 구분 안에서 계산. view_code 하나는 segment 하나에만 속한다';


-- [sub3] 읍면동 × 업종 점포 수 (중심 테이블) --------------------------------------
CREATE TABLE sub3_store_count (
    year_month     CHAR(6)     NOT NULL REFERENCES sub3_snapshot (year_month),
    adm_dong_code  CHAR(10)    NOT NULL REFERENCES common_region (adm_dong_code),
    scls_code      VARCHAR(10) NOT NULL REFERENCES sub3_industry (scls_code),
    store_count    INTEGER     NOT NULL CHECK (store_count > 0),
    PRIMARY KEY (year_month, adm_dong_code, scls_code)
);

-- 기본 키는 읍면동별 조회에 쓰이므로, 업종별로 동네 순위를 볼 때를 위한 인덱스
CREATE INDEX idx_sub3_store_count_scls ON sub3_store_count (year_month, scls_code, adm_dong_code);

COMMENT ON TABLE sub3_store_count IS '상가(상권)정보 점포 수: 기준월 × 읍면동 × 업종 소분류. 중복 점포는 뺐고, 점포가 없는 조합은 행이 없다';
COMMENT ON COLUMN sub3_store_count.year_month IS '상가정보 기준연월 (YYYYMM)';
COMMENT ON COLUMN sub3_store_count.adm_dong_code IS '읍면동 행정동 코드 10자리 (common_region)';
COMMENT ON COLUMN sub3_store_count.scls_code IS '업종 소분류 코드 (sub3_industry)';
COMMENT ON COLUMN sub3_store_count.store_count IS '점포 수 (1 이상, 중복 점포 제외). 영업 중으로 가정한 등록 점포 수';
