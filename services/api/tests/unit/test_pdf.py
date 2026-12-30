"""PDF files of quotations (FR-DOC). The engine needs libraries that only the image and CI have:
with REQUIRE_PDF these tests fail without them, else they are left out."""

import os
import re
from datetime import UTC, date, datetime
from decimal import Decimal as D
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from app.core import paper
from app.core.errors import AppError
from app.domain.sales import document, line_sum
from app.integrations import pdf

AT = datetime(2026, 12, 29, 3, 15, tzinfo=UTC)
SELLER = {
    "company": "Example",
    "name_th": "บริษัท ตัวอย่างเฟอร์นิเจอร์ จำกัด",
    "name_en": "Example Furniture Co., Ltd.",
    "address_th": "99/1 ถนนบางนา-ตราด\nกรุงเทพมหานคร 10260",
    "address_en": "99/1 Bang Na-Trat Road\nBangkok 10260",
    "tax_id": "0105536000313",
    "branch_code": "00000",
    "phone": "02 123 4567",
    "email": "sales@example.com",
    "website": None,
    "logo_id": None,
}
KEPT = {
    "code": "QT00001",
    "title": "Oak tables",
    "manager": "Ann",
    "units": [],
    "seller": SELLER,
    "buyer": {
        "name": "Furniture World",
        "other_name": "เฟอร์นิเจอร์เวิลด์",
        "tax_id": None,
        "branch_code": None,
        "address": "Gate 2, Phuket",
    },
}


def offers(*prices: tuple[str, str], discount="0") -> paper.Line:
    of = [paper.Offer(D(q), D(p), line_sum(D(q), D(p), D(discount))) for q, p in prices]
    return paper.Line("Oak table\nsolid top", "pcs", D(discount), of)


def content(*lines: paper.Line, language="en", discount="10", tax="20", **more) -> paper.Content:
    lines = lines or (offers(("2", "50")),)
    single = all(len(line.offers) == 1 for line in lines)
    amounts = [line.offers[0].amount or D(0) for line in lines]
    values = {
        "number": 1,
        "is_draft": False,
        "currency": "THB",
        "dated": date(2026, 12, 29),
        "valid_until": date(2027, 1, 28),
        "payment_days": 30,
        "payment_from": "end_of_month",
        "contact_name": "Mali",
        "delivery": "30 days",
        "notes": None,
        "sums": document(amounts, D(discount), D(tax)) if single else None,
    }
    return paper.Content(
        lines=lines, language=language, discount=D(discount), tax_rate=D(tax), **{**values, **more}
    )


