"""Importing tables: first a rehearsal of all rows, then those that are fine (FR-COM-15, 23, 24).

The page asks for one step after the other, each of about a second. So whoever imports is there as
with every other change, and an import can be interrupted at any time and continued.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access, not_found
from app.core.errors import AppError, wrong
from app.core.importing import (
    KEPT,
    KINDS,
    Importing,
    ImportKind,
    Outcome,
    Problem,
    Refused,
    Rehearsal,
    Row,
)
from app.core.lists import ListQuery, read_page
from app.core.numbers import reserved
from app.modules.imports import files
from app.modules.imports.models import ImportJob, ImportRow

type Database = async_sessionmaker[AsyncSession]
logger = logging.getLogger(__name__)

_GROUPS_AT_ONCE = 25
_SECONDS_AT_ONCE = 1.0


@dataclass(frozen=True)
class JobView:
    job: ImportJob
    counts: Mapping[str, int]  # rows by status
    warnings: int  # rows with something to look at
    first_rows: Sequence[Sequence[str]] = ()


def kind_for(actor: Access, name: str) -> ImportKind:
    kind = KINDS.get(name)
    if kind is None:
        raise not_found()
    if not {f"{kind.resource}:create", f"{kind.resource}:update"} <= actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")
    return kind


def _same(text: str) -> str:
    return " ".join(text.replace("*", " ").replace("_", " ").lower().split())


def suggested(kind: ImportKind, header: Sequence[str]) -> list[str | None]:
    """By the titles of the columns; each at most once. The first title of a column wins over the
    others: "Name" of an item is not its "Description"."""
    found: list[str | None] = [None] * len(header)
    names = [_same(one) for one in header]
    most = max(len(column.titles) for column in kind.columns)
    for n in range(most + 1):
        for column in kind.columns:
            if column.key in found:
                continue
            title = column.titles[n - 1] if 0 < n <= len(column.titles) else None
            title = column.key if n == 0 else title
            for at, name in enumerate(names):
                if title and found[at] is None and name == _same(title):
                    found[at] = column.key
                    break
    return found


async def create(
    database: Database, actor: Access, kind_name: str, file_name: str, content: bytes
) -> JobView:
    kind = kind_for(actor, kind_name)
    try:
        table = await asyncio.to_thread(files.read, file_name, content)
    except files.Unreadable as error:
        raise AppError(
            422,
            error.message_key.removeprefix("error."),
            error.message_key,
            ["content"],
            error.details,
        ) from None
    async with database.begin() as db:
        await db.execute(delete(ImportJob).where(ImportJob.created_at < func.now() - KEPT))
        job = ImportJob(
            kind=kind.name,
            file_name=file_name,
            sheet=table.sheet,
            header=table.header,
            mapping=suggested(kind, table.header),
            create_missing=False,
            phase="new",
            groups=0,
            position=0,
            attempt=uuid.uuid4(),
            created_by=actor.user_id,
        )
        db.add(job)
        await db.flush()
        await db.execute(
            insert(ImportRow),
            [
                {"job_id": job.id, "line": line, "cells": cells, "place": 0, "problems": []}
                for line, cells in table.rows
            ],
        )
        return await _view(db, job)


async def _job(db: AsyncSession, actor: Access, job_id: uuid.UUID, *, lock: bool = False):
    statement = select(ImportJob).where(
        ImportJob.id == job_id, ImportJob.created_by == actor.user_id
    )
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    job = (await db.execute(statement)).scalar_one_or_none()
    if job is None:
        raise not_found()
    kind_for(actor, job.kind)  # rights may have changed since
    return job


async def _view(db: AsyncSession, job: ImportJob) -> JobView:
    mine = ImportRow.job_id == job.id
    counted = select(ImportRow.status, func.count()).where(mine).group_by(ImportRow.status)
    counts = {status or "open": count for status, count in (await db.execute(counted)).all()}
    warned = select(func.count()).where(
        mine, ImportRow.status != "refused", ImportRow.problems != []
    )
    first = select(ImportRow.cells).where(mine).order_by(ImportRow.line).limit(5)
    return JobView(
        job,
        counts,
        (await db.execute(warned)).scalar_one(),
        (await db.execute(first)).scalars().all(),
    )


async def get(database: Database, actor: Access, job_id: uuid.UUID) -> JobView:
    async with database.begin() as db:
        return await _view(db, await _job(db, actor, job_id))


async def list_rows(
    database: Database, actor: Access, job_id: uuid.UUID, query: ListQuery, status: str | None
) -> tuple[ImportJob, list[ImportRow], int, bool]:
    async with database.begin() as db:
        job = await _job(db, actor, job_id)
        wanted: list[ColumnElement[bool]] = [ImportRow.job_id == job_id]
        if status == "warning":
            wanted += [ImportRow.status != "refused", ImportRow.problems != []]
        elif status is not None:
            wanted.append(ImportRow.status == status)
        rows, total, more = await read_page(
            db,
            select(ImportRow).where(*wanted),
            query,
            sortable={"line": ImportRow.line},
            default_sort="line",
            searched=[ImportRow.record_code, ImportRow.record_name],
            row_id=ImportRow.id,
        )
        return job, [row[0] for row in rows], total, more


# ---- checking and running


def _cells(job: ImportJob, row: ImportRow) -> dict[str, str]:
    return {key: cell for key, cell in zip(job.mapping, row.cells, strict=True) if key}


async def begin_check(
    database: Database,
    actor: Access,
    job_id: uuid.UUID,
    mapping: Sequence[str | None],
    create_missing: bool,
) -> JobView:
    """From the beginning, also when it was checked before; not after something was written."""
    async with database.begin() as db:
        job = await _job(db, actor, job_id, lock=True)
        if job.phase in ("running", "done"):
            raise _wrong_phase()
        kind = KINDS[job.kind]
        _check_mapping(kind, mapping, len(job.header))
        job.mapping, job.create_missing = list(mapping), create_missing
        job.phase, job.position, job.attempt = "checking", 0, uuid.uuid4()
        mine = select(ImportRow).where(ImportRow.job_id == job_id).order_by(ImportRow.line)
        places: dict[str, int] = {}
        seen: dict[str, int] = {}
        rows = (await db.execute(mine)).scalars().all()
        table = [_cells(job, row) for row in rows]
        keys = await kind.group(db, table) if kind.group else [f"line {r.line}" for r in rows]
        if kind.same:
            same = await kind.same(db, table)
        else:
            same = [cells.get(kind.identifies or "", "") for cells in table]
        about = kind.identifies or kind.columns[0].key
        for row, group, number in zip(rows, keys, same, strict=True):
            row.place = places.setdefault(group, len(places))
            row.status, row.record_code, row.record_name, row.problems = None, None, None, []
            if not number:
                continue
            if number in seen:
                details = {"line": seen[number]}
                again = Problem(about, "error.line_twice", details)
                row.status, row.problems = "refused", [_kept(again)]
            seen.setdefault(number, row.line)
        job.groups = len(places)
        await db.flush()
        return await _view(db, job)


def _check_mapping(kind: ImportKind, mapping: Sequence[str | None], width: int) -> None:
    chosen = [key for key in mapping if key]
    known = {column.key for column in kind.columns}
    if len(mapping) != width or len(set(chosen)) < len(chosen) or not known.issuperset(chosen):
        raise wrong("mapping")
    if kind.identifies and kind.identifies in chosen:
        return
    if any(column.required and column.key not in chosen for column in kind.columns):
        raise wrong("mapping", "columns_missing")


def _wrong_phase() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


async def begin_run(database: Database, actor: Access, job_id: uuid.UUID) -> JobView:
    async with database.begin() as db:
        job = await _job(db, actor, job_id, lock=True)
        if job.phase != "checked":
            raise _wrong_phase()
        job.phase, job.position = "running", 0
        fine = (ImportRow.job_id == job_id, ImportRow.status != "refused")
        await db.execute(
            update(ImportRow).where(*fine).values(planned=ImportRow.status, status=None)
        )
        await db.flush()
        return await _view(db, job)


async def step(database: Database, actor: Access, job_id: uuid.UUID) -> JobView:
    """The next groups. Asked for twice at the same moment, both do the same: a group has a key of
    its own, by which it is saved only once."""
    async with database.begin() as db:
        job = await _job(db, actor, job_id)
        if job.phase not in ("checking", "running"):
            return await _view(db, job)
        begin, phase, attempt = job.position, job.phase, job.attempt
        end = min(begin + _GROUPS_AT_ONCE, job.groups)
        wanted = select(ImportRow).where(
            ImportRow.job_id == job_id, ImportRow.place >= begin, ImportRow.place < end
        )
        rows = (await db.execute(wanted.order_by(ImportRow.place, ImportRow.line))).scalars().all()
        said: set[str] = set()
        if "code" in job.mapping:
            code = ImportRow.cells[job.mapping.index("code")].astext
            mine = select(code).where(ImportRow.job_id == job_id)
            said = set((await db.execute(mine)).scalars())
    groups: dict[int, list[ImportRow]] = {}
    for row in rows:
        groups.setdefault(row.place, []).append(row)
    if phase == "checking":
        async with database() as db:
            transaction = await db.begin()
            try:
                stage: Any = Rehearsal(db)
                with reserved(said):
                    position = await _save_groups(stage, actor, job, groups)
            finally:
                await transaction.rollback()
    else:
        with reserved(said):
            position = await _save_groups(database, actor, job, groups)
    async with database.begin() as db:
        now = await _job(db, actor, job_id, lock=True)
        # else somebody else was faster, or has begun to check with other columns
        if (now.phase, now.position, now.attempt) == (phase, begin, attempt):
            for row in rows:
                if row.place < position:
                    await db.execute(
                        update(ImportRow)
                        .where(ImportRow.id == row.id)
                        .values(
                            status=row.status,
                            record_code=row.record_code,
                            record_name=row.record_name,
                            problems=row.problems,
                        )
                    )
            now.position = position
            if position >= now.groups:
                now.phase = "checked" if phase == "checking" else "done"
            await db.flush()
        return await _view(db, now)


async def _save_groups(
    database: Database, actor: Access, job: ImportJob, groups: Mapping[int, list[ImportRow]]
) -> int:
    """Fills in what became of the rows. The position after the last group that was done."""
    kind, until = KINDS[job.kind], time.monotonic() + _SECONDS_AT_ONCE
    position = job.position
    for place, rows in groups.items():
        if place > job.position and time.monotonic() > until:
            break
        position = place + 1
        if any(row.status == "refused" for row in rows):
            for row in rows:  # one is wrong: the others of its group stay out as well
                row.status = "refused"
            continue
        key = uuid.uuid5(job.id, f"{rows[0].line}")
        planned: Any = rows[0].planned if job.phase == "running" else None
        on = Importing(database, actor, job.create_missing, key, planned)
        try:
            outcome = await kind.save(on, [Row(row.line, _cells(job, row)) for row in rows])
        except Refused as error:
            _note(rows, error.problems, refused=True)
        except AppError as error:
            details = dict(error.details or {})
            _note(rows, [(rows[0].line, Problem(None, error.message_key, details))], refused=True)
        except Exception:
            logger.exception("a group of an import has failed")
            _note(rows, [(rows[0].line, Problem(None, "error.internal"))], refused=True)
        else:
            _note(rows, outcome.warnings, outcome=outcome, checked=job.phase == "checking")
    return position


def _note(
    rows: Sequence[ImportRow],
    problems: Sequence[tuple[int, Problem]],
    *,
    refused: bool = False,
    outcome: Outcome | None = None,
    checked: bool = False,
) -> None:
    for row in rows:
        mine = [problem for line, problem in problems if line == row.line]
        row.problems = [_kept(problem, warning=not refused) for problem in mine]
        row.status = "refused" if outcome is None else outcome.done
        if outcome is not None and not (checked and outcome.done == "created"):
            # the number of a rehearsal belongs to nobody
            row.record_code = outcome.code
        row.record_name = outcome.name if outcome else None


def _kept(problem: Problem, *, warning: bool = False) -> dict[str, Any]:
    return {
        "column": problem.column,
        "message_key": problem.message_key,
        "details": problem.details,
        "warning": warning,
    }


# ---- files


def template(actor: Access, kind_name: str) -> bytes:
    return files.write([column.titles[0] for column in kind_for(actor, kind_name).columns], [])


@dataclass(frozen=True)
class Words:
    """In the language of the page, which has all texts."""

    number: str
    result: str
    reason: str
    statuses: Mapping[str, str]
    messages: Mapping[str, str]  # by message key, with {names} for the details


async def result(database: Database, actor: Access, job_id: uuid.UUID, words: Words) -> bytes:
    """The file again, with numbers and reasons, to be corrected and imported once more."""
    async with database.begin() as db:
        job = await _job(db, actor, job_id)
        mine = select(ImportRow).where(ImportRow.job_id == job_id).order_by(ImportRow.line)
        rows = (await db.execute(mine)).scalars().all()
    kind = KINDS[job.kind]
    at = job.mapping.index("code") if "code" in job.mapping else None
    has_numbers = any(column.key == "code" for column in kind.columns)
    adds_number = has_numbers and at is None
    header = [*([words.number] if adds_number else []), *job.header, words.result, words.reason]

    def shown(row: ImportRow) -> list[str]:
        cells, code = list(row.cells), row.record_code or ""
        if at is not None and code:
            cells[at] = code
        reasons = [_said(problem, job, words) for problem in row.problems]
        status = words.statuses.get(row.status or "", "")
        return [*([code] if adds_number else []), *cells, status, "; ".join(reasons)]

    return await asyncio.to_thread(files.write, header, [shown(row) for row in rows])


def _said(problem: Mapping[str, Any], job: ImportJob, words: Words) -> str:
    text = words.messages.get(problem["message_key"], problem["message_key"])
    for name, value in problem["details"].items():
        text = text.replace("{" + name + "}", str(value))
    column = problem["column"]
    title = job.header[job.mapping.index(column)] if column in job.mapping else None
    return f"{title}: {text}" if title else text
