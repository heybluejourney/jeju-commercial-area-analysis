-- sub1: 읍면동 코드표를 팀 공통 코드표(common_region)로 바꾼다
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
-- common_region 은 202612101123__common__create_region.sql 에서 만든다 (이 파일보다 먼저 적용됨).
-- sub1_region 과 common_region 의 행정동 코드 43개는 같으므로 기존 데이터는 그대로 FK 를 통과한다.


-- BC카드 소비: FK 를 common_region 으로 바꾼다
ALTER TABLE sub1_card_consumption_monthly
    DROP CONSTRAINT sub1_card_consumption_monthly_adm_dong_code_fkey;
ALTER TABLE sub1_card_consumption_monthly
    ADD CONSTRAINT sub1_card_consumption_monthly_adm_dong_code_fkey
    FOREIGN KEY (adm_dong_code) REFERENCES common_region (adm_dong_code);
COMMENT ON COLUMN sub1_card_consumption_monthly.adm_dong_code IS '가맹점 소재 읍면동 행정동 코드 (common_region)';


-- 방문객: FK 를 common_region 으로 바꾼다
ALTER TABLE sub1_visitors_monthly
    DROP CONSTRAINT sub1_visitors_monthly_adm_dong_code_fkey;
ALTER TABLE sub1_visitors_monthly
    ADD CONSTRAINT sub1_visitors_monthly_adm_dong_code_fkey
    FOREIGN KEY (adm_dong_code) REFERENCES common_region (adm_dong_code);
COMMENT ON COLUMN sub1_visitors_monthly.adm_dong_code IS '읍면동 행정동 코드 (common_region)';


-- sub1 전용 코드표는 더 이상 쓰지 않는다
DROP TABLE sub1_region;
