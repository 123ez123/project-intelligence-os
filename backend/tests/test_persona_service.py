import pytest

from app.core.enums import PersonaSuggestionStatus, PersonaSuggestionTarget
from app.persona.service import (
    create_suggestion,
    initialize_workspace,
    load_workspace,
    resolve_suggestion,
)


@pytest.mark.asyncio
async def test_persona_initialization_is_idempotent_and_does_not_fake_learning(session, owner):
    first = await initialize_workspace(session, owner_id=owner.id)
    second = await initialize_workspace(session, owner_id=owner.id)

    assert first.profile is not None
    assert first.profile.id == second.profile.id
    assert first.profile.style_memory == {"patterns": [], "evidence_count": 0}
    assert first.profile.recent_taste == {"signals": [], "expires_at": None}
    assert len(first.voice_preferences) == 5
    assert len(first.content_rules) == 6
    assert first.examples == []


@pytest.mark.asyncio
async def test_long_term_persona_changes_only_after_multi_evidence_acceptance(session, owner):
    workspace = await initialize_workspace(session, owner_id=owner.id)
    assert workspace.profile is not None
    original_version = workspace.profile.version

    with pytest.raises(ValueError, match="至少需要两条"):
        await create_suggestion(
            session,
            owner_id=owner.id,
            target=PersonaSuggestionTarget.VOICE,
            target_key="lead_with_conclusion",
            proposed_value={"statement": "先给结论。"},
            reason="一次修改还不够形成稳定偏好。",
            evidence_refs=["draft-1"],
        )

    suggestion = await create_suggestion(
        session,
        owner_id=owner.id,
        target=PersonaSuggestionTarget.VOICE,
        target_key="lead_with_conclusion",
        proposed_value={"statement": "先给结论，再按需展开。", "category": "开头习惯"},
        reason="两次最终稿都把结论移到了开头。",
        evidence_refs=["draft-1", "draft-2"],
    )
    before_accept = await load_workspace(session, owner_id=owner.id)
    assert all(item.preference_key != "lead_with_conclusion" for item in before_accept.voice_preferences)

    accepted = await resolve_suggestion(
        session,
        owner_id=owner.id,
        suggestion_id=suggestion.id,
        decision=PersonaSuggestionStatus.ACCEPTED,
    )
    after_accept = await load_workspace(session, owner_id=owner.id)

    assert accepted.status == PersonaSuggestionStatus.ACCEPTED
    assert any(item.preference_key == "lead_with_conclusion" for item in after_accept.voice_preferences)
    assert after_accept.profile is not None and after_accept.profile.version == original_version + 1

    with pytest.raises(ValueError, match="已经处理"):
        await resolve_suggestion(
            session,
            owner_id=owner.id,
            suggestion_id=suggestion.id,
            decision=PersonaSuggestionStatus.REJECTED,
        )
