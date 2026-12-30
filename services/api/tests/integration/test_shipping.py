"""Shipments (FR-SHP). The fixture checks in the end that stock, orders and shipments agree."""

import asyncio

import pytest

from tests.integration.conftest import code_of
from tests.integration.test_documents import printed
from tests.integration.test_inventory import PLACES, is_consistent
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_orders import ORDERS
from tests.integration.test_purchase_orders import Buyer, soon

__all__ = ["printed"]  # a fixture
SHIPMENTS = "/shipments"
WRONG_STATUS = (409, "wrong_status")


class Sender(Buyer):
    async def shippable(self, order: dict, but: dict | None = None) -> list[dict]:
        more = f"&shipment_id={but['id']}" if but else ""
        return (await self.get(f"{SHIPMENTS}/shippable?order_id={order['id']}{more}"))["lines"]

    async def pack(self, order: dict, *quantities: str | None, person=None):
        """So many of each line that can leave; without any: all of it."""
        lines = [
            {name: line[name] for name in ("order_line_id", "lot_id")}
            | {"quantity": quantity or line["quantity"]}
            for line, quantity in zip(
                await self.shippable(order), quantities or [None] * 99, strict=False
            )
        ]
        body = {"order_id": order["id"], "lines": lines}
        return await self.send("POST", SHIPMENTS, body, person)

    async def packed(self, order: dict, *quantities: str | None) -> dict:
        response = await self.pack(order, *quantities)
        assert response.status_code == 201, response.text
        return response.json()

    async def do(self, shipment: dict, action: str, body=None, person=None):
        body = {} if action == "ship" and body is None else body
        version = f'"{shipment["version"]}"'
        path = f"{SHIPMENTS}/{shipment['id']}/{action}"
        return await self.send("POST", path, body, person, If_Match=version)

    async def done(self, shipment: dict, action: str, body=None) -> dict:
        response = await self.do(shipment, action, body)
        assert response.status_code == 200, response.text
        return response.json()

    async def sold(self, *lines: dict, **terms) -> dict:
        return await self.book(await self.confirmed(*lines, **terms))

    async def ready(self) -> list[tuple[str, bool]]:
        found = await self.get(f"{SHIPMENTS}/ready")
        return [(one["order_code"], one["is_complete"]) for one in found]


