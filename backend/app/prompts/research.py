from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.interfaces import LLMRequest


PROMPT_VERSION = "research-v1"


class ResearchEvidenceType(str, Enum):
    OFFICIAL_CLAIM = "OFFICIAL_CLAIM"
    EXTERNAL_EVIDENCE = "EXTERNAL_EVIDENCE"
    SYSTEM_INFERENCE = "SYSTEM_INFERENCE"


class ResearchEvidenceOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_type: ResearchEvidenceType
    statement: str = Field(min_length=1, max_length=500)
    source_key: str | None

    @model_validator(mode="after")
    def validate_source_boundary(self) -> "ResearchEvidenceOutput":
        if self.evidence_type == ResearchEvidenceType.SYSTEM_INFERENCE and self.source_key is not None:
            raise ValueError("SYSTEM_INFERENCE must not cite a source key")
        if self.evidence_type != ResearchEvidenceType.SYSTEM_INFERENCE and not self.source_key:
            raise ValueError("Official/external evidence requires a source key")
        return self


class ResearchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    executive_summary: str = Field(min_length=1, max_length=800)
    what_it_is: str = Field(min_length=1, max_length=800)
    problem_solved: str = Field(min_length=1, max_length=800)
    why_now: str = Field(min_length=1, max_length=800)
    genuine_novelty: str = Field(min_length=1, max_length=800)
    architecture: str = Field(min_length=1, max_length=1200)
    maturity: str = Field(min_length=1, max_length=800)
    install_and_use: str = Field(min_length=1, max_length=1200)
    deployment_and_hardware: str = Field(min_length=1, max_length=800)
    pricing_and_license: str = Field(min_length=1, max_length=800)
    risks: list[str] = Field(max_length=8)
    alternatives: list[str] = Field(max_length=8)
    test_recommendation: str = Field(min_length=1, max_length=800)
    personal_relevance: str = Field(min_length=1, max_length=800)
    evidence: list[ResearchEvidenceOutput] = Field(min_length=1, max_length=24)


INSTRUCTIONS = """你是谨慎的 AI 项目研究员。不要翻译 README，要回答项目价值、成熟度、使用与测试判断。
只能使用输入 source_catalog 中提供的材料；证据必须引用现有 source_key。
OFFICIAL_CLAIM 只能引用官方仓库、README 或 Release；EXTERNAL_EVIDENCE 只能引用 Issue 等第三方/用户材料。
SYSTEM_INFERENCE 必须明确是推断且 source_key=null。当前没有真实运行测试，所以绝对不得输出 TEST_EVIDENCE，也不得写“已实测”。
证据不足的问题必须直接写“尚无足够证据”，禁止补造安装、硬件、价格、商业许可或竞品事实。
输出紧凑、具体，避免宣传腔。"""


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
        output_schema_name="project_research",
        output_schema=ResearchOutput.model_json_schema(),
        max_output_tokens=3200,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        reasoning_effort="none",
    )
