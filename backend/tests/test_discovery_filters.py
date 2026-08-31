from datetime import datetime, timedelta, timezone

import pytest

from app.core.enums import FilterReason, SourceType
from app.discovery.candidates import Candidate
from app.discovery.filters import FilterPolicy, evaluate_candidate


NOW = datetime(2026, 8, 31, tzinfo=timezone.utc)


def candidate(**overrides) -> Candidate:
    values = {
        "source": SourceType.GITHUB,
        "source_external_id": "123",
        "canonical_url": "https://github.com/example/ai-animation",
        "title": "example/ai-animation",
        "description": "AI animation workflow for creators",
        "author": "example",
        "published_at": NOW - timedelta(days=30),
        "discovered_at": NOW,
        "raw_metadata": {},
        "stars": 10,
        "forks": 1,
        "repository_created_at": NOW - timedelta(days=30),
        "last_commit_at": NOW - timedelta(days=1),
    }
    values.update(overrides)
    return Candidate(**values)


@pytest.mark.parametrize(
    ("overrides", "expected_reason"),
    [
        ({"is_fork": True}, FilterReason.FILTERED_FORK),
        ({"archived": True}, FilterReason.FILTERED_ARCHIVED),
        ({"disabled": True}, FilterReason.FILTERED_DISABLED),
        (
            {"last_commit_at": NOW - timedelta(days=731)},
            FilterReason.FILTERED_INACTIVE,
        ),
        (
            {"title": "example/weather", "description": "Simple weather widget", "stars": 3},
            FilterReason.FILTERED_IRRELEVANT,
        ),
    ],
)
def test_rule_filter_records_reasons(overrides, expected_reason):
    decision = evaluate_candidate(candidate(**overrides), now=NOW)

    assert decision.accepted is False
    assert expected_reason in decision.reasons


def test_low_signal_repository_is_recorded():
    decision = evaluate_candidate(
        candidate(
            title="example/agent",
            description=None,
            stars=0,
            forks=0,
            repository_created_at=NOW - timedelta(days=30),
        ),
        now=NOW,
    )

    assert FilterReason.FILTERED_LOW_SIGNAL in decision.reasons


def test_short_term_ai_does_not_match_inside_maintainer():
    decision = evaluate_candidate(
        candidate(
            title="example/maintainer",
            description="A package maintainer dashboard",
            topics=(),
            stars=3,
        ),
        policy=FilterPolicy(relevance_terms=("ai",)),
        now=NOW,
    )

    assert FilterReason.FILTERED_IRRELEVANT in decision.reasons


def test_new_relevant_repository_passes_rules():
    decision = evaluate_candidate(candidate(), now=NOW)

    assert decision.accepted is True
    assert decision.reasons == ()


def test_real_pilot_openai_embedder_story_is_not_false_negative():
    decision = evaluate_candidate(
        candidate(
            source=SourceType.HACKER_NEWS,
            source_external_id="pilot-hn-story",
            canonical_url="https://example.com/local-embedder",
            source_url="https://news.ycombinator.com/item?id=1",
            title="Run local embedder for 0.24% of the OpenAI price",
            description=None,
            stars=0,
            forks=0,
            repository_created_at=None,
            last_commit_at=None,
            engagement_score=1,
        ),
        now=NOW,
    )

    assert decision.accepted is True


def test_high_engagement_social_post_still_needs_topic_relevance():
    decision = evaluate_candidate(
        candidate(
            source=SourceType.HACKER_NEWS,
            source_external_id="popular-unrelated",
            canonical_url="https://example.com/career-plan",
            title="What is your career plan B?",
            description=None,
            stars=0,
            repository_created_at=None,
            last_commit_at=None,
            engagement_score=200,
        ),
        now=NOW,
    )

    assert FilterReason.FILTERED_IRRELEVANT in decision.reasons
