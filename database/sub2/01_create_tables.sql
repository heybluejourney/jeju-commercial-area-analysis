-- sub2 테이블 정의
-- 다시 실행하면 sub2 테이블과 뷰를 지우고 새로 만든다. 다른 주제 테이블은 건드리지 않는다.
-- 데이터는 backend/collectors/sub2/load.py 로 적재한다 (load.py 가 이 파일을 먼저 실행한다).
--
-- ※ [sub1 담당] 표시 테이블·뷰 안내
--    BC카드 개인/업종별 데이터와 그 소비 분석은 sub1 담당이다.
--    sub1 데이터 병합 전에 sub2 쪽에서 미리 만들어 본 것이라 지우지 않고 남겨 둔다.
--    sub1과 병합할 때 sub1 테이블과 비교한 뒤, 중복되면 정리하거나 sub1 DDL로 옮긴다.
--    [sub1 결합]: sub1 데이터(BC카드 소비)와 sub2 데이터(내비 도착)를 합친 뷰
--    [공통 후보]: sub1·sub2가 함께 쓰는 코드표
--    sub2 테이블: sub2_nav_arrival_monthly (내비 도착), sub2_dining_* (도민 외식)

DROP VIEW IF EXISTS sub2_dong_visit_spend;
DROP TABLE IF EXISTS sub2_dining_price_monthly;
DROP TABLE IF EXISTS sub2_dining_spend_monthly;
DROP TABLE IF EXISTS sub2_dining_menu_industry;
DROP TABLE IF EXISTS sub2_dining_industry;
DROP TABLE IF EXISTS sub2_survey_daily_goods;  -- 사회조사 생활필수품은 쓰지 않기로 함. 예전 DB에 남은 테이블 정리용
DROP TABLE IF EXISTS sub2_nav_arrival_monthly;
DROP TABLE IF EXISTS sub2_card_spend_monthly;
DROP TABLE IF EXISTS sub2_dong_code;


-- [공통 후보] 읍면동 코드표 -------------------------------------------------
-- sub1(카드)과 sub2(내비)가 같은 읍면동 단위를 쓰므로 병합 시 database/init/ 공통 코드 테이블로 옮길 후보
CREATE TABLE sub2_dong_code (
    dong_code       VARCHAR(7)  PRIMARY KEY,
    dong_name       VARCHAR(20) NOT NULL UNIQUE,
    nav_dong_code   VARCHAR(8)  NOT NULL UNIQUE,
    skt_dong_code   VARCHAR(10) NOT NULL UNIQUE,
    sigungu_name    VARCHAR(10) NOT NULL,
    region_name     VARCHAR(20) NOT NULL,
    exclude_reason  TEXT
);

COMMENT ON TABLE sub2_dong_code IS '제주 읍면동 코드표 (카드·내비·SKT 코드 매핑)';
COMMENT ON COLUMN sub2_dong_code.dong_code IS '읍면동 코드 7자리 (BC카드 기준, 기본 키)';
COMMENT ON COLUMN sub2_dong_code.dong_name IS '읍면동명';
COMMENT ON COLUMN sub2_dong_code.nav_dong_code IS '내비게이션 데이터 읍면동 코드 8자리 (= dong_code × 10)';
COMMENT ON COLUMN sub2_dong_code.skt_dong_code IS 'SKT 유동인구 행정동 코드 10자리 (읍면동명으로 매칭)';
COMMENT ON COLUMN sub2_dong_code.sigungu_name IS '시군구명 (제주시, 서귀포시)';
COMMENT ON COLUMN sub2_dong_code.region_name IS '권역명 (제주시 동지역·동부·서부, 서귀포시 동지역·동부·서부)';
COMMENT ON COLUMN sub2_dong_code.exclude_reason IS '지수 계산 제외 사유. NULL 이면 포함';


-- [sub1 담당] 카드 소비 (BC카드 개인/업종별) --------------------------------
CREATE TABLE sub2_card_spend_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    dong_code       VARCHAR(7)  NOT NULL REFERENCES sub2_dong_code (dong_code),
    visitor_type    VARCHAR(10) NOT NULL CHECK (visitor_type IN ('도민', '내국인 관광객', '외국인 관광객')),
    industry_name   VARCHAR(20) NOT NULL CHECK (industry_name IN ('소매업', '음식점업', '숙박업', '예술스포츠여가업', '기타서비스업')),
    spend_amount    BIGINT      NOT NULL CHECK (spend_amount >= 0),
    use_count       INTEGER     NOT NULL CHECK (use_count >= 0),
    PRIMARY KEY (year_month, dong_code, visitor_type, industry_name)
);

