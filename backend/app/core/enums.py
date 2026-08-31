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


class CandidateStatus(StrEnum):
    DISCOVERED = "DISCOVERED"
    FILTERED = "FILTERED"
    ACCEPTED = "ACCEPTED"
    PERSISTED = "PERSISTED"
    FAILED = "FAILED"


class FilterReason(StrEnum):
    FILTERED_FORK = "FILTERED_FORK"
    FILTERED_ARCHIVED = "FILTERED_ARCHIVED"
    FILTERED_DISABLED = "FILTERED_DISABLED"
    FILTERED_DUPLICATE = "FILTERED_DUPLICATE"
    FILTERED_INACTIVE = "FILTERED_INACTIVE"
    FILTERED_LOW_SIGNAL = "FILTERED_LOW_SIGNAL"
    FILTERED_IRRELEVANT = "FILTERED_IRRELEVANT"
    FILTERED_SPAM = "FILTERED_SPAM"


class ScreeningDecision(StrEnum):
    IGNORE = "IGNORE"
    WATCH = "WATCH"
    RESEARCH = "RESEARCH"
    DEEP_ANALYZE = "DEEP_ANALYZE"


class EvidenceType(StrEnum):
    OFFICIAL_CLAIM = "OFFICIAL_CLAIM"
    EXTERNAL_EVIDENCE = "EXTERNAL_EVIDENCE"
    SYSTEM_INFERENCE = "SYSTEM_INFERENCE"
    TEST_EVIDENCE = "TEST_EVIDENCE"


class JobType(StrEnum):
    DISCOVERY = "DISCOVERY"
    RESEARCH = "RESEARCH"
    TEST = "TEST"
    CONTENT = "CONTENT"
    IMAGE = "IMAGE"
    TELEGRAM = "TELEGRAM"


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


class TelegramUpdateStatus(StrEnum):
    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class TelegramOutboxStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"


class TelegramIntent(StrEnum):
    TODAY_DIGEST = "TODAY_DIGEST"
    URL_RESEARCH = "URL_RESEARCH"
    SAVE_ORDINAL = "SAVE_ORDINAL"
    IGNORE_ORDINAL = "IGNORE_ORDINAL"
    RESEARCH_ORDINAL = "RESEARCH_ORDINAL"
    TEST_ORDINAL = "TEST_ORDINAL"
    CONTENT_ORDINAL = "CONTENT_ORDINAL"
    SYSTEM_STATUS = "SYSTEM_STATUS"
    HELP = "HELP"


class TestLevel(StrEnum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class TestConfidence(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class SecurityDecision(StrEnum):
    ELIGIBLE_FOR_L2 = "ELIGIBLE_FOR_L2"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    BLOCKED = "BLOCKED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class FindingSeverity(StrEnum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class PolicyAction(StrEnum):
    REVIEW = "REVIEW"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    BLOCK = "BLOCK"


class TestEvidenceType(StrEnum):
    LOG = "LOG"
    SCREENSHOT = "SCREENSHOT"
    METRIC = "METRIC"
    REPORT = "REPORT"


class ClaimVerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    NOT_VERIFIED = "NOT_VERIFIED"
    FAILED = "FAILED"
    NOT_TESTED = "NOT_TESTED"


class PersonaExampleType(StrEnum):
    SATISFIED = "SATISFIED"
    USER_FINAL = "USER_FINAL"
    PERFORMING = "PERFORMING"
    AI_ORIGINAL = "AI_ORIGINAL"
    NEGATIVE = "NEGATIVE"


class PersonaSuggestionTarget(StrEnum):
    PERSONA = "PERSONA"
    VOICE = "VOICE"
    CONTENT_RULE = "CONTENT_RULE"


class PersonaSuggestionStatus(StrEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class ContentChannel(StrEnum):
    X = "X"
    XIAOHONGSHU = "XIAOHONGSHU"


class ContentDraftStatus(StrEnum):
    DRAFT = "DRAFT"
    READY = "READY"
    PUBLISHED = "PUBLISHED"


class ContentQualityStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"


class ContentVersionKind(StrEnum):
    AI_ORIGINAL = "AI_ORIGINAL"
    AI_REVISED = "AI_REVISED"
    USER_EDIT = "USER_EDIT"


class PersonaLearningEventType(StrEnum):
    CONTENT_EDIT = "CONTENT_EDIT"
