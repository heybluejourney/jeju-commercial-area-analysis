"""여러 주제가 함께 쓰는 Pydantic 모델.

API 응답 JSON 은 카멜케이스로 내보낸다. 주제별 스키마도 CamelModel 을 상속하면
파이썬에서는 snake_case 로 쓰고 응답에서는 camelCase 로 바뀐다.
"""

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class InsightResult(CamelModel):
    summary: str = Field(description='핵심 요약')
    risks: list[str] = Field(default_factory=list, description='위험 요인')
    actions: list[str] = Field(default_factory=list, description='실행 제안')
    parsed: bool = Field(description='AI 응답을 JSON 으로 해석했는지 여부. false 면 summary 에 원문이 들어 있음')


class HealthResult(CamelModel):
    status: str = Field(description='백엔드 상태')
    database: str = Field(description='DB 상태: ok / not_configured / error')
    ai_server: str = Field(description='AI 서버 상태: ok / error')
