from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import re
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ContentDraftStatus,
    ContentVersionKind,
    PersonaLearningEventType,
    PersonaSuggestionStatus,
    PersonaSuggestionTarget,
    TestConfidence,
    TestLevel,
)
from app.db.models import (
    ContentDraft,
    ContentVersion,
    PersonaLearningEvent,
    PersonaProfile,
    PersonaSuggestion,
)
from app.persona.service import create_suggestion


TEST_EXPERIENCE_PATTERN = re.compile(
    r"(我(?!们).{0,6}(?:实测|亲测|测试|试过|跑过|运行过|安装过|体验过|上手)|"
    r"实际(?:运行|测试|体验)|亲自(?:测试|运行|体验)|上手跑|跑了一遍|"
    r"\bI\s+(?:tested|tried|ran|installed|used)\b|\bhands[- ]on\b)",
    re.IGNORECASE,
)

LEARNABLE_PHRASES = (
    "让我们一起来看看",
    "值得关注的是",
    "非常值得关注",
    "综上所述",
    "赋能",
    "堪称",
    "颠覆",
    "无疑",
)
RIGID_TRANSITIONS = ("首先", "其次", "最后")


@dataclass(frozen=True)
class SaveUserEditResult:
    version: ContentVersion
    event: PersonaLearningEvent | None
    created: bool


def _content_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\0{body}".encode("utf-8")).hexdigest()


