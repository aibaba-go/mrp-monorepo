"""What modules say about their records so that people can import them from a table (FR-COM-15).

Each module has a file `importing.py` with an `ImportKind`, which `main.py` registers. The module
`imports` reads files and keeps the results; it knows none of the others.

Saving a group of rows goes through the same use cases as the pages: the same rules, numbers and
action log. A rehearsal does so as well, and is then rolled back.
"""

import re
import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access
from app.core.errors import AppError
from app.core.once import Submission

KEPT = timedelta(days=30)  # so long an import can be continued

type Database = async_sessionmaker[AsyncSession]
# By key of the column. Only columns that were assigned; "" is an empty cell.
type Cells = Mapping[str, str]
type Done = Literal["created", "changed", "unchanged"]

NOTHING = "-"  # empties a field


@dataclass(frozen=True)
class Column:
    key: str
    # How it is called in files; the first one stands in the template.
    titles: tuple[str, ...]
    required: bool = False


@dataclass(frozen=True)
class Row:
    line: int  # in the file
    cells: Cells


@dataclass(frozen=True)
class Problem:
    column: str | None
    message_key: str
    details: dict[str, Any] = field(default_factory=dict[str, Any])


class Refused(Exception):
    """What keeps a group from being saved, by line."""

    def __init__(self, problems: Sequence[tuple[int, Problem]]) -> None:
        super().__init__(str(problems))
        self.problems = problems


@dataclass(frozen=True)
class Outcome:
    done: Done
    code: str
    name: str
    # Something to look at, which does not keep it from being saved.
    warnings: Sequence[tuple[int, Problem]] = ()


@dataclass(frozen=True)
class Importing:
    """One group of rows on its way."""

    database: Database
    actor: Access
    create_missing: bool
    key: uuid.UUID  # the same whenever this group is saved
    # What the check has said about it; nothing during the check.
    planned: Done | None = None

    def submission(self, what: str = "") -> Submission:
        """So that a group that is saved again after an interruption makes nothing twice."""
        key = uuid.uuid5(self.key, what)
        keep = KEPT + timedelta(days=1)
        return Submission(self.actor.user_id, key, key.bytes, kind="import", keep=keep)


@dataclass(frozen=True)
class ImportKind:
    name: str  # in addresses
    resource: str  # whose rights to create and to update are needed
    columns: Sequence[Column]
    save: Callable[[Importing, Sequence[Row]], Awaitable[Outcome]]
    # A key for each row: those with the same one belong together, wherever they are. Without it
    # each is its own.
    group: Callable[[AsyncSession, Sequence[Cells]], Awaitable[Sequence[str]]] | None = None
    # Another way to tell that two rows are about the same record; "" is like no other. Of these
    # only the first is taken, as with `identifies`.
    same: Callable[[AsyncSession, Sequence[Cells]], Awaitable[Sequence[str]]] | None = None
    # With this column assigned the required ones may be missing: the records are there already.
    identifies: str | None = "code"


KINDS: dict[str, ImportKind] = {}


def register(kind: ImportKind) -> None:
    KINDS[kind.name] = kind


class Rehearsal:
    """In the place of a `Database`: all of it happens inside of one transaction, which somebody
    rolls back in the end."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    @asynccontextmanager
    async def begin(self):
        async with self._db.begin_nested():
            yield self._db


# ---- from cells to requests

_THOUSANDS = re.compile(r"[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?")
_PERCENT = re.compile(r"[0-9]+(\.[0-9]+)? ?%")
_YES_NO = {"ใช่": "yes", "ไม่ใช่": "no", "ไม่": "no", "是": "yes", "否": "no", "x": "yes"}


def typed[M: BaseModel](
    schema: type[M],
    row: Row,
    *,
    numbers: Collection[str] = (),
    percents: Collection[str] = (),
    switches: Collection[str] = (),
    choices: Mapping[str, Mapping[str, str]] | None = None,
    skip: Collection[str] = (),
    known: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The cells as the endpoint would have got them, checked by its own type. Empty cells are left
    out. `choices`: words by column that mean a value; `known`: values that come from elsewhere."""
    values: dict[str, Any] = dict(known or {})
    for key, cell in row.cells.items():
        if key in skip or cell == "":
            continue
        if cell == NOTHING:
            values[key] = None
        elif key in percents and _PERCENT.fullmatch(cell):
            values[key] = cell.rstrip("% ")
        elif key in numbers:
            values[key] = cell.replace(",", "") if _THOUSANDS.fullmatch(cell) else cell
        elif key in switches:
            values[key] = _YES_NO.get(cell.lower(), cell)
        elif choices and key in choices:
            values[key] = choices[key].get(" ".join(cell.lower().split()), cell)
        else:
            values[key] = cell
    try:
        body = schema(**values)
    except ValidationError as error:
        raise Refused(
            [(row.line, _problem(one, numbers)) for one in error.errors(include_url=False)]
        ) from None
    return {name: value for name, value in body if name in body.model_fields_set}


def _problem(error: Any, numbers: Collection[str]) -> Problem:
    column = str(error["loc"][0]) if error["loc"] else None
    kind: str = error["type"]
    if kind == "missing" or error.get("input") is None:
        return Problem(column, "error.cell_required")
    if column in numbers and (kind == "value_error" or "parsing" in kind or "type" in kind):
        return Problem(column, "error.not_a_number")
    if kind == "string_too_long":
        return Problem(column, "error.too_long", {"most": error["ctx"]["max_length"]})
    if kind in ("literal_error", "bool_parsing"):
        return Problem(column, "error.unknown_choice")
    return Problem(column, "error.validation")


def refusal(error: AppError, line: int, columns: Mapping[str, str] | None = None) -> Refused:
    """`columns`: those that have another name than the field of the request."""
    fields = error.fields or [None]
    names = [None if one is None else (columns or {}).get(one, one) for one in fields]
    details = dict(error.details or {})
    return Refused([(line, Problem(name, error.message_key, details)) for name in names])


def one_of[T](row: Row, column: str, found: Sequence[T], *, missing: str = "error.not_there") -> T:
    """The one that a cell names. `found` has those with that number, or else with that name."""
    details = {"value": row.cells[column]}
    if not found:
        raise Refused([(row.line, Problem(column, missing, details))])
    if len(found) > 1:
        raise Refused([(row.line, Problem(column, "error.several", details))])
    return found[0]


def values_of(body: BaseModel) -> dict[str, Any]:
    """All fields, as the use cases take them: numbers stay numbers, also in lists."""
    return {
        name: [values_of(one) if isinstance(one, BaseModel) else one for one in value]
        if isinstance(value, list)
        else value
        for name, value in body
    }


def renamed(refused: Refused, names: Callable[[str], str]) -> Refused:
    """With the columns of the table instead of the fields of a request."""
    return Refused(
        [
            (line, Problem(one.column and names(one.column), one.message_key, one.details))
            for line, one in refused.problems
        ]
    )
