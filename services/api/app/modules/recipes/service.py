"""What other modules may use of this one. The endpoints use `work_centers`, `routings` and
`boms` next to this file."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.recipes import common, repository
from app.modules.recipes.models import Bom, Routing


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """The BOMs and routings that keep an item from being deleted (FR-ITM-06)."""
    uses = repository.uses_part(item_id) | (Bom.item_id == item_id)
    boms = await repository.recipes_where(db, Bom, uses, limit=11)
    routings = await repository.recipes_where(db, Routing, Routing.item_id == item_id, limit=11)
    return [common.label(recipe, item) for recipe, item in [*boms, *routings]]
