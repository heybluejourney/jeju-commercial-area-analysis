-- sub5 테이블 정의 (마이그레이션): 제주지역 물가지수 동향, 소비자동향조사, 카드 이용금액
-- python database/migrate.py up 으로 적용한다. 적용된 파일은 수정하지 말고 새 마이그레이션 파일을 추가한다.
-- 데이터는 backend/collectors/sub5/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).
--
-- ※ sub5_card_amount_monthly 는 sub4 가 쓰는 「시간대별 카드 이용금액 현황」과 같은 원본이다.
--    sub4 적재가 만들어지면 한쪽으로 합치거나 이 테이블 대신 sub4 테이블을 참조하도록 정리한다(확인 필요).


-- [sub5] 제주지역 물가지수 (연 단위) -----------------------------------------
CREATE TABLE sub5_price_index_yearly (
    year              CHAR(4)       PRIMARY KEY CHECK (year ~ '^[0-9]{4}$'),
    consumer_price    NUMERIC(12,5) NOT NULL,
    living_price      NUMERIC(12,5) NOT NULL,
    fresh_food_price  NUMERIC(12,5) NOT NULL,
    base_note         VARCHAR(20)   NOT NULL,
    data_date         DATE          NOT NULL
);

COMMENT ON TABLE sub5_price_index_yearly IS '제주지역 물가지수 동향 (연 평균, 2020년=100). 제주연구원, 공공데이터포털 15051469';
COMMENT ON COLUMN sub5_price_index_yearly.year IS '연도 (YYYY, 기본 키)';
COMMENT ON COLUMN sub5_price_index_yearly.consumer_price IS '소비자물가지수';
COMMENT ON COLUMN sub5_price_index_yearly.living_price IS '생활물가지수';
COMMENT ON COLUMN sub5_price_index_yearly.fresh_food_price IS '신선식품지수';
COMMENT ON COLUMN sub5_price_index_yearly.base_note IS '기준 표기 (예: 2020년=100%)';
COMMENT ON COLUMN sub5_price_index_yearly.data_date IS '데이터 기준 일자';


-- [sub5] 소비자동향조사 (월 단위, 세로형) -------------------------------------
-- 값이 없는 달(결측)은 행이 없다.
CREATE TABLE sub5_consumer_survey_monthly (
    year_month  CHAR(6)       NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    category    VARCHAR(40)   NOT NULL,
    indicator   VARCHAR(40)   NOT NULL,
    region      VARCHAR(10)   NOT NULL,
    stat_type   VARCHAR(20)   NOT NULL CHECK (stat_type IN ('원자료', '전기대비증감', '전기대비증감률')),
    value       NUMERIC(10,2) NOT NULL,
    PRIMARY KEY (year_month, indicator, region, stat_type)
);

COMMENT ON TABLE sub5_consumer_survey_monthly IS '소비자동향조사(한국은행, 지역별) 월별 지표: 월 × 지표 × 통계종류';
COMMENT ON COLUMN sub5_consumer_survey_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub5_consumer_survey_monthly.category IS '지표 분류 (경제인식조사, 소비자심리지수 등)';
COMMENT ON COLUMN sub5_consumer_survey_monthly.indicator IS '지표명 (예: 현재생활형편CSI, 소비자심리지수)';
COMMENT ON COLUMN sub5_consumer_survey_monthly.region IS '지역 (제주)';
COMMENT ON COLUMN sub5_consumer_survey_monthly.stat_type IS '통계종류 (원자료, 전기대비증감, 전기대비증감률)';
COMMENT ON COLUMN sub5_consumer_survey_monthly.value IS '값 (CSI는 100 기준, 증감률은 %)';


-- [sub5] 카드 이용금액 (월 단위) ---------------------------------------------
CREATE TABLE sub5_card_amount_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    time_type       VARCHAR(10) NOT NULL CHECK (time_type IN ('밤', '오전', '점심', '오후', '저녁')),
    user_type       VARCHAR(10) NOT NULL,
    age_range       VARCHAR(10) NOT NULL,
    amount_million  BIGINT      NOT NULL CHECK (amount_million >= 0),
    PRIMARY KEY (year_month, time_type, user_type, age_range)
);

COMMENT ON TABLE sub5_card_amount_monthly IS '시간대별 카드 이용금액 현황(제주데이터허브): 월 × 시간대 × 이용자 유형 × 연령대. 제주 전체, 명목 금액';
COMMENT ON COLUMN sub5_card_amount_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub5_card_amount_monthly.time_type IS '시간대 (밤, 오전, 점심, 오후, 저녁)';
COMMENT ON COLUMN sub5_card_amount_monthly.user_type IS '이용자 유형 (제주도민, 내국인, 법인, 중국, 일본, 동남아, 기타외국)';
COMMENT ON COLUMN sub5_card_amount_monthly.age_range IS '연령대 (10대~70대 이상, 알수없음)';
COMMENT ON COLUMN sub5_card_amount_monthly.amount_million IS '이용금액 (백만원)';
