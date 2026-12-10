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
