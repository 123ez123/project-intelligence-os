from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    PersonaExampleType,
    PersonaSuggestionStatus,
    PersonaSuggestionTarget,
)
from app.db.models import (
    ContentRule,
    PersonaExample,
    PersonaLearningEvent,
    PersonaProfile,
    PersonaSuggestion,
    VoicePreference,
)


BASE_LONG_TERM_PERSONA: dict[str, Any] = {
    "confirmed": [
        "长期关注领域与工具价值判断方式以 Discovery Profile 为准。",
        "内容必须有事实、有个人判断、有真实使用价值。",
        "Persona 用来改变判断角度，不在每篇内容中机械自我介绍。",
    ],
    "unknown": [
        "长期职业背景和真实工作经历",
        "内容定位和稳定价值取向",
        "对具体项目的采用或拒绝证据",
    ],
}

BASE_VOICE_PREFERENCES = (
    ("avoid_lets_look", "禁用表达", "避免“让我们一起来看看”。"),
    ("avoid_worth_attention", "禁用表达", "避免“值得关注的是”和“非常值得关注”。"),
    ("avoid_in_summary", "禁用表达", "避免“综上所述”。"),
    ("avoid_marketing_words", "禁用表达", "避免“赋能、生态、堪称、颠覆、无疑”等空泛营销词。"),
    ("avoid_rigid_parallelism", "节奏", "避免过于整齐的排比和机械的“首先、其次、最后”。"),
)

BASE_CONTENT_RULES = (
    ("facts_and_judgment", "必须有事实、有判断、有真实使用价值。", True),
    ("evidence_levels", "重要结论必须标明来自官方、外部证据、系统推断还是真实测试。", True),
    ("no_fabrication", "禁止虚构测试、用户经历或项目能力。", True),
    ("test_wording", "静态分析不能写成“我跑过”，D 级研究不能写“我实测”。", True),
    ("review_only", "V0.1 内容只进入审核箱，不自动发布。", True),
    ("default_logic", "默认按是什么、为何注意、解决什么、研究或测试、价值、问题、适用人群、是否保留来组织判断，但不强制套模板。", False),
)


@dataclass(frozen=True)
class PersonaWorkspace:
    initialized: bool
    profile: PersonaProfile | None
    voice_preferences: list[VoicePreference]
    content_rules: list[ContentRule]
    examples: list[PersonaExample]
    suggestions: list[PersonaSuggestion]
    learning_events: list[PersonaLearningEvent]


async def load_workspace(session: AsyncSession, *, owner_id: str) -> PersonaWorkspace:
    profile = await session.scalar(
        select(PersonaProfile).where(PersonaProfile.owner_id == owner_id)
    )
    voice = list(
        await session.scalars(
            select(VoicePreference)
            .where(VoicePreference.owner_id == owner_id, VoicePreference.is_active.is_(True))
            .order_by(VoicePreference.category.asc(), VoicePreference.created_at.asc())
        )
    )
    rules = list(
        await session.scalars(
            select(ContentRule)
            .where(ContentRule.owner_id == owner_id, ContentRule.is_active.is_(True))
            .order_by(ContentRule.sort_order.asc(), ContentRule.created_at.asc())
        )
    )
    examples = list(
        await session.scalars(
            select(PersonaExample)
            .where(PersonaExample.owner_id == owner_id)
            .order_by(PersonaExample.created_at.desc())
            .limit(100)
        )
    )
    suggestions = list(
        await session.scalars(
            select(PersonaSuggestion)
            .where(PersonaSuggestion.owner_id == owner_id)
            .order_by(PersonaSuggestion.created_at.desc())
            .limit(100)
        )
    )
    learning_events = list(
        await session.scalars(
            select(PersonaLearningEvent)
            .where(PersonaLearningEvent.owner_id == owner_id)
            .order_by(PersonaLearningEvent.created_at.desc())
            .limit(20)
        )
    )
    return PersonaWorkspace(
        initialized=profile is not None,
        profile=profile,
        voice_preferences=voice,
        content_rules=rules,
        examples=examples,
        suggestions=suggestions,
        learning_events=learning_events,
    )


async def initialize_workspace(session: AsyncSession, *, owner_id: str) -> PersonaWorkspace:
    current = await load_workspace(session, owner_id=owner_id)
    if current.initialized:
        return current

    session.add(
        PersonaProfile(
            owner_id=owner_id,
            long_term_persona=BASE_LONG_TERM_PERSONA,
            # 没有真实修改样本前，这两层必须保持空白，不能把默认规则伪装成学习结果。
            style_memory={"patterns": [], "evidence_count": 0},
            recent_taste={"signals": [], "expires_at": None},
            version=1,
        )
    )
    for key, category, statement in BASE_VOICE_PREFERENCES:
        session.add(
            VoicePreference(
                owner_id=owner_id,
                preference_key=key,
                category=category,
                statement=statement,
            )
        )
    for sort_order, (key, statement, is_hard_rule) in enumerate(BASE_CONTENT_RULES):
        session.add(
            ContentRule(
                owner_id=owner_id,
                rule_key=key,
                statement=statement,
                is_hard_rule=is_hard_rule,
                sort_order=sort_order,
            )
        )
    await session.commit()
    return await load_workspace(session, owner_id=owner_id)


