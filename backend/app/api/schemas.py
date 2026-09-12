from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core.enums import (
    ClaimVerificationStatus,
    ContentChannel,
    ContentDraftStatus,
    ContentQualityStatus,
    ContentVersionKind,
    EvidenceType,
    FindingSeverity,
    GeneratedAssetStatus,
    GeneratedAssetType,
    JobStatus,
    PersonaExampleType,
    PersonaSuggestionStatus,
    PersonaSuggestionTarget,
    JobType,
    PolicyAction,
    ProjectStatus,
    ScreeningDecision,
    SecurityDecision,
    TestConfidence,
    TestEvidenceType,
    TestLevel,
)


class JobCreate(BaseModel):
    job_type: JobType
    request_id: str = Field(min_length=1, max_length=200)
    dedupe_key: str = Field(min_length=1, max_length=500)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=2, ge=0, le=10)
    estimated_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_type: JobType
    status: JobStatus
    request_id: str
    dedupe_key: str
    retry_count: int
    max_retries: int
    estimated_cost_cny: Decimal
    actual_cost_cny: Decimal | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None
    error_message: str | None


class JobCreateResponse(BaseModel):
    created: bool
    job: JobRead


class HealthResponse(BaseModel):
    status: str
    service: str


class ReadyResponse(BaseModel):
    status: str
    database: str


class ScreeningSummary(BaseModel):
    decision: ScreeningDecision
    personal_relevance_score: int
    trend_score: int
    test_worthiness_score: int
    reason: str
    categories: list[str]


class ResearchSummary(BaseModel):
    id: str
    executive_summary: str
    test_recommendation: str
    created_at: datetime


class TestSummary(BaseModel):
    test_level: TestLevel
    status: JobStatus
    confidence: TestConfidence
    security_decision: SecurityDecision | None
    safety_score: int | None
    score: int | None


class ProjectListItem(BaseModel):
    id: str
    title: str
    description: str | None
    canonical_url: str
    status: ProjectStatus
    favorite: bool
    source_names: list[str]
    stars: int | None
    trend_percent: float | None
    last_commit_at: datetime | None
    screening: ScreeningSummary | None
    research: ResearchSummary | None
    test: TestSummary | None


class ProjectListResponse(BaseModel):
    items: list[ProjectListItem]
    total: int
    limit: int
    offset: int


class EvidenceRead(BaseModel):
    evidence_type: EvidenceType
    statement: str
    source_title: str | None
    source_url: str | None


class ProjectDetailResponse(ProjectListItem):
    primary_language: str | None
    license_spdx: str | None
    topics: list[str]
    repository_created_at: datetime | None
    repository_updated_at: datetime | None
    latest_release: dict[str, Any] | None
    research_report: dict[str, Any] | None
    evidence: list[EvidenceRead]


class ProjectActionRequest(BaseModel):
    action: Literal["SAVE", "WATCH", "IGNORE", "RESTORE"]


class LatestJobSummary(BaseModel):
    id: str
    job_type: JobType
    completed_at: datetime | None


class AutomationSummary(BaseModel):
    status: Literal["NOT_STARTED", "SCHEDULED", "HEALTHY", "ATTENTION"]
    source_count: int
    last_run_at: datetime | None
    next_run_at: datetime | None
    message: str
    runner_state: Literal["NOT_STARTED", "RUNNING", "STOPPED", "STALE"]


class DashboardResponse(BaseModel):
    data_state: Literal["ready", "empty"]
    discovered_today: int
    waiting_approval: int
    pending_content_review: int
    completed_today: int
    daily_cost_cny: Decimal
    daily_budget_cny: Decimal
    provider_configured: bool
    top_projects: list[ProjectListItem]
    latest_job: LatestJobSummary | None
    automation: AutomationSummary


class AssetArchiveStatusResponse(BaseModel):
    """图片永久归档的安全、只读状态摘要。"""

    status: Literal["NOT_CONFIGURED", "CONFIGURED_UNVERIFIED", "ATTENTION"]
    message: str
    storage_configured: bool
    pending: int = Field(ge=0)
    active_lease: int = Field(ge=0)
    failed_retryable: int = Field(ge=0)
    exhausted: int = Field(ge=0)
    archived: int = Field(ge=0)


