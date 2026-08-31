from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


async def find_owner_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email, User.is_active.is_(True)))


async def ensure_owner(session: AsyncSession, *, email: str, display_name: str) -> User:
    owner = await find_owner_by_email(session, email)
    if owner is None:
        owner = User(email=email, display_name=display_name)
        session.add(owner)
        await session.commit()
        await session.refresh(owner)
    return owner
