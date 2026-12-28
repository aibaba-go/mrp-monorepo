"""Two people edit the same record (FR-COM-11, BR-GEN-009).

A record that has an edit page inherits VersionMixin and its answers contain `version`. Its
PATCH and DELETE use `based_on` and call `check_version` on the locked row.
"""

import re
import uuid
from typing import Annotated, Any

from fastapi import Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.core.action_log import last_change
from app.core.errors import AppError


class VersionMixin:
    id: Any
    version: Mapped[int] = mapped_column(server_default="1")

    @declared_attr.directive
    @classmethod
    def __mapper_args__(cls) -> dict[str, Any]:
        return {"version_id_col": cls.version}  # SQLAlchemy raises it with every change


async def based_on(if_match: Annotated[str | None, Header()] = None) -> int:
    """The version that the page had loaded, sent as `If-Match: "3"`."""
    found = re.fullmatch(r'"(\d{1,9})"', if_match or "")
    if found is None:
        raise AppError(428, "version_required", "error.version_required")
    return int(found[1])


async def check_version(db: AsyncSession, kind: str, record: VersionMixin, expected: int) -> None:
    if record.version == expected:
        return
    record_id: uuid.UUID = record.id
    change = await last_change(db, kind, record_id)
    details = None
    if change is not None:
        actor_kind, name, at = change
        details = {"actor": actor_kind, "name": name or "", "at": at.isoformat()}
    raise AppError(409, "version_conflict", "error.version_conflict", details=details)
