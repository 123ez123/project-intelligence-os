from datetime import datetime, timezone

import pytest
import httpx
from sqlalchemy import func, select

from app.content.learning import (
    assert_current_version_fact_boundary,
    create_suggestion_for_repeated_signal,
    initialize_draft_versions,
    save_user_edit,
)
from app.api import routes
from app.core.config import Settings
from app.db.session import get_session
from app.main import app
from app.core.enums import (
    ContentChannel,
    ContentDraftStatus,
    ContentQualityStatus,
    ContentVersionKind,
    JobStatus,
    JobType,
    PersonaSuggestionStatus,
    PersonaSuggestionTarget,
    SecurityDecision,
    TestConfidence as ConfidenceGrade,
    TestLevel as Level,
)
from app.db.models import (
    ContentDraft,
    ContentVersion,
    PersonaLearningEvent,
    PersonaProfile,
    Project,
    ResearchReport,
    TestRun as DbTestRun,
)
from app.jobs.service import create_job
from app.persona.service import initialize_workspace, load_workspace, resolve_suggestion


async def _make_draft(session, owner, *, suffix: str, status=ContentDraftStatus.DRAFT):
    await initialize_workspace(session, owner_id=owner.id)
    project = Project(
        owner_id=owner.id,
        canonical_url=f"https://github.com/example/{suffix}",
        title=f"example/{suffix}",
    )
    session.add(project)
    await session.flush()
    research_job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id=f"learning-research-{suffix}",
            dedupe_key=f"learning-research-{suffix}",
            owner_id=owner.id,
        )
    ).job
    report = ResearchReport(
        project_id=project.id,
        job_id=research_job.id,
        prompt_version="research-v1",
        provider="fake",
        executive_summary="研究摘要",
        test_recommendation="静态核验",
        report={},
    )
    session.add(report)
    await session.flush()
    test_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id=f"learning-test-{suffix}",
            dedupe_key=f"learning-test-{suffix}",
            owner_id=owner.id,
        )
    ).job
    run = DbTestRun(
        owner_id=owner.id,
        project_id=project.id,
        job_id=test_job.id,
        test_level=Level.L1,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.C,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-v1",
        conclusion="只完成静态核验",
        completed_at=datetime.now(timezone.utc),
    )
    session.add(run)
    await session.flush()
    content_job = (
        await create_job(
            session,
            job_type=JobType.CONTENT,
            request_id=f"learning-content-{suffix}",
            dedupe_key=f"learning-content-{suffix}",
            owner_id=owner.id,
        )
    ).job
    original_title = "这是一个非常冗长且值得关注的项目标题"
    original_body = (
        "让我们一起来看看这个项目。首先介绍背景，其次介绍功能，最后再下结论。"
        + "这是一段可以删减的铺垫。" * 8
    )
    draft = ContentDraft(
        owner_id=owner.id,
        project_id=project.id,
        job_id=content_job.id,
        research_report_id=report.id,
        test_run_id=run.id,
        channel=ContentChannel.X,
        status=status,
        title="这是一条非常冗长而且需要删减的项目标题",
        body=original_body.replace("让我们一起来看看", "直接看结论"),
        original_title=original_title,
        original_body=original_body,
        revision_count=1,
        quality_status=ContentQualityStatus.PASSED,
        quality_report={"passed": True},
        evidence_snapshot={},
        input_snapshot={"test": {"allows_first_person_test_wording": False}},
        persona_version=1,
        test_level=Level.L1,
        test_confidence=ConfidenceGrade.C,
        generation_prompt_version="generation-v1",
        quality_prompt_version="quality-v1",
        provider="fake",
    )
    session.add(draft)
    await session.flush()
    await initialize_draft_versions(session, draft=draft)
    await session.commit()
    return draft


@pytest.mark.asyncio
async def test_ai_baselines_are_append_only_and_user_edit_is_idempotent(session, owner):
    draft = await _make_draft(session, owner, suffix="one", status=ContentDraftStatus.READY)
    baselines = list(
        await session.scalars(
            select(ContentVersion)
            .where(ContentVersion.draft_id == draft.id)
            .order_by(ContentVersion.version_number)
        )
    )
    assert [item.kind for item in baselines] == [
        ContentVersionKind.AI_ORIGINAL,
        ContentVersionKind.AI_REVISED,
    ]
    assert draft.current_version_number == 2
    assert draft.quality_checked_version_number == 2
    assert draft.ready_version_number == 2

    profile = await session.scalar(select(PersonaProfile).where(PersonaProfile.owner_id == owner.id))
    long_term_before = dict(profile.long_term_persona)
    style_before = dict(profile.style_memory)
    result = await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="项目结论",
        body="它解决了具体问题，但当前只有 L1 静态核验证据。",
        edit_request_id="edit-one",
        base_version_number=2,
    )
    repeated = await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="项目结论",
        body="它解决了具体问题，但当前只有 L1 静态核验证据。",
        edit_request_id="edit-one",
        base_version_number=2,
    )
    await session.refresh(draft)
    await session.refresh(profile)

    assert result.created is True and result.event is not None
    assert repeated.created is False and repeated.version.id == result.version.id
    assert draft.status == ContentDraftStatus.DRAFT
    assert draft.current_version_number == 3
    assert draft.quality_checked_version_number == 2
    assert draft.ready_version_number is None
    assert profile.long_term_persona == long_term_before
    assert profile.style_memory == style_before
    assert profile.recent_taste["signals"][-1]["event_id"] == result.event.id
    assert await session.scalar(
        select(func.count(ContentVersion.id)).where(ContentVersion.draft_id == draft.id)
    ) == 3
    assert await session.scalar(
        select(func.count(PersonaLearningEvent.id)).where(PersonaLearningEvent.draft_id == draft.id)
    ) == 1


