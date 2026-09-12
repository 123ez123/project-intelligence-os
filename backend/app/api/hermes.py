"""Hermes 微信入口的最小只读 API。

这里不提供“执行测试、生成内容、发布”等写操作。Hermes 只是把用户问题
转换为受限查询；真正的批准、成本和状态机仍留在原有 Web/API 工作流中。
"""

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.project_queries import ProjectView, dashboard_counts, list_project_views
from app.api.schemas import (
    HermesBriefResponse,
    HermesProjectRead,
    HermesProjectSearchResponse,
)
from app.core.config import get_settings
from app.core.enums import ProjectStatus
from app.db.models import User
from app.db.session import get_session
from app.system_health.service import get_system_health


router = APIRouter(prefix="/api/v1/hermes", tags=["hermes"])


def _project_read(view: ProjectView) -> HermesProjectRead:
    """将内部 ProjectView 收窄为微信回复可安全展示的稳定字段。"""

    screening = view.latest_screening
    test = view.latest_test
    runtime_report = test.runtime_report if test and isinstance(test.runtime_report, dict) else {}
    official_result = runtime_report.get("official_test_result")
    return HermesProjectRead(
        id=view.project.id,
        title=view.project.title,
        description=view.project.description,
        canonical_url=view.project.canonical_url,
        sources=view.source_names,
        relevance_score=screening.personal_relevance_score if screening else None,
        relevance_reason=screening.reason if screening else None,
        trend_score=screening.trend_score if screening else None,
        test_level=test.test_level if test else None,
        test_status=test.status if test else None,
        test_confidence=test.confidence if test else None,
        official_test_result=str(official_result) if official_result is not None else None,
        test_conclusion=test.conclusion if test else None,
    )


async def _owner(session: AsyncSession) -> User | None:
    settings = get_settings()
    from sqlalchemy import select

    return await session.scalar(select(User).where(User.email == settings.app_owner_email))


def _rank(views: list[ProjectView]) -> list[ProjectView]:
    """与 Dashboard 相同地先看相关度，再看趋势；不重新推荐已忽略项目。"""

    views.sort(
        key=lambda view: (
            view.latest_screening.personal_relevance_score if view.latest_screening else -1,
            view.latest_screening.trend_score if view.latest_screening else -1,
            view.latest_metric.stars if view.latest_metric and view.latest_metric.stars else -1,
        ),
        reverse=True,
    )
    return views


@router.get("/brief", response_model=HermesBriefResponse)
async def get_brief(session: AsyncSession = Depends(get_session)) -> HermesBriefResponse:
    """回答“今天有什么值得看/有没有要处理的事”，不返回原始 Job 或错误。"""

    settings = get_settings()
    owner = await _owner(session)
    health = await get_system_health(session, settings=settings)
    if owner is None:
        return HermesBriefResponse(
            system_status=health.status,
            system_reason=health.reason,
            waiting_approval=0,
            pending_content_review=0,
            today_ai_cost_cny=Decimal("0"),
            top_projects=[],
        )
    counts = await dashboard_counts(
        session,
        owner_id=owner.id,
        daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
    )
    views, _ = await list_project_views(
        session,
        owner_id=owner.id,
        exclude_statuses=(ProjectStatus.IGNORED, ProjectStatus.REJECTED),
        limit=30,
    )
    return HermesBriefResponse(
        system_status=health.status,
        system_reason=health.reason,
        waiting_approval=counts["waiting_approval"],
        pending_content_review=counts["pending_content_review"],
        today_ai_cost_cny=counts["daily_cost_cny"],
        top_projects=[_project_read(view) for view in _rank(views)[:5]],
    )


@router.get("/projects", response_model=HermesProjectSearchResponse)
async def search_projects(
    query: str = Query(min_length=1, max_length=120),
    limit: int = Query(default=5, ge=1, le=5),
    session: AsyncSession = Depends(get_session),
) -> HermesProjectSearchResponse:
    """按名称或简介搜索项目；用户文本只作为数据库查询条件，绝不执行。"""

    owner = await _owner(session)
    if owner is None:
        return HermesProjectSearchResponse(items=[], total=0)
    views, total = await list_project_views(
        session,
        owner_id=owner.id,
        query=query,
        limit=limit,
    )
    return HermesProjectSearchResponse(
        items=[_project_read(view) for view in _rank(views)], total=total
    )
