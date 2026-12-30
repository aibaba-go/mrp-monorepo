"""What the company calls itself (FR-SET-01), and the documents that say so (FR-DOC). The files
themselves are made in tests/unit/test_pdf.py."""

from base64 import b64decode, b64encode
from io import BytesIO

import pytest
from PIL import Image

from tests.integration.conftest import code_of
from tests.integration.test_crm import CUSTOMERS
from tests.integration.test_items import FORBIDDEN
from tests.integration.test_purchase_orders import PURCHASES, Buyer, buyer, soon
from tests.integration.test_quotations import QUOTATIONS, Offers, offers, prices

__all__ = ["buyer", "offers"]  # fixtures


def picture(kind: str, size=(1200, 200)) -> str:
    made = BytesIO()
    Image.new("RGB", size, "red").save(made, kind)
    return f"data:image/{kind.lower()};base64,{b64encode(made.getvalue()).decode()}"


async def company(offers: Offers | Buyer, **body) -> dict:
    version = (await offers.get("/company-settings"))["version"]
    etag = f'"{version}"'
    response = await offers.send("PATCH", "/company-settings", body, If_Match=etag)
    assert response.status_code == 200, response.text
    return response.json()


ABOUT = {
    "name_th": "บริษัท ตัวอย่าง จำกัด",
    "name_en": "Example Ltd.",
    "address_en": "99/1 Bang Na-Trat Road\nBangkok",
    "branch_code": "00000",
}


async def test_ac_set_16_about_the_company(offers):
    saved = await company(offers, **ABOUT, tax_id="0-1055-36000-31-3", logo=picture("PNG"))
    assert saved["tax_id"] == "0105536000313" and saved["name_th"] == ABOUT["name_th"]
    media_type, _, content = saved["logo"].partition(";base64,")
    assert media_type == "data:image/png"
    assert Image.open(BytesIO(b64decode(content))).size == (600, 100)
    [entry] = await offers.log("kind=company_settings")
    assert entry["changes"]["logo"] is None
    assert entry["changes"]["name_en"] == [None, "Example Ltd."]
    assert (await company(offers, phone="02 123"))["logo"] == saved["logo"]
    assert (await company(offers, logo=picture("JPEG")))["logo"].startswith("data:image/jpeg")
    assert (await company(offers, logo=None))["logo"] is None


async def test_ac_set_17_no_picture(offers):
    logo = (await company(offers, logo=picture("PNG")))["logo"]
    svg = b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'/>").decode()
    for wrong in (
        f"data:image/png;base64,{b64encode(b'a text').decode()}",
        f"data:image/svg+xml;base64,{svg}",
        f"data:image/png;base64,{svg}",
        "http://example.com/logo.png",
        picture("PNG", (10_000, 5_000)),  # small as a file, and enormous
    ):
        refused = await offers.send("PATCH", "/company-settings", {"logo": wrong}, If_Match='"1"')
        assert code_of(refused) == (422, "not_a_picture"), wrong[:40]
        assert refused.json()["fields"] == ["logo"]
    assert (await offers.get("/company-settings"))["logo"] == logo


async def test_ac_set_18_tax_id(offers):
    body = {"tax_id": "0105536000316"}
    refused = await offers.send("PATCH", "/company-settings", body, If_Match='"0"')
    assert code_of(refused) == (422, "tax_id_check_digit")
    assert refused.json()["fields"] == ["tax_id"]


# ---- documents


@pytest.fixture
def printed(monkeypatch) -> list[dict]:
    """What the engine is given: the same makes the same file."""
    given: list[dict] = []

    async def pdf(body: str, **more) -> bytes:
        given.append({"body": body, **more})
        return b"%PDF-"

    monkeypatch.setattr("app.integrations.pdf.pdf", pdf)
    return given


async def test_ac_doc_10_the_document_of_a_version(offers, printed):
    table, _, _ = await offers.made()
    lion = await offers.customer(
        "Lion",
        language="en",
        addresses=[
            {"kind": "shipping", "line1": "Gate 2"},
            {"kind": "billing", "line1": "1 Raffles Place", "country": "SG", "postcode": "048616"},
        ],
    )
    line = offers.offer(item_id=table["id"], prices=prices(q2="50"))
    draft = await offers.draft(line, customer=lion, discount="10", tax_rate="20")
    sent = await offers.done(draft, "send")
    seller = await offers.member("sales")
    path = f"/quotations/{sent['id']}/versions/1/document"
    response = await offers.send("GET", path, person=seller)
    assert response.status_code == 200 and response.content == b"%PDF-"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'inline; filename="QT00001-v1.pdf"'
    [paper] = printed
    assert paper["language"] == "en"
    for text in ("108.00 THB", "1 Raffles Place\n048616\nSG", ">A</b>"):
        assert text in paper["body"], text
    # neither costs, nor where goods go, nor numbers of items
    for text in ("14.5", "Gate 2", table["code"]):
        assert text not in paper["body"], text


