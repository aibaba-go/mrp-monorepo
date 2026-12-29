"""Reading and writing tables (FR-COM-15, 26)."""

import io
import zipfile
from datetime import date, datetime

import pytest
from openpyxl import Workbook, load_workbook

from app.modules.imports.files import MOST_ROWS, Unreadable, _text, read, write


def book(*rows, before=(), name="Sheet1") -> bytes:
    """`before`: names of empty sheets that come first."""
    made = Workbook()
    made.remove(made.active)
    for title in before:
        made.create_sheet(title)
    sheet = made.create_sheet(name)
    for row in rows:
        sheet.append(row)
    file = io.BytesIO()
    made.save(file)
    return file.getvalue()


def test_ac_com_44_numbers_as_somebody_would_write_them():
    values = [0.1, 12, 12.0, 1234.5, 1e-7, 0.25, 10**15, True, None]
    table = read("a.xlsx", book(["x"] * len(values), values))
    [(line, cells)] = table.rows
    assert line == 2
    assert cells == [
        *("0.1", "12", "12", "1234.5", "0.0000001", "0.25"),
        *("1000000000000000", "yes", ""),
    ]


def test_ac_com_44_what_excel_has_worked_out():
    assert [_text(one) for one in (0.1 + 0.2, 1.1 * 3, 1234.5600000000002, 1e15)] == [
        *("0.3", "3.3", "1234.56", "1000000000000000"),
    ]


def test_texts_and_days():
    day, moment = date(2026, 12, 30), datetime(2026, 12, 30, 8, 5)
    table = read("a.xlsx", book(["a", "b", "c"], ["  โต๊ะ ไม้\r\n", day, moment]))
    assert table.rows == [(2, ["โต๊ะ ไม้", "2026-12-30", "2026-12-30 08:05:00"])]


def test_the_first_sheet_with_something_and_only_filled_lines():
    table = read("a.xlsx", book([None], ["Name", None], [], ["Table", None], before=["Empty"]))
    assert (table.sheet, table.header) == ("Sheet1", ["Name"])
    assert table.rows == [(4, ["Table"])]


@pytest.mark.parametrize(
    ("encoding", "mark"),
    [("utf-8", b""), ("utf-8-sig", b""), ("cp874", b""), ("utf-16", b"")],
)
def test_ac_com_42_csv_from_thailand(encoding, mark):
    content = mark + 'Name,Price\n"โต๊ะไม้, ใหญ่","1,234.50"\n'.encode(encoding)
    table = read("a.csv", content)
    assert (table.sheet, table.header) == (None, ["Name", "Price"])
    assert table.rows == [(2, ["โต๊ะไม้, ใหญ่", "1,234.50"])]


def test_other_delimiters_and_lines_within_a_cell():
    table = read("a.csv", b'Name;Notes\nTable;"one\r\ntwo"\n\nChair;x;more\n')
    assert table.header == ["Name", "Notes", ""]
    assert table.rows == [(3, ["Table", "one\ntwo", ""]), (5, ["Chair", "x", "more"])]
    assert read("a.txt", b"Name\tUnit\nTable\tpcs\n").header == ["Name", "Unit"]


def test_empty_lines_do_not_count():
    content = b"Name\n" + b"a\n\n\n" * MOST_ROWS
    table = read("a.csv", content)
    assert len(table.rows) == MOST_ROWS and table.rows[-1][0] == 3 * MOST_ROWS - 1
    with pytest.raises(Unreadable):
        read("a.csv", content + b"b\n")


@pytest.mark.parametrize("size", ["A1", "A1:A2"])
def test_a_file_that_is_wrong_about_its_size(size):
    made = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(book(["a", "b"], ["1", "2"], ["3", "4"]))) as old,
        zipfile.ZipFile(made, "w") as new,
    ):
        for name in old.namelist():
            content = old.read(name)
            if name.endswith("sheet1.xml"):
                assert b'ref="A1:B3"' in content
                content = content.replace(b'ref="A1:B3"', f'ref="{size}"'.encode())
            new.writestr(name, content)
    assert read("a.xlsx", made.getvalue()).rows == [(2, ["1", "2"]), (3, ["3", "4"])]


def test_percentages_as_people_see_them():
    made = Workbook()
    sheet = made.worksheets[0]
    sheet.append(["a", "b", "c", "d"])
    sheet.append([0.05, 0.075, 1, 5])
    for cell, shown in zip(sheet[2], ("0%", "0.0%", "0%", '0" % off"'), strict=True):
        cell.number_format = shown
    file = io.BytesIO()
    made.save(file)
    assert read("a.xlsx", file.getvalue()).rows == [(2, ["5%", "7.5%", "100%", "5"])]


def bomb() -> bytes:
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("xl/worksheets/sheet1.xml", b"0" * (60 * 1024 * 1024))
    return made.getvalue()


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("a.xlsx", b"\x89PNG\r\n\x1a\n\x00\x00", "file_unreadable"),
        ("a.xls", b"\xd0\xcf\x11\xe0 an old file", "file_unreadable"),
        ("a.xlsx", b"PK\x03\x04 broken", "file_unreadable"),
        ("a.csv", b"a\x00b", "file_unreadable"),
        ("a.csv", b"", "file_empty"),
        ("a.csv", b"Name,Unit\n,\n", "file_empty"),
        ("a.xlsx", book(["Name"]), "file_empty"),
        ("a.xlsx", bomb(), "file_too_large"),
        ("a.csv", b"x" * (5 * 1024 * 1024 + 1), "file_too_large"),
        ("a.csv", b"Name\n" + b"a\n" * (MOST_ROWS + 1), "too_many_rows"),
        ("a.csv", (",".join("abc" for _ in range(61)) + "\n").encode() * 2, "too_many_columns"),
    ],
)
def test_ac_com_43_what_cannot_be_read(name, content, reason):
    with pytest.raises(Unreadable) as refused:
        read(name, content)
    assert refused.value.message_key == f"error.{reason}"


def test_ac_com_52_what_looks_like_a_formula_is_a_text():
    rows = [["=1+1", "+1", "-1", "@x", "", "โต๊ะ"]]
    made = write(["Name", "=A1", "c", "d", "e", "f"], rows)
    sheet = load_workbook(io.BytesIO(made)).worksheets[0]
    [header, cells] = list(sheet.iter_rows())
    assert header[1].value == "=A1" and header[1].data_type == "s"
    assert [cell.value for cell in cells] == ["=1+1", "+1", "-1", "@x", None, "โต๊ะ"]
    assert all(cell.data_type != "f" for cell in cells)
    # and it can be read again
    assert read("a.xlsx", made).rows == [(2, rows[0])]


def test_all_rows_that_are_allowed():
    table = read("a.csv", b"Name\n" + b"a\n" * MOST_ROWS)
    assert len(table.rows) == MOST_ROWS