class SettingsResponse(BaseModel):
    """设置页使用的只读摘要；不包含 Secret 或供应商原始错误。"""

    asset_archive: AssetArchiveStatusResponse
    telegram: "TelegramConnectionStatusResponse"
    system_health: "SystemHealthResponse"


class SystemHealthSourceResponse(BaseModel):
    source: str
    status: Literal["HEALTHY", "FAILED", "NO_DATA"]
    last_activity_at: datetime | None = None


class SystemHealthResponse(BaseModel):
    """系统状态摘要；只允许稳定的结论和聚合数字出 API。"""
    status: Literal["HEALTHY", "ATTENTION", "STOPPED", "NOT_STARTED"]
    last_activity_at: datetime | None = None
    reason: str
    sources: list[SystemHealthSourceResponse] = Field(default_factory=list)
    stuck_jobs: int = Field(default=0, ge=0)
    failed_jobs: int = Field(default=0, ge=0)
    waiting_approval: int = Field(default=0, ge=0)
    pending_review: int = Field(default=0, ge=0)
    today_ai_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)
    telegram_status: Literal["HEALTHY", "ATTENTION", "NOT_CONFIGURED", "NO_DATA"]


class HermesProjectRead(BaseModel):
    """聊天入口所需的最小项目事实，不返回完整研究、日志或 Provider 数据。"""

    id: str
    title: str
    description: str | None
    canonical_url: str
    sources: list[str]
    relevance_score: int | None
    relevance_reason: str | None
    trend_score: int | None
    test_level: TestLevel | None
    test_status: JobStatus | None
    test_confidence: TestConfidence | None
    official_test_result: str | None
    test_conclusion: str | None


class HermesProjectSearchResponse(BaseModel):
    items: list[HermesProjectRead]
    total: int = Field(ge=0)


class HermesBriefResponse(BaseModel):
    """给 Hermes 的首页摘要；先给判断，细节由项目搜索按需读取。"""

    system_status: Literal["HEALTHY", "ATTENTION", "STOPPED", "NOT_STARTED"]
    system_reason: str
    waiting_approval: int = Field(ge=0)
    pending_content_review: int = Field(ge=0)
    today_ai_cost_cny: Decimal = Field(ge=0)
    top_projects: list[HermesProjectRead]


class TelegramConnectionStatusResponse(BaseModel):
    """无凭据、无消息正文的 Telegram 连接结论。"""
    status: Literal["CONFIGURED_UNVERIFIED", "POLLING_VERIFIED", "WEBHOOK_UNVERIFIED", "NEEDS_ATTENTION"]
    message: str
    next_step: str | None = None
    transport_mode: Literal["LOCAL_POLLING", "WEBHOOK", "NONE"]
    polling_cursor_present: bool
    latest_allowed_update_at: datetime | None = None
    latest_outbox_success_at: datetime | None = None
    latest_outbox_failure_at: datetime | None = None
    webhook_verified: bool
    daily_digest_status: Literal["DISABLED", "NOT_CONFIGURED", "SCHEDULED", "SENT", "ATTENTION"]
    daily_digest_message: str


class TelegramWebhookResponse(BaseModel):
    accepted: bool
    reused: bool
    intent: str | None


class L1QueueResponse(BaseModel):
    created: bool
    job: JobRead


class L2QueueResponse(BaseModel):
    created: bool
    job: JobRead


class TestProjectOption(BaseModel):
    id: str
    title: str
    description: str | None
    priority_score: float | None


class TestQueueItem(BaseModel):
    job_id: str
    project_id: str
    project_title: str
    test_level: TestLevel
    status: JobStatus
    created_at: datetime
    error_message: str | None


class TestRunListItem(BaseModel):
    id: str
    project_id: str
    project_title: str
    test_level: TestLevel
    status: JobStatus
    confidence: TestConfidence
    security_decision: SecurityDecision | None
    safety_score: int | None
    score: int | None
    conclusion: str | None
    requires_approval: bool
    source_commit_sha: str | None
    completed_at: datetime | None
    # 首层只公开官方测试的受控结论，避免把 L2 Worker 已收敛误读为测试通过。
    official_test_result: str | None