async def test_ac_doc_14_the_document_of_a_draft(offers, printed):
    draft = await offers.draft(offers.offer())
    path = f"/quotations/{draft['id']}/versions/1/document"
    assert (await offers.send("GET", path)).status_code == 200
    assert "ฉบับร่าง" in printed[0]["body"]
    assert (await offers.send("GET", path.replace("/1/", "/2/"))).status_code == 404


async def test_ac_doc_15_a_sent_document_stays(offers, printed):
    await company(offers, **ABOUT, logo=picture("PNG"))
    unit = (await offers.send("POST", "/units", {"name": "set"})).json()
    world = await offers.customer(language="en")
    line = {**offers.offer(), "unit_id": unit["id"]}
    sent = await offers.done(await offers.draft(line, customer=world), "send")
    path = f"/quotations/{sent['id']}/versions/1/document"
    await offers.send("GET", path)
    await company(offers, name_en="Other Ltd.", logo=picture("JPEG"))
    renamed = await offers.change(world, {"name": "New World"}, path=CUSTOMERS)
    assert renamed.status_code == 200
    body = {"name": "sets", "conversions": []}
    assert (await offers.change(unit, body, path="/units")).status_code == 200
    chosen = {"chosen": [sent["lines"][0]["prices"][0]["id"]]}
    accepted = await offers.done(sent, "accept", chosen)
    await offers.send("GET", path)
    draft = await offers.done(await offers.done(accepted, "reopen"), "versions")
    changed = await offers.change(draft, {"title": "Better", "code": "Q/1 ก"}, path=QUOTATIONS)
    await offers.done(changed.json(), "send")
    await offers.send("GET", path)
    first, second, third = printed
    assert first == second == third
    response = await offers.send("GET", path.replace("/1/", "/2/"))
    assert response.headers["content-disposition"] == 'inline; filename="Q-1-v2.pdf"'
    latest = printed[-1]["body"]
    for text in ("Other Ltd.", "New World", "Better", "sets", "data:image/jpeg"):
        assert text in latest and text not in first["body"], text


async def test_ac_inq_28_no_document_without_the_right(offers, printed):
    draft = await offers.draft(offers.offer())
    engineer = await offers.member("engineering")
    path = f"/quotations/{draft['id']}/versions/1/document"
    assert code_of(await offers.send("GET", path, person=engineer)) == FORBIDDEN
    other, bob = await offers.api.company("B", "bob@example.com")
    assert (await bob.inside(other, "GET", path)).status_code == 404
    assert printed == []


# ---- orders


async def test_ac_doc_17_the_confirmation_of_an_order(buyer, printed):
    await company(buyer, **ABOUT, logo=picture("PNG"))
    table = await buyer.add("Table")
    order = await buyer.confirmed(
        buyer.want(table, "5"),
        language="en",
        customer_reference="PO-9",
        shipping_address="Gate 2",
        deliver_on=soon(9),
        internal_notes="a secret",
    )
    path = f"/customer-orders/{order['id']}/document"
    response = await buyer.send("GET", path)
    assert response.status_code == 200 and response.content == b"%PDF-"
    assert response.headers["content-disposition"] == 'inline; filename="CO00001.pdf"'
    for text in ("Order confirmation", "Example Ltd.", "PO-9", "Gate 2", "Delivery date"):
        assert text in printed[0]["body"], text
    for text in ("a secret", table["code"], "DRAFT"):
        assert text not in printed[0]["body"], text
    # who both are stays as it was
    await company(buyer, name_en="Other Ltd.", logo=None)
    customer = await buyer.get(f"{CUSTOMERS}/{order['customer_id']}")
    renamed = await buyer.change(customer, {"name": "Renamed"}, path=CUSTOMERS)
    assert renamed.status_code == 200
    unit = next(one for one in await buyer.get("/units") if one["name"] == "pcs")
    new = {"name": "sets", "conversions": []}
    assert (await buyer.change(unit, new, path="/units")).status_code == 200
    await buyer.api.sql("UPDATE mrp.app_user SET name = 'Anna' RETURNING 1")
    await buyer.send("GET", path)
    assert printed[0] == printed[1]
    assert "Ann" in printed[0]["body"] and "pcs" in printed[0]["body"]
    # but not when it is confirmed again
    reopened = await buyer.acted(order, "reopen")
    await buyer.send("GET", path)
    for text in ("DRAFT", "Other Ltd.", "Renamed", "sets", "Anna"):
        assert text in printed[2]["body"], text
    canceled = await buyer.acted(await buyer.acted(reopened, "confirm"), "cancel")
    assert canceled["status"] == "canceled"
    await buyer.send("GET", path)
    assert "CANCELED" in printed[3]["body"]


