from enum import Enum


class StrEnum(str, Enum):
    """Python 3.10 兼容的字符串枚举基类。"""


class ProjectStatus(StrEnum):
    NEW = "NEW"
    WATCHING = "WATCHING"
    SAVED = "SAVED"
    TEST_QUEUED = "TEST_QUEUED"
    TESTING = "TESTING"
    TESTED = "TESTED"
    ADOPTED = "ADOPTED"
    CONTENT_READY = "CONTENT_READY"
    PUBLISHED = "PUBLISHED"
    IGNORED = "IGNORED"
    REJECTED = "REJECTED"


class SourceType(StrEnum):
    GITHUB = "GITHUB"
    HACKER_NEWS = "HACKER_NEWS"
    REDDIT = "REDDIT"
    MANUAL_URL = "MANUAL_URL"


class JobType(StrEnum):
    DISCOVERY = "DISCOVERY"
    RESEARCH = "RESEARCH"
    TEST = "TEST"
    CONTENT = "CONTENT"
    IMAGE = "IMAGE"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class BudgetEventType(StrEnum):
    RESERVED = "RESERVED"
    CONSUMED = "CONSUMED"
    RELEASED = "RELEASED"
    ADJUSTED = "ADJUSTED"

