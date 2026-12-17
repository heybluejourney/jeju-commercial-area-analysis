-- common: update_stale_comments
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
-- 테이블·컬럼 주석 3곳을 지금 결정에 맞게 고친다. 구조와 데이터는 바꾸지 않는다(COMMENT 만).
--   1) common_region.ijto_code8: sub2 내비 8자리 코드 43개 일치를 2026-12-10 확인했으므로 「추정, 확인 필요」를 뺀다.
--   2) sub2_dining_price_monthly.menu_code: MENU_INDUSTRY 상수는 2026-12-15 메뉴 가격 ↔ 업종 소비 분석을 빼면서 없어졌다.
--   3) sub4_card_time_monthly: sub5 는 2026-12-14 이 테이블을 범위에서 뺐다(sub1 BC카드만 읽음).
-- 정리 근거: docs/01_서비스기획_아키텍처설계서/00_전체_DB_ERD.md 5장

COMMENT ON COLUMN common_region.ijto_code8 IS
    '제주관광빅데이터플랫폼 읍면동 코드 8자리 = ijto_code7 || 0. 내비게이션 도착(sub2) 원본 코드 (43개 일치 확인, 2026-12-10)';

COMMENT ON COLUMN sub2_dining_price_monthly.menu_code IS
    '행정안전부 외식비 메뉴 코드 (BA~BI, 9개). 메뉴와 음식점 세부업종은 연결하지 않음 (메뉴 가격과 업종 소비의 관계는 2026-12-15 분석에서 제외)';

COMMENT ON TABLE sub4_card_time_monthly IS
    '시간대별 카드 이용금액: 월 × 시간대 × 이용자 유형 × 연령대 (제주 전체). 제주데이터허브 CSV. sub4 전용 (sub5 는 2026-12-14 범위에서 제외)';
