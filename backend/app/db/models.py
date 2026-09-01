from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    BudgetEventType,
    CandidateStatus,
    ClaimVerificationStatus,
    ContentChannel,
    ContentDraftStatus,
    ContentQualityStatus,
    ContentVersionKind,
    EvidenceType,
    GeneratedAssetStatus,
    GeneratedAssetType,
    JobStatus,
    JobType,
    PersonaExampleType,
    PersonaLearningEventType,
    PersonaSuggestionStatus,
    PersonaSuggestionTarget,
    ProjectStatus,
    ScreeningDecision,
    SecurityDecision,
    SourceType,
    FindingSeverity,
    PolicyAction,
    TelegramOutboxStatus,
    TelegramUpdateStatus,
    TestConfidence,
    TestEvidenceType,
    TestLevel,
)
from app.db.base import Base, IdMixin, TimestampMixin, utc_now


def enum_column(enum_type: type, name: str) -> Enum:
    """使用非原生 Enum，让 PostgreSQL 与测试用 SQLite 共用同一套模型。"""

    return Enum(enum_type, name=name, native_enum=False, validate_strings=True)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Project(IdMixin, TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("owner_id", "canonical_url", name="uq_projects_owner_canonical_url"),
        Index("idx_projects_owner_status", "owner_id", "status"),
        Index("idx_projects_canonical_url", "canonical_url"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    primary_language: Mapped[str | None] = mapped_column(String(100))
    license_spdx: Mapped[str | None] = mapped_column(String(100))
    topics: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    repository_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    repository_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_commit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latest_release: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[ProjectStatus] = mapped_column(
        enum_column(ProjectStatus, "project_status"), default=ProjectStatus.NEW, nullable=False
    )
    favorite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    sources: Mapped[list["ProjectSource"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    metric_snapshots: Mapped[list["ProjectMetricSnapshot"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    screenings: Mapped[list["ProjectScreening"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    research_reports: Mapped[list["ResearchReport"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    test_runs: Mapped[list["TestRun"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectSource(IdMixin, TimestampMixin, Base):
    __tablename__ = "project_sources"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "source", "source_external_id", name="uq_project_sources_owner_source_external_id"
        ),
        Index("idx_project_sources_project_discovered", "project_id", "discovered_at"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[SourceType] = mapped_column(enum_column(SourceType, "source_type"), nullable=False)
    source_external_id: Mapped[str] = mapped_column(String(500), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    author: Mapped[str | None] = mapped_column(String(500))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    project: Mapped[Project] = relationship(back_populates="sources")


class DiscoveryCandidate(IdMixin, TimestampMixin, Base):
    """保存过滤前的统一 Candidate，包括被过滤的记录。

    如果只保存通过的项目，以后无法回答“为什么这条没进列表”，
    也无法根据真实错杀调整规则。
    """

    __tablename__ = "discovery_candidates"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "source", "source_external_id", name="uq_candidates_owner_source_external_id"
        ),
        Index("idx_candidates_owner_status_discovered", "owner_id", "status", "discovered_at"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    source: Mapped[SourceType] = mapped_column(enum_column(SourceType, "candidate_source_type"), nullable=False)
    source_external_id: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(String(500))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    status: Mapped[CandidateStatus] = mapped_column(
        enum_column(CandidateStatus, "candidate_status"), default=CandidateStatus.DISCOVERED, nullable=False
    )
    filter_reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    filter_version: Mapped[str | None] = mapped_column(String(80))
    filter_detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ProjectMetricSnapshot(IdMixin, Base):
    __tablename__ = "project_metric_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "collection_job_id", name="uq_metric_snapshots_project_collection_job"
        ),
        Index("idx_metric_snapshots_project_captured", "project_id", "captured_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    collection_job_id: Mapped[str | None] = mapped_column(
        ForeignKey("system_jobs.id", ondelete="SET NULL")
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    stars: Mapped[int | None] = mapped_column(Integer)
    forks: Mapped[int | None] = mapped_column(Integer)
    open_issues: Mapped[int | None] = mapped_column(Integer)
    mentions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    project: Mapped[Project] = relationship(back_populates="metric_snapshots")


class SystemJob(IdMixin, TimestampMixin, Base):
    __tablename__ = "system_jobs"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_system_jobs_request_id"),
        UniqueConstraint("dedupe_key", name="uq_system_jobs_dedupe_key"),
        Index("idx_system_jobs_status_created", "status", "created_at"),
        Index("idx_system_jobs_lease", "status", "lease_expires_at"),
    )

    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    job_type: Mapped[JobType] = mapped_column(enum_column(JobType, "job_type"), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus, "job_status"), default=JobStatus.QUEUED, nullable=False
    )
    request_id: Mapped[str] = mapped_column(String(200), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(500), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(120))
    error_message: Mapped[str | None] = mapped_column(Text)
    estimated_cost_cny: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"), nullable=False)
    actual_cost_cny: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))


class ScheduledTask(IdMixin, TimestampMixin, Base):
    """持久化调度游标；Scheduler 重启后从 next_run_at 继续。"""

    __tablename__ = "scheduled_tasks"
    __table_args__ = (
        UniqueConstraint("owner_id", "task_key", name="uq_scheduled_tasks_owner_key"),
        # 这条约束已由 0011 迁移写入 PostgreSQL；模型也必须同步声明，
        # 否则 Alembic 会误以为线上数据库多了一条需要删除的约束。
        CheckConstraint("interval_seconds >= 300", name="ck_scheduled_tasks_interval"),
        Index("idx_scheduled_tasks_due", "enabled", "next_run_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    task_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source: Mapped[SourceType] = mapped_column(
        enum_column(SourceType, "scheduled_task_source_type"), nullable=False
    )
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_enqueued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class SchedulerRuntime(IdMixin, TimestampMixin, Base):
    """常驻 Scheduler 的单实例租约和心跳，不把一次 tick 冒充长期运行。"""

    __tablename__ = "scheduler_runtimes"
    __table_args__ = (UniqueConstraint("owner_id", name="uq_scheduler_runtimes_owner"),)

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    instance_id: Mapped[str] = mapped_column(String(100), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ProjectScreening(IdMixin, Base):
    __tablename__ = "project_screenings"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_project_screenings_job"),
        Index("idx_project_screenings_project_created", "project_id", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[str] = mapped_column(ForeignKey("system_jobs.id", ondelete="CASCADE"), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str | None] = mapped_column(String(200))
    is_relevant: Mapped[bool] = mapped_column(Boolean, nullable=False)
    categories: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    novelty_score: Mapped[int] = mapped_column(Integer, nullable=False)
    practicality_score: Mapped[int] = mapped_column(Integer, nullable=False)
    trend_score: Mapped[int] = mapped_column(Integer, nullable=False)
    personal_relevance_score: Mapped[int] = mapped_column(Integer, nullable=False)
    content_potential_score: Mapped[int] = mapped_column(Integer, nullable=False)
    test_worthiness_score: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[ScreeningDecision] = mapped_column(
        enum_column(ScreeningDecision, "screening_decision"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    raw_output: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped[Project] = relationship(back_populates="screenings")


class ResearchReport(IdMixin, Base):
    __tablename__ = "research_reports"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_research_reports_job"),
        Index("idx_research_reports_project_created", "project_id", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[str] = mapped_column(ForeignKey("system_jobs.id", ondelete="CASCADE"), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str | None] = mapped_column(String(200))
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    test_recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped[Project] = relationship(back_populates="research_reports")
    evidence: Mapped[list["ResearchEvidence"]] = relationship(
        back_populates="report_record", cascade="all, delete-orphan"
    )


class ResearchEvidence(IdMixin, Base):
    __tablename__ = "research_evidence"
    __table_args__ = (Index("idx_research_evidence_report_type", "report_id", "evidence_type"),)

    report_id: Mapped[str] = mapped_column(
        ForeignKey("research_reports.id", ondelete="CASCADE"), nullable=False
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        enum_column(EvidenceType, "research_evidence_type"), nullable=False
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    source_key: Mapped[str | None] = mapped_column(String(120))
    source_title: Mapped[str | None] = mapped_column(String(500))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    report_record: Mapped[ResearchReport] = relationship(back_populates="evidence")


class ProviderUsage(IdMixin, Base):
    __tablename__ = "provider_usage"
    __table_args__ = (
        Index("idx_provider_usage_created", "created_at"),
        Index("idx_provider_usage_reference", "reference_type", "reference_id"),
    )

    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str | None] = mapped_column(String(200))
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    request_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    estimated_cost_cny: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"), nullable=False)
    actual_cost_cny: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    reference_type: Mapped[str | None] = mapped_column(String(80))
    reference_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BudgetEvent(IdMixin, Base):
    __tablename__ = "budget_events"
    __table_args__ = (Index("idx_budget_events_user_created", "user_id", "created_at"),)

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[BudgetEventType] = mapped_column(
        enum_column(BudgetEventType, "budget_event_type"), nullable=False
    )
    amount_cny: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("system_jobs.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class TelegramUpdate(IdMixin, TimestampMixin, Base):
    __tablename__ = "telegram_updates"
    __table_args__ = (
        UniqueConstraint("update_id", name="uq_telegram_updates_update_id"),
        Index("idx_telegram_updates_status_created", "status", "created_at"),
    )

    update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    chat_id: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_id: Mapped[str | None] = mapped_column(String(120))
    message_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[TelegramUpdateStatus] = mapped_column(
        enum_column(TelegramUpdateStatus, "telegram_update_status"),
        default=TelegramUpdateStatus.RECEIVED,
        nullable=False,
    )
    intent: Mapped[str | None] = mapped_column(String(80))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)


class TelegramPollingCursor(IdMixin, TimestampMixin, Base):
    """本地一次性轮询游标；独立于 Scheduler，避免改变其运行合同。"""
    __tablename__ = "telegram_polling_cursors"
    __table_args__ = (UniqueConstraint("owner_id", name="uq_telegram_polling_cursors_owner"),)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    next_offset: Mapped[int | None] = mapped_column(BigInteger)


class TelegramOutbox(IdMixin, TimestampMixin, Base):
    __tablename__ = "telegram_outbox"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_telegram_outbox_dedupe_key"),
        Index("idx_telegram_outbox_status_created", "status", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    update_record_id: Mapped[str | None] = mapped_column(
        ForeignKey("telegram_updates.id", ondelete="SET NULL")
    )
    chat_id: Mapped[str] = mapped_column(String(120), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(500), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    reply_markup: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[TelegramOutboxStatus] = mapped_column(
        enum_column(TelegramOutboxStatus, "telegram_outbox_status"),
        default=TelegramOutboxStatus.PENDING,
        nullable=False,
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelegramDigest(IdMixin, TimestampMixin, Base):
    __tablename__ = "telegram_digests"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "chat_id", "digest_date", name="uq_telegram_digests_owner_chat_date"
        ),
        Index("idx_telegram_digests_owner_date", "owner_id", "digest_date"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    chat_id: Mapped[str] = mapped_column(String(120), nullable=False)
    digest_date: Mapped[date] = mapped_column(nullable=False)
    project_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    digest_text: Mapped[str] = mapped_column(Text, nullable=False)
    outbox_id: Mapped[str | None] = mapped_column(
        ForeignKey("telegram_outbox.id", ondelete="SET NULL")
    )


class TestRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "test_runs"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_test_runs_job"),
        Index("idx_test_runs_owner_status_created", "owner_id", "status", "created_at"),
        Index("idx_test_runs_project_created", "project_id", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[str] = mapped_column(ForeignKey("system_jobs.id", ondelete="CASCADE"), nullable=False)
    parent_test_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("test_runs.id", ondelete="SET NULL")
    )
    test_level: Mapped[TestLevel] = mapped_column(
        enum_column(TestLevel, "test_level"), default=TestLevel.L1, nullable=False
    )
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus, "test_run_status"), default=JobStatus.RUNNING, nullable=False
    )
    confidence: Mapped[TestConfidence] = mapped_column(
        enum_column(TestConfidence, "test_confidence"), default=TestConfidence.C, nullable=False
    )
    security_decision: Mapped[SecurityDecision | None] = mapped_column(
        enum_column(SecurityDecision, "security_decision")
    )
    policy_version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(255))
    source_commit_sha: Mapped[str | None] = mapped_column(String(80))
    environment: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    static_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    runtime_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    safety_score: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int | None] = mapped_column(Integer)
    conclusion: Mapped[str | None] = mapped_column(Text)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    project: Mapped[Project] = relationship(back_populates="test_runs")
    artifacts: Mapped[list["TestArtifact"]] = relationship(
        back_populates="test_run", cascade="all, delete-orphan"
    )
    findings: Mapped[list["SecurityFinding"]] = relationship(
        back_populates="test_run", cascade="all, delete-orphan"
    )
    evidence: Mapped[list["TestEvidence"]] = relationship(
        back_populates="test_run", cascade="all, delete-orphan"
    )
    claim_verifications: Mapped[list["ClaimVerification"]] = relationship(
        back_populates="test_run", cascade="all, delete-orphan"
    )


class TestArtifact(IdMixin, Base):
    __tablename__ = "test_artifacts"
    __table_args__ = (
        UniqueConstraint("test_run_id", "path", name="uq_test_artifacts_run_path"),
        Index("idx_test_artifacts_run_category", "test_run_id", "category"),
    )

    test_run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    object_sha: Mapped[str | None] = mapped_column(String(80))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    inspected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    content_truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    test_run: Mapped[TestRun] = relationship(back_populates="artifacts")


class SecurityFinding(IdMixin, Base):
    __tablename__ = "security_findings"
    __table_args__ = (
        UniqueConstraint(
            "test_run_id", "code", "source_path", "line_number",
            name="uq_security_findings_run_location",
        ),
        Index("idx_security_findings_run_severity", "test_run_id", "severity"),
    )

    test_run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[FindingSeverity] = mapped_column(
        enum_column(FindingSeverity, "finding_severity"), nullable=False
    )
    policy_action: Mapped[PolicyAction] = mapped_column(
        enum_column(PolicyAction, "policy_action"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    source_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evidence_excerpt: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    test_run: Mapped[TestRun] = relationship(back_populates="findings")


class TestEvidence(IdMixin, Base):
    __tablename__ = "test_evidence"
    __table_args__ = (
        UniqueConstraint("test_run_id", "evidence_key", name="uq_test_evidence_run_key"),
        Index("idx_test_evidence_run_type", "test_run_id", "evidence_type"),
    )

    test_run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
    )
    evidence_key: Mapped[str] = mapped_column(String(160), nullable=False)
    evidence_type: Mapped[TestEvidenceType] = mapped_column(
        enum_column(TestEvidenceType, "test_evidence_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    storage_uri: Mapped[str | None] = mapped_column(String(2048))
    content_text: Mapped[str | None] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    test_run: Mapped[TestRun] = relationship(back_populates="evidence")


class ClaimVerification(IdMixin, Base):
    __tablename__ = "claim_verifications"
    __table_args__ = (
        UniqueConstraint("test_run_id", "claim_key", name="uq_claim_verifications_run_key"),
        Index("idx_claim_verifications_run_status", "test_run_id", "status"),
    )

    test_run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
    )
    claim_key: Mapped[str] = mapped_column(String(64), nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[ClaimVerificationStatus] = mapped_column(
        enum_column(ClaimVerificationStatus, "claim_verification_status"), nullable=False
    )
    evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("test_evidence.id", ondelete="SET NULL")
    )
    result: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    test_run: Mapped[TestRun] = relationship(back_populates="claim_verifications")


class PersonaProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "persona_profiles"
    __table_args__ = (UniqueConstraint("owner_id", name="uq_persona_profiles_owner"),)

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    long_term_persona: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    style_memory: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    recent_taste: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class VoicePreference(IdMixin, TimestampMixin, Base):
    __tablename__ = "voice_preferences"
    __table_args__ = (
        UniqueConstraint("owner_id", "preference_key", name="uq_voice_preferences_owner_key"),
        Index("idx_voice_preferences_owner_category", "owner_id", "category"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    preference_key: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ContentRule(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_rules"
    __table_args__ = (
        UniqueConstraint("owner_id", "rule_key", name="uq_content_rules_owner_key"),
        Index("idx_content_rules_owner_order", "owner_id", "sort_order"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rule_key: Mapped[str] = mapped_column(String(120), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    is_hard_rule: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PersonaExample(IdMixin, TimestampMixin, Base):
    __tablename__ = "persona_examples"
    __table_args__ = (
        Index("idx_persona_examples_owner_type_created", "owner_id", "example_type", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    example_type: Mapped[PersonaExampleType] = mapped_column(
        enum_column(PersonaExampleType, "persona_example_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    topics: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    note: Mapped[str | None] = mapped_column(Text)


class PersonaSuggestion(IdMixin, TimestampMixin, Base):
    __tablename__ = "persona_suggestions"
    __table_args__ = (
        Index("idx_persona_suggestions_owner_status_created", "owner_id", "status", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    target: Mapped[PersonaSuggestionTarget] = mapped_column(
        enum_column(PersonaSuggestionTarget, "persona_suggestion_target"), nullable=False
    )
    target_key: Mapped[str] = mapped_column(String(120), nullable=False)
    proposed_value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PersonaSuggestionStatus] = mapped_column(
        enum_column(PersonaSuggestionStatus, "persona_suggestion_status"),
        default=PersonaSuggestionStatus.PENDING,
        nullable=False,
    )
    resolved_value: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContentDraft(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_drafts"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_content_drafts_job"),
        Index("idx_content_drafts_owner_status_updated", "owner_id", "status", "updated_at"),
        Index("idx_content_drafts_project_channel", "project_id", "channel"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[str] = mapped_column(
        ForeignKey("system_jobs.id", ondelete="CASCADE"), nullable=False
    )
    research_report_id: Mapped[str] = mapped_column(
        ForeignKey("research_reports.id", ondelete="RESTRICT"), nullable=False
    )
    test_run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="RESTRICT"), nullable=False
    )
    channel: Mapped[ContentChannel] = mapped_column(
        enum_column(ContentChannel, "content_channel"), nullable=False
    )
    status: Mapped[ContentDraftStatus] = mapped_column(
        enum_column(ContentDraftStatus, "content_draft_status"),
        default=ContentDraftStatus.DRAFT,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    original_title: Mapped[str] = mapped_column(String(500), nullable=False)
    original_body: Mapped[str] = mapped_column(Text, nullable=False)
    revision_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quality_status: Mapped[ContentQualityStatus] = mapped_column(
        enum_column(ContentQualityStatus, "content_quality_status"), nullable=False
    )
    quality_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    persona_version: Mapped[int] = mapped_column(Integer, nullable=False)
    test_level: Mapped[TestLevel] = mapped_column(
        enum_column(TestLevel, "content_test_level"), nullable=False
    )
    test_confidence: Mapped[TestConfidence] = mapped_column(
        enum_column(TestConfidence, "content_test_confidence"), nullable=False
    )
    generation_prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    quality_prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str | None] = mapped_column(String(200))
    # Phase 8 将正文编辑变为追加版本；该字段是并发保护游标，0 表示尚未补齐基线版本。
    current_version_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 质量报告和 Ready 决定都必须绑定到具体版本，不能沿用编辑前的通过状态。
    quality_checked_version_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ready_version_number: Mapped[int | None] = mapped_column(Integer)


class ContentVersion(IdMixin, Base):
    """内容的不可覆盖版本。

    这张表只允许追加：AI 原稿、AI 自动返修稿和每次用户最终稿都保留。
    `ContentDraft.title/body` 只是便于列表查询的当前投影，历史真相以本表为准。
    """

    __tablename__ = "content_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_content_versions_positive_number"),
        UniqueConstraint("draft_id", "version_number", name="uq_content_versions_draft_number"),
        UniqueConstraint("owner_id", "idempotency_key", name="uq_content_versions_owner_idempotency"),
        Index("idx_content_versions_draft_created", "draft_id", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    draft_id: Mapped[str] = mapped_column(
        ForeignKey("content_drafts.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[ContentVersionKind] = mapped_column(
        enum_column(ContentVersionKind, "content_version_kind"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    parent_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("content_versions.id", ondelete="RESTRICT")
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PersonaLearningEvent(IdMixin, Base):
    """从一次真实用户编辑得到的追加式学习证据。"""

    __tablename__ = "persona_learning_events"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "idempotency_key", name="uq_learning_events_owner_idempotency"
        ),
        UniqueConstraint("to_version_id", name="uq_learning_events_to_version"),
        Index("idx_learning_events_owner_created", "owner_id", "created_at"),
        Index("idx_learning_events_draft_created", "draft_id", "created_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    draft_id: Mapped[str] = mapped_column(
        ForeignKey("content_drafts.id", ondelete="CASCADE"), nullable=False
    )
    from_version_id: Mapped[str] = mapped_column(
        ForeignKey("content_versions.id", ondelete="RESTRICT"), nullable=False
    )
    to_version_id: Mapped[str] = mapped_column(
        ForeignKey("content_versions.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[PersonaLearningEventType] = mapped_column(
        enum_column(PersonaLearningEventType, "persona_learning_event_type"), nullable=False
    )
    diff_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    signal_keys: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class GeneratedAsset(IdMixin, TimestampMixin, Base):
    """绑定具体内容版本的异步生成素材。

    URL 是供应商结果线索，不假设永久有效；只有实际复制到自有存储后才填写
    storage_path。完整 V2 results/usage 放在 result_data，避免只保存第一张图。
    """

    __tablename__ = "generated_assets"
    __table_args__ = (
        CheckConstraint("source_version_number > 0", name="ck_generated_assets_version_positive"),
        UniqueConstraint("job_id", name="uq_generated_assets_job"),
        UniqueConstraint(
            "owner_id", "request_id", name="uq_generated_assets_owner_request"
        ),
        UniqueConstraint(
            "owner_id",
            "approval_request_id",
            name="uq_generated_assets_owner_approval_request",
        ),
        UniqueConstraint(
            "provider", "provider_task_id", name="uq_generated_assets_provider_task"
        ),
        Index(
            "idx_generated_assets_draft_version_created",
            "content_draft_id",
            "source_version_number",
            "created_at",
        ),
        Index("idx_generated_assets_owner_status", "owner_id", "status"),
    )

    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    content_draft_id: Mapped[str] = mapped_column(
        ForeignKey("content_drafts.id", ondelete="CASCADE"), nullable=False
    )
    content_version_id: Mapped[str] = mapped_column(
        ForeignKey("content_versions.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[str] = mapped_column(
        ForeignKey("system_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    source_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    asset_type: Mapped[GeneratedAssetType] = mapped_column(
        enum_column(GeneratedAssetType, "generated_asset_type"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    workflow: Mapped[str | None] = mapped_column(String(200))
    provider_task_id: Mapped[str | None] = mapped_column(String(200))
    request_id: Mapped[str] = mapped_column(String(200), nullable=False)
    approval_request_id: Mapped[str | None] = mapped_column(String(200))
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[GeneratedAssetStatus] = mapped_column(
        enum_column(GeneratedAssetStatus, "generated_asset_status"),
        default=GeneratedAssetStatus.REQUESTED,
        nullable=False,
    )
    result_url: Mapped[str | None] = mapped_column(String(4096))
    storage_path: Mapped[str | None] = mapped_column(String(2048))
    storage_attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    storage_error_code: Mapped[str | None] = mapped_column(String(120))
    storage_error_message: Mapped[str | None] = mapped_column(Text)
    storage_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    content_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    result_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    estimated_cost_cny: Mapped[Decimal] = mapped_column(
        Numeric(12, 4), default=Decimal("0"), nullable=False
    )
    actual_cost_cny: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    error_code: Mapped[str | None] = mapped_column(String(120))
    error_message: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
