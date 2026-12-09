-- sub2 외식물가를 행안부 원본(월 × 시도 16개 × 메뉴 9개)으로 바꾸고, 사회조사 생활필수품 테이블을 없앤다.
-- 202612090001__sub2__create_tables.sql 이후 변경분이다. 적용된 파일은 수정하지 않는다.
--
-- 1. 사회조사 생활필수품은 쓰지 않기로 해서 테이블을 지운다.
-- 2. 외식물가 연결표에 행안부 품목 코드(menu_code)를 더한다.
-- 3. 외식물가에 시도 코드(region_code)를 더하고 기본 키를 시도 코드 기준으로 바꾼다.
-- 두 외식물가 테이블은 load.py 가 매번 비우고 다시 채우므로, 지우고 새로 만든다.
-- 적용 후 python backend/collectors/sub2/load.py 로 다시 적재한다.

DROP TABLE IF EXISTS sub2_survey_daily_goods;

DROP TABLE sub2_dining_price_monthly;
DROP TABLE sub2_dining_menu_industry;


-- [sub2] 도민 외식: 외식물가 메뉴 → 세부업종 연결표 -------------------------
CREATE TABLE sub2_dining_menu_industry (
    menu_name       VARCHAR(20) PRIMARY KEY,
    menu_code       CHAR(2)     NOT NULL UNIQUE,
    industry_code   VARCHAR(5)  NOT NULL REFERENCES sub2_dining_industry (industry_code),
    mapping_note    TEXT
);

COMMENT ON TABLE sub2_dining_menu_industry IS '외식물가 메뉴 → 음식점 세부업종 연결표. 한국표준산업분류 기준 제안안 (팀 확정 전)';
COMMENT ON COLUMN sub2_dining_menu_industry.menu_name IS '메뉴명 (행안부 외식비 품목명 그대로)';
COMMENT ON COLUMN sub2_dining_menu_industry.menu_code IS '행안부 하모니시스템 품목 코드 (BA~BI)';
COMMENT ON COLUMN sub2_dining_menu_industry.mapping_note IS '연결 근거 (판단이 갈릴 수 있는 메뉴만 기록)';


-- [sub2] 도민 외식: 월별 외식물가 ------------------------------------------
CREATE TABLE sub2_dining_price_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    region_code     CHAR(7)     NOT NULL,
    region_name     VARCHAR(20) NOT NULL,
    menu_name       VARCHAR(20) NOT NULL REFERENCES sub2_dining_menu_industry (menu_name),
    price           INTEGER     NOT NULL CHECK (price > 0),
    PRIMARY KEY (year_month, region_code, menu_name)
);

CREATE INDEX ON sub2_dining_price_monthly (region_name, menu_name, year_month);

COMMENT ON TABLE sub2_dining_price_monthly IS '외식물가: 월 × 시도 × 메뉴 가격 (행정안전부 지방물가정보 개인서비스 외식비, 원출처 국가데이터처, 2026-01~)';
COMMENT ON COLUMN sub2_dining_price_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub2_dining_price_monthly.region_code IS '시도 코드 (행안부 하모니시스템, 제주 6490000)';
COMMENT ON COLUMN sub2_dining_price_monthly.region_name IS '시도명 (16개, 세종은 충남에 포함). 조사 대상처가 시도마다 달라 시도 간 비교는 참고용';
COMMENT ON COLUMN sub2_dining_price_monthly.price IS '가격 (원)';
