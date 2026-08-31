import pytest

from app.api.project_queries import list_project_views
from app.core.enums import ProjectStatus
from app.db.models import Project


@pytest.mark.asyncio
async def test_dashboard_project_query_excludes_ignored_and_rejected(session, owner):
    """用户明确否定的项目不能再次进入“今天最值得看”。"""

    session.add_all(
        [
            Project(
                owner_id=owner.id,
                title="可关注项目",
                description="active",
                canonical_url="https://example.com/active",
                status=ProjectStatus.NEW,
            ),
            Project(
                owner_id=owner.id,
                title="已忽略项目",
                description="ignored",
                canonical_url="https://example.com/ignored",
                status=ProjectStatus.IGNORED,
            ),
            Project(
                owner_id=owner.id,
                title="已拒绝项目",
                description="rejected",
                canonical_url="https://example.com/rejected",
                status=ProjectStatus.REJECTED,
            ),
        ]
    )
    await session.commit()

    views, total = await list_project_views(
        session,
        owner_id=owner.id,
        exclude_statuses=(ProjectStatus.IGNORED, ProjectStatus.REJECTED),
    )

    assert total == 1
    assert [view.project.title for view in views] == ["可关注项目"]