def _field_operations(before: str, after: str, *, split_lines: bool) -> list[dict[str, Any]]:
    old_units = before.splitlines(keepends=True) if split_lines else list(before)
    new_units = after.splitlines(keepends=True) if split_lines else list(after)
    operations: list[dict[str, Any]] = []
    for tag, old_start, old_end, new_start, new_end in SequenceMatcher(
        None, old_units, new_units, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        operations.append(
            {
                "operation": tag.upper(),
                "old_range": [old_start, old_end],
                "new_range": [new_start, new_end],
                "removed": "".join(old_units[old_start:old_end]),
                "added": "".join(new_units[new_start:new_end]),
            }
        )
    return operations


def build_structured_diff(
    *, before_title: str, before_body: str, after_title: str, after_body: str
) -> dict[str, Any]:
    """生成可追踪的结构化 diff。

    完整正文由前后两个 ContentVersion 保留；diff 记录精确位置和增删内容，
    因此后续学习不需要根据摘要反推用户改了什么。
    """

    return {
        "schema_version": "content-edit-diff-v1",
        "before_hash": _content_hash(before_title, before_body),
        "after_hash": _content_hash(after_title, after_body),
        "changed_fields": [
            field
            for field, before, after in (
                ("title", before_title, after_title),
                ("body", before_body, after_body),
            )
            if before != after
        ],
        "title": {
            "before": before_title,
            "after": after_title,
            "char_delta": len(after_title) - len(before_title),
            "operations": _field_operations(before_title, after_title, split_lines=False),
        },
        "body": {
            "char_delta": len(after_body) - len(before_body),
            "operations": _field_operations(before_body, after_body, split_lines=True),
        },
    }


def derive_learning_signals(
    *, before_title: str, before_body: str, after_title: str, after_body: str
) -> list[str]:
    """只从可确定的文本变化产生信号，不用语义猜测冒充用户偏好。"""

    signals: list[str] = []
    before_all = f"{before_title}\n{before_body}"
    after_all = f"{after_title}\n{after_body}"
    for phrase in LEARNABLE_PHRASES:
        if phrase in before_all and phrase not in after_all:
            signals.append(f"avoid_phrase:{phrase}")
    if len(before_title) >= 12 and len(after_title) <= int(len(before_title) * 0.8):
        signals.append("prefer_concise_titles")
    if len(before_body) - len(after_body) >= 40 and len(after_body) <= int(len(before_body) * 0.85):
        signals.append("prefer_concise_body")
    before_transitions = sum(before_all.count(item) for item in RIGID_TRANSITIONS)
    after_transitions = sum(after_all.count(item) for item in RIGID_TRANSITIONS)
    if before_transitions >= 2 and before_transitions - after_transitions >= 2:
        signals.append("avoid_rigid_transitions")
    return list(dict.fromkeys(signals))


def find_user_edit_fact_boundary_violations(
    draft: ContentDraft, *, title: str, body: str
) -> list[str]:
    """用于保存和 Ready 前的确定性事实底线检查。"""

    allows_wording = (
        draft.test_level == TestLevel.L2
        and draft.test_confidence in {TestConfidence.A, TestConfidence.B}
        and bool((draft.input_snapshot.get("test") or {}).get("allows_first_person_test_wording"))
    )
    if not allows_wording and TEST_EXPERIENCE_PATTERN.search(f"{title}\n{body}"):
        return ["当前证据不支持“亲测/我测试/I tested”等第一人称实测措辞。"]
    return []


async def assert_current_version_fact_boundary(
    session: AsyncSession, *, owner_id: str, draft_id: str
) -> None:
    """Ready 端点可直接调用的所有权 + 当前版本事实检查。"""

    draft = await session.scalar(
        select(ContentDraft)
        .where(ContentDraft.id == draft_id, ContentDraft.owner_id == owner_id)
        .execution_options(populate_existing=True)
    )
    if draft is None:
        raise ValueError("Content draft does not exist for this owner")
    violations = find_user_edit_fact_boundary_violations(draft, title=draft.title, body=draft.body)
    if violations:
        raise ValueError(violations[0])


async def initialize_draft_versions(
    session: AsyncSession, *, draft: ContentDraft
) -> ContentVersion:
    """在草稿生成事务内幂等保存 AI 基线，不等到用户编辑才补历史。"""

    if not draft.id:
        await session.flush()
    existing = await session.scalar(
        select(ContentVersion)
        .where(ContentVersion.draft_id == draft.id, ContentVersion.owner_id == draft.owner_id)
        .order_by(ContentVersion.version_number.desc())
        .limit(1)
    )
    if existing is not None:
        draft.current_version_number = existing.version_number
        return existing

    original = ContentVersion(
        owner_id=draft.owner_id,
        draft_id=draft.id,
        version_number=1,
        kind=ContentVersionKind.AI_ORIGINAL,
        title=draft.original_title,
        body=draft.original_body,
        parent_version_id=None,
        idempotency_key=f"bootstrap:{draft.id}:ai-original",
        content_hash=_content_hash(draft.original_title, draft.original_body),
    )
    session.add(original)
    await session.flush()
    latest = original
    if (
        draft.revision_count > 0
        or draft.title != draft.original_title
        or draft.body != draft.original_body
    ):
        latest = ContentVersion(
            owner_id=draft.owner_id,
            draft_id=draft.id,
            version_number=2,
            kind=ContentVersionKind.AI_REVISED,
            title=draft.title,
            body=draft.body,
            parent_version_id=original.id,
            idempotency_key=f"bootstrap:{draft.id}:ai-revised",
            content_hash=_content_hash(draft.title, draft.body),
        )
        session.add(latest)
        await session.flush()
    draft.current_version_number = latest.version_number
    draft.quality_checked_version_number = latest.version_number
    if draft.status in {ContentDraftStatus.READY, ContentDraftStatus.PUBLISHED}:
        draft.ready_version_number = latest.version_number
    return latest


async def save_user_edit(
    session: AsyncSession,
    *,
    owner_id: str,
    draft_id: str,
    title: str,
    body: str,
    edit_request_id: str,
    base_version_number: int,
) -> SaveUserEditResult:
    title = title.strip()
    body = body.strip()
    request_id = edit_request_id.strip()
    if not title or len(title) > 500:
        raise ValueError("标题必须为 1–500 个字符。")
    if not body or len(body) > 50_000:
        raise ValueError("正文必须为 1–50000 个字符。")
    if not request_id or len(request_id) > 160:
        raise ValueError("edit_request_id 必须为 1–160 个字符。")
    if base_version_number < 0:
        raise ValueError("base_version_number 不能小于 0。")

    version_key = f"user-edit:{request_id}"
    event_key = f"learning:{request_id}"
    existing_event = await session.scalar(
        select(PersonaLearningEvent).where(
            PersonaLearningEvent.owner_id == owner_id,
            PersonaLearningEvent.idempotency_key == event_key,
        )
    )
    if existing_event is not None:
        existing_version = await session.scalar(
            select(ContentVersion).where(
                ContentVersion.id == existing_event.to_version_id,
                ContentVersion.owner_id == owner_id,
            )
        )
        if (
            existing_version is None
            or existing_event.draft_id != draft_id
            or existing_version.title != title
            or existing_version.body != body
        ):
            raise ValueError("同一 edit_request_id 已用于不同的编辑内容。")
        return SaveUserEditResult(version=existing_version, event=existing_event, created=False)

    draft = await session.scalar(
        select(ContentDraft)
        .where(ContentDraft.id == draft_id, ContentDraft.owner_id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if draft is None:
        raise ValueError("Content draft does not exist for this owner")
    if draft.status == ContentDraftStatus.PUBLISHED:
        raise ValueError("已发布内容不能直接改写，请新建草稿。")

    observed_version_number = draft.current_version_number
    if base_version_number != observed_version_number:
        raise ValueError(
            f"草稿已被其他编辑更新：当前版本为 {observed_version_number}，请刷新后重试。"
        )

    previous = await initialize_draft_versions(session, draft=draft)
    if previous.title == title and previous.body == body:
        await session.commit()
        return SaveUserEditResult(version=previous, event=None, created=False)

    next_number = previous.version_number + 1
    diff_data = build_structured_diff(
        before_title=previous.title,
        before_body=previous.body,
        after_title=title,
        after_body=body,
    )
    signals = derive_learning_signals(
        before_title=previous.title,
        before_body=previous.body,
        after_title=title,
        after_body=body,
    )
    violations = find_user_edit_fact_boundary_violations(draft, title=title, body=body)
    diff_data["fact_boundary_violations"] = violations
    version = ContentVersion(
        owner_id=owner_id,
        draft_id=draft.id,
        version_number=next_number,
        kind=ContentVersionKind.USER_EDIT,
        title=title,
        body=body,
        parent_version_id=previous.id,
        idempotency_key=version_key,
        content_hash=_content_hash(title, body),
    )
    session.add(version)
    await session.flush()
    event = PersonaLearningEvent(
        owner_id=owner_id,
        draft_id=draft.id,
        from_version_id=previous.id,
        to_version_id=version.id,
        event_type=PersonaLearningEventType.CONTENT_EDIT,
        diff_data=diff_data,
        signal_keys=signals,
        idempotency_key=event_key,
    )
    session.add(event)
    await session.flush()

    profile = await session.scalar(
        select(PersonaProfile).where(PersonaProfile.owner_id == owner_id).with_for_update()
    )
    if profile is None:
        raise ValueError("Persona workspace is not initialized")
    recent = dict(profile.recent_taste or {})
    recent_signals = list(recent.get("signals") or [])
    recent_signals.append(
        {
            "event_id": event.id,
            "draft_id": draft.id,
            "signal_keys": signals,
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    recent["signals"] = recent_signals[-20:]
    recent["expires_at"] = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    profile.recent_taste = recent

    # 用条件 UPDATE 而不只依赖 ORM 锁：SQLite 不支持 FOR UPDATE，
    # PostgreSQL 多 Worker 下也能以 rowcount 明确识别过期写入。
    target_status = (
        ContentDraftStatus.DRAFT
        if draft.status == ContentDraftStatus.READY
        else draft.status
    )
    update_result = await session.execute(
        update(ContentDraft)
        .where(
            ContentDraft.id == draft.id,
            ContentDraft.owner_id == owner_id,
            ContentDraft.current_version_number == previous.version_number,
        )
        .values(
            title=title,
            body=body,
            current_version_number=next_number,
            status=target_status,
            ready_version_number=None,
        )
        .execution_options(synchronize_session=False)
    )
    if update_result.rowcount != 1:
        await session.rollback()
        raise ValueError("草稿已被其他编辑更新，本次修改未保存。")

    for signal in signals:
        try:
            await create_suggestion_for_repeated_signal(
                session,
                owner_id=owner_id,
                signal_key=signal,
                commit=False,
            )
        except ValueError as exc:
            if "两个不同草稿" not in str(exc):
                raise
    await session.commit()
    await session.refresh(version)
    await session.refresh(event)
    await session.refresh(draft)
    return SaveUserEditResult(version=version, event=event, created=True)


def _signal_suggestion(signal_key: str) -> tuple[PersonaSuggestionTarget, str, dict[str, Any]]:
    if signal_key.startswith("avoid_phrase:"):
        phrase = signal_key.split(":", 1)[1]
        if phrase not in LEARNABLE_PHRASES:
            raise ValueError("该信号不在可靠的自动学习白名单中。")
        suffix = hashlib.sha256(phrase.encode("utf-8")).hexdigest()[:10]
        return (
            PersonaSuggestionTarget.VOICE,
            f"avoid_learned_phrase_{suffix}",
            {"statement": f"避免使用“{phrase}”。", "category": "禁用表达"},
        )
    mappings: dict[str, tuple[PersonaSuggestionTarget, str, dict[str, Any]]] = {
        "prefer_concise_titles": (
            PersonaSuggestionTarget.VOICE,
            "prefer_concise_titles",
            {"statement": "标题保持简洁，优先删除不影响判断的修饰。", "category": "标题习惯"},
        ),
        "prefer_concise_body": (
            PersonaSuggestionTarget.VOICE,
            "prefer_concise_body",
            {"statement": "正文优先保留结论、证据和判断，删去不影响理解的铺垫。", "category": "篇幅"},
        ),
        "avoid_rigid_transitions": (
            PersonaSuggestionTarget.VOICE,
            "avoid_rigid_transitions",
            {"statement": "避免机械套用“首先、其次、最后”式转折。", "category": "节奏"},
        ),
    }
    if signal_key not in mappings:
        raise ValueError("该信号不在可靠的自动学习白名单中。")
    return mappings[signal_key]


async def create_suggestion_for_repeated_signal(
    session: AsyncSession, *, owner_id: str, signal_key: str, commit: bool = True
) -> PersonaSuggestion:
    """只从至少两个不同草稿的同一确定性信号生成待批准建议。"""

    target, target_key, proposed_value = _signal_suggestion(signal_key)
    events = list(
        await session.scalars(
            select(PersonaLearningEvent)
            .where(PersonaLearningEvent.owner_id == owner_id)
            .order_by(PersonaLearningEvent.created_at.asc())
        )
    )
    matched: list[PersonaLearningEvent] = []
    seen_drafts: set[str] = set()
    for event in events:
        if signal_key in event.signal_keys and event.draft_id not in seen_drafts:
            matched.append(event)
            seen_drafts.add(event.draft_id)
    if len(matched) < 2:
        raise ValueError("长期偏好建议至少需要两个不同草稿的独立 Learning Event。")

    existing = await session.scalar(
        select(PersonaSuggestion)
        .where(
            PersonaSuggestion.owner_id == owner_id,
            PersonaSuggestion.target == target,
            PersonaSuggestion.target_key == target_key,
            PersonaSuggestion.status == PersonaSuggestionStatus.PENDING,
        )
        .order_by(PersonaSuggestion.created_at.desc())
        .limit(1)
    )
    if existing is not None:
        return existing
    evidence_refs = [f"learning-event:{event.id}" for event in matched]
    return await create_suggestion(
        session,
        owner_id=owner_id,
        target=target,
        target_key=target_key,
        proposed_value=proposed_value,
        reason=(
            f"系统在 {len(matched)} 个不同草稿中观察到同一可验证修改信号：{signal_key}。"
        ),
        evidence_refs=evidence_refs,
        commit=commit,
    )
