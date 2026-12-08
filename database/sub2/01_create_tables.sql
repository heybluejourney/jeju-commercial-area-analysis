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
--    sub2 테이블: sub2_nav_arrival_monthly (내비 도착), sub2_survey_daily_goods, sub2_dining_* (도민 외식)

DROP VIEW IF EXISTS sub2_dong_visit_spend;
DROP TABLE IF EXISTS sub2_dining_price_monthly;
DROP TABLE IF EXISTS sub2_dining_spend_monthly;
DROP TABLE IF EXISTS sub2_dining_menu_industry;
DROP TABLE IF EXISTS sub2_dining_industry;
DROP TABLE IF EXISTS sub2_survey_daily_goods;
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


-- [sub2] 사회조사 생활필수품 ------------------------------------------------
CREATE TABLE sub2_survey_daily_goods (
    survey_year     SMALLINT     NOT NULL,
    group_type      VARCHAR(20)  NOT NULL,
    group_name      VARCHAR(30)  NOT NULL,
    place_name      VARCHAR(30)  NOT NULL,
    usage_rate      NUMERIC(5,1),
    visit_count     NUMERIC(6,2),
    purchase_cost   NUMERIC(8,2),
    expected_cost   NUMERIC(8,2),
    PRIMARY KEY (survey_year, group_type, group_name, place_name)
);

COMMENT ON TABLE sub2_survey_daily_goods IS '제주 사회조사 생활필수품 구매장소별 이용률·이용횟수·구매비용';
COMMENT ON COLUMN sub2_survey_daily_goods.group_type IS '응답자 그룹 구분 (전체, 권역별, 소득별, 연령별 등)';
COMMENT ON COLUMN sub2_survey_daily_goods.group_name IS '응답자 그룹명 (예: 제주시 동지역, 40~49세)';
COMMENT ON COLUMN sub2_survey_daily_goods.place_name IS '구매 장소 (중소형 슈퍼마켓 및 편의점, 대형마트, 전통시장, TV홈쇼핑, 인터넷쇼핑몰, 기타)';
COMMENT ON COLUMN sub2_survey_daily_goods.usage_rate IS '이용률 (%)';
COMMENT ON COLUMN sub2_survey_daily_goods.visit_count IS '월평균 이용횟수 (회)';
COMMENT ON COLUMN sub2_survey_daily_goods.purchase_cost IS '이용자 기준 월평균 구매비용 (만 원). 장소끼리 더하면 안 됨';
COMMENT ON COLUMN sub2_survey_daily_goods.expected_cost IS '응답자 전체 기준 추정 지출 = 이용률/100 × 구매비용 (만 원). 보고서 값이 아닌 추정치';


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
    industry_code   VARCHAR(5)  NOT NULL REFERENCES sub2_dining_industry (industry_code),
    mapping_note    TEXT
);

COMMENT ON TABLE sub2_dining_menu_industry IS '외식물가 메뉴 → 음식점 세부업종 연결표. 한국표준산업분류 기준 제안안 (팀 확정 전)';
COMMENT ON COLUMN sub2_dining_menu_industry.mapping_note IS '연결 근거 (판단이 갈릴 수 있는 메뉴만 기록)';


-- [sub2] 도민 외식: 월별 외식물가 ------------------------------------------
CREATE TABLE sub2_dining_price_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    region_name     VARCHAR(10) NOT NULL,
    menu_name       VARCHAR(20) NOT NULL REFERENCES sub2_dining_menu_industry (menu_name),
    price           INTEGER     NOT NULL CHECK (price > 0),
    PRIMARY KEY (year_month, region_name, menu_name)
);

COMMENT ON TABLE sub2_dining_price_monthly IS '외식물가: 월 × 메뉴 가격';
COMMENT ON COLUMN sub2_dining_price_monthly.region_name IS '지역 (현재 제주만 있음)';
COMMENT ON COLUMN sub2_dining_price_monthly.price IS '가격 (원)';
