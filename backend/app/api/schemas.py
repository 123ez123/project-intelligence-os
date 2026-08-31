from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import EvidenceType, JobStatus, JobType, ProjectStatus, ScreeningDecision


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
