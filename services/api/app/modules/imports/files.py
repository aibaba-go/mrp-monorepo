"""Tables from and to files: Excel (.xlsx) and CSV (FR-COM-15, 26)."""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

LARGEST_FILE = 5 * 1024 * 1024
MOST_ROWS, MOST_COLUMNS = 3000, 60
LONGEST_CELL = 5000
_LARGEST_UNPACKED = 50 * 1024 * 1024
# Excel in Thailand saves "CSV" in the code page of Windows, "CSV UTF-8" with a mark.
_LITERAL = re.compile(r'"[^"]*"|\\.')  # texts within the format of a number
_ENCODINGS = ("utf-8-sig", "cp874", "latin-1")


class Unreadable(Exception):
    """`message_key` says why."""

    def __init__(self, message_key: str, **details: Any) -> None:
        super().__init__(message_key)
        self.message_key, self.details = message_key, details


@dataclass(frozen=True)
class Table:
    sheet: str | None
    header: list[str]
    rows: list[tuple[int, list[str]]]  # (line in the file, cells)


def read(name: str, content: bytes) -> Table:
    if len(content) > LARGEST_FILE:
        raise Unreadable("error.file_too_large")
    if content.startswith(b"PK"):
        sheet, lines = _excel(content)
    elif name.lower().endswith((".xlsx", ".xlsm", ".xls")) or b"\x00" in _start(content):
        raise Unreadable("error.file_unreadable")
    else:
        sheet, lines = None, _csv(content)
    filled = [(number, cells) for number, cells in lines if any(cells)]
    if len(filled) < 2:
        raise Unreadable("error.file_empty")
    if len(filled) > MOST_ROWS + 1:
        raise Unreadable("error.too_many_rows", most=MOST_ROWS)
    width = max(len(cells) for _, cells in filled)
    while width and not any(len(cells) >= width and cells[width - 1] for _, cells in filled):
        width -= 1
    if width > MOST_COLUMNS:
        raise Unreadable("error.too_many_columns", most=MOST_COLUMNS)
    even = [(number, (cells + [""] * width)[:width]) for number, cells in filled]
    return Table(sheet, even[0][1], even[1:])


def _start(content: bytes) -> bytes:
    """A CSV in UTF-16 has zeros too, but says so at its beginning."""
    return b"" if content[:2] in (b"\xff\xfe", b"\xfe\xff") else content[:4096]


def _excel(content: bytes) -> tuple[str, Iterable[tuple[int, list[str]]]]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as packed:
            if sum(one.file_size for one in packed.infolist()) > _LARGEST_UNPACKED:
                raise Unreadable("error.file_too_large")
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Unreadable:
        raise
    except Exception:  # whatever a broken file makes of the library
        raise Unreadable("error.file_unreadable") from None
    try:
        for sheet in book.worksheets:
            lines: list[tuple[int, list[str]]] = []
            sheet.reset_dimensions()  # what the file says about its size may be wrong
            for number, row in enumerate(sheet.iter_rows(), 1):
                cells = [_shown(cell) for cell in row[: MOST_COLUMNS + 1]]
                if any(cells):
                    lines.append((number, cells))
                if len(lines) > MOST_ROWS + 1:
                    break
            if lines:
                return sheet.title, lines
    except Exception:
        raise Unreadable("error.file_unreadable") from None
    finally:
        book.close()
    raise Unreadable("error.file_empty")


def _shown(cell: Any) -> str:
    """0.05 with the format of a percentage is 5%, as people see it."""
    value = cell.value
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "%" in _LITERAL.sub("", cell.number_format or ""):
            return _text(float(Decimal(f"{value:.15g}") * 100)) + "%"
    return _text(value)


def _text(value: Any) -> str:
    """A number as somebody would write it: 0.1, 12."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        # 15 digits, as Excel shows them: 0.1 + 0.2 stands in the file as 0.30000000000000004
        value = Decimal(f"{value:.15g}")
        if value == value.to_integral_value():
            value = value.to_integral_value()
        return format(value, "f")
    if isinstance(value, datetime):
        at_midnight = (value.hour, value.minute, value.second) == (0, 0, 0)
        return value.date().isoformat() if at_midnight else value.isoformat(" ", "seconds")
    if isinstance(value, date):
        return value.isoformat()
    return _clean(str(value))


def _clean(text: str) -> str:
    """Without what neither people nor the database can see, and what Excel puts around."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = "".join(one for one in text if one >= " " or one in "\n\t")
    return text.strip()[:LONGEST_CELL]


def _csv(content: bytes) -> Iterable[tuple[int, list[str]]]:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = content.decode("utf-16", errors="replace")
    else:
        for encoding in _ENCODINGS:
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:  # pragma: no cover  # latin-1 reads everything
            raise Unreadable("error.file_unreadable")
    first = text.lstrip("\n\r").split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        lines: list[tuple[int, list[str]]] = []
        for cells in reader:
            cleaned = [_clean(one) for one in cells]
            if any(cleaned):
                lines.append((reader.line_num, cleaned))
            if len(lines) > MOST_ROWS + 1:
                break
        return lines
    except csv.Error:
        raise Unreadable("error.file_unreadable") from None


# ---- writing


def write(header: Sequence[str], rows: Iterable[Sequence[str]]) -> bytes:
    """All cells are texts: what looks like a formula is none (AC-COM-52)."""
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Sheet1")
    sheet.freeze_panes = "A2"

    def cell(text: str, *, bold: bool = False) -> Any:
        made = WriteOnlyCell(sheet, value=text or None)
        if text:
            made.data_type = "s"
        made.number_format = "@"
        if bold:
            made.font = Font(bold=True)
        return made

    sheet.append([cell(one, bold=True) for one in header])
    for row in rows:
        sheet.append([cell(one) for one in row])
    made = io.BytesIO()
    book.save(made)
    return made.getvalue()
