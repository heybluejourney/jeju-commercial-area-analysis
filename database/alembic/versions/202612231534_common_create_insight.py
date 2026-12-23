"""common create_insight

리비전 ID: 202612231534
직전 리비전: 202612171637
작성: 2026-12-23 15:34:12.441812
"""

from sql_runner import no_downgrade, run_sql

revision = '202612231534'
down_revision = '202612171637'
branch_labels = None
depends_on = None

# 이 리비전에서 실행할 SQL (여러 문장 가능, 리비전 전체가 트랜잭션 하나).
# 공용 DB 에 적용한 뒤에는 이 파일을 고치지 않는다. 바꿀 일이 있으면 새 리비전을 추가한다.
# 규칙: 테이블은 subN_ 접두사(여러 주제가 함께 쓰면 common_), PK·CHECK·COMMENT 포함, 읍면동은 common_region 참조.
#       CREATE INDEX CONCURRENTLY 처럼 트랜잭션 밖에서만 되는 문장은 쓰지 않는다.
SQL = '''
CREATE TABLE common_insight (
    id            BIGSERIAL PRIMARY KEY,
    topic         VARCHAR(10) NOT NULL CHECK (topic IN ('sub1', 'sub2', 'sub3', 'sub4')),
    condition_key TEXT        NOT NULL,
    prompt_hash   CHAR(64)    NOT NULL,
    result        JSONB       NOT NULL,
    removed_count INTEGER     NOT NULL DEFAULT 0 CHECK (removed_count >= 0),
    source        VARCHAR(10) NOT NULL CHECK (source IN ('batch', 'on_demand')),
    generated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_common_insight_topic_condition UNIQUE (topic, condition_key)
);

COMMENT ON TABLE common_insight IS 'AI 인사이트 저장(하루 1회 배치 + 첫 요청 때 저장). 조건 하나에 최신 결과 한 행. prompt_hash 가 지금 프롬프트와 같을 때만 쓴다(00_공통설계서 3.6)';
COMMENT ON COLUMN common_insight.topic IS '주제: sub1~sub4 (sub5 는 AI 를 쓰지 않는 고정 요약이라 없음)';
COMMENT ON COLUMN common_insight.condition_key IS '기본값을 채운 조회 조건(프롬프트의 [조회 조건])을 키 이름순 JSON 문자열로 만든 값';
COMMENT ON COLUMN common_insight.prompt_hash IS 'AI 에 보낸 프롬프트의 SHA-256. 데이터를 다시 적재하거나 프롬프트를 고치면 달라져 새로 만든다';
COMMENT ON COLUMN common_insight.result IS '수치 검증(verify_insight)을 마친 {summary, risks, actions, parsed}. parsed=true 만 저장';
COMMENT ON COLUMN common_insight.removed_count IS '수치 검증에서 뺀 문장·항목 수';
COMMENT ON COLUMN common_insight.source IS 'batch(하루 1회 배치) / on_demand(화면 첫 요청)';
COMMENT ON COLUMN common_insight.generated_at IS 'AI 로 만든 시각';
'''


def upgrade():
    run_sql(SQL)


def downgrade():
    no_downgrade()