COMMENT ON TABLE sub2_card_spend_monthly IS 'BC카드 개인 소비: 월 × 읍면동 × 방문객 유형 × 업종';
COMMENT ON COLUMN sub2_card_spend_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub2_card_spend_monthly.visitor_type IS '방문객 유형 (도민, 내국인 관광객, 외국인 관광객)';
COMMENT ON COLUMN sub2_card_spend_monthly.industry_name IS '업종 대분류 5개';
COMMENT ON COLUMN sub2_card_spend_monthly.spend_amount IS '소비금액 (원)';
COMMENT ON COLUMN sub2_card_spend_monthly.use_count IS '이용건수';


-- [sub2] 내비게이션 도착 (유입) ---------------------------------------------
CREATE TABLE sub2_nav_arrival_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    dong_code       VARCHAR(7)  NOT NULL REFERENCES sub2_dong_code (dong_code),
    visitor_type    VARCHAR(10) NOT NULL CHECK (visitor_type IN ('도민', '내국인 관광객')),
    arrival_count   INTEGER     NOT NULL CHECK (arrival_count >= 0),
    PRIMARY KEY (year_month, dong_code, visitor_type)
);

COMMENT ON TABLE sub2_nav_arrival_monthly IS '내비게이션 도착: 월 × 읍면동 × 방문객 유형 (내비 관광객 = 내국인 관광객)';
COMMENT ON COLUMN sub2_nav_arrival_monthly.arrival_count IS '도착 수 (내비 이용자 표본이므로 실제 방문자 수가 아님)';


-- [sub1 결합] 도착·소비 결합 뷰: 내비 도착(sub2) + BC카드 소비(sub1) ---------
-- 도착 1건당 소비는 내국인 관광객만 계산한다.
-- 도민은 생활권 안에서 내비 없이 다녀 도착이 적게 잡히므로 지수가 부풀려진다.
CREATE VIEW sub2_dong_visit_spend AS
WITH spend AS (
    SELECT year_month, dong_code, visitor_type,
           SUM(spend_amount) AS spend_amount,
           SUM(use_count) AS use_count
    FROM sub2_card_spend_monthly
    GROUP BY year_month, dong_code, visitor_type
)
SELECT s.year_month,
       s.dong_code,
       d.dong_name,
       d.region_name,
       s.visitor_type,
       n.arrival_count,
       s.spend_amount,
       s.use_count,
       CASE
           WHEN s.visitor_type = '내국인 관광객' AND n.arrival_count > 0
               THEN ROUND(s.spend_amount::NUMERIC / n.arrival_count)
       END AS spend_per_arrival,
       d.exclude_reason
FROM spend s
JOIN sub2_dong_code d ON d.dong_code = s.dong_code
LEFT JOIN sub2_nav_arrival_monthly n
    ON n.year_month = s.year_month
   AND n.dong_code = s.dong_code
   AND n.visitor_type = s.visitor_type;

COMMENT ON VIEW sub2_dong_visit_spend IS '월 × 읍면동 × 방문객 유형 도착·소비 결합. spend_per_arrival 은 내국인 관광객만 값이 있음';


-- [sub2] 도민 외식: 음식점 세부업종 코드표 ----------------------------------
CREATE TABLE sub2_dining_industry (
    industry_code   VARCHAR(5)  PRIMARY KEY,
    industry_name   VARCHAR(50) NOT NULL UNIQUE
);

COMMENT ON TABLE sub2_dining_industry IS '음식점 세부업종 코드표 (한국표준산업분류 기준 19개)';
COMMENT ON COLUMN sub2_dining_industry.industry_code IS '업종코드 (원본 그대로. 제과점업은 원본이 4자리 5615)';
COMMENT ON COLUMN sub2_dining_industry.industry_name IS '세부업종명';


-- [sub2] 도민 외식: 월별 세부업종 소비 -------------------------------------
CREATE TABLE sub2_dining_spend_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    industry_code   VARCHAR(5)  NOT NULL REFERENCES sub2_dining_industry (industry_code),
    spend_amount    BIGINT      NOT NULL CHECK (spend_amount >= 0),
    PRIMARY KEY (year_month, industry_code)
);

COMMENT ON TABLE sub2_dining_spend_monthly IS '도민·개인 음식점 소비: 월 × 세부업종 (제주 전체, 지역 구분 없음)';
COMMENT ON COLUMN sub2_dining_spend_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub2_dining_spend_monthly.spend_amount IS '소비금액 (원)';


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
