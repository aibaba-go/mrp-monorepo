"""Feedback of customers and the end of an order (FR-FBK). The fixture checks in the end that stock,
orders and shipments agree."""

import asyncio

import pytest

from app.core.clock import local_today
from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_inventory import PLACES, is_consistent
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_manufacturing import MADE, Maker
from tests.integration.test_orders import ORDERS, same_lines
from tests.integration.test_purchase_orders import soon
from tests.integration.test_quotations import QUOTATIONS
from tests.integration.test_shipping import SHIPMENTS, WRONG_STATUS, Sender

FEEDBACK = "/feedback"


class After(Sender, Maker):
    async def on(self, path: str, record: dict, action: str, body=None, person=None):
        version = f'"{record["version"]}"'
        path = f"{path}/{record['id']}/{action}"
        return await self.send("POST", path, body, person, If_Match=version)

    async def was(self, path: str, record: dict, action: str, body=None) -> dict:
        response = await self.on(path, record, action, body)
        assert response.status_code == 200, response.text
        return response.json()

    async def left(self, order: dict, *quantities: str | None, on: str | None = None) -> dict:
        """A shipment that is on its way."""
        shipment = await self.packed(order, *quantities)
        return await self.was(SHIPMENTS, shipment, "ship", {"shipped_on": on})

    async def signed(self, shipment: dict) -> dict:
        body = {"delivered_on": soon(0)}
        return await self.was(SHIPMENTS, shipment, "delivery", body)

    async def say(self, order: dict, person=None, **body):
        body = {"order_id": order["id"], "kind": "quality", "text": "Scratches", **body}
        return await self.send("POST", FEEDBACK, body, person)

    async def said(self, order: dict, shipment: dict | None = None, **body) -> dict:
        if shipment:
            body = {"shipment_line_id": shipment["lines"][0]["id"], "quantity": "2", **body}
        response = await self.say(order, **body)
        assert response.status_code == 201, response.text
        return response.json()

    async def solved(self, feedback: dict, solution: str = "nothing") -> dict:
        body = {"solution": solution, "result": "Told the customer"}
        return await self.was(FEEDBACK, feedback, "finish", body)

    async def alter(self, feedback: dict, person=None, **body):
        return await self.change(feedback, body, person, path=FEEDBACK)

    async def source(self, feedback: dict, person=None) -> dict:
        return await self.get(f"{FEEDBACK}/{feedback['id']}/source", person)

    async def compared(self, order: dict, person=None) -> dict:
        return await self.get(f"{ORDERS}/{order['id']}/comparison", person)

    async def sent_order(self, quantity="30") -> tuple[dict, dict]:
        table = await self.add("Table")
        await self.lot(table, quantity, "29.5")
        order = await self.sold(self.want(table, quantity), shipping_address="Gate 2")
        return order, await self.left(order)


