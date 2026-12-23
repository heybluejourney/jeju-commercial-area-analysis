"""여러 주제가 함께 쓰는 Pydantic 모델.

API 응답 JSON 은 카멜케이스로 내보낸다. 주제별 스키마도 CamelModel 을 상속하면
파이썬에서는 snake_case 로 쓰고 응답에서는 camelCase 로 바뀐다.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from app.common.ai_client import clean_text


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# 기간 형식 (입력 검증 공통 처리, 00_공통설계서.md 4.6). 주제마다 다른 규칙(빈 값 허용 등)은 주제 스키마에 그대로 둔다.
YEAR_PATTERN = r'^\d{4}$'                                  # 연도 YYYY (\d 라 전각 숫자도 형식은 통과)
YEAR_MONTH_PATTERN = r'^20[0-9]{2}(0[1-9]|1[0-2])$'        # 연월 YYYYMM (2000~2099년, 01~12월)


class ConditionModel(CamelModel):
    """조회 조건 모델의 공통 부모. 주제별 조건 모델(쿼리·질문하기 본문)이 상속한다.

    글자 칸에 짝이 맞지 않는 유니코드(예: \\ud800)가 오면 받을 때 '?' 로 바꾼다. 그대로 두면 DB 조회나
    안내 문구를 만들 때 500 이 난다. '?' 는 어느 목록에도 없는 이름이라 주제 서비스가 없는 조건(404)으로 처리한다.
    글자 칸의 앞뒤 공백(띄어쓰기·줄바꿈·탭·전각 공백)은 지운다(2026-12-22 팀 결정 C3, SPEC_common.md C10).
    공백을 지워 빈 값('')이 되면 그 뜻(기본값·전체·형식 오류)은 주제 모델이 정한다.
    """

    @field_validator('*', mode='before')
    @classmethod
    def clean_condition_text(cls, value):
        value = clean_text(value)
        return value.strip() if isinstance(value, str) else value


class InsightResult(CamelModel):
    summary: str = Field(description='핵심 요약')
    risks: list[str] = Field(default_factory=list, description='위험 요인')
    actions: list[str] = Field(default_factory=list, description='실행 제안')
    parsed: bool = Field(description='AI 응답을 JSON 으로 해석했는지 여부. false 면 summary 에 원문이 들어 있음')
    generated_at: datetime | None = Field(default=None, description='인사이트를 AI 로 만든 시각(ISO 8601, UTC). DB 에 저장된 결과면 저장한 때의 시각')


class ChatMessage(CamelModel):
    role: Literal['user', 'assistant'] = Field(description='말한 사람: user(사용자) 또는 assistant(AI)')
    content: str = Field(min_length=1, max_length=500, description='메시지 내용. 공백만 있는 메시지는 거절한다')

    @field_validator('content')
    @classmethod
    def not_blank(cls, content):
        if not content.strip():
            raise ValueError('메시지 내용이 비어 있습니다.')
        return content


class ChatRequest(CamelModel):
    """「AI에게 질문하기」 요청의 공통 부분. 주제별 요청 모델이 이를 상속해 조건 필드(기간, 지역 등)를 더한다."""

    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=21,
        description='지금까지의 대화 전체. AI 서버는 대화를 기억하지 못하므로 매번 전체를 보낸다. 마지막은 항상 새 질문(user)',
    )

    @field_validator('messages')
    @classmethod
    def last_must_be_user(cls, messages):
        if messages[-1].role != 'user':
            raise ValueError('messages 의 마지막은 사용자 질문(user)이어야 합니다.')
        return messages


class ChatResult(CamelModel):
    answer: str = Field(description='AI 답변')


class HealthResult(CamelModel):
    status: str = Field(description='백엔드 상태')
    database: str = Field(description='DB 상태: ok / not_configured / error')
    ai_server: str = Field(description='AI 서버 상태: ok / error')