class TestLabResponse(BaseModel):
    data_state: Literal["ready", "empty"]
    available_projects: list[TestProjectOption]
    queue: list[TestQueueItem]
    runs: list[TestRunListItem]


class SecurityFindingRead(BaseModel):
    code: str
    severity: FindingSeverity
    policy_action: PolicyAction
    title: str
    detail: str
    source_path: str
    source_url: str
    line_number: int
    evidence_excerpt: str | None


class TestArtifactRead(BaseModel):
    category: str
    path: str
    source_url: str
    object_sha: str | None
    size_bytes: int | None
    inspected: bool
    content_truncated: bool


class TestEvidenceRead(BaseModel):
    evidence_key: str
    evidence_type: TestEvidenceType
    title: str
    storage_uri: str | None
    content_text: str | None
    content_sha256: str | None
    metadata_json: dict[str, Any]


class ClaimVerificationRead(BaseModel):
    claim: str
    source_url: str | None
    status: ClaimVerificationStatus
    evidence_id: str | None
    result: str


class TestRunDetailResponse(TestRunListItem):
    policy_version: str
    source_ref: str | None
    environment: dict[str, Any]
    static_report: dict[str, Any]
    runtime_report: dict[str, Any]
    started_at: datetime | None
    error_message: str | None
    findings: list[SecurityFindingRead]
    artifacts: list[TestArtifactRead]
    evidence: list[TestEvidenceRead]
    claim_verifications: list[ClaimVerificationRead]


class PersonaProfileRead(BaseModel):
    id: str
    long_term_persona: dict[str, Any]
    style_memory: dict[str, Any]
    recent_taste: dict[str, Any]
    version: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class VoicePreferenceRead(BaseModel):
    id: str
    preference_key: str
    category: str
    statement: str

    model_config = ConfigDict(from_attributes=True)


class ContentRuleRead(BaseModel):
    id: str
    rule_key: str
    statement: str
    is_hard_rule: bool
    sort_order: int

    model_config = ConfigDict(from_attributes=True)


class PersonaExampleRead(BaseModel):
    id: str
    example_type: PersonaExampleType
    title: str
    content: str
    topics: list[str]
    source_url: str | None
    note: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PersonaSuggestionRead(BaseModel):
    id: str
    target: PersonaSuggestionTarget
    target_key: str
    proposed_value: dict[str, Any]
    reason: str
    evidence_refs: list[str]
    evidence_count: int
    status: PersonaSuggestionStatus
    resolved_value: dict[str, Any] | None
    resolved_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PersonaLearningEventRead(BaseModel):
    id: str
    from_version_id: str
    to_version_id: str
    diff_data: dict[str, Any]
    signal_keys: list[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PersonaWorkspaceResponse(BaseModel):
    initialized: bool
    profile: PersonaProfileRead | None
    voice_preferences: list[VoicePreferenceRead]
    content_rules: list[ContentRuleRead]
    examples: list[PersonaExampleRead]
    suggestions: list[PersonaSuggestionRead]
    learning_events: list[PersonaLearningEventRead]


class PersonaExampleCreate(BaseModel):
    example_type: PersonaExampleType
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=50_000)
    topics: list[str] = Field(default_factory=list, max_length=20)
    source_url: str | None = Field(default=None, max_length=2048)
    note: str | None = Field(default=None, max_length=2000)


class PersonaSuggestionCreate(BaseModel):
    target: PersonaSuggestionTarget
    target_key: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9_]+$")
    proposed_value: dict[str, Any]
    reason: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[str] = Field(min_length=2, max_length=20)


class PersonaSuggestionResolve(BaseModel):
    decision: Literal["ACCEPTED", "REJECTED"]
    edited_value: dict[str, Any] | None = None


class ContentDraftCreate(BaseModel):
    channel: ContentChannel


