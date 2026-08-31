from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import (
    ClaimVerificationStatus,
    EvidenceType,
    FindingSeverity,
    JobStatus,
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
    result: dict[str, Any] | None


class DashboardResponse(BaseModel):
    data_state: Literal["ready", "empty"]
    discovered_today: int
    waiting_approval: int
    completed_today: int
    daily_cost_cny: Decimal
    daily_budget_cny: Decimal
    provider_configured: bool
    top_projects: list[ProjectListItem]
    latest_job: LatestJobSummary | None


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
