-- [sub2] 메뉴 → 업종 연결표(sub2_dining_menu_industry)를 없앤다.
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
-- 연결표는 원본 데이터가 아니라 사람이 정한 분석 규칙(분석 4 전용, 팀 확정 전 제안안)이라
-- backend/app/services/sub2.py 의 MENU_INDUSTRY 상수로 옮겼다 (EXCLUDED_DONGS 와 같은 방식).
-- 메뉴 이름은 시도 이름처럼 가격 테이블(sub2_dining_price_monthly.menu_name)에 함께 둔다.
-- 가격 테이블에 이미 적재된 행이 있으므로 연결표에서 메뉴 이름을 채운 뒤 NOT NULL 을 건다.

ALTER TABLE sub2_dining_price_monthly ADD COLUMN menu_name VARCHAR(20);

UPDATE sub2_dining_price_monthly p
SET menu_name = m.menu_name
FROM sub2_dining_menu_industry m
WHERE m.menu_code = p.menu_code;

ALTER TABLE sub2_dining_price_monthly
    ALTER COLUMN menu_name SET NOT NULL,
    DROP CONSTRAINT sub2_dining_price_monthly_menu_code_fkey;

DROP TABLE sub2_dining_menu_industry;

COMMENT ON COLUMN sub2_dining_price_monthly.menu_code IS '행정안전부 외식비 메뉴 코드 (BA~BI, 9개). 메뉴 → 업종 연결은 services/sub2.py 의 MENU_INDUSTRY';
COMMENT ON COLUMN sub2_dining_price_monthly.menu_name IS '메뉴명 (행정안전부 원본 그대로, 예: 삼겹살 환산 후)';
