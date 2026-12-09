-- sub5: drop_card_amount_monthly
-- 적용 후에는 이 파일을 수정하지 않는다. 변경은 새 마이그레이션으로 추가한다.
--
-- 「시간대별 카드 이용금액 현황」은 sub4 가 같은 원본을 적재하므로 sub5 에서는 따로 적재하지 않는다.
-- sub5 의 실질 소비 분석은 sub4 적재 테이블을 조회해 쓴다. (CLAUDE.md 확인 필요 14번 해결)
-- 이미 만들어진 DB 에도 없는 DB 에도 안전하도록 IF EXISTS 를 쓴다.

DROP TABLE IF EXISTS sub5_card_amount_monthly;