async def add_example(
    session: AsyncSession,
    *,
    owner_id: str,
    example_type: PersonaExampleType,
    title: str,
    content: str,
    topics: list[str],
    source_url: str | None,
    note: str | None,
) -> PersonaExample:
    normalized_topics = list(dict.fromkeys(item.strip() for item in topics if item.strip()))[:20]
    example = PersonaExample(
        owner_id=owner_id,
        example_type=example_type,
        title=title.strip(),
        content=content.strip(),
        topics=normalized_topics,
        source_url=source_url,
        note=note.strip() if note else None,
    )
    session.add(example)
    await session.commit()
    await session.refresh(example)
    return example


async def create_suggestion(
    session: AsyncSession,
    *,
    owner_id: str,
    target: PersonaSuggestionTarget,
    target_key: str,
    proposed_value: dict[str, Any],
    reason: str,
    evidence_refs: list[str],
    commit: bool = True,
) -> PersonaSuggestion:
    refs = list(dict.fromkeys(item.strip() for item in evidence_refs if item.strip()))
    if len(refs) < 2:
        raise ValueError("长期偏好建议至少需要两条独立证据。")
    suggestion = PersonaSuggestion(
        owner_id=owner_id,
        target=target,
        target_key=target_key.strip(),
        proposed_value=proposed_value,
        reason=reason.strip(),
        evidence_refs=refs,
        evidence_count=len(refs),
        status=PersonaSuggestionStatus.PENDING,
    )
    session.add(suggestion)
    if commit:
        await session.commit()
    else:
        await session.flush()
    await session.refresh(suggestion)
    return suggestion


def _required_text(value: dict[str, Any], key: str) -> str:
    text = value.get(key)
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"建议内容缺少 {key}。")
    return text.strip()


async def resolve_suggestion(
    session: AsyncSession,
    *,
    owner_id: str,
    suggestion_id: str,
    decision: PersonaSuggestionStatus,
    edited_value: dict[str, Any] | None = None,
) -> PersonaSuggestion:
    suggestion = await session.scalar(
        select(PersonaSuggestion)
        .where(PersonaSuggestion.id == suggestion_id, PersonaSuggestion.owner_id == owner_id)
        .with_for_update()
    )
    if suggestion is None:
        raise ValueError("Persona suggestion does not exist")
    if suggestion.status != PersonaSuggestionStatus.PENDING:
        raise ValueError("这条建议已经处理，不能重复修改长期记忆。")
    if decision not in {PersonaSuggestionStatus.ACCEPTED, PersonaSuggestionStatus.REJECTED}:
        raise ValueError("Suggestion decision must be ACCEPTED or REJECTED")

    resolved_value = edited_value or suggestion.proposed_value
    if decision == PersonaSuggestionStatus.ACCEPTED:
        learning_refs = [
            item.removeprefix("learning-event:")
            for item in suggestion.evidence_refs
            if item.startswith("learning-event:")
        ]
        if learning_refs:
            if len(learning_refs) != len(suggestion.evidence_refs):
                raise ValueError("学习建议的证据引用格式不一致。")
            events = list(
                await session.scalars(
                    select(PersonaLearningEvent).where(
                        PersonaLearningEvent.owner_id == owner_id,
                        PersonaLearningEvent.id.in_(learning_refs),
                    )
                )
            )
            # 接受时再次核对真实数据库证据，防止旧建议或伪造引用改写长期 Persona。
            if len(events) != len(set(learning_refs)) or len({item.draft_id for item in events}) < 2:
                raise ValueError("长期偏好建议仍需至少两个不同草稿的真实学习证据。")
        profile = await session.scalar(
            select(PersonaProfile).where(PersonaProfile.owner_id == owner_id).with_for_update()
        )
        if profile is None:
            raise ValueError("Persona workspace is not initialized")
        if suggestion.target == PersonaSuggestionTarget.PERSONA:
            statement = _required_text(resolved_value, "statement")
            long_term = dict(profile.long_term_persona)
            accepted = dict(long_term.get("accepted_rules") or {})
            accepted[suggestion.target_key] = statement
            long_term["accepted_rules"] = accepted
            profile.long_term_persona = long_term
        elif suggestion.target == PersonaSuggestionTarget.VOICE:
            statement = _required_text(resolved_value, "statement")
            preference = await session.scalar(
                select(VoicePreference).where(
                    VoicePreference.owner_id == owner_id,
                    VoicePreference.preference_key == suggestion.target_key,
                )
            )
            if preference is None:
                preference = VoicePreference(
                    owner_id=owner_id,
                    preference_key=suggestion.target_key,
                    category=str(resolved_value.get("category") or "稳定偏好"),
                    statement=statement,
                )
                session.add(preference)
            else:
                preference.statement = statement
                preference.category = str(resolved_value.get("category") or preference.category)
                preference.is_active = True
        else:
            statement = _required_text(resolved_value, "statement")
            rule = await session.scalar(
                select(ContentRule).where(
                    ContentRule.owner_id == owner_id,
                    ContentRule.rule_key == suggestion.target_key,
                )
            )
            if rule is None:
                rule = ContentRule(
                    owner_id=owner_id,
                    rule_key=suggestion.target_key,
                    statement=statement,
                    is_hard_rule=bool(resolved_value.get("is_hard_rule", False)),
                    sort_order=int(resolved_value.get("sort_order", 100)),
                )
                session.add(rule)
            else:
                rule.statement = statement
                rule.is_hard_rule = bool(resolved_value.get("is_hard_rule", rule.is_hard_rule))
                rule.is_active = True
        profile.version += 1

    suggestion.status = decision
    suggestion.resolved_value = resolved_value if decision == PersonaSuggestionStatus.ACCEPTED else None
    suggestion.resolved_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(suggestion)
    return suggestion
