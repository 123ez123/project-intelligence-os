from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.providers.interfaces import LLMRequest


PROMPT_VERSION = "initial-screening-v1"


class InitialScreeningOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_relevant: bool
    categories: list[str] = Field(min_length=1, max_length=6)
    novelty_score: int = Field(ge=0, le=100)
    practicality_score: int = Field(ge=0, le=100)
    trend_score: int = Field(ge=0, le=100)
    personal_relevance_score: int = Field(ge=0, le=100)
    content_potential_score: int = Field(ge=0, le=100)
    test_worthiness_score: int = Field(ge=0, le=100)
    decision: Literal["IGNORE", "WATCH", "RESEARCH", "DEEP_ANALYZE"]
    reason: str = Field(min_length=1, max_length=240)


INSTRUCTIONS = """你是 AI 项目情报系统的低成本初筛器。
只根据输入事实和用户 Discovery Profile 判断，不补充外部事实，不声称做过测试。
输出应短、可比较；reason 只写一条最关键判断。
decision 含义：IGNORE=不再处理，WATCH=观察，RESEARCH=进入研究，DEEP_ANALYZE=高优先深度研究。
评分为 0-100，必须保持内部一致。"""


def build_request(
    input_data: dict,
    *,
    timeout_seconds: int,
    max_retries: int,
) -> LLMRequest:
    return LLMRequest(
        prompt_version=PROMPT_VERSION,
        instructions=INSTRUCTIONS,
        input_data=input_data,
        output_schema_name="initial_screening",
        output_schema=InitialScreeningOutput.model_json_schema(),
        max_output_tokens=700,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        reasoning_effort="none",
    )
