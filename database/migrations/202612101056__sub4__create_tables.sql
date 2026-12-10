-- sub4 테이블 정의 (마이그레이션): 시간대·연령대별 카드 이용금액, 월별 공휴일 수
-- python database/migrate.py up 으로 적용한다. 적용된 파일은 수정하지 말고 새 마이그레이션 파일을 추가한다.
-- 데이터는 backend/collectors/sub4/load.py 로 적재한다 (load.py 는 테이블을 만들지 않고 비운 뒤 채운다).
--
-- ※ sub4_card_time_monthly 는 sub5 도 조회한다(실질 소비 계산). 컬럼을 바꿀 때는 sub5 담당자와 먼저 맞춘다.


-- [sub4] 시간대·연령대별 카드 이용금액 (월 단위) ------------------------------
CREATE TABLE sub4_card_time_monthly (
    year_month      CHAR(6)     NOT NULL CHECK (year_month ~ '^[0-9]{6}$'),
    time_type       VARCHAR(5)  NOT NULL CHECK (time_type IN ('오전', '점심', '오후', '저녁', '밤')),
    user_type       VARCHAR(10) NOT NULL CHECK (user_type IN ('제주도민', '내국인', '법인', '일본', '중국', '동남아', '기타외국')),
    age_range       VARCHAR(10) NOT NULL,
    amount_million  INTEGER     NOT NULL CHECK (amount_million >= 0),
    PRIMARY KEY (year_month, time_type, user_type, age_range)
);

COMMENT ON TABLE sub4_card_time_monthly IS '시간대별 카드 이용금액: 월 × 시간대 × 이용자 유형 × 연령대 (제주 전체). 제주데이터허브 CSV, sub5 도 조회';
COMMENT ON COLUMN sub4_card_time_monthly.year_month IS '기준연월 (YYYYMM)';
COMMENT ON COLUMN sub4_card_time_monthly.time_type IS '시간대 (오전, 점심, 오후, 저녁, 밤)';
COMMENT ON COLUMN sub4_card_time_monthly.user_type IS '이용자 유형 7개, 원본 그대로 (제주도민, 내국인, 법인, 일본, 중국, 동남아, 기타외국)';
COMMENT ON COLUMN sub4_card_time_monthly.age_range IS '연령대 (10대~60대, 70대 이상, 알수없음)';
COMMENT ON COLUMN sub4_card_time_monthly.amount_million IS '카드 이용금액 (백만 원)';


-- [sub4] 월별 공휴일 수 --------------------------------------------------------
CREATE TABLE sub4_holiday_monthly (
    year_month             CHAR(6)  PRIMARY KEY CHECK (year_month ~ '^[0-9]{6}$'),
    holiday_count          SMALLINT NOT NULL CHECK (holiday_count >= 0),
    weekday_holiday_count  SMALLINT NOT NULL CHECK (weekday_holiday_count >= 0),
    CHECK (weekday_holiday_count <= holiday_count)
);

COMMENT ON TABLE sub4_holiday_monthly IS '월별 공휴일 수 (한국천문연구원 특일 정보 API, isHoliday=Y). 공휴일 없는 달은 0';
COMMENT ON COLUMN sub4_holiday_monthly.year_month IS '기준연월 (YYYYMM, 기본 키)';
COMMENT ON COLUMN sub4_holiday_monthly.holiday_count IS '공휴일 수 (같은 날짜에 이름이 여러 개여도 1일)';
COMMENT ON COLUMN sub4_holiday_monthly.weekday_holiday_count IS '월~금에 해당하는 공휴일 수';