@pytest.fixture
async def after(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = After(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)


async def test_ac_fbk_01_two_tables_have_scratches(after):
    order, shipment = await after.sent_order()
    [line] = shipment["lines"]
    one = await after.said(order, shipment)
    assert (one["code"], one["status"], one["order_code"]) == ("FB00001", "open", "CO00001")
    assert (one["shipment_code"], one["lot_code"], one["quantity"]) == ("SH00001", "L00001", "2")
    assert one["reported_on"] == local_today().isoformat()
    refused = await after.say(order, shipment_line_id=line["id"], quantity="31")
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["quantity"]
    for body in (
        {"quantity": "2"},
        {"shipment_line_id": UNKNOWN_ID},
        {"shipment_id": UNKNOWN_ID},
        {"shipment_id": UNKNOWN_ID, "shipment_line_id": line["id"]},
        {"manager_id": UNKNOWN_ID},
        {"kind": "weather"},
        {"text": " "},
    ):
        assert code_of(await after.say(order, **body)) == WRONG, body
    later = await after.say(order, reported_on=soon(1))
    assert code_of(later) == (422, "in_future")
    [entry] = await after.log("kind=feedback")
    assert entry["changes"]["goods"] == [None, "Table (L00001): 2 pcs"]


async def test_only_of_what_has_left_and_of_this_order(after):
    order, shipment = await after.sent_order()
    chair = await after.add("Chair")
    await after.lot(chair, "5")
    other = await after.sold(after.want(chair, "5"))
    assert code_of(await after.say(other)) == (409, "not_shipped")
    waiting = await after.packed(other, "3")
    await after.left(other, "2")
    assert code_of(await after.say(other, shipment_id=waiting["id"])) == WRONG
    line = shipment["lines"][0]["id"]
    assert code_of(await after.say(other, shipment_line_id=line)) == WRONG
    one = await after.said(other)
    assert (one["shipment_id"], one["lot_id"], one["quantity"]) == (None, None, None)
    changed = await after.alter(one, shipment_line_id=line)
    assert code_of(changed) == WRONG


async def test_ac_fbk_02_where_it_came_from_and_who_else_has_it(after):
    table, top, leg, varnish, bom = await after.table()
    for part, quantity in ((top, "10"), (leg, "40"), (varnish, "5")):
        await after.lot(part, quantity)
    made = await after.made(table, "10")
    made = await after.was(MADE, made, "book", {})
    made = await after.was(MADE, made, "start") if made["status"] == "new" else made
    body = {"quantity": "10", "location_id": after.main}
    made = await after.was(MADE, made, "finish", body)
    # a part of the lot is moved elsewhere, and is still of the same production
    place = await after.place("Hall 2")
    [lot] = (await after.get(f"/lots?item_id={table['id']}"))["items"]
    assert (await after.move(lot, "4", place)).status_code in (200, 201)
    first = await after.sold(after.want(table, "6"))
    second = await after.sold(after.want(table, "4"))
    shipment = await after.left(first)
    await after.left(second)
    one = await after.said(first, shipment)
    found = await after.source(one)
    assert found["bought"] is None
    assert found["made"] == {
        "order_id": made["id"],
        "code": "MO00001",
        "bom_id": bom["id"],
        "bom_code": bom["code"],
        "bom_revision": bom["revision"],
    }
    assert [other["code"] for other in found["others"]] == ["CO00002"]
    nothing = {"made": None, "bought": None, "others": []}
    assert await after.source(await after.said(first)) == nothing


async def test_goods_that_were_bought(after):
    lamp = await after.part("Lamp")
    purchase = await after.ordered(after.buy(lamp, "9"))
    purchase = await after.receive(purchase, "4")
    order = await after.sold(after.want(lamp, "4"))
    one = await after.said(order, await after.left(order))
    found = (await after.source(one))["bought"]
    assert (found["code"], found["order_id"]) == ("PO00001", purchase["id"])
    assert found["vendor_name"] == purchase["vendor_name"]
    seen = await after.source(one, await after.member("sales"))  # knows no vendors
    assert (seen["bought"]["code"], seen["bought"]["vendor_name"]) == ("PO00001", None)


async def test_ac_fbk_03_a_replacement(after):
    order, shipment = await after.sent_order()
    one = await after.said(order, shipment)
    path = f"{FEEDBACK}/{one['id']}/replacement"
    engineer = await after.member("engineering")
    assert code_of(await after.send("POST", path, person=engineer)) == FORBIDDEN
    made = (await after.send("POST", path)).json()
    assert (made["replacement_code"], made["status"]) == ("CO00002", "in_progress")
    draft = await after.get(f"{ORDERS}/{made['replacement_id']}")
    [line] = draft["lines"]
    assert (draft["status"], draft["customer_id"]) == ("draft", order["customer_id"])
    assert draft["shipping_address"] == "Gate 2"
    assert (line["description"], line["quantity"], line["price"]) == ("Table", "2", "0")
    assert line["item_id"] == order["lines"][0]["item_id"]
    again = await after.send("POST", path)
    assert code_of(again) == (409, "already_replaced")
    assert again.json()["details"] == {"name": "CO00002"}
    found = await after.get(f"{FEEDBACK}?replacement_id={draft['id']}")
    assert [each["code"] for each in found["items"]] == ["FB00001"]
    assert (await after.get(ORDERS))["total"] == 2
    assert (await after.acted(draft, "confirm"))["status"] == "confirmed"
    vague = await after.said(order)
    refused = await after.send("POST", f"{FEEDBACK}/{vague['id']}/replacement")
    assert code_of(refused) == WRONG


async def test_two_people_replace_at_once(after):
    order, shipment = await after.sent_order()
    one = await after.said(order, shipment)
    path = f"{FEEDBACK}/{one['id']}/replacement"
    results = await asyncio.gather(*(after.send("POST", path) for _ in range(3)))
    assert sorted(result.status_code for result in results) == [201, 409, 409]
    assert (await after.get(ORDERS))["total"] == 2


async def test_ac_fbk_04_the_result_has_to_be_told(after):
    order, shipment = await after.sent_order()
    one = await after.was(FEEDBACK, await after.said(order, shipment), "start")
    assert one["status"] == "in_progress"
    for body in ({"solution": "bom_change"}, {"solution": "bom_change", "result": " "}):
        assert code_of(await after.on(FEEDBACK, one, "finish", body)) == WRONG
    assert (await after.get(f"{FEEDBACK}/{one['id']}"))["status"] == "in_progress"
    done = await after.solved(one, "bom_change")
    assert (done["status"], done["solution"], done["result"]) == (
        "done",
        "bom_change",
        "Told the customer",
    )
    assert done["done_at"]
    assert code_of(await after.alter(done, text="x")) == WRONG_STATUS
    assert code_of(await after.on(FEEDBACK, done, "start")) == WRONG_STATUS
    again = await after.was(FEEDBACK, done, "reopen")
    assert (again["status"], again["done_at"]) == ("in_progress", None)
    assert code_of(await after.on(FEEDBACK, one, "start")) == (409, "version_conflict")


async def test_what_was_done_about_it(after):
    table, *_, bom = await after.table()
    order, shipment = await after.sent_order()
    other = await after.order(after.want(table), customer={"id": order["customer_id"]})
    stranger = await after.order(after.want(table))
    made = await after.made(table)
    one = await after.said(order, shipment)
    changed = await after.alter(
        one,
        replacement_id=other["id"],
        manufacturing_order_id=made["id"],
        bom_id=bom["id"],
    )
    seen = changed.json()
    assert seen["replacement_code"] == other["code"]
    assert (seen["manufacturing_order_code"], seen["bom_code"]) == (made["code"], bom["code"])
    for body in (
        {"replacement_id": stranger["id"]},
        {"replacement_id": order["id"]},
        {"replacement_id": UNKNOWN_ID},
        {"manufacturing_order_id": UNKNOWN_ID},
        {"bom_id": UNKNOWN_ID},
    ):
        refused = await after.alter(seen, **body)
        assert code_of(refused) == WRONG and refused.json()["fields"] == list(body), body


async def test_ac_fbk_05_ac_sal_42_when_an_order_can_be_closed(after):
    table = await after.add("Table")
    await after.lot(table, "10")
    order = await after.sold(after.want(table, "10"))
    first = await after.left(order, "4")
    seen = await after.shown(order)
    assert code_of(await after.on(ORDERS, seen, "close")) == (409, "not_all_shipped")
    second = await after.left(order)
    first = await after.signed(first)
    one = await after.said(order, first)
    refused = await after.on(ORDERS, await after.shown(order), "close")
    assert code_of(refused) == (409, "cannot_close")
    assert refused.json()["details"] == {"names": "SH00002, FB00001"}
    second = await after.signed(second)
    one = await after.solved(one)
    old = {**order, "version": order["version"] - 1}
    assert code_of(await after.on(ORDERS, old, "close")) == (409, "version_conflict")
    ended = await after.was(ORDERS, await after.shown(order), "close")
    assert ended["closed_at"]
    seen = await after.shown(order)
    assert (seen["status"], seen["version"]) == ("closed", ended["version"])
    for status, count in (("closed", 1), ("shipped", 0), ("confirmed", 0)):
        assert (await after.get(f"{ORDERS}?status={status}"))["total"] == count
    # nothing takes away what the end was based on
    not_received = await after.on(SHIPMENTS, second, "delivery", {"delivered_on": None})
    assert code_of(not_received) == (409, "order_closed")
    assert code_of(await after.edit(seen, notes="x")) == WRONG_STATUS
    assert (await after.begin(copy_of_id=order["id"]))["status"] == "draft"
    # more feedback opens it again, and so does feedback that is not done after all
    another = await after.said(order)
    assert (await after.shown(order))["status"] == "shipped"
    await after.solved(another)
    await after.was(ORDERS, await after.shown(order), "close")
    await after.was(FEEDBACK, one, "reopen")
    assert (await after.shown(order))["status"] == "shipped"
    await after.solved(await after.get(f"{FEEDBACK}/{one['id']}"))
    await after.was(ORDERS, await after.shown(order), "close")
    opened = await after.was(ORDERS, await after.shown(order), "open-again")
    assert opened["closed_at"] is None
    log = await after.log("kind=customer_order")
    assert ["shipped", "closed"] in [entry["changes"].get("status") for entry in log]


async def test_it_names_at_most_ten(after):
    order, shipment = await after.sent_order()
    for _ in range(11):
        await after.said(order)
    refused = await after.on(ORDERS, await after.shown(order), "close")
    names = refused.json()["details"]["names"].split(", ")
    assert (names[0], len(names), names[-1]) == (shipment["code"], 11, "…")


async def test_feedback_while_somebody_closes(after):
    order, shipment = await after.sent_order()
    await after.signed(shipment)
    seen = await after.shown(order)
    ended, said = await asyncio.gather(after.on(ORDERS, seen, "close"), after.say(order))
    assert said.status_code == 201 and ended.status_code in (200, 409)
    assert (await after.shown(order))["status"] == "shipped"


async def test_a_shipment_with_feedback_stays(after):
    order, shipment = await after.sent_order()
    one = await after.said(order, shipment)
    refused = await after.on(SHIPMENTS, shipment, "undo")
    assert code_of(refused) == (409, "in_use") and "FB00001" in refused.text
    assert (await after.delete(one, path=FEEDBACK)).status_code == 204
    assert (await after.was(SHIPMENTS, shipment, "undo"))["status"] == "new"
    [entry] = [one for one in await after.log("kind=feedback") if one["action"] == "delete"]
    assert entry["changes"]["text"] == ["Scratches", None]


async def quoted_order(after: After, cost: str) -> dict:
    """10 tables for 50 each, which were thought to cost 29.50 each."""
    table, *_ = await after.table()
    customer = await after.customer("Furniture World")
    offer = after.offer("Table", item_id=table["id"], prices=[{"quantity": "10", "price": "50"}])
    made = await after.quotation(customer_id=customer["id"], title="Tables")
    made = (await after.change(made, {"lines": [offer]}, path=QUOTATIONS)).json()
    made = await after.was(QUOTATIONS, made, "send")
    made = await after.was(QUOTATIONS, made, "accept", {"chosen": []})
    order = await after.begin(quotation_id=made["id"])
    order = (await after.edit(order, deliver_on=soon(-2))).json()
    order = await after.acted(order, "confirm")
    await after.lot(table, "10", cost)
    return await after.book(order)


async def test_ac_fbk_06_it_has_cost_more(after):
    order = await quoted_order(after, "32.5")
    path = f"{ORDERS}/{order['id']}/comparison"
    assert code_of(await after.send("GET", path)) == (409, "not_all_shipped")
    shipment = await after.left(order)
    found = await after.compared(order)
    assert (found["due_on"], found["ready_on"], found["days_late"]) == (soon(-2), soon(0), 2)
    assert found["shipped_on"] == soon(0)
    assert found["delivered_on"] is None and found["has_quotation"] is True
    assert found["costs"] == {
        "quoted": "295",
        "actual": "325",
        "more": "30",
        "is_complete": True,
        "quoted_margin": "41",
        "actual_margin": "35",
    }
    await after.signed(shipment)
    assert (await after.compared(order))["delivered_on"] == soon(0)


async def test_it_has_cost_less_and_more_than_was_paid(after):
    order = await quoted_order(after, "55.5")
    await after.left(order)
    costs = (await after.compared(order))["costs"]
    assert (costs["more"], costs["actual_margin"]) == ("260", "-11")


async def test_only_lines_that_can_be_compared(after):
    order = await quoted_order(after, "32.5")
    chair = await after.add("Chair")
    await after.lot(chair, "1", "100")
    [line] = same_lines(order)
    more = [line, after.want(chair, "1", "120"), after.want(None, "1", "80")]
    changed = await after.edit(order, lines=more)
    assert changed.status_code == 200, changed.text
    await after.left(await after.book(changed.json()))
    assert (await after.compared(order))["costs"] == {
        "quoted": "295",
        "actual": "325",
        "more": "30",
        "is_complete": False,
        "quoted_margin": None,
        "actual_margin": None,
    }


async def test_no_margin_in_another_currency(after):
    order = await quoted_order(after, "32.5")
    changed = await after.edit(order, currency="USD")
    assert changed.status_code == 200, changed.text
    await after.left(order)
    costs = (await after.compared(order))["costs"]
    assert (costs["more"], costs["actual_margin"]) == ("30", None)


async def test_the_last_shipment_and_the_latest_line(after):
    table, chair = await after.add("Table"), await after.add("Chair")
    for item in (table, chair):
        await after.lot(item, "5", received_on=soon(-9))
    order = await after.sold(
        after.want(table, "5", deliver_on=soon(-5)), after.want(chair, "5", deliver_on=soon(9))
    )
    [first] = [one for one in await after.shippable(order) if one["description"] == "Table"]
    line = {name: first[name] for name in ("order_line_id", "lot_id", "quantity")}
    body = {"order_id": order["id"], "lines": [line]}
    packed = (await after.send("POST", SHIPMENTS, body)).json()
    await after.was(SHIPMENTS, packed, "ship", {"shipped_on": soon(-3)})
    await after.left(order)
    found = await after.compared(order)
    assert (found["due_on"], found["ready_on"], found["days_late"]) == (soon(-5), soon(-3), 2)
    assert found["shipped_on"] == soon(0)


async def test_what_the_previous_version_may_do_with_a_closed_order(after):
    order, shipment = await after.sent_order()
    shipment = await after.signed(shipment)
    await after.was(ORDERS, await after.shown(order), "close")
    # it knows nothing of closing, and takes the shipment back
    await after.api.sql("UPDATE mrp.shipment SET delivered_on = NULL")
    back = await after.get(f"{SHIPMENTS}/{shipment['id']}")
    back = await after.was(SHIPMENTS, back, "undo")
    assert (await after.shown(order))["status"] == "ready"
    await after.was(SHIPMENTS, back, "ship", {})
    assert (await after.shown(order))["status"] == "shipped"


async def test_ac_fbk_07_without_the_right_for_costs(after):
    order = await quoted_order(after, "32.5")
    await after.left(order)
    sales = await after.compared(order, await after.member("sales"))
    assert (sales["days_late"], sales["has_quotation"], sales["costs"]) == (2, True, None)
    engineer = await after.compared(order, await after.member("engineering"))
    assert engineer["costs"]["actual"] == "325"
    assert (engineer["costs"]["quoted_margin"], engineer["costs"]["actual_margin"]) == (None, None)


async def test_days_and_costs_that_nobody_knows(after):
    table, chair = await after.add("Table"), await after.add("Chair")
    for item in (table, chair):
        await after.lot(item, "5")
    order = await after.sold(
        after.want(table, "5", deliver_on=soon(3)), after.want(chair, "5", deliver_on=soon(-1))
    )
    await after.left(order)
    found = await after.compared(order)
    assert (found["due_on"], found["days_late"]) == (soon(-1), 1)  # the chair was late
    assert (found["has_quotation"], found["costs"]) == (False, None)
    service = await after.sold(after.want(None, "1"))
    await after.left(service)
    found = await after.compared(service)
    assert (found["due_on"], found["days_late"], found["shipped_on"]) == (None, None, soon(0))


async def test_the_list(after):
    order, shipment = await after.sent_order()
    one = await after.said(order, shipment)
    [me] = await after.get("/members")
    two = await after.said(order, kind="delivery", text="Too late", manager_id=me["id"])
    await after.solved(two)
    for query, codes in (
        ("", ["FB00002", "FB00001"]),
        ("status=open", ["FB00001"]),
        ("kind=delivery", ["FB00002"]),
        (f"manager_id={me['id']}", ["FB00002"]),
        (f"order_id={order['id']}&sort=code", ["FB00001", "FB00002"]),
        ("q=too+late", ["FB00002"]),
        ("q=CO00001", ["FB00002", "FB00001"]),
    ):
        found = (await after.get(f"{FEEDBACK}?{query}"))["items"]
        assert [each["code"] for each in found] == codes, query
    assert found[0]["manager_name"] is not None
    taken = await after.alter(one, code="FB00002")
    assert code_of(taken) == (409, "number_taken")


async def test_who_does_what(after):
    order, shipment = await after.sent_order()
    warehouse, engineer = await after.member("warehouse"), await after.member("engineering")
    viewer = await after.member("viewer")
    one = (await after.say(order, warehouse)).json()
    assert code_of(await after.say(order, engineer)) == FORBIDDEN
    assert (await after.alter(one, engineer, text="Paint too thin")).status_code == 200
    assert code_of(await after.alter(one, viewer, text="x")) == FORBIDDEN
    assert code_of(await after.delete(one, warehouse, path=FEEDBACK)) == FORBIDDEN
    seen = await after.shown(order)
    assert code_of(await after.on(ORDERS, seen, "close", person=viewer)) == FORBIDDEN
    other, bob = await after.api.company("B", BOB)
    assert (await bob.inside(other, "GET", FEEDBACK)).json()["total"] == 0
    path = f"{FEEDBACK}/{one['id']}"
    for hidden in (path, f"{path}/source", f"{ORDERS}/{order['id']}/comparison"):
        assert (await bob.inside(other, "GET", hidden)).status_code == 404, hidden
    body = {"order_id": order["id"], "kind": "other", "text": "x"}
    headers = {"Idempotency-Key": UNKNOWN_ID}
    refused = await bob.inside(other, "POST", FEEDBACK, body, **headers)
    assert refused.status_code in (400, 404)
