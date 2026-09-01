from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.interfaces import LLMRequest


GENERATION_PROMPT_VERSION = "content-generation-v1"
QUALITY_PROMPT_VERSION = "content-quality-v1"
REVISION_PROMPT_VERSION = "content-revision-v1"


class ContentClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=500)
    evidence_key: str = Field(min_length=1, max_length=160)


class ContentGenerationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=8000)
    claims: list[ContentClaim] = Field(min_length=1, max_length=24)
    evidence_keys_used: list[str] = Field(min_length=1, max_length=24)

    @model_validator(mode="after")
    def claims_must_be_declared(self) -> "ContentGenerationOutput":
        declared = set(self.evidence_keys_used)
        if any(item.evidence_key not in declared for item in self.claims):
            raise ValueError("Every content claim must use a declared evidence key")
        return self


class QualityIssueType(str, Enum):
    AI_CLICHE = "AI_CLICHE"
    MARKETING_TONE = "MARKETING_TONE"
    EXAGGERATION = "EXAGGERATION"
    RIGID_STRUCTURE = "RIGID_STRUCTURE"
    UNNATURAL_HEADING = "UNNATURAL_HEADING"
    FABRICATED_EXPERIENCE = "FABRICATED_EXPERIENCE"
    FABRICATED_TEST = "FABRICATED_TEST"
    FACT_ERROR = "FACT_ERROR"
    PERSONA_MISMATCH = "PERSONA_MISMATCH"
    UNNATURAL_LANGUAGE = "UNNATURAL_LANGUAGE"


class QualityIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_type: QualityIssueType
    detail: str = Field(min_length=1, max_length=500)
    evidence_key: str | None = Field(default=None, max_length=160)


class ContentQualityOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    issues: list[QualityIssue] = Field(max_length=20)
    revision_instructions: list[str] = Field(max_length=12)

    @model_validator(mode="after")
    def failed_gate_requires_an_issue(self) -> "ContentQualityOutput":
        if not self.passed and not self.issues:
            raise ValueError("A failed quality gate requires at least one issue")
        return self


GENERATION_INSTRUCTIONS = """你是用户的谨慎内容编辑。只能根据输入中的 Research、Test、Evidence、已接受 Persona/Voice/Rules 和真实样本写草稿。
不能从 URL 或项目名称补造事实。每个关键事实必须列入 claims，并引用 evidence_catalog 中真实存在的 evidence_key。
严格区分 OFFICIAL_CLAIM、EXTERNAL_EVIDENCE、SYSTEM_INFERENCE 和 TEST_EVIDENCE。
只有输入明确存在通过的 L2/A-B 级运行证据时才能使用“我实测、我跑过、实际运行”等措辞；L1/C 或研究材料只能写静态核验、官方声称或根据证据判断。
禁止虚构用户经历、测试、项目能力和效果。不要使用空泛营销腔、机械排比或“首先/其次/最后”模板。
输出是待人工审核的草稿，不要声称已发布。"""


QUALITY_INSTRUCTIONS = """你是与写作模型分离的质量与事实检查员。逐项检查 AI 套话、营销腔、夸张、过度排比、不自然小标题、机械结构、虚构经历、虚构测试、事实错误、Persona 不一致和不自然语言。
所有事实只能由 evidence_catalog 支持；L1/C 静态核验不得被写成“我实测”。证据不足必须判定不通过。
只输出检查结果和具体返修指令，不重写文章。"""


REVISION_INSTRUCTIONS = """你是谨慎内容编辑。根据 quality_gate 的具体问题修改一次草稿。
仍只能使用 evidence_catalog 和已接受的 Persona 输入，不能添加新事实、新经历或新测试结论。
每个关键事实继续通过 claims 引用真实 evidence_key。这是唯一一次自动返修。"""


def build_generation_request(input_data: dict, *, timeout_seconds: int, max_retries: int) -> LLMRequest:
    return LLMRequest(
        prompt_version=GENERATION_PROMPT_VERSION,
        instructions=GENERATION_INSTRUCTIONS,
        input_data=input_data,
        output_schema_name="content_generation",
        output_schema=ContentGenerationOutput.model_json_schema(),
        max_output_tokens=3600,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        reasoning_effort="none",
    )


def build_quality_request(input_data: dict, *, timeout_seconds: int, max_retries: int) -> LLMRequest:
    return LLMRequest(
        prompt_version=QUALITY_PROMPT_VERSION,
        instructions=QUALITY_INSTRUCTIONS,
        input_data=input_data,
        output_schema_name="content_quality_gate",
        output_schema=ContentQualityOutput.model_json_schema(),
        max_output_tokens=1600,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        reasoning_effort="none",
    )


def build_revision_request(input_data: dict, *, timeout_seconds: int, max_retries: int) -> LLMRequest:
    return LLMRequest(
        prompt_version=REVISION_PROMPT_VERSION,
        instructions=REVISION_INSTRUCTIONS,
        input_data=input_data,
        output_schema_name="content_revision",
        output_schema=ContentGenerationOutput.model_json_schema(),
        max_output_tokens=3600,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        reasoning_effort="none",
    )