@pytest.mark.asyncio
async def test_no_change_and_stale_version_do_not_create_learning_event(session, owner):
    draft = await _make_draft(session, owner, suffix="stale")
    no_change = await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title=draft.title,
        body=draft.body,
        edit_request_id="no-change",
        base_version_number=2,
    )
    assert no_change.created is False and no_change.event is None

    await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="更短标题",
        body="保留有依据的结论。",
        edit_request_id="winner",
        base_version_number=2,
    )
    with pytest.raises(ValueError, match="已被其他编辑更新"):
        await save_user_edit(
            session,
            owner_id=owner.id,
            draft_id=draft.id,
            title="过期写入",
            body="这次修改不应覆盖新版本。",
            edit_request_id="loser",
            base_version_number=2,
        )


@pytest.mark.asyncio
async def test_l1_user_edit_test_claim_is_saved_but_blocked_from_ready(session, owner):
    draft = await _make_draft(session, owner, suffix="fact")
    result = await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="项目结论",
        body="我亲测运行后觉得它很稳定。",
        edit_request_id="fabricated-test",
        base_version_number=2,
    )
    assert result.event is not None
    assert result.event.diff_data["fact_boundary_violations"]
    with pytest.raises(ValueError, match="当前证据不支持"):
        await assert_current_version_fact_boundary(
            session, owner_id=owner.id, draft_id=draft.id
        )


@pytest.mark.asyncio
async def test_plural_we_is_not_mistaken_for_first_person_test_claim(session, owner):
    draft = await _make_draft(session, owner, suffix="plural")
    result = await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="保守结论",
        body="我们只能确认官方测试未通过，尚未判断失败原因。",
        edit_request_id="plural-we",
        base_version_number=2,
    )
    assert result.event is not None
    assert result.event.diff_data["fact_boundary_violations"] == []


@pytest.mark.asyncio
async def test_repeated_signal_requires_two_different_drafts_and_stays_pending(session, owner):
    first = await _make_draft(session, owner, suffix="signal-one")
    second = await _make_draft(session, owner, suffix="signal-two")
    for index, draft in enumerate((first, second), start=1):
        await save_user_edit(
            session,
            owner_id=owner.id,
            draft_id=draft.id,
            title="简短标题",
            body=draft.body,
            edit_request_id=f"concise-{index}",
            base_version_number=2,
        )
        if index == 1:
            with pytest.raises(ValueError, match="两个不同草稿"):
                await create_suggestion_for_repeated_signal(
                    session, owner_id=owner.id, signal_key="prefer_concise_titles"
                )

    workspace_before = await load_workspace(session, owner_id=owner.id)
    long_term_before = dict(workspace_before.profile.long_term_persona)
    persona_version_before = workspace_before.profile.version
    suggestion = await create_suggestion_for_repeated_signal(
        session, owner_id=owner.id, signal_key="prefer_concise_titles"
    )
    workspace_after = await load_workspace(session, owner_id=owner.id)

    assert suggestion.status == PersonaSuggestionStatus.PENDING
    assert suggestion.evidence_count == 2
    assert all(item.startswith("learning-event:") for item in suggestion.evidence_refs)
    assert workspace_after.profile.long_term_persona == long_term_before

    accepted = await resolve_suggestion(
        session,
        owner_id=owner.id,
        suggestion_id=suggestion.id,
        decision=PersonaSuggestionStatus.ACCEPTED,
        edited_value={"statement": "标题要短，先保留判断。", "category": "标题习惯"},
    )
    workspace_accepted = await load_workspace(session, owner_id=owner.id)
    assert accepted.target == PersonaSuggestionTarget.VOICE
    assert accepted.status == PersonaSuggestionStatus.ACCEPTED
    assert workspace_accepted.profile.version == persona_version_before + 1


@pytest.mark.asyncio
async def test_content_edit_api_returns_versions_events_and_checks_ready_version(
    session, owner, monkeypatch
):
    draft = await _make_draft(session, owner, suffix="api-edit")
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            saved = await client.patch(
                f"/api/v1/content/drafts/{draft.id}",
                json={
                    "title": "更清楚的标题",
                    "body": "这是用户确认后的最终正文，保留证据边界。",
                    "base_version_number": 2,
                    "edit_request_id": "api-edit-request-1",
                },
            )
            stale_ready = await client.patch(
                f"/api/v1/content/drafts/{draft.id}/ready",
                json={"expected_version_number": 2},
            )
            ready = await client.patch(
                f"/api/v1/content/drafts/{draft.id}/ready",
                json={"expected_version_number": 3},
            )
            persona = await client.get("/api/v1/persona")
    finally:
        app.dependency_overrides.clear()

    assert saved.status_code == 200
    assert saved.json()["current_version_number"] == 3
    assert len(saved.json()["versions"]) == 3
    assert len(saved.json()["learning_events"]) == 1
    assert stale_ready.status_code == 409
    assert ready.status_code == 200 and ready.json()["status"] == "READY"
    assert len(persona.json()["learning_events"]) == 1