class ContentProjectOptionRead(BaseModel):
    id: str
    title: str
    test_level: TestLevel
    test_confidence: TestConfidence


class ContentQueueItemRead(BaseModel):
    job_id: str
    project_id: str
    project_title: str
    channel: ContentChannel
    status: JobStatus
    error_code: str | None
    error_message: str | None
    estimated_cost_cny: Decimal
    actual_cost_cny: Decimal | None
    evidence_saved: bool
    created_at: datetime


class ContentDraftSummaryRead(BaseModel):
    id: str
    project_id: str
    project_title: str
    channel: ContentChannel
    status: ContentDraftStatus
    title: str
    revision_count: int
    quality_status: ContentQualityStatus
    current_version_number: int
    quality_checked_version_number: int
    persona_version: int
    test_level: TestLevel
    test_confidence: TestConfidence
    updated_at: datetime


class ContentDraftEditRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=50_000)
    base_version_number: int = Field(ge=0)
    edit_request_id: str = Field(min_length=8, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")


class ContentDraftReadyRequest(BaseModel):
    expected_version_number: int = Field(ge=0)


class ContentVersionRead(BaseModel):
    id: str
    version_number: int
    kind: ContentVersionKind
    title: str
    body: str
    parent_version_id: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GeneratedAssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    content_draft_id: str
    content_version_id: str
    source_version_number: int
    asset_type: GeneratedAssetType
    provider: str
    provider_task_id: str | None
    prompt: str
    status: GeneratedAssetStatus
    # result_url 只供后端归档/轮询使用，绝不能通过公共 API 暴露给浏览器。
    # 仅用于计算本地安全预览能力，响应序列化时不暴露内部本地/S3 路径。
    storage_path: str | None = Field(exclude=True)
    storage_attempt_count: int
    storage_error_code: str | None
    storage_error_message: str | None
    content_sha256: str | None
    content_type: str | None
    size_bytes: int | None
    estimated_cost_cny: Decimal
    actual_cost_cny: Decimal | None
    error_code: str | None
    error_message: str | None
    approved_at: datetime | None
    submitted_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def preview_available(self) -> bool:
        return bool(
            self.storage_path
            and self.storage_path.startswith("local://")
            and self.content_sha256
            and self.content_type in {"image/jpeg", "image/png", "image/webp"}
        )


class GeneratedAssetCreateRequest(BaseModel):
    asset_type: GeneratedAssetType
    prompt: str = Field(min_length=1, max_length=10_000)
    expected_version_number: int = Field(gt=0)
    request_id: str = Field(min_length=8, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")


class GeneratedAssetApprovalRequest(BaseModel):
    approval_request_id: str = Field(
        min_length=8,
        max_length=160,
        pattern=r"^[A-Za-z0-9._:-]+$",
    )


class GeneratedAssetReconciliationRequest(BaseModel):
    outcome: Literal["RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]
    provider_task_id: str | None = Field(default=None, min_length=1, max_length=200)
    result_url: str | None = Field(default=None, max_length=4096)
    actual_cost_cny: Decimal | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=2_000)


class GeneratedAssetQueueResponse(BaseModel):
    created: bool
    asset: GeneratedAssetRead
    job: JobRead


class ContentDraftDetailResponse(ContentDraftSummaryRead):
    body: str
    quality_report: dict[str, Any]
    original_title: str
    original_body: str
    evidence_snapshot: dict[str, Any]
    input_snapshot: dict[str, Any]
    generation_prompt_version: str
    quality_prompt_version: str
    provider: str
    model: str | None
    quality_checked_version_number: int
    ready_version_number: int | None
    versions: list[ContentVersionRead]
    learning_events: list[PersonaLearningEventRead]
    generated_assets: list[GeneratedAssetRead]


class ContentWorkspaceResponse(BaseModel):
    data_state: Literal["ready", "empty"]
    persona_initialized: bool
    available_projects: list[ContentProjectOptionRead]
    queue: list[ContentQueueItemRead]
    drafts: list[ContentDraftSummaryRead]


class ContentQueueResponse(BaseModel):
    created: bool
    job: JobRead
