from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from app.core.enums import SourceType


@dataclass(frozen=True)
class Candidate:
    """所有发现源共用的内部 Candidate 合同。"""

    source: SourceType
    source_external_id: str
    canonical_url: str
    title: str
    description: str | None
    author: str | None
    published_at: datetime | None
    discovered_at: datetime
    raw_metadata: dict[str, Any]

    is_fork: bool = False
    archived: bool = False
    disabled: bool = False
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    watchers: int = 0
    primary_language: str | None = None
    license_spdx: str | None = None
    topics: tuple[str, ...] = field(default_factory=tuple)
    repository_created_at: datetime | None = None
    repository_updated_at: datetime | None = None
    last_commit_at: datetime | None = None
    latest_release: dict[str, Any] | None = None

    def with_latest_release(self, latest_release: dict[str, Any] | None) -> "Candidate":
        return replace(self, latest_release=latest_release)