def words(html: str) -> str:
    """What stands there, without the tags."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ---- what it says


def test_ac_doc_10_in_english():
    said = words(paper.body(content(), KEPT, None))
    for text in (
        "Quotation",
        "QT00001",
        "29 December 2026",
        "28 January 2027",
        "Example Furniture Co., Ltd.",
        "99/1 Bang Na-Trat Road",
        "Tax ID 0105536000313 (Head office)",
        "Furniture World",
        "Attention: Mali",
        "Discount 10% −10.00",
        "VAT 20% 18.00",
        "Total 108.00 THB",
        "Within 30 days of the end of the month of the invoice",
        "Offered by Ann",
    ):
        assert text in said, text
    assert "ตัวอย่าง" not in said and "DRAFT" not in said


def test_ac_doc_11_in_thai():
    said = words(paper.body(content(language="th"), KEPT, None))
    for text in (
        "ใบเสนอราคา",
        "29 ธันวาคม 2569",
        "บริษัท ตัวอย่างเฟอร์นิเจอร์ จำกัด",
        "กรุงเทพมหานคร",
        "สำนักงานใหญ่",
        "เฟอร์นิเจอร์เวิลด์",
        "ภาษีมูลค่าเพิ่ม 20% 18.00",
        "จำนวนเงินรวมทั้งสิ้น 108.00 THB",
    ):
        assert text in said, text


def order(kind: str, **more) -> paper.Content:
    line = paper.Line(
        "Oak top", "box", D(0), [paper.Offer(D(2), D(50), D(100))], **more.pop("line", {})
    )
    plain = {"valid_until": None, "contact_name": None, "delivery": None}
    return content(line, kind=kind, number=None, **{**plain, **more})


SIDES = {name: KEPT[name] for name in ("manager", "seller", "buyer")}


def test_ac_doc_17_a_confirmation():
    more = {"quotation": "QT00007", "reference": "PO-9", "ship_to": "Gate 2\nPhuket"}
    shown = order("confirmation", deliver_on=date(2027, 1, 5), **more)
    html = paper.body(shown, {**SIDES, "code": "CO00001"}, None)
    said = words(html)
    for text in (
        "Order confirmation Number CO00001 Date 29 December 2026 Quotation QT00007",
        "Your reference PO-9 Delivery date 5 January 2027",
        "Customer Furniture World",
        "Total 108.00 THB",
        "Deliver to Gate 2 Phuket",
        "Confirmed by Ann",
        "Accepted by the customer",
    ):
        assert text in said, text
    assert "Version" not in said and "Subject" not in said and "DRAFT" not in said
    assert "CANCELED" in paper.body(order("confirmation", is_canceled=True), KEPT, None)
    thai = words(paper.body(order("confirmation", language="th"), KEPT, None))
    assert "ใบยืนยันคำสั่งซื้อ" in thai


def test_ac_doc_18_a_purchase_order():
    line = {"part_no": "W-1", "day": date(2027, 1, 5)}
    kept = {**SIDES, "code": "PO00001"}
    said = words(paper.body(order("purchase", fees=D("12.50"), line=line), kept, None))
    for text in (
        "Purchase order Number PO00001",
        "Vendor Furniture World",
        "1 Oak top Part no. W-1 5 Jan 2027 2 box 50.00 100.00",
        "VAT 20% 18.00 Freight and other costs 12.50 Total 120.50 THB",
        "Ordered by Ann",
        "Accepted by the vendor",
    ):
        assert text in said, text
    said = words(paper.body(order("purchase", line=line, language="th"), kept, None))
    for text in ("ใบสั่งซื้อ", "ผู้ขาย", "รหัสสินค้า W-1 05/01/2570"):
        assert text in said, text
    evil = "<b>x</b>"
    shown = order("purchase", line={"part_no": evil}, reference=evil, ship_to=evil, quotation=evil)
    assert evil not in paper.body(shown, kept, None)


def test_who_is_responsible():
    ann, bob = uuid4(), uuid4()
    kept = paper.kept_names(ann, "Ann", {})
    assert paper.manager_in(kept, ann, "Anna") == "Ann"
    assert paper.manager_in(kept, None, None) == "Ann"
    assert paper.manager_in(kept, bob, "Bob") == "Bob"
    assert paper.manager_in(paper.kept_names(None, None, {}), None, None) is None


def test_addresses():
    place = {"district": "Bang Na", "province": "Bangkok", "postcode": "10260"}
    assert paper.address("1 Road", None, **place, country="TH") == "1 Road\nBang Na, Bangkok 10260"
    nowhere = dict.fromkeys(place)
    assert paper.address("1 Road", **nowhere, country="SG") == "1 Road\nSG"
    assert paper.address(None, **nowhere, country="SG") is None


def test_names_of_files():
    assert paper.file_name("Q/1 ก", "x") == "Q-1"
    assert paper.file_name("ใบ", "x") == "x"


def test_both_languages_have_the_same_texts():
    assert paper._TEXTS["en"].keys() == paper._TEXTS["th"].keys()
    for name, text in paper._TEXTS["en"].items():
        assert ("{n}" in text) == ("{n}" in paper._TEXTS["th"][name]), name
    assert all(len(months.split()) == 12 for months in paper._MONTHS.values())


def test_a_name_in_the_language_or_the_only_one():
    assert paper.name_in("th", "World", "เวิลด์") == "เวิลด์"
    assert paper.name_in("en", "เวิลด์", "World") == "World"
    assert paper.name_in("en", None, "เวิลด์", None) == "เวิลด์"


def test_ac_doc_13_several_quantities_have_no_sum():
    several = content(offers(("100", "10"), ("200", "9"), discount="5"), tax="7")
    said = words(paper.body(several, KEPT, None))
    assert "100 pcs 10.00 5% 950.00" in said and "200 pcs 9.00 5% 1,710.00" in said
    assert "Please choose a quantity. VAT 7% is not included." in said
    assert "10% on the total is not yet taken off" in said
    assert "Total" not in said and said.count("Oak table solid top") == 1


def test_ac_doc_14_a_draft_says_so():
    said = words(paper.body(content(is_draft=True, valid_until=None, payment_days=0), KEPT, None))
    assert "DRAFT" in said and "Valid until" not in said
    unknown = content(paper.Line("x", "pcs", D(0), [paper.Offer(D(1), None, None)]), sums=None)
    said = words(paper.body(unknown, KEPT, None))
    assert "1 pcs – –" in said and "choose" not in said


def test_the_company_as_it_has_written_itself():
    """The names of the company are not guessed from their letters."""
    seller = {**SELLER, "name_th": "SCG PCL", "name_en": "Siam Cement"}
    for language, name in (("th", "SCG PCL"), ("en", "Siam Cement")):
        assert name in words(
            paper.body(content(language=language), {**KEPT, "seller": seller}, None)
        )
    unnamed = {**SELLER, "name_th": None, "name_en": None, "address_en": None}
    said = words(paper.body(content(), {**KEPT, "seller": unnamed}, None))
    assert "Example Tel." not in said and "Example 99/1 ถนน" in said


def test_columns_are_wide_enough():
    assert paper._width(["100", "1,234,567.8901"], 15) == 29
    assert paper._width([], 15) == 15 and paper._width(["9" * 80], 15) == 45


def test_ac_doc_16_texts_are_only_texts():
    evil = '<img src="http://example.com/x.png"><b>Table</b>'
    buyer = {**KEPT["buyer"], "name": evil, "other_name": None, "address": evil}
    kept = {**KEPT, "code": evil, "title": evil, "manager": evil, "buyer": buyer}
    kept["seller"] = {**SELLER, "name_en": evil, "address_en": evil, "phone": evil, "email": evil}
    line = paper.Line(evil, evil, D(0), [paper.Offer(D(1), D(1), D(1))])
    shown = content(line, contact_name=evil, delivery=evil, notes=evil)
    html = paper.body(shown, kept, None)
    assert "<img" not in html and "<b>Table" not in html
    assert html.count("&lt;img src=&quot;http") >= 12


def test_money():
    assert paper._money(D("1234567.5"), 2) == "1,234,567.50"
    assert paper._money(D("0.1234"), 2) == "0.1234"
    assert paper._money(D("1500"), 0) == "1,500"
    assert paper._money(None, 2) == "–"


# ---- the files


@pytest.fixture
def engine():
    try:
        import weasyprint  # noqa: F401
    except OSError:
        if os.environ.get("REQUIRE_PDF"):
            raise
        pytest.skip("no libraries for PDF files here")


async def made(shown: paper.Content, kept=KEPT) -> bytes:
    return await pdf.pdf(
        paper.body(shown, kept, None),
        style=paper.STYLE,
        language=shown.language,
        title="QT00001 Oak tables",
        made_at=AT,
        identifier="q1",
    )


def pages(file: bytes) -> list[str]:
    """Without spaces: where they are is a matter of the reader."""
    return [re.sub(r"\s", "", page.extract_text()) for page in PdfReader(BytesIO(file)).pages]


async def test_ac_doc_10_ac_doc_11_figures_can_be_read_back(engine):
    [english] = pages(await made(content()))
    for text in ("Quotation", "QT00001·Version1", "29December2026", "108.00THB", "Page1/1"):
        assert text in english, text
    [thai] = pages(await made(content(language="th")))
    for text in ("108.00THB", "2569", "18.00", "1/1"):
        assert text in thai, text
    assert len(await made(content(language="th"))) < 200_000


async def test_ac_doc_17_ac_doc_18_as_files(engine):
    line = {"part_no": "W-1", "day": date(2027, 1, 5)}
    for kind, title in (("confirmation", "Orderconfirmation"), ("purchase", "Purchaseorder")):
        [page] = pages(await made(order(kind, line=line, is_canceled=True)))
        for text in (title, "QT00001Page1/1", "5Jan2027", "108.00THB", "CANCELED"):
            assert text in page, text


async def test_ac_doc_12_many_lines(engine):
    found = pages(await made(content(*[offers(("2", "50"))] * 60, is_draft=True)))
    assert len(found) >= 2
    for number, page in enumerate(found, 1):
        assert f"Page{number}/{len(found)}" in page and "DRAFT" in page
    rows = [page for page in found if "Oaktable" in page]
    assert all("Unitprice" in page for page in rows)
    assert "Subtotal" in found[-1] and "Total" in found[-1]


async def test_ac_doc_15_the_same_bytes(engine):
    assert await made(content()) == await made(content())
    assert await made(content()) != await made(content(notes="x"))


async def test_ac_doc_16_nothing_is_fetched(engine, tmp_path, caplog):
    """Even if a tag came through, neither files nor the network are read."""
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    for address in (secret.as_uri(), "http://127.0.0.1:9/x.png"):
        body = f'<p>Text</p><object data="{address}"></object><img src="{address}">'
        file = await pdf.pdf(body, style="", language="en", title="", made_at=AT, identifier="x")
        assert "secret" not in "".join(pages(file))
    assert "disallowed protocol" in caplog.text


async def test_without_the_libraries(monkeypatch):
    import builtins

    real = builtins.__import__

    def without(name: str, *args, **more):
        if name.startswith("weasyprint"):
            raise OSError("cannot load library")
        return real(name, *args, **more)

    monkeypatch.setattr(builtins, "__import__", without)
    with pytest.raises(AppError) as refused:
        await made(content())
    assert (refused.value.status, refused.value.code) == (503, "pdf_unavailable")
