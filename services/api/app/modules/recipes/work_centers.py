"""Work centers (FR-MFD-01). A short list like item groups: one that is used stays."""

import uuid
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, wrong
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.modules.recipes import repository
from app.modules.recipes.common import Database, label, refusal
from app.modules.recipes.models import WorkCenter

_FIELDS = ("code", "name", "kind", "hourly_rate")


async def list_all(database: Database) -> Sequence[WorkCenter]:
    async with database.begin() as db:
        return await repository.list_work_centers(db)


def _check(actor: Access, sent: Mapping[str, Any], present: Decimal | None = None) -> None:
    changes = "hourly_rate" in sent and sent["hourly_rate"] != present
    if changes and "costs:update" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")


def _settled(center: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    if center["kind"] == "work":
        return dict(center)
    if sent.get("hourly_rate") is not None:
        raise wrong("hourly_rate", "not_applicable")
    return {**center, "hourly_rate": None}


def _without_costs(changes: Changes) -> Changes:
    """As with purchase prices (BR-GEN-016)."""
    return {name: None if name == "hourly_rate" else both for name, both in changes.items()}


async def create(
    database: Database, actor: Access, sent: Submission, values: dict[str, Any]
) -> WorkCenter:
    _check(actor, values)
    settled = _settled({"hourly_rate": None, **values}, values)

    async def taken(db: AsyncSession, code: str) -> bool:
        return await repository.has_code(db, WorkCenter, code)

    settled["code"] = settled.get("code") or await take_number(database, "work_center", taken)
    center = WorkCenter(**settled)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _find(db, earlier)
            db.add(center)
            await db.flush()
            await remember(db, sent, center.id)
            content: Changes = {k: (None, v) for k, v in settled.items() if v is not None}
            name = f"{center.code} {center.name}"
            await record(db, "create", "work_center", center.id, name, _without_costs(content))
            return center
    except IntegrityError as error:
        raise refusal(error) from None


async def _find(db: AsyncSession, center_id: uuid.UUID, version: int | None = None) -> WorkCenter:
    center = await repository.work_center_by_id(db, center_id, lock=version is not None)
    if center is None:
        raise not_found()
    if version is not None:
        await check_version(db, "work_center", center, version)
    return center


async def update(
    database: Database, actor: Access, center_id: uuid.UUID, version: int, values: dict[str, Any]
) -> WorkCenter:
    try:
        async with database.begin() as db:
            center = await _find(db, center_id, version)
            before = {name: getattr(center, name) for name in _FIELDS}
            settled = _settled(before | values, values)
            _check(actor, settled, center.hourly_rate)  # also a rate that goes with the kind
            for name, value in settled.items():
                setattr(center, name, value)
            if differences := changed(before, settled):
                name = f"{center.code} {center.name}"
                await record(
                    db, "update", "work_center", center.id, name, _without_costs(differences)
                )
            return center
    except IntegrityError as error:
        if broken_constraint(error) == "fk_operation_tenant_id_work_center_id_kind":
            raise await _still_used(database, center_id) from None
        raise refusal(error) from None


async def delete(database: Database, center_id: uuid.UUID, version: int) -> None:
    try:
        async with database.begin() as db:
            center = await _find(db, center_id, version)
            await db.delete(center)
            name = f"{center.code} {center.name}"
            await record(db, "delete", "work_center", center_id, name)
    except IntegrityError:
        raise await _still_used(database, center_id) from None


async def _still_used(database: Database, center_id: uuid.UUID) -> AppError:
    async with database.begin() as db:
        users = await repository.routings_with_work_center(db, center_id, limit=11)
    if not users:  # not any more
        return AppError(409, "conflict", "error.conflict")
    present = [row for row in users if row[0].deleted_at is None]
    return in_use([label(*row) for row in present or users], only_deleted=not present)
