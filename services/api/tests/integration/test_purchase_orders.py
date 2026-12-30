"""Purchase orders, expected goods and receiving (FR-PUR)."""

import asyncio
from datetime import timedelta

import pytest

from app.core.clock import local_today
from app.modules.inventory import repository
from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_bookings import Keeper, bookings_fit
from tests.integration.test_inventory import PLACES, is_consistent
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG

PURCHASES = "/purchase-orders"
WRONG_STATUS = (409, "wrong_status")


def soon(days: int) -> str:
    return (local_today() + timedelta(days=days)).isoformat()


class Buyer(Keeper):
    async def part(self, name="Table top", **more) -> dict:
        return await self.add(name, source="purchased", **more)

    def buy(self, item: dict | None = None, quantity="100", price: str | None = "5", **more):
        body = {"quantity": quantity, "price": price, "description": "Transport"}
        if item is None:
            return {**body, "unit_id": self.units["pcs"], **more}
        return {**body, "description": item["name"], "item_id": item["id"], **more}

    async def begin_purchase(self, vendor: dict, person=None) -> dict:
        response = await self.send("POST", PURCHASES, {"vendor_id": vendor["id"]}, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def revise(self, order: dict, person=None, **body):
        return await self.change(order, body, person, path=PURCHASES)

    async def purchase(self, *lines: dict, vendor: dict | None = None, **terms) -> dict:
        vendor = vendor or await self.vendor(country="SG")  # no tax
        terms.setdefault("expected_on", soon(7))
        begun = await self.begin_purchase(vendor)
        changed = await self.revise(begun, lines=list(lines), **terms)
        assert changed.status_code == 200, changed.text
        return changed.json()

    async def do_purchase(self, order: dict, action: str, body=None, person=None):
        version = f'"{order["version"]}"'
        path = f"{PURCHASES}/{order['id']}/{action}"
        return await self.send("POST", path, body, person, If_Match=version)

    async def did(self, order: dict, action: str, body=None) -> dict:
        response = await self.do_purchase(order, action, body)
        assert response.status_code == 200, response.text
        return response.json()

    async def ordered(self, *lines: dict, **terms) -> dict:
        return await self.did(await self.purchase(*lines, **terms), "order")

    def came(self, order: dict, *quantities: str | None, **more) -> dict:
        """So many of each line that is still open."""
        open_ = [line for line in order["lines"] if line["received_at"] is None]
        lines = [
            {"line_id": line["id"], "quantity": quantity, "location_id": self.main}
            for line, quantity in zip(open_, quantities, strict=False)
            if quantity is not None
        ]
        return {"lines": lines, **more}

    async def receive(self, order: dict, *quantities: str | None, **more) -> dict:
        return await self.did(order, "receive", self.came(order, *quantities, **more))

    async def bought_order(self, order: dict) -> dict:
        return await self.get(f"{PURCHASES}/{order['id']}")

    async def coming(self, item: dict) -> tuple[str, str, str, str]:
        """(on hand, expected, available, projected)"""
        [row] = (await self.get(f"/stock?item_id={item['id']}&also_empty=true"))["items"]
        return row["on_hand"], row["expected"], row["available"], row["projected"]


def lines_of(order: dict) -> list[dict]:
    names = ("id", "description", "item_id", "unit_id", "vendor_part_no", "quantity")
    names += ("vendor_unit", "conversion", "price", "expected_on")
    return [{name: line[name] for name in names} for line in order["lines"]]


async def purchases_fit(buyer: Buyer) -> None:
    """What is expected is what the open lines of ordered orders say, and nothing else."""
    wrong = await buyer.api.sql(
        """
        SELECT 'line', o.code FROM mrp.purchase_order_line l
          JOIN mrp.purchase_order o ON o.id = l.order_id
          LEFT JOIN mrp.item i ON i.id = l.item_id
          LEFT JOIN mrp.lot ON lot.id = l.lot_id
          WHERE CASE WHEN o.status IN ('new', 'canceled') OR NOT coalesce(i.is_stocked, false)
            THEN l.lot_id IS NOT NULL
            WHEN l.received_at IS NULL
            THEN lot.expected_quantity IS DISTINCT FROM round(l.quantity * l.conversion, 4)
              OR lot.expected_on IS DISTINCT FROM coalesce(l.expected_on, o.expected_on)
            ELSE lot.expected_quantity IS NOT NULL OR lot.status <> 'received' END
        UNION ALL
        SELECT 'lot', code FROM mrp.lot WHERE expected_quantity IS NOT NULL AND NOT EXISTS (
          SELECT FROM mrp.purchase_order_line l WHERE l.lot_id = lot.id AND l.received_at IS NULL)
        UNION ALL
        SELECT 'status', o.code FROM mrp.purchase_order o WHERE status IN ('ordered', 'received')
          AND (status = 'received') <> (SELECT bool_and(received_at IS NOT NULL)
            FROM mrp.purchase_order_line l WHERE l.order_id = o.id)
        """
    )
    assert wrong == []


@pytest.fixture
async def buyer(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Buyer(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)
    await bookings_fit(one)
    await purchases_fit(one)


# ---- what is ordered


async def test_ac_pur_01_ac_pur_10_what_the_terms_say(buyer):
    top, vendor = await buyer.part(), await buyer.vendor(lead_time_days=9)
    await buyer.term(top, vendor, "5", lead_time_days=3, vendor_part_no="W-1")
    box = {"vendor_unit": "box", "conversion": "40", "whole_units_only": True}
    leg = await buyer.part("Leg")
    await buyer.term(leg, vendor, "400", **box)

    async def propose(item: dict, needed: str) -> dict:
        query = f"vendor_id={vendor['id']}&item_id={item['id']}&needed={needed}"
        return await buyer.get(f"{PURCHASES}/proposal?{query}")

    found = await propose(top, "50")
    assert (found["price"], found["quantity"], found["vendor_part_no"]) == ("5", "50", "W-1")
    assert found["expected_on"] == soon(3)
    boxes = await propose(leg, "90")
    assert (boxes["quantity"], boxes["vendor_unit"], boxes["conversion"]) == ("3", "box", "40")
    assert boxes["expected_on"] == soon(9)
    # without a need only a minimum counts; a third is never too little
    assert (await buyer.get(f"{PURCHASES}/proposal?vendor_id={vendor['id']}&item_id={leg['id']}"))[
        "quantity"
    ] is None
    screw = await buyer.part("Screw")
    await buyer.term(screw, vendor, "9", vendor_unit="bag", conversion="3", min_quantity="2")
    assert (await propose(screw, "100"))["quantity"] == "33.3334"
    query = f"vendor_id={vendor['id']}&item_id={screw['id']}"
    assert (await buyer.get(f"{PURCHASES}/proposal?{query}"))["quantity"] == "2"
    nothing = await propose(await buyer.part("Varnish"), "2")
    assert (nothing["price"], nothing["quantity"]) == (None, "2")
    lines = [buyer.buy(top, "50"), buyer.buy(leg, "3", "400", vendor_unit="box", conversion="40")]
    order = await buyer.ordered(*lines, vendor=vendor, tax_rate="0")
    assert (order["code"], order["status"], order["ordered_on"]) == ("PO00001", "ordered", soon(0))
    assert [(x["amount"], x["pieces"]) for x in order["lines"]] == [("250", "50"), ("1200", "120")]
    assert order["totals"]["gross"] == "1450"
    assert await buyer.coming(leg) == ("0", "120", "0", "120")
    [lot] = (await buyer.get(f"/lots?state=expected&item_id={leg['id']}"))["items"]
    assert (lot["status"], lot["remaining"], lot["unit_cost"]) == ("expected", "0", "10")
    assert (lot["expected_quantity"], lot["free"], lot["source"]) == ("120", "120", "purchase")
    assert (await buyer.get(f"/lots?state=expected&location_id={buyer.main}"))["items"] == []


async def test_an_order_begins_with_what_the_vendor_says(buyer):
    order = await buyer.begin_purchase(await buyer.vendor("Wood Inc."))
    assert (order["currency"], order["exchange_rate"], order["tax_rate"]) == ("THB", "1", "7")
    assert (order["fees"], order["lines"], order["manager_name"]) == ("0", [], "Ann")
    abroad = await buyer.begin_purchase(await buyer.vendor("Lion", country="SG", currency="SGD"))
    assert (abroad["exchange_rate"], abroad["tax_rate"]) == (None, "0")
    gone = await buyer.vendor("Gone")
    await buyer.delete(gone, path="/vendors")
    refused = await buyer.send("POST", PURCHASES, {"vendor_id": gone["id"]})
    assert code_of(refused) == (409, "uses_deleted")
    assert code_of(await buyer.send("POST", PURCHASES, {"vendor_id": UNKNOWN_ID})) == WRONG


async def test_ac_pur_16_what_is_missing_for_an_order(buyer):
    top = await buyer.part()
    draft = await buyer.part("Idea", state="draft")
    for lines, terms, answer in (
        ([], {}, "prices_missing"),
        ([buyer.buy(top, price=None)], {}, "prices_missing"),
        ([buyer.buy(top)], {"expected_on": None}, "day_missing"),
        ([buyer.buy(top)], {"exchange_rate": None}, "rate_missing"),
        ([buyer.buy(draft)], {}, "items_are_drafts"),
    ):
        order = await buyer.purchase(*lines, **terms)
        assert code_of(await buyer.do_purchase(order, "order")) == (409, answer)
    for line in (buyer.buy(top, "0"), {**buyer.buy(), "unit_id": None}):
        order = await buyer.purchase()
        assert (await buyer.revise(order, lines=[line])).status_code == 422


async def test_ac_pur_17_expected_goods_are_not_there(buyer):
    top = await buyer.part()
    order = await buyer.purchase(buyer.buy(top))
    assert await buyer.coming(top) == ("0", "0", "0", "0")
    order = await buyer.did(order, "order")
    assert await buyer.coming(top) == ("0", "100", "0", "100")
    assert await buyer.moves() == [] and (await buyer.get("/lots"))["items"] == []
    [lot] = (await buyer.get("/lots?state=expected"))["items"]
    for refused in (
        await buyer.off(lot, "1"),
        await buyer.move(lot, "1", await buyer.place()),
        await buyer.cancel(await buyer.see(lot)),
        await buyer.change(await buyer.see(lot), {"unit_cost": "9"}, path="/lots"),
    ):
        assert refused.status_code == 409
    again = await buyer.did(order, "reopen")
    assert (again["status"], again["ordered_on"]) == ("new", None)
    assert await buyer.coming(top) == ("0", "0", "0", "0")
    await buyer.did(again, "order")


async def test_ac_pur_18_changed_after_ordering(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    wanted = await buyer.book(await buyer.confirmed(buyer.want(top, "80")))
    assert wanted["status"] == "preparing"
    [line] = lines_of(order)
    order = (await buyer.revise(order, lines=[{**line, "quantity": "60"}])).json()
    assert await buyer.coming(top) == ("0", "60", "-20", "-20")
    assert await buyer.goods(wanted) == [("missing", "60", "20")]
    assert (await buyer.shown(wanted))["status"] == "confirmed"
    # more is coming: who waits gets it; and another day is another day for the goods
    line |= {"quantity": "90", "expected_on": soon(30)}
    order = (await buyer.revise(order, lines=[line])).json()
    assert (await buyer.shown(wanted))["status"] == "preparing"
    [lot] = (await buyer.get("/lots?state=expected"))["items"]
    assert (lot["expected_on"], lot["free"]) == (soon(30), "10")
    # another item: other goods; and none for what is not kept in stock
    leg = await buyer.part("Leg")
    line |= {"item_id": leg["id"], "description": "Leg"}
    order = (await buyer.revise(order, lines=[line, buyer.buy()])).json()
    assert await buyer.goods(wanted) == [("missing", "0", "80")]
    assert await buyer.coming(leg) == ("0", "90", "0", "90")
    assert [bool(x["lot_id"]) for x in order["lines"]] == [True, False]


async def test_two_people_edit(buyer):
    order = await buyer.purchase(buyer.buy())
    assert (await buyer.revise(order, notes="x")).status_code == 200
    assert code_of(await buyer.revise(order, notes="y")) == (409, "version_conflict")
    same = await buyer.bought_order(order)
    assert (await buyer.revise(same, lines=lines_of(same))).json() == same


async def test_sums_with_fees(buyer):
    body = {"currency": "EUR", "discount": "10", "tax_rate": "7", "fees": "20"}
    body["lines"] = [{"quantity": "3", "price": "10"}, {"quantity": "1", "price": "70"}]
    found = (await buyer.send("POST", f"{PURCHASES}/calculate", body)).json()
    assert found["amounts"] == ["30", "70"]
    totals = found["totals"]
    assert (totals["net"], totals["tax"], totals["fees"]) == ("90", "6.3", "20")
    assert totals["gross"] == "116.3"


# ---- receiving


async def test_ac_pur_03_ac_pur_04_in_two_parts(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    order = await buyer.receive(order, "60")
    assert order["status"] == "ordered"
    assert [(x["quantity"], x["received_at"] is not None) for x in order["lines"]] == [
        ("60", True),
        ("40", False),
    ]
    assert order["totals"]["gross"] == "500"
    assert await buyer.coming(top) == ("60", "40", "60", "100")
    [row] = (await buyer.get(PURCHASES))["items"]
    assert (row["lines"], row["received_lines"]) == (2, 1)
    [move] = await buyer.moves()
    assert (move["reason"], move["document_code"], move["value"]) == ("purchase", "PO00001", "300")
    order = await buyer.receive(order, "40")
    assert order["status"] == "received"
    assert await buyer.coming(top) == ("100", "0", "100", "100")
    assert code_of(await buyer.do_purchase(order, "receive", buyer.came(order))) == WRONG
    found = await buyer.get(f"/stock-movement?since={soon(0)}&until={soon(0)}")
    assert found["rows"] == [{"reason": "purchase", "value_in": "500", "value_out": "0"}]


async def test_ac_pur_19_more_than_ordered(buyer):
    top = await buyer.part()
    order = await buyer.receive(await buyer.ordered(buyer.buy(top)), "105")
    assert (order["status"], order["totals"]["gross"]) == ("received", "525")
    assert await buyer.coming(top) == ("105", "0", "105", "105")


async def test_the_last_open_line_is_removed(buyer):
    top = await buyer.part()
    order = await buyer.receive(await buyer.ordered(buyer.buy(top)), "60")
    done = await buyer.revise(order, lines=[lines_of(order)[0]])
    assert (done.json()["status"], done.json()["is_overdue"]) == ("received", False)


async def test_a_slip_does_not_stay_in_the_order(buyer):
    top = await buyer.part()
    order = await buyer.receive(await buyer.ordered(buyer.buy(top)), "1000")
    wanted = await buyer.book(await buyer.confirmed(buyer.want(top, "300")))
    assert wanted["status"] == "ready"
    order = await buyer.did(order, f"lines/{order['lines'][0]['id']}/undo-receipt")
    assert (order["lines"][0]["quantity"], order["totals"]["gross"]) == ("100", "500")
    assert await buyer.goods(wanted) == [("missing", "100", "200")]


async def test_what_is_coming_decides_how_it_is_kept(buyer):
    top, cover = await buyer.part(), await buyer.part("Cover", is_stocked=False)
    order = await buyer.ordered(buyer.buy(top), buyer.buy(cover))
    for item, stocked in ((top, False), (cover, True)):
        refused = await buyer.change(item, {"is_stocked": stocked})
        assert code_of(refused) == (409, "in_use")
        assert refused.json()["details"]["users"].startswith("PO00001")
    lines = [{"line_id": x["id"], "quantity": "100"} for x in order["lines"]]
    lines[0]["location_id"] = buyer.main
    await buyer.did(order, "receive", {"lines": lines})
    assert (await buyer.change(cover, {"is_stocked": True})).status_code == 200


async def test_without_any_location(buyer):
    [place] = await buyer.get(PLACES)
    assert (await buyer.delete(place, path=PLACES)).status_code == 204
    order = await buyer.purchase(buyer.buy(await buyer.part()))
    assert code_of(await buyer.do_purchase(order, "order")) == (409, "location_missing")


async def test_a_lot_number_that_somebody_typed_meanwhile(buyer, monkeypatch):
    top = await buyer.part()
    order = await buyer.purchase(buyer.buy(top))
    await buyer.lot(top, "1", code="L00001")

    async def not_yet(*_) -> bool:
        return False

    monkeypatch.setattr(repository, "lot_has_code", not_yet)
    assert code_of(await buyer.do_purchase(order, "order")) == (409, "conflict")
    order = await buyer.did(order, "order")
    await buyer.lot(top, "1", code="L00003")
    refused = await buyer.do_purchase(order, "receive", buyer.came(order, "60"))
    assert code_of(refused) == (409, "conflict")
    assert (await buyer.coming(top))[:2] == ("2", "100")


async def test_ac_pur_20_who_needs_it_first_gets_it(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    later = await buyer.confirmed(buyer.want(top, "70"), deliver_on=soon(20))
    first = await buyer.confirmed(buyer.want(top, "30"), deliver_on=soon(10))
    for one in (later, first):
        assert (await buyer.book(one))["status"] == "preparing"
    await buyer.receive(order, "60")
    assert (await buyer.shown(first))["status"] == "ready"
    shown = await buyer.shown(later)
    assert (shown["status"], shown["lines"][0]["goods"]) == ("preparing", "expected")
    kept = shown["lines"][0]["bookings"]
    assert [(one["quantity"], one["expected_on"]) for one in kept] == [
        ("30", None),
        ("40", soon(7)),
    ]
    [row] = [r for r in (await buyer.get("/customer-orders"))["items"] if r["id"] == later["id"]]
    assert (row["stocked_lines"], row["booked_lines"], row["ready_lines"]) == (1, 1, 0)
    assert await buyer.codes("status=preparing") == [later["code"]]
    await buyer.receive(await buyer.bought_order(order), "40")
    assert (await buyer.shown(later))["status"] == "ready"


async def test_what_is_there_goes_before_what_is_coming(buyer):
    top = await buyer.part()
    await buyer.ordered(buyer.buy(top, "10"), expected_on=soon(2))
    await buyer.ordered(buyer.buy(top, "10"), expected_on=soon(1))
    await buyer.lot(top, "5")
    order = await buyer.book(await buyer.confirmed(buyer.want(top, "18")))
    kept = [(one["quantity"], one["expected_on"]) for one in order["lines"][0]["bookings"]]
    assert kept == [("5", None), ("10", soon(1)), ("3", soon(2))]


async def test_ac_sal_06_whether_goods_come_in_time(buyer):
    top = await buyer.part()
    purchase = await buyer.ordered(buyer.buy(top), expected_on=soon(5))
    for days, state in ((6, "expected"), (5, "possibly_delayed"), (4, "delayed"), (-1, "delayed")):
        order = await buyer.confirmed(buyer.want(top, "1"), deliver_on=soon(days))
        assert (await buyer.book(order))["lines"][0]["goods"] == state
    whenever = await buyer.confirmed(buyer.want(top, "1"))
    assert (await buyer.book(whenever))["lines"][0]["goods"] == "expected"
    # what is late may come today at the earliest
    assert (await buyer.revise(purchase, expected_on=soon(-3))).status_code == 200
    assert [x[0] for x in await buyer.goods(order)] == ["delayed"]


async def test_ac_pur_21_two_receive_at_the_same_moment(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    body = buyer.came(order, "100")
    results = await asyncio.gather(*(buyer.do_purchase(order, "receive", body) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (await buyer.coming(top))[0] == "100"


async def test_ac_pur_02_costs_with_fees_and_a_rate(buyer):
    top, leg = await buyer.part(), await buyer.part("Leg")
    vendor = await buyer.vendor(country="DE", currency="EUR")
    lines = (buyer.buy(top, "100", "5"), buyer.buy(leg, "250", "2"))
    terms = {"fees": "100", "exchange_rate": "1.1"}
    order = await buyer.ordered(*lines, vendor=vendor, **terms)
    lots = (await buyer.get("/lots?state=expected&sort=code"))["items"]
    assert [lot["unit_cost"] for lot in lots] == ["6.05", "2.42"]
    order = await buyer.receive(order, "100", "250")
    there = (await buyer.get("/lots?sort=code"))["items"]
    assert [(lot["unit_cost"], lot["value"]) for lot in there] == [("6.05", "605"), ("2.42", "605")]
    # what is there already has its costs
    refused = await buyer.do_purchase(order, "cancel")
    assert code_of(refused) == WRONG_STATUS


async def test_cheap_goods_keep_their_value(buyer):
    """A-04: 30,000 screws for 100.00"""
    screw = await buyer.part("Screw")
    line = buyer.buy(screw, "1", "100", vendor_unit="bag", conversion="30000")
    await buyer.receive(await buyer.ordered(line, discount="10"), "1")
    assert await buyer.stock() == {"Screw": ("30000", "90")}


async def test_prices_stay_after_something_was_received(buyer):
    top = await buyer.part()
    order = await buyer.receive(await buyer.ordered(buyer.buy(top)), "60")
    assert code_of(await buyer.revise(order, fees="9")) == (409, "partly_received")
    assert (await buyer.revise(order, fees="0", notes="x")).status_code == 200
    order = await buyer.bought_order(order)
    came, rest = lines_of(order)
    for lines in ([{**came, "price": "9"}, rest], [rest]):
        refused = await buyer.revise(order, lines=lines)
        assert code_of(refused) == (409, "line_received")
    changed = await buyer.revise(order, lines=[came, {**rest, "quantity": "30", "price": "6"}])
    assert changed.status_code == 200
    assert (await buyer.coming(top))[:2] == ("60", "30")
    assert code_of(await buyer.do_purchase(changed.json(), "reopen")) == (409, "partly_received")


async def test_what_can_be_received(buyer):
    top, main = await buyer.part(), buyer.main
    order = await buyer.ordered(buyer.buy(top), buyer.buy())
    first = order["lines"][0]["id"]

    def body(line=first, quantity="1", place=main, **more) -> dict:
        return {"lines": [{"line_id": line, "quantity": quantity, "location_id": place}], **more}

    twice = body()["lines"] * 2
    for wrong_body, field in (
        (body(quantity="0"), "quantity"),
        (body(line=UNKNOWN_ID), "lines"),
        (body(place=None), "location_id"),
        (body(place=UNKNOWN_ID), "location_id"),
        (body(received_on=soon(1)), "received_on"),
        ({"lines": twice}, "lines"),
        ({"lines": []}, "lines"),
    ):
        refused = await buyer.do_purchase(order, "receive", wrong_body)
        assert refused.status_code == 422 and refused.json()["fields"] == [field], wrong_body
    done = await buyer.did(order, "receive", body(quantity="100", received_on=soon(-3)))
    assert done["lines"][0]["received_at"].startswith(soon(-4))  # midnight in Bangkok
    transport = {"line_id": order["lines"][1]["id"], "quantity": "100"}
    done = await buyer.did(done, "receive", {"lines": [transport]})
    assert done["status"] == "received" and done["lines"][1]["lot_id"] is None
    new = await buyer.purchase(buyer.buy(top))
    assert code_of(await buyer.do_purchase(new, "receive", buyer.came(new, "1"))) == WRONG_STATUS


# ---- taking back, canceling


async def test_ac_pur_22_a_receipt_is_taken_back(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    wanted = await buyer.book(await buyer.confirmed(buyer.want(top, "20")))
    order = await buyer.receive(order, "60")
    assert (await buyer.shown(wanted))["status"] == "ready"
    came = order["lines"][0]["id"]
    order = await buyer.did(order, f"lines/{came}/undo-receipt")
    assert await buyer.coming(top) == ("0", "100", "0", "80")
    assert (await buyer.shown(wanted))["status"] == "preparing"
    assert [m["quantity"] for m in await buyer.moves()] == ["60", "-60"]
    assert code_of(await buyer.do_purchase(order, f"lines/{came}/undo-receipt")) == WRONG_STATUS
    unknown = await buyer.do_purchase(order, f"lines/{UNKNOWN_ID}/undo-receipt")
    assert unknown.status_code == 404
    assert [x["quantity"] for x in order["lines"]] == ["40", "60"]
    order = await buyer.receive(order, "40", "60")
    assert order["status"] == "received"
    order = await buyer.did(order, f"lines/{came}/undo-receipt")
    assert order["status"] == "ordered"


async def test_ac_pur_09_what_is_used_stays_received(buyer):
    top = await buyer.part()
    order = await buyer.receive(await buyer.ordered(buyer.buy(top)), "100")
    path = f"lines/{order['lines'][0]['id']}/undo-receipt"
    [lot] = (await buyer.get("/lots"))["items"]
    assert code_of(await buyer.cancel(await buyer.see(lot))) == WRONG_STATUS
    gone = (await buyer.off(lot, "1")).json()
    assert code_of(await buyer.do_purchase(order, path)) == (409, "lot_in_use")
    assert (await buyer.coming(top))[0] == "99"
    await buyer.undo(gone)
    general = await buyer.place()
    await buyer.move(lot, "1", general)
    assert code_of(await buyer.do_purchase(order, path)) == (409, "lot_in_use")


async def test_ac_pur_08_booked_goods_are_not_canceled(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    wanted = await buyer.book(await buyer.confirmed(buyer.want(top, "5")))
    for action in ("cancel", "reopen"):
        refused = await buyer.do_purchase(order, action)
        assert code_of(refused) == (409, "in_use")
        assert refused.json()["details"] == {"users": "CO00001"}
    await buyer.release(wanted)
    canceled = await buyer.did(order, "cancel")
    assert canceled["status"] == "canceled"
    assert await buyer.coming(top) == ("0", "0", "0", "0")
    assert code_of(await buyer.revise(canceled, notes="x")) == WRONG_STATUS


async def test_ac_pur_23_the_rest_does_not_come(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    rest = f"lines/{order['lines'][0]['id']}/close"
    assert code_of(await buyer.do_purchase(order, rest)) == WRONG_STATUS
    wanted = await buyer.book(await buyer.confirmed(buyer.want(top, "70")))
    order = await buyer.receive(order, "60")
    order = await buyer.did(order, rest)
    assert (order["status"], len(order["lines"])) == ("received", 1)
    assert await buyer.goods(wanted) == [("missing", "60", "10")]
    assert await buyer.coming(top) == ("60", "0", "-10", "-10")


async def test_only_new_orders_are_deleted(buyer):
    top, vendor = await buyer.part(), await buyer.vendor()
    order = await buyer.purchase(buyer.buy(top), vendor=vendor)
    assert (await buyer.delete(order, path=PURCHASES)).status_code == 204
    gone = await buyer.bought_order(order)
    assert code_of(await buyer.revise(gone, notes="x")) == (409, "record_deleted")
    assert (await buyer.delete(vendor, path="/vendors")).status_code == 204
    assert code_of(await buyer.do_purchase(gone, "restore")) == (409, "uses_deleted")
    vendor = await buyer.get(f"/vendors/{vendor['id']}")
    version = f'"{vendor["version"]}"'
    path = f"/vendors/{vendor['id']}/restore"
    assert (await buyer.send("POST", path, If_Match=version)).status_code == 200
    back = await buyer.did(gone, "restore")
    ordered = await buyer.did(back, "order")
    assert code_of(await buyer.delete(ordered, path=PURCHASES)) == WRONG_STATUS


# ---- the list, what is in use, rights


async def test_ac_pur_24_overdue(buyer):
    vendor, top = await buyer.vendor("Wood Inc."), await buyer.part("Table top")
    late = {"vendor": vendor, "expected_on": soon(-1)}
    waiting = await buyer.ordered(buyer.buy(top), **late)
    received = await buyer.receive(await buyer.ordered(buyer.buy(), **late), "100")
    await buyer.did(await buyer.ordered(buyer.buy(), **late), "cancel")
    rows = {one["code"]: one["is_overdue"] for one in (await buyer.get(PURCHASES))["items"]}
    assert rows == {waiting["code"]: True, received["code"]: False}

    async def codes(query: str) -> list[str]:
        return [one["code"] for one in (await buyer.get(f"{PURCHASES}?{query}"))["items"]]

    assert await codes("status=canceled") == ["PO00003"]
    # the days of the lines count, as far as they are still to come
    own = [buyer.buy(top, expected_on=soon(-2)), buyer.buy(top, expected_on=soon(9))]
    parts = await buyer.ordered(*own, expected_on=None)
    [row] = [r for r in (await buyer.get(PURCHASES))["items"] if r["id"] == parts["id"]]
    assert (row["expected_on"], row["is_overdue"], parts["is_overdue"]) == (soon(-2), True, True)
    parts = await buyer.receive(parts, "100")
    [row] = [r for r in (await buyer.get(PURCHASES))["items"] if r["id"] == parts["id"]]
    assert (row["expected_on"], row["is_overdue"], parts["is_overdue"]) == (soon(9), False, False)
    [ann] = await buyer.get(f"{PURCHASES}/managers")
    assert (ann["name"], ann["active"]) == ("Ann", True)
    assert await codes("q=table top") == ["PO00004", "PO00001"]
    assert await codes(f"vendor_id={vendor['id']}&sort=expected_on&q=wood") == [
        "PO00001",
        "PO00002",
    ]
    assert await codes(f"manager_id={UNKNOWN_ID}") == []


async def test_ac_pur_25_what_an_order_uses_stays(buyer):
    vendor, top = await buyer.vendor("Wood Inc."), await buyer.part()
    order = await buyer.ordered(buyer.buy(top), vendor=vendor)
    for refused in (await buyer.delete(vendor, path="/vendors"), await buyer.delete(top)):
        assert code_of(refused) == (409, "in_use")
        assert refused.json()["details"] == {"users": "PO00001 Wood Inc."}
    refused = await buyer.change(top, {"unit_id": buyer.units["kg"]})
    assert code_of(refused) == (409, "unit_in_use")
    await buyer.did(order, "cancel")
    assert (await buyer.delete(vendor, path="/vendors")).status_code == 204
    assert (await buyer.delete(top)).status_code == 204


async def test_ac_pur_26_the_warehouse_receives(buyer):
    top = await buyer.part()
    order = await buyer.ordered(buyer.buy(top))
    worker = await buyer.member("warehouse")
    seen = await buyer.get(f"{PURCHASES}/{order['id']}", worker)
    [row] = (await buyer.get(PURCHASES, worker))["items"]
    assert not {"totals", "fees", "exchange_rate", "gross"} & (seen.keys() | row.keys())
    assert not {"price", "amount"} & seen["lines"][0].keys()
    assert code_of(await buyer.revise(order, worker, notes="x")) == FORBIDDEN
    done = await buyer.do_purchase(order, "receive", buyer.came(order, "60"), worker)
    assert done.status_code == 200 and "price" not in done.json()["lines"][0]
    path = f"lines/{done.json()['lines'][0]['id']}/undo-receipt"
    assert (await buyer.do_purchase(done.json(), path, None, worker)).status_code == 200
    viewer = await buyer.member("viewer")
    order = await buyer.bought_order(order)
    body = buyer.came(order, "1")
    for answer in (
        await buyer.do_purchase(order, "receive", body, viewer),
        await buyer.do_purchase(order, "cancel", None, viewer),
        await buyer.send("POST", PURCHASES, {"vendor_id": order["vendor_id"]}, viewer),
    ):
        assert code_of(answer) == FORBIDDEN
    log = await buyer.log("kind=purchase_order")
    assert log and all(e["changes"].get("prices") is None for e in log if e["changes"])


async def test_ac_pur_27_another_company(buyer):
    order = await buyer.ordered(buyer.buy(await buyer.part()))
    b, bob = await buyer.api.company("B", BOB)
    path = f"{PURCHASES}/{order['id']}"
    for method, address, body in (
        ("GET", path, None),
        ("PATCH", path, {"notes": "x"}),
        ("POST", f"{path}/order", None),
        ("POST", f"{path}/receive", buyer.came(order, "1")),
    ):
        answer = await bob.inside(b, method, address, body, If_Match='"1"')
        assert answer.status_code == 404
    body = {"vendor_id": order["vendor_id"]}
    assert (await bob.inside(b, "POST", PURCHASES, body)).json()["fields"] == ["vendor_id"]
    assert (await bob.inside(b, "GET", PURCHASES)).json()["total"] == 0


# ---- all at once


async def test_everything_at_the_same_time(buyer):
    """A-01, as far as orders, purchases, receipts and counts touch the same goods."""
    items = [await buyer.part(name) for name in ("Top", "Leg")]
    purchases = [
        await buyer.ordered(*(buyer.buy(item, "20") for item in pair))
        for pair in (items, items[::-1], items)
    ]
    orders = [
        await buyer.confirmed(*(buyer.want(item, "15") for item in pair), deliver_on=soon(n))
        for n, pair in enumerate((items, items[::-1], items))
    ]
    work = [buyer.send("POST", f"/customer-orders/{one['id']}/book", {}) for one in orders]
    work += [
        buyer.do_purchase(one, "receive", buyer.came(one, "12", "20")) for one in purchases[:2]
    ]
    work += [buyer.revise(purchases[2], lines=[{**lines_of(purchases[2])[0], "quantity": "3"}])]
    work += [buyer.act(orders[0], "cancel")]
    work += [
        buyer.send(
            "POST", "/lots", {"item_id": i["id"], "location_id": buyer.main, "quantity": "4"}
        )
        for i in items
    ]
    results = await asyncio.gather(*work)
    assert [r.status_code for r in results[3:6]] == [200, 200, 200]
    assert {r.status_code for r in results} <= {200, 201, 409}