async def test_ac_doc_18_a_purchase_order_for_the_vendor(buyer, printed):
    await company(buyer, **ABOUT)
    address = {"address_line1": "1 Raffles Place", "postcode": "048616", "payment_days": 30}
    lion = await buyer.vendor("Lion", country="SG", **address)
    top, leg = await buyer.part(), await buyer.part("Leg")
    lines = [
        buyer.buy(top, "2", vendor_part_no="W-1", vendor_unit="box", conversion="40"),
        buyer.buy(leg, "10", expected_on=soon(20)),
    ]
    more = {"fees": "12.5", "internal_notes": "a secret", "notes": "Ring twice"}
    order = await buyer.ordered(*lines, vendor=lion, **more)
    path = f"{PURCHASES}/{order['id']}/document"
    response = await buyer.send("GET", path)
    assert response.headers["content-disposition"] == 'inline; filename="PO00001.pdf"'
    paper = printed[0]
    assert paper["language"] == "en"
    for text in ("Purchase order", "1 Raffles Place\n048616\nSG", "Part no. W-1", "box", "72.50"):
        assert text in paper["body"], text
    assert "Within 30 days" in paper["body"] and "Ring twice" in paper["body"]
    for text in ("a secret", top["code"], "DRAFT", "exchange"):
        assert text not in paper["body"], text
    assert (
        await buyer.change(lion, {"name": "Tiger", "country": "TH"}, path="/vendors")
    ).status_code == 200
    await buyer.send("GET", path)
    assert printed[1] == paper
    await buyer.send("GET", f"{path}?language=th")
    assert (printed[2]["language"], "ใบสั่งซื้อ" in printed[2]["body"]) == ("th", True)
    await buyer.did(order, "reopen")
    await buyer.send("GET", path)
    assert "ฉบับร่าง" in printed[3]["body"] and "Tiger" in printed[3]["body"]  # and in Thai now


async def test_more_has_come_than_was_ordered(buyer, printed):
    """The paper says what was ordered, not what is in stock now."""
    order = await buyer.ordered(buyer.buy(await buyer.part(), "100"))
    path = f"{PURCHASES}/{order['id']}/document?language=en"
    await buyer.send("GET", path)
    came = await buyer.receive(order, "105")
    assert came["lines"][0]["quantity"] == "105"
    await buyer.send("GET", path)
    assert printed[0] == printed[1] and "500.00 THB" in printed[1]["body"]


async def test_somebody_else_is_responsible_since(buyer, printed):
    order = await buyer.ordered(buyer.buy(quantity="1"))
    bob = next(one for one in await buyer.get(f"{PURCHASES}/managers"))
    path = f"{PURCHASES}/{order['id']}/document"
    assert (await buyer.revise(order, manager_id=None)).status_code == 200
    await buyer.send("GET", path)
    assert bob["name"] in printed[0]["body"]  # as it was given out


async def test_in_the_language_of_the_country(buyer, printed):
    begun = await buyer.begin_purchase(await buyer.vendor("Wood Inc."))  # of Thailand
    path = f"{PURCHASES}/{begun['id']}/document"
    assert (await buyer.send("GET", path)).status_code == 200  # also without lines
    assert printed[0]["language"] == "th" and "ฉบับร่าง" in printed[0]["body"]
    assert (await buyer.send("GET", f"{path}?language=de")).status_code == 422


async def test_ac_doc_19_orders_only_for_those_who_see_prices(buyer, printed):
    table = await buyer.add("Table")
    sold = f"/customer-orders/{(await buyer.confirmed(buyer.want(table, '1')))['id']}/document"
    bought = f"{PURCHASES}/{(await buyer.purchase(buyer.buy(quantity='1')))['id']}/document"
    warehouse = await buyer.member("warehouse")
    other, bob = await buyer.api.company("B", "bob@example.com")
    for path in (sold, bought):
        assert code_of(await buyer.send("GET", path, person=warehouse)) == FORBIDDEN
        assert (await bob.inside(other, "GET", path)).status_code == 404
    assert printed == []
