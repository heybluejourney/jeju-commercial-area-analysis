-- sub1 테이블 정의 (마이그레이션): 지역별(읍면동) 도민·내국인 관광객·외국인 관광객 소비 동향
-- python database/migrate.py up 으로 적용한다. 적용된 파일은 수정하지 말고 새 마이그레이션 파일을 추가한다.
-- 데이터는 backend/collectors/sub1/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).
-- 가공 규칙·품질 결정: backend/collectors/sub1/preprocess.py, docs/01_서비스기획_아키텍처설계서/sub1.md
--
-- ※ sub1_region 은 팀 공통 읍면동 코드표가 생기면 그쪽을 참조하도록 바꾼다 (sub1.md Q13, CLAUDE.md 확인 필요 18번).


-- [sub1] 읍면동 코드표 (43개) -------------------------------------------------
CREATE TABLE sub1_region (
    adm_dong_code  CHAR(10)     PRIMARY KEY CHECK (adm_dong_code ~ '^50[0-9]{8}$'),
    bc_emd_code    CHAR(7)      NOT NULL UNIQUE CHECK (bc_emd_code ~ '^39[0-9]{5}$'),
    sigungu_name   VARCHAR(10)  NOT NULL CHECK (sigungu_name IN ('제주시', '서귀포시')),
    emd_name       VARCHAR(20)  NOT NULL UNIQUE,
    area_name      VARCHAR(20)  NOT NULL CHECK (area_name IN (
                       '제주시 동지역', '제주시 동부지역', '제주시 서부지역',
                       '서귀포시 동지역', '서귀포시 동부지역', '서귀포시 서부지역'))
);

COMMENT ON TABLE sub1_region IS '읍면동 코드표 43개: 행정동 코드 ↔ 제주관광빅데이터플랫폼(BC카드) 코드, 시군구, 권역';
COMMENT ON COLUMN sub1_region.adm_dong_code IS '행정동 코드 10자리 (행정안전부, 기본 키). 상가정보(sub3) 8자리 코드는 이 코드의 앞 8자리';
COMMENT ON COLUMN sub1_region.bc_emd_code IS 'BC카드 소비 원본의 읍면동 코드 7자리 (제주관광빅데이터플랫폼). 내비(sub2) 8자리는 이 코드 뒤에 0 을 붙인 값으로 추정';
COMMENT ON COLUMN sub1_region.sigungu_name IS '시군구 (제주시, 서귀포시)';
COMMENT ON COLUMN sub1_region.emd_name IS '읍면동명';
COMMENT ON COLUMN sub1_region.area_name IS '권역 (제공처 구분 6개, 공식 생활권 아님). 추자면은 제주시 서부지역';


-- [sub1] BC카드 소비 (월 × 관광객구분 × 읍면동 × 업종) ---------------------------
-- 원본은 같은 키가 거주 시·도별·국적별로 나뉘어 있어 합산해 넣는다. 원본에 없는 조합은 행이 없다(0 으로 채우지 않음).
CREATE TABLE sub1_card_consumption_monthly (
    year_month        CHAR(6)      NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    visitor_type      VARCHAR(10)  NOT NULL CHECK (visitor_type IN ('도민', '내국인 관광객', '외국인 관광객')),
    adm_dong_code     CHAR(10)     NOT NULL REFERENCES sub1_region (adm_dong_code),
    industry_name     VARCHAR(20)  NOT NULL CHECK (industry_name IN (
                          '소매업', '음식점업', '숙박업', '기타서비스업', '예술스포츠여가업')),
    use_count         BIGINT       NOT NULL CHECK (use_count >= 1),
    amount            BIGINT       NOT NULL CHECK (amount >= 1),
    source_row_count  INTEGER      NOT NULL CHECK (source_row_count >= 1),
    quality_flag      VARCHAR(10)  CHECK (quality_flag IN ('outlier')),
    PRIMARY KEY (year_month, visitor_type, adm_dong_code, industry_name)
);

CREATE INDEX sub1_card_consumption_monthly_region_idx
    ON sub1_card_consumption_monthly (adm_dong_code, year_month);

COMMENT ON TABLE sub1_card_consumption_monthly IS 'BC카드 개인 결제 소비: 월 × 관광객구분 × 읍면동(가맹점 소재지) × 업종. 제주관광빅데이터플랫폼, 2020-01 ~ 2026-09';
COMMENT ON COLUMN sub1_card_consumption_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub1_card_consumption_monthly.visitor_type IS '관광객구분 (도민, 내국인 관광객, 외국인 관광객). 제공처 정의, 외국인은 국내 체류 외국인 포함 가능';
COMMENT ON COLUMN sub1_card_consumption_monthly.adm_dong_code IS '가맹점 소재 읍면동 행정동 코드 (sub1_region)';
COMMENT ON COLUMN sub1_card_consumption_monthly.industry_name IS '업종 대분류 5개. 외국인 숙박업은 고액 복합 결제가 섞였을 수 있음';
COMMENT ON COLUMN sub1_card_consumption_monthly.use_count IS '이용건수 (원본 행 합산). 30건 미만은 순위 계산 제외, 10건 미만은 건당 금액·증감률 미표시';
COMMENT ON COLUMN sub1_card_consumption_monthly.amount IS '소비금액 (원, 원본 행 합산)';
COMMENT ON COLUMN sub1_card_consumption_monthly.source_row_count IS '합친 원본 행 수 (도민 1, 내국인 최대 16, 외국인 최대 105)';
COMMENT ON COLUMN sub1_card_consumption_monthly.quality_flag IS '품질 표시. outlier = 단발성·장기 고액 의심(R14). 값은 그대로이며 순위·최고/최저·급증 문구에서만 제외';


-- [sub1] 방문객 (월 × 읍면동) --------------------------------------------------
CREATE TABLE sub1_visitors_monthly (
    year_month         CHAR(6)   NOT NULL CHECK (year_month ~ '^20[0-9]{2}(0[1-9]|1[0-2])$'),
    adm_dong_code      CHAR(10)  NOT NULL REFERENCES sub1_region (adm_dong_code),
    domestic_visitors  INTEGER   NOT NULL CHECK (domestic_visitors >= 1),
    foreign_visitors   INTEGER   NOT NULL CHECK (foreign_visitors >= 0),
    total_visitors     INTEGER   NOT NULL,
    PRIMARY KEY (year_month, adm_dong_code),
    CHECK (total_visitors = domestic_visitors + foreign_visitors)
);

COMMENT ON TABLE sub1_visitors_monthly IS '읍면동별 방문객 추정치 (SKT 통신 기반, 연인원·읍면동 간 중복 포함). 사람 수가 아니므로 "1인당" 지표에 쓰지 않음. 2020-01 ~ 2026-09';
COMMENT ON COLUMN sub1_visitors_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub1_visitors_monthly.adm_dong_code IS '읍면동 행정동 코드 (sub1_region)';
COMMENT ON COLUMN sub1_visitors_monthly.domestic_visitors IS '내국인 방문객 추정치 (연인원)';
COMMENT ON COLUMN sub1_visitors_monthly.foreign_visitors IS '외국인 방문객 추정치 (연인원)';
COMMENT ON COLUMN sub1_visitors_monthly.total_visitors IS '총 방문객 = 내국인 + 외국인';