@pytest.fixture
async def sender(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Sender(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)


async def test_ac_shp_01_ac_shp_02_ac_shp_03_out_and_back(sender):
    table = await sender.add("Table")
    lot = await sender.lot(table, "50", "29.5")
    order = await sender.sold(sender.want(table, "30"), shipping_address="Gate 2")
    assert await sender.ready() == [("CO00001", True)]
    shipment = await sender.packed(order)
    assert (shipment["code"], shipment["status"], shipment["address"]) == (
        "SH00001",
        "new",
        "Gate 2",
    )
    [line] = shipment["lines"]
    assert (line["lot_code"], line["location_code"], line["quantity"]) == ("L00001", "MAIN", "30")
    assert (await sender.see(lot))["remaining"] == "50" and await sender.ready() == []
    sent = await sender.done(shipment, "ship")
    assert sent["status"] == "shipped" and sent["shipped_at"]
    lot = await sender.see(lot)
    assert (lot["remaining"], lot["booked"]) == ("20", "0")
    [out] = [one for one in await sender.moves() if one["reason"] == "shipment"]
    assert (out["quantity"], out["value"], out["document_code"]) == ("-30", "-885", "SH00001")
    seen = await sender.shown(order)
    assert (seen["status"], seen["lines"][0]["shipped"]) == ("shipped", "30")
    assert seen["lines"][0]["goods"] == "shipped"
    assert (await sender.get(f"{ORDERS}?status=shipped"))["total"] == 1
    assert (await sender.get(f"{ORDERS}?status=confirmed"))["total"] == 0
    back = await sender.done(sent, "undo")
    assert (back["status"], back["shipped_at"]) == ("new", None)
    lot = await sender.see(lot)
    assert (lot["remaining"], lot["booked"], lot["value"]) == ("50", "30", "1475")
    assert (await sender.shown(order))["status"] == "ready"


async def test_ac_shp_04_what_another_shipment_has(sender):
    table = await sender.add("Table")
    await sender.lot(table, "50")
    order = await sender.sold(sender.want(table, "50"))
    first = await sender.packed(order, "30")
    [left] = await sender.shippable(order)
    assert left["quantity"] == "20"
    refused = await sender.pack(order, "21")
    assert code_of(refused) == (409, "more_than_booked")
    assert refused.json()["details"] == {"name": "Table", "most": "20"}
    assert (await sender.shippable(order, first))[0]["quantity"] == "50"
    line = {name: left[name] for name in ("order_line_id", "lot_id")}
    more = await sender.change(first, {"lines": [line | {"quantity": "45"}]}, path=SHIPMENTS)
    assert more.json()["lines"][0]["quantity"] == "45"
    results = await asyncio.gather(*(sender.pack(order, "5") for _ in range(3)))
    assert sorted(one.status_code for one in results) == [201, 409, 409]
    await sender.done(more.json(), "cancel")
    assert (await sender.shippable(order))[0]["quantity"] == "45"
    for lines in ([], [line | {"quantity": "1"}] * 2):
        body = {"order_id": order["id"], "lines": lines}
        assert code_of(await sender.send("POST", SHIPMENTS, body)) == WRONG


async def test_ac_shp_05_goods_that_are_not_there(sender):
    table, chair = await sender.add("Table"), await sender.part("Chair")
    lot = await sender.lot(table, "5")
    await sender.ordered(sender.buy(chair, "5"))
    order = await sender.sold(sender.want(table, "5"), sender.want(chair, "5"))
    shipment = await sender.packed(order)
    assert [one["is_there"] for one in shipment["lines"]].count(False) == 1
    refused = await sender.do(shipment, "ship")
    assert code_of(refused) == (409, "goods_not_there")
    assert refused.json()["details"]["names"].startswith("Chair (L0000")
    assert (await sender.see(lot))["remaining"] == "5"
    # goods that somebody has released meanwhile
    order = await sender.sold(sender.want(table, "0.5"))
    lot2 = await sender.lot(table, "5")
    order = await sender.book(order)
    other = await sender.packed(order)
    assert (await sender.release(order)).status_code == 200
    assert code_of(await sender.do(other, "ship")) == (409, "goods_not_there")
    assert (await sender.see(lot2))["remaining"] == "5"


async def test_ac_shp_09_as_one_walks_through_the_store(sender):
    table, chair = await sender.add("Table"), await sender.add("Chair")
    for item, place in ((table, "A"), (chair, "B")):
        await sender.lot(item, "5", location_id=await sender.place(place))
    text = {"description": "Assembly", "quantity": "1", "price": "100"}
    lines = (sender.want(chair, "5"), sender.want(**text), sender.want(table, "5"))
    shipment = await sender.packed(await sender.sold(*lines))
    assert [one["location_code"] for one in shipment["lines"]] == ["A", "B", None]
    order = await sender.done(shipment, "ship")
    assert order["status"] == "shipped"
    assert (await sender.get(ORDERS))["items"][0]["status"] == "shipped"


async def test_ac_shp_10_ac_sal_40_ac_sal_41_in_two_parts(sender):
    table = await sender.add("Table")
    await sender.lot(table, "20")
    order = await sender.sold(sender.want(table, "10"))
    first = await sender.done(await sender.packed(order, "4"), "ship")
    seen = await sender.shown(order)
    [line] = seen["lines"]
    assert (seen["status"], line["shipped"], line["booked"], line["unbooked"]) == (
        "ready",
        "4",
        "6",
        "0",
    )
    body = {key: line[key] for key in ("id", "item_id", "unit_id", "description", "price")}
    for quantity in ("3", None):
        lines = (
            [body | {"quantity": quantity, "discount": "0"}]
            if quantity
            else [sender.want(table, "9")]
        )
        refused = await sender.edit(seen, lines=lines)
        assert code_of(refused) == (409, "line_shipped")
    for action in ("cancel", "reopen"):
        assert code_of(await sender.act(seen, action)) == (409, "already_shipped")
    fewer = await sender.edit(seen, lines=[body | {"quantity": "8", "discount": "0"}])
    assert fewer.json()["lines"][0]["booked"] == "4"
    await sender.done(await sender.packed(order), "ship")
    assert (await sender.shown(order))["status"] == "shipped"
    assert code_of(await sender.edit(await sender.shown(order), notes="x")) == WRONG_STATUS
    await sender.done(first, "undo")
    seen = await sender.shown(order)
    assert (seen["status"], seen["lines"][0]["shipped"], seen["lines"][0]["booked"]) == (
        "ready",
        "4",
        "4",
    )


async def test_as_much_as_was_shipped_is_enough(sender):
    table = await sender.add("Table")
    await sender.lot(table, "4")
    order = await sender.sold(sender.want(table, "10"))
    await sender.done(await sender.packed(order), "ship")
    seen = await sender.shown(order)
    assert (seen["status"], seen["lines"][0]["missing"]) == ("confirmed", "6")
    [line] = seen["lines"]
    body = {key: line[key] for key in ("id", "item_id", "unit_id", "description", "price")}
    enough = await sender.edit(seen, lines=[body | {"quantity": "4", "discount": "0"}])
    assert (enough.json()["status"], enough.json()["lines"][0]["missing"]) == ("shipped", "0")


async def test_ac_sal_40_an_order_with_a_shipment_stays(sender):
    table = await sender.add("Table")
    await sender.lot(table, "5")
    order = await sender.sold(sender.want(table, "5"))
    shipment = await sender.packed(order)
    refused = await sender.act(await sender.shown(order), "cancel")
    assert code_of(refused) == (409, "in_use") and "SH00001" in refused.text
    await sender.done(shipment, "cancel")
    canceled = await sender.acted(await sender.shown(order), "cancel")
    assert canceled["status"] == "canceled"
    assert (await sender.get(SHIPMENTS))["total"] == 0
    assert (await sender.get(f"{SHIPMENTS}?status=canceled"))["total"] == 1


async def test_ac_shp_11_some_of_it_is_there(sender):
    table, chair = await sender.add("Table"), await sender.add("Chair")
    await sender.lot(table, "5")
    await sender.lot(chair, "1")
    order = await sender.sold(sender.want(table, "5"), sender.want(chair, "2"))
    await sender.sold(sender.want(chair, "1"))  # has nothing
    assert await sender.ready() == [("CO00001", False)]
    await sender.packed(order, "5")
    assert await sender.ready() == [("CO00001", False)]
    await sender.packed(order)
    assert await sender.ready() == []


async def test_goods_that_come_do_not_hide_those_that_are_there(sender):
    chair = await sender.part("Chair")
    await sender.lot(chair, "5")
    await sender.ordered(sender.buy(chair, "5"))
    order = await sender.sold(sender.want(chair, "10"))
    late = next(one for one in await sender.shippable(order) if not one["is_there"])
    line = {name: late[name] for name in ("order_line_id", "lot_id", "quantity")}
    body = {"order_id": order["id"], "lines": [line]}
    assert (await sender.send("POST", SHIPMENTS, body)).status_code == 201
    assert await sender.ready() == [("CO00001", False)]


async def test_two_shipments_of_a_service(sender):
    text = {"description": "Assembly", "quantity": "1", "price": "100"}
    order = await sender.confirmed(sender.want(**text))
    results = await asyncio.gather(*(sender.pack(order) for _ in range(4)))
    assert sorted(one.status_code for one in results) == [201, 409, 409, 409]
    [made] = [one.json() for one in results if one.status_code == 201]
    many = [sender.do(made, "ship") for _ in range(3)]
    assert sorted(one.status_code for one in await asyncio.gather(*many)) == [200, 409, 409]
    assert (await sender.shown(order))["status"] == "shipped"


async def test_who_edits_the_order_has_no_conflict(sender):
    table = await sender.add("Table")
    await sender.lot(table, "10")
    order = await sender.sold(sender.want(table, "10"))
    before = await sender.shown(order)
    await sender.done(await sender.packed(order, "4"), "ship")
    assert (await sender.edit(before, notes="Ring twice")).status_code == 200
    [shipped] = [
        one for one in await sender.log("kind=customer_order") if "shipped" in one["changes"]
    ]
    assert shipped["changes"]["shipped"] == [None, "Table: 4 / 10"]


async def test_a_line_that_is_to_leave_stays(sender):
    table, chair = await sender.add("Table"), await sender.add("Chair")
    await sender.lot(table, "5")
    order = await sender.sold(sender.want(table, "5"), sender.want(chair, "1"))
    shipment = await sender.packed(order)
    seen = await sender.shown(order)
    keys = ("id", "item_id", "unit_id", "description", "quantity", "price", "discount")
    [_, other] = [{key: line[key] for key in keys} for line in seen["lines"]]
    refused = await sender.edit(seen, lines=[other])
    assert code_of(refused) == (409, "in_use") and "SH00001" in refused.text
    await sender.done(shipment, "cancel")
    assert (await sender.edit(seen, lines=[other])).status_code == 200


async def test_a_canceled_shipment_outlives_its_order(sender, printed):
    unit = (await sender.send("POST", "/units", {"name": "set"})).json()
    line = {"description": "Tools", "quantity": "1", "price": "9", "unit_id": unit["id"]}
    order = await sender.confirmed(sender.want(**line))
    shipment = await sender.done(await sender.packed(order), "cancel")
    draft = await sender.acted(await sender.shown(order), "reopen")
    text = {"description": "Other", "quantity": "1", "price": "9"}
    draft = (await sender.edit(draft, lines=[sender.want(**text)])).json()
    refused = await sender.delete(unit, path="/units")
    assert code_of(refused) == (409, "in_use") and "SH00001" in refused.text
    await sender.delete(draft, path=ORDERS)
    response = await sender.send("GET", f"{SHIPMENTS}/{shipment['id']}/document")
    assert response.status_code == 200
    assert "Tools" in printed[0]["body"] and "ยกเลิก" in printed[0]["body"]


async def test_ac_shp_12_the_customer_has_it(sender):
    table = await sender.add("Table")
    await sender.lot(table, "5", received_on=soon(-9))
    shipment = await sender.packed(await sender.sold(sender.want(table, "5")))
    assert code_of(await sender.do(shipment, "delivery", {"delivered_on": soon(0)})) == WRONG_STATUS
    assert code_of(await sender.do(shipment, "ship", {"shipped_on": soon(1)})) == (422, "in_future")
    sent = await sender.done(shipment, "ship", {"shipped_on": soon(-1)})
    for day, reason in ((soon(-2), "before_shipped"), (soon(1), "in_future")):
        assert code_of(await sender.do(sent, "delivery", {"delivered_on": day})) == (422, reason)
    body = {"delivered_on": soon(0), "received_by": "Mali", "note": "One box is wet"}
    got = await sender.done(sent, "delivery", body)
    assert (got["status"], got["delivered_on"], got["received_by"]) == (
        "delivered",
        soon(0),
        "Mali",
    )
    assert (await sender.get(f"{SHIPMENTS}?status=delivered"))["total"] == 1
    assert (await sender.get(f"{SHIPMENTS}?status=shipped"))["total"] == 0
    assert code_of(await sender.do(got, "undo")) == (409, "shipment_delivered")
    not_yet = await sender.done(got, "delivery", {"delivered_on": None, "received_by": "x"})
    assert (not_yet["status"], not_yet["received_by"]) == ("shipped", None)
    assert (await sender.done(not_yet, "undo"))["status"] == "new"


async def test_what_may_change_when(sender):
    table = await sender.add("Table")
    await sender.lot(table, "5")
    shipment = await sender.packed(await sender.sold(sender.want(table, "5")))
    planned = await sender.change(shipment, {"ship_on": soon(3), "address": "B"}, path=SHIPMENTS)
    sent = await sender.done(planned.json(), "ship")
    later = await sender.change(sent, {"tracking_no": "TH123", "notes": "x"}, path=SHIPMENTS)
    assert later.json()["tracking_no"] == "TH123"
    assert code_of(await sender.change(later.json(), {"address": "C"}, path=SHIPMENTS)) == (
        WRONG_STATUS
    )
    assert (await sender.get(f"{SHIPMENTS}?q=th123"))["total"] == 1
    assert code_of(await sender.do(shipment, "undo")) == (409, "version_conflict")
    assert len(await sender.log("kind=shipment")) == 4


async def test_ac_doc_20_the_delivery_note(sender, printed):
    table = await sender.add("Table")
    await sender.lot(table, "5")
    terms = {"language": "en", "customer_reference": "PO-9", "shipping_address": "Gate 2"}
    shipment = await sender.packed(await sender.sold(sender.want(table, "5", "70"), **terms))
    path = f"{SHIPMENTS}/{shipment['id']}/document"
    assert (await sender.send("GET", path)).status_code == 200
    assert "DRAFT" in printed[0]["body"]
    await sender.done(shipment, "ship")
    response = await sender.send("GET", path)
    assert response.headers["content-disposition"] == 'inline; filename="SH00001.pdf"'
    paper = printed[1]["body"]
    for text in ("Delivery note", "CO00001", "PO-9", "Gate 2", "Lot L00001", "Received by"):
        assert text in paper, text
    for text in ("70", "THB", "price", "DRAFT", table["code"]):
        assert text not in paper, text


async def test_ac_shp_13_who_does_what(sender):
    table = await sender.add("Table")
    await sender.lot(table, "5")
    order = await sender.sold(sender.want(table, "5"))
    sales, warehouse = await sender.member("sales"), await sender.member("warehouse")
    viewer = await sender.member("viewer")
    assert code_of(await sender.pack(order, person=viewer)) == FORBIDDEN
    shipment = (await sender.pack(order, person=sales)).json()
    assert code_of(await sender.do(shipment, "ship", person=sales)) == FORBIDDEN
    sent = await sender.do(shipment, "ship", person=warehouse)
    assert sent.status_code == 200
    assert code_of(await sender.do(sent.json(), "undo", person=sales)) == FORBIDDEN
    other, bob = await sender.api.company("B", BOB)
    assert (await bob.inside(other, "GET", SHIPMENTS)).json()["total"] == 0
    for path in (shipment["id"], f"shippable?order_id={order['id']}"):
        assert (await bob.inside(other, "GET", f"{SHIPMENTS}/{path}")).status_code == 404


async def test_the_nightly_check_finds_what_is_wrong(sender):
    table = await sender.add("Table")
    await sender.lot(table, "9")
    order = await sender.sold(sender.want(table, "5"))
    shipment = await sender.done(await sender.packed(order), "ship")
    assert shipment["status"] == "shipped"
    for damage, back, found in (
        (
            "customer_order SET is_shipped = false",
            "is_shipped = true",
            {"order_status CO00001 None None"},
        ),
        (
            "customer_order_line SET shipped = 4",
            "shipped = 5",
            {"shipment_order CO00001 – Table 5 4", "order_status CO00001 None None"},
        ),
        (
            "shipment_line SET quantity = 4",
            "quantity = 5",
            {"shipment_goods SH00001 – Table 4 5", "shipment_order CO00001 – Table 4 5"},
        ),
    ):
        await sender.api.sql(f"UPDATE mrp.{damage}")
        assert set(await sender.api.stock_differences(sender.company)) == found
        await sender.api.sql(f"UPDATE mrp.{damage.split()[0]} SET {back}")
