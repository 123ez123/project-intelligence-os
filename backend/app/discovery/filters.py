import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.enums import FilterReason, SourceType
from app.discovery.candidates import Candidate


FILTER_VERSION = "rule-filter-v1"


DEFAULT_RELEVANCE_TERMS = (
    "ai video",
    "ai animation",
    "animation",
    "blender",
    "3d",
    "agent",
    "coding agent",
    "codex",
    "mcp",
    "automation",
    "workflow",
    "developer tool",
    "productivity",
    "generative",
    "llm",
    "openai",
    "embedding",
    "inference",
    "image generation",
    "video generation",
    "text-to-video",
    "image-to-video",
)

DEFAULT_SPAM_TERMS = (
    "free followers",
    "free likes",
    "casino bonus",
    "airdrop bot",
    "crypto giveaway",
)


@dataclass(frozen=True)
class FilterPolicy:
    inactive_days: int = 730
    high_signal_stars: int = 25
    low_signal_grace_days: int = 14
    relevance_terms: tuple[str, ...] = DEFAULT_RELEVANCE_TERMS
    spam_terms: tuple[str, ...] = DEFAULT_SPAM_TERMS


@dataclass(frozen=True)
class FilterDecision:
    accepted: bool
    reasons: tuple[FilterReason, ...] = field(default_factory=tuple)
    detail: dict[str, Any] = field(default_factory=dict)
    version: str = FILTER_VERSION


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _matches_term(text: str, term: str) -> bool:
    """短词使用单词边界，避免 `ai` 误命中 `maintainer` 这类文字。"""

    pattern = rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def evaluate_candidate(
    candidate: Candidate,
    *,
    policy: FilterPolicy | None = None,
    now: datetime | None = None,
) -> FilterDecision:
    policy = policy or FilterPolicy()
    current = _utc(now or datetime.now(timezone.utc))
    reasons: list[FilterReason] = []
    detail: dict[str, Any] = {}

    if candidate.is_fork:
        reasons.append(FilterReason.FILTERED_FORK)
    if candidate.archived:
        reasons.append(FilterReason.FILTERED_ARCHIVED)
    if candidate.disabled:
        reasons.append(FilterReason.FILTERED_DISABLED)

    if candidate.last_commit_at is not None:
        last_commit = _utc(candidate.last_commit_at)
        inactive_cutoff = current - timedelta(days=policy.inactive_days)
        if last_commit < inactive_cutoff:
            reasons.append(FilterReason.FILTERED_INACTIVE)
            detail["inactive_days"] = (current - last_commit).days

    searchable = " ".join(
        value
        for value in (
            candidate.title,
            candidate.description or "",
            " ".join(candidate.topics),
        )
        if value
    ).lower()

    spam_matches = [term for term in policy.spam_terms if _matches_term(searchable, term)]
    if spam_matches:
        reasons.append(FilterReason.FILTERED_SPAM)
        detail["spam_terms"] = spam_matches

    relevance_matches = [term for term in policy.relevance_terms if _matches_term(searchable, term)]
    signal_score = (
        candidate.stars
        if candidate.source.value == "GITHUB"
        else candidate.engagement_score
    )
    repository_high_signal = (
        candidate.source == SourceType.GITHUB
        and candidate.stars >= policy.high_signal_stars
    )
    if not relevance_matches and not repository_high_signal:
        reasons.append(FilterReason.FILTERED_IRRELEVANT)
    else:
        detail["relevance_terms"] = relevance_matches

    repository_age_days: int | None = None
    if candidate.repository_created_at is not None:
        repository_age_days = (current - _utc(candidate.repository_created_at)).days
    has_description = bool((candidate.description or "").strip())
    if (
        candidate.source == SourceType.GITHUB
        and signal_score < 2
        and candidate.forks == 0
        and not has_description
        and (repository_age_days is None or repository_age_days > policy.low_signal_grace_days)
    ):
        reasons.append(FilterReason.FILTERED_LOW_SIGNAL)
        detail["repository_age_days"] = repository_age_days

    # 去重后保持原顺序，防止同一原因重复写入数据库。
    unique_reasons = tuple(dict.fromkeys(reasons))
    return FilterDecision(
        accepted=not unique_reasons,
        reasons=unique_reasons,
        detail=detail,
    )
