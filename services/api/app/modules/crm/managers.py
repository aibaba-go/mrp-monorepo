"""Members who look after customers and inquiries."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import wrong
from app.modules.identity import service as identity


async def check_manager(
    db: AsyncSession, manager_id: uuid.UUID | None, before: uuid.UUID | None = None
) -> None:
    """Only active members get more; who has something already keeps it."""
    if manager_id is None or manager_id == before:
        return
    member = await identity.member_name(db, manager_id)
    if member is None or not member.active:
        raise wrong("manager_id")
