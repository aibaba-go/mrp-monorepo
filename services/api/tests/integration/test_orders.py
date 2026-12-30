"""Customer orders (FR-SAL)."""

import asyncio

import pytest

from app.core import clock
from app.modules.crm import orders
from tests.integration.conftest import code_of
from tests.integration.test_crm import CUSTOMERS
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_quotations import NOW, Offers, day, prices

ORDERS = "/customer-orders"
SHIP_TO = {"kind": "shipping", "line1": "1 Road", "province": "Bangkok", "postcode": "10110"}


class Seller(Offers):
    def want(self, item: dict | None = None, quantity="5", price: str | None = "70", **more):
        body = {"quantity": quantity, "price": price, "description": "Mould"}
        if item is None:
            return {**body, "unit_id": self.units["pcs"], **more}
        return {**body, "description": item["name"], "item_id": item["id"], **more}

    async def begin(self, person=None, **body) -> dict:
        response = await self.send("POST", ORDERS, body, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def edit(self, order: dict, person=None, **body):
        return await self.change(order, body, person, path=ORDERS)

    async def order(self, *lines: dict, customer: dict | None = None, **terms) -> dict:
        customer = customer or await self.customer(country="SG")  # no tax
        begun = await self.begin(customer_id=customer["id"])
        changed = await self.edit(begun, lines=list(lines), **terms)
        assert changed.status_code == 200, changed.text
        return changed.json()

    async def act(self, order: dict, action: str, person=None):
        version = f'"{order["version"]}"'
        path = f"{ORDERS}/{order['id']}/{action}"
        return await self.send("POST", path, None, person, If_Match=version)

    async def acted(self, order: dict, action: str) -> dict:
        response = await self.act(order, action)
        assert response.status_code == 200, response.text
        return response.json()

    async def accepted(self, *lines: dict, chosen: int = 0, **terms) -> dict:
        sent = await self.done(await self.draft(*lines, **terms), "send")
        several = [line["prices"][chosen]["id"] for line in sent["lines"] if line["prices"][1:]]
        return await self.done(sent, "accept", {"chosen": several})

    async def new_bom_version(self, bom: dict, quantity: str) -> dict:
        lines = [{"item_id": bom["lines"][0]["item_id"], "quantity": quantity}]
        return (await self.change(bom, {"lines": lines}, path="/boms")).json()

    async def codes(self, query: str = "") -> list[str]:
        return [one["code"] for one in (await self.get(f"{ORDERS}?{query}"))["items"]]


@pytest.fixture
async def seller(api, monkeypatch) -> Seller:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    monkeypatch.setattr(clock, "utcnow", lambda: NOW)
    return Seller(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


def same_lines(order: dict) -> list[dict]:
    names = ("id", "description", "item_id", "unit_id", "quantity", "price", "discount")
    return [{name: line[name] for name in names} for line in order["lines"]]


# ---- drafts


async def test_ac_sal_01_an_order(seller):
    table = await seller.add("Wooden table")
    order = await seller.order(seller.want(table))
    assert (order["code"], order["status"]) == ("CO00001", "draft")
    assert order["totals"]["gross"] == "350" and order["manager_name"] == "Ann"
    [line] = order["lines"]
    assert (line["amount"], line["unit_name"], line["bom_revision"]) == ("350", "pcs", None)
    [changed, created] = await seller.log("kind=customer_order")
    assert created["record_name"] == "CO00001 Furniture World"
    assert changed["changes"]["lines"] == [None, "Wooden table (A00001): 5 pcs"]
    assert changed["changes"]["prices"] is None  # not everybody may see them


async def test_ac_sal_15_what_an_order_begins_with(seller):
    billing = {**SHIP_TO, "kind": "billing", "line1": "Office"}
    terms = {"discount": "5", "payment_days": 30, "payment_from": "end_of_month"}
    world = await seller.customer(addresses=[billing, SHIP_TO], **terms)
    order = await seller.begin(customer_id=world["id"])
    assert (order["tax_rate"], order["discount"], order["payment_days"]) == ("7", "5", 30)
    assert order["shipping_address"] == "1 Road\nBangkok 10110"
    moved = [{**SHIP_TO, "line1": "2 Road"}]
    changed = await seller.change(world, {"addresses": moved}, path=CUSTOMERS)
    assert changed.status_code == 200
    assert (await seller.get(f"{ORDERS}/{order['id']}"))["shipping_address"].startswith("1 Road")
    only = await seller.customer("Other", addresses=[billing])
    assert (await seller.begin(customer_id=only["id"]))["shipping_address"].startswith("Office")


async def test_ac_sal_16_what_cannot_be_sold(seller):
    kit = await seller.add("Kit", is_sellable=False)
    gone = await seller.add("Gone")
    await seller.delete(gone)
    order = await seller.order()
    refused = await seller.edit(order, lines=[seller.want(kit)])
    assert code_of(refused) == (422, "item_not_sellable") and refused.json()["fields"] == ["lines"]
    assert code_of(await seller.edit(order, lines=[seller.want(gone)])) == (409, "uses_deleted")
    # what is in an order already may stay
    table = await seller.add("Table")
    order = await seller.order(seller.want(table))
    assert (await seller.change(table, {"is_sellable": False})).status_code == 200
    lines = [{**same_lines(order)[0], "quantity": "6"}]
    assert (await seller.edit(order, lines=lines)).status_code == 200


async def test_lines_are_checked(seller):
    order = await seller.order(seller.want())
    for lines, answer in (
        ([seller.want(quantity="0")], WRONG),
        ([seller.want(price="1.23456")], WRONG),
        ([{**seller.want(), "unit_id": None}], (422, "unknown_unit")),
        ([{**same_lines(order)[0]}] * 2, WRONG),
    ):
        assert code_of(await seller.edit(order, lines=lines)) == answer
    other = await seller.order(seller.want())
    copied = (await seller.edit(order, lines=same_lines(other))).json()
    assert copied["version"] == order["version"]  # the same content is no change


async def test_ac_sal_17_two_people_edit(seller):
    order = await seller.order(seller.want())
    line = same_lines(order)[0]
    first = await seller.edit(order, lines=[{**line, "quantity": "6"}])
    assert first.json()["lines"][0]["id"] == line["id"]
    refused = await seller.edit(order, lines=[{**line, "quantity": "7"}])
    assert code_of(refused) == (409, "version_conflict")
    assert (await seller.edit(order, notes="x")).status_code == 409


async def test_ac_sal_18_sums(seller):
    line = {"quantity": "1", "price": "95"}
    body = {"currency": "THB", "discount": "0", "tax_rate": "6.75", "lines": [line, line]}
    found = (await seller.send("POST", f"{ORDERS}/calculate", body)).json()
    assert found["amounts"] == ["95", "95"]
    assert (found["totals"]["tax"], found["totals"]["gross"]) == ("12.82", "202.82")
    body["lines"] = [line, {"quantity": "1"}]
    found = (await seller.send("POST", f"{ORDERS}/calculate", body)).json()
    assert found == {"amounts": ["95", None], "totals": None}


async def test_one_beginning_and_a_typed_number(seller):
    world = await seller.customer()
    for body in ({}, {"customer_id": world["id"], "copy_of_id": world["id"]}):
        assert code_of(await seller.send("POST", ORDERS, body)) == WRONG
    first, second = [await seller.begin(customer_id=world["id"]) for _ in range(2)]
    assert (await seller.edit(first, code="PO-7")).json()["code"] == "PO-7"
    assert code_of(await seller.edit(second, code="PO-7")) == (409, "number_taken")


async def test_the_same_submission_twice(seller):
    body = {"customer_id": (await seller.customer())["id"]}
    key = "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a21"
    answers = [await seller.send("POST", ORDERS, body, Idempotency_Key=key) for _ in range(2)]
    assert answers[0].json() == answers[1].json()
    assert len(await seller.codes()) == 1


# ---- from a quotation


async def test_ac_sal_19_from_a_quotation(seller):
    world = await seller.customer(country="SG")
    table = await seller.add("Table")
    quotation = await seller.accepted(
        seller.offer("Table", item_id=table["id"], prices=prices(q100="10", q200="9")),
        seller.offer("Mould", prices=prices(q1="500")),
        customer=world,
        chosen=1,
        delivery="30 days",
        contact_name="Mali",
        discount="10",
    )
    order = await seller.begin(quotation_id=quotation["id"])
    assert [(x["description"], x["quantity"], x["price"]) for x in order["lines"]] == [
        ("Table", "200", "9"),
        ("Mould", "1", "500"),
    ]
    assert [x["item_id"] for x in order["lines"]] == [table["id"], None]
    assert (order["quotation_code"], order["quotation_number"]) == ("QT00001", 1)
    assert (order["delivery_terms"], order["contact_name"]) == ("30 days", "Mali")
    assert order["totals"] == quotation["totals"]
    # what was accepted counts, also for an item that is not for sale any more
    assert (await seller.change(table, {"is_sellable": False})).status_code == 200
    # customers order in parts
    assert (await seller.begin(quotation_id=quotation["id"]))["code"] == "CO00002"
    assert await seller.codes(f"quotation_id={quotation['id']}") == ["CO00002", "CO00001"]


async def test_ac_sal_20_not_accepted(seller):
    sent = await seller.done(await seller.draft(seller.offer(prices=prices(q1="5"))), "send")
    refused = await seller.send("POST", ORDERS, {"quotation_id": sent["id"]})
    assert code_of(refused) == (409, "quotation_not_accepted")
    assert refused.json()["details"] == {"name": "QT00001"}


async def test_ac_sal_21_taking_back_the_acceptance(seller):
    quotation = await seller.accepted(seller.offer(prices=prices(q1="5")))
    order = await seller.begin(quotation_id=quotation["id"])
    refused = await seller.do(quotation, "reopen")
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "CO00001 Furniture World"}
    await seller.acted(await seller.acted(order, "confirm"), "cancel")
    assert (await seller.done(quotation, "reopen"))["status"] == "sent"


async def test_a_deleted_order_comes_back_only_with_its_quotation(seller):
    quotation = await seller.accepted(seller.offer(prices=prices(q1="5")))
    order = await seller.begin(quotation_id=quotation["id"])
    await seller.delete(order, path=ORDERS)
    order["version"] += 1
    again = await seller.acted(order, "restore")
    await seller.delete(again, path=ORDERS)
    await seller.done(quotation, "reopen")
    again["version"] += 1
    assert code_of(await seller.act(again, "restore")) == (409, "quotation_not_accepted")


def meanwhile(monkeypatch, something):
    """It happens after an order was asked for, just before it takes its first lock."""
    hold = orders.inquiries.hold_customer

    async def late(db, customer_id):
        monkeypatch.setattr(orders.inquiries, "hold_customer", hold)
        await something()
        return await hold(db, customer_id)

    monkeypatch.setattr(orders.inquiries, "hold_customer", late)


async def test_what_counts_is_what_is_there_after_waiting(seller, monkeypatch):
    quotation = await seller.accepted(seller.offer(prices=prices(q5="7", q9="6")), chosen=0)

    async def another_quantity():
        sent = await seller.done(quotation, "reopen")
        second = sent["lines"][0]["prices"][1]["id"]
        await seller.done(sent, "accept", {"chosen": [second]})

    meanwhile(monkeypatch, another_quantity)
    order = await seller.begin(quotation_id=quotation["id"])
    assert [(x["quantity"], x["price"]) for x in order["lines"]] == [("9", "6")]


async def test_a_copy_for_a_customer_who_is_being_deleted(seller, monkeypatch):
    world = await seller.customer()
    order = await seller.order(seller.want(), customer=world)
    order = await seller.acted(await seller.acted(order, "confirm"), "cancel")
    meanwhile(monkeypatch, lambda: seller.delete(world, path=CUSTOMERS))
    refused = await seller.send("POST", ORDERS, {"copy_of_id": order["id"]})
    assert code_of(refused) == (409, "uses_deleted")


async def test_an_order_while_the_acceptance_is_taken_back(seller):
    quotation = await seller.accepted(seller.offer(prices=prices(q1="5")))
    made, back = await asyncio.gather(
        seller.send("POST", ORDERS, {"quotation_id": quotation["id"]}),
        seller.do(quotation, "reopen"),
    )
    assert sorted((made.status_code == 201, back.status_code == 200)) == [False, True]


# ---- confirming


async def test_ac_sal_22_ac_sal_35_the_bom_of_the_quotation(seller):
    table, bom, _ = await seller.made()
    offer = seller.offer("Table", item_id=table["id"], prices=prices(q5="70"))
    quotation = await seller.accepted(offer)
    bom = await seller.new_bom_version(bom, "2")
    assert bom["revision"] == 2
    order = await seller.begin(quotation_id=quotation["id"])
    [line] = order["lines"]
    assert (line["bom_revision"], line["bom_is_current"]) == (None, True)
    order = await seller.acted(order, "confirm")
    [line] = order["lines"]
    assert order["status"] == "confirmed" and order["confirmed_at"] is not None
    assert (line["bom_code"], line["bom_revision"]) == (bom["code"], 1)
    assert line["bom_is_current"] is False
    order = await seller.acted(order, "current-boms")
    assert (order["lines"][0]["bom_revision"], order["lines"][0]["bom_is_current"]) == (2, True)
    [entry, *_] = await seller.log("kind=customer_order")
    assert entry["changes"]["lines"][1] == f"Table ({table['code']}): 5 pcs, {bom['code']} v2"
    # another line of the same product gets the same
    lines = [*same_lines(order), seller.want(table, "1")]
    order = (await seller.edit(order, lines=lines)).json()
    assert [x["bom_revision"] for x in order["lines"]] == [2, 2]
    # a draft has none, and gets that of the quotation again
    order = await seller.acted(order, "reopen")
    assert order["lines"][0]["bom_id"] is None and order["confirmed_at"] is None
    assert (await seller.acted(order, "confirm"))["lines"][0]["bom_revision"] == 1


async def test_ac_sal_23_the_present_bom(seller):
    table, bom, _ = await seller.made()
    bom = await seller.new_bom_version(bom, "2")
    order = await seller.acted(await seller.order(seller.want(table)), "confirm")
    assert order["lines"][0]["bom_revision"] == 2
    bom = await seller.new_bom_version(bom, "3")
    [line] = (await seller.get(f"{ORDERS}/{order['id']}"))["lines"]
    assert (line["bom_revision"], line["bom_is_current"]) == (2, False)


async def test_the_quoted_bom_was_deleted(seller):
    table, bom, _ = await seller.made()
    offer = seller.offer("Table", item_id=table["id"], prices=prices(q5="70"))
    quotation = await seller.accepted(offer)
    assert (await seller.delete(bom, path="/boms")).status_code == 204
    order = await seller.begin(quotation_id=quotation["id"])
    assert (await seller.acted(order, "confirm"))["lines"][0]["bom_id"] is None


async def test_a_product_without_a_bom_now_keeps_what_it_had(seller):
    table, bom, _ = await seller.made()
    order = await seller.acted(await seller.order(seller.want(table)), "confirm")
    assert (await seller.delete(bom, path="/boms")).status_code == 204
    after = await seller.acted(order, "current-boms")
    assert (after["lines"][0]["bom_code"], after["lines"][0]["bom_revision"]) == (bom["code"], 1)
    assert after["lines"][0]["bom_is_current"] is False


async def test_ac_sal_24_what_cannot_be_confirmed(seller):
    assert code_of(await seller.act(await seller.order(), "confirm")) == (409, "prices_missing")
    order = await seller.order(seller.want(price=None))
    assert order["totals"] is None and order["lines"][0]["amount"] is None
    assert code_of(await seller.act(order, "confirm")) == (409, "prices_missing")
    draft = await seller.add("Idea", state="draft")
    refused = await seller.act(await seller.order(seller.want(draft)), "confirm")
    assert code_of(refused) == (409, "items_are_drafts")
    assert refused.json()["details"] == {"names": f"{draft['code']} Idea"}


async def test_ac_sal_25_canceled(seller):
    draft = await seller.order(seller.want())
    assert code_of(await seller.act(draft, "cancel")) == (409, "wrong_status")
    order = await seller.acted(await seller.acted(draft, "confirm"), "cancel")
    assert order["status"] == "canceled"
    assert code_of(await seller.edit(order, notes="x")) == (409, "wrong_status")
    for action in ("confirm", "reopen", "cancel", "current-boms"):
        assert code_of(await seller.act(order, action)) == (409, "wrong_status")


async def test_ac_sal_26_ac_sal_27_changes_after_confirming(seller):
    table, bom, _ = await seller.made()
    order = await seller.acted(await seller.order(seller.want(table)), "confirm")
    await seller.new_bom_version(bom, "2")
    lines = [{**same_lines(order)[0], "quantity": "8"}, seller.want(table, "1")]
    order = (await seller.edit(order, lines=lines)).json()
    assert [x["bom_revision"] for x in order["lines"]] == [1, 2]
    [entry, *_] = await seller.log("kind=customer_order")
    before, after = entry["changes"]["lines"]
    assert ": 5 pcs" in before and ": 8 pcs" in after
    # another product takes another BOM, or none
    other = await seller.add("Stool")
    lines = same_lines(order)
    lines[0] |= {"item_id": other["id"], "description": "Stool"}
    changed = (await seller.edit(order, lines=lines)).json()
    assert [x["bom_revision"] for x in changed["lines"]] == [None, 2]
    for wrong_lines in ([], [seller.want(price=None)]):
        refused = await seller.edit(changed, lines=wrong_lines)
        assert code_of(refused) == (409, "prices_missing")
    draft = await seller.add("Idea", state="draft")
    refused = await seller.edit(changed, lines=[seller.want(draft)])
    assert code_of(refused) == (409, "items_are_drafts")
    assert (await seller.get(f"{ORDERS}/{order['id']}")) == changed


# ---- the list, copies, deleting


async def test_ac_sal_28_overdue(seller):
    world = await seller.customer()
    late = {"customer": world, "deliver_on": day(-1)}
    draft = await seller.order(seller.want(), **late)
    confirmed = await seller.acted(await seller.order(seller.want(), **late), "confirm")
    gone = await seller.acted(await seller.order(seller.want(), **late), "confirm")
    await seller.acted(gone, "cancel")
    await seller.order(seller.want(), customer=world, deliver_on=day(0))
    rows = {one["code"]: one for one in (await seller.get(ORDERS))["items"]}
    assert {code: one["is_overdue"] for code, one in rows.items()} == {
        "CO00004": False,
        confirmed["code"]: True,
        draft["code"]: True,
    }
    assert rows["CO00001"]["gross"] == "374.5"
    assert await seller.codes("status=canceled") == ["CO00003"]
    assert await seller.codes("status=confirmed") == ["CO00002"]
    assert await seller.codes("sort=deliver_on&q=furniture") == ["CO00001", "CO00002", "CO00004"]


async def test_the_list(seller):
    world, lion = await seller.customer(), await seller.customer("Lion")
    await seller.order(customer=world, customer_reference="PO-55")
    second = await seller.order(customer=lion)
    assert await seller.codes("q=po-55") == ["CO00001"]
    assert await seller.codes(f"customer_id={lion['id']}") == ["CO00002"]
    assert await seller.codes(f"manager_id={second['manager_id']}") == ["CO00002", "CO00001"]
    assert await seller.codes(f"manager_id={lion['id']}") == []


async def test_ac_sal_29_a_copy(seller):
    table = await seller.add("Table")
    terms = {"deliver_on": day(9), "customer_reference": "PO-1", "notes": "Careful"}
    lines = [seller.want(table, deliver_on=day(8)), seller.want()]
    order = await seller.acted(await seller.order(*lines, **terms), "confirm")
    order = await seller.acted(order, "cancel")
    copy = await seller.begin(copy_of_id=order["id"])
    assert (copy["code"], copy["status"], copy["notes"]) == ("CO00002", "draft", "Careful")
    assert (copy["deliver_on"], copy["customer_reference"]) == (None, None)
    assert copy["totals"] == order["totals"]
    strip = [{k: v for k, v in one.items() if k != "id"} for one in same_lines(copy)]
    assert strip == [{k: v for k, v in one.items() if k != "id"} for one in same_lines(order)]
    assert copy["lines"][0]["deliver_on"] is None
    await seller.edit(copy, lines=[])
    assert (await seller.delete(table)).status_code == 204
    refused = await seller.send("POST", ORDERS, {"copy_of_id": order["id"]})
    assert code_of(refused) == (409, "uses_deleted")


async def test_ac_sal_30_what_an_order_uses_stays(seller):
    world, table = await seller.customer(), await seller.add("Table")
    order = await seller.acted(await seller.order(seller.want(table), customer=world), "confirm")
    for refused in (await seller.delete(world, path=CUSTOMERS), await seller.delete(table)):
        assert code_of(refused) == (409, "in_use")
        assert refused.json()["details"] == {"users": "CO00001 Furniture World"}
    refused = await seller.change(table, {"unit_id": seller.units["kg"]})
    assert code_of(refused) == (409, "unit_in_use")
    await seller.acted(order, "cancel")
    assert (await seller.delete(world, path=CUSTOMERS)).status_code == 204
    assert (await seller.delete(table)).status_code == 204
    shown = await seller.get(f"{ORDERS}/{order['id']}")
    assert (shown["customer_name"], shown["lines"][0]["item_name"]) == ("Furniture World", "Table")


async def test_a_unit_of_an_order_stays(seller):
    unit = (await seller.send("POST", "/units", {"name": "set"})).json()
    order = await seller.order({**seller.want(), "unit_id": unit["id"]})
    order = await seller.acted(await seller.acted(order, "confirm"), "cancel")
    assert code_of(await seller.delete(unit, path="/units")) == (409, "in_use")


async def test_ac_sal_31_deleting(seller):
    order = await seller.order(seller.want())
    confirmed = await seller.acted(order, "confirm")
    assert code_of(await seller.delete(confirmed, path=ORDERS)) == (409, "wrong_status")
    draft = await seller.acted(confirmed, "reopen")
    assert (await seller.delete(draft, path=ORDERS)).status_code == 204
    assert await seller.codes() == [] and await seller.codes("deleted=true") == ["CO00001"]
    gone = await seller.get(f"{ORDERS}/{order['id']}")
    assert code_of(await seller.edit(gone, notes="x")) == (409, "record_deleted")
    assert (await seller.acted(gone, "restore"))["deleted"] is False


# ---- rights


async def test_ac_sal_32_somebody_who_only_looks(seller):
    order = await seller.order(seller.want(), deliver_on=day(3))
    worker = await seller.member("warehouse")
    seen = await seller.get(f"{ORDERS}/{order['id']}", worker)
    [row] = (await seller.get(ORDERS, worker))["items"]
    assert (seen["deliver_on"], row["code"]) == (day(3), "CO00001")
    assert not {"totals", "gross"} & (seen.keys() | row.keys())
    assert not {"price", "amount"} & seen["lines"][0].keys()
    body = {"customer_id": order["customer_id"]}
    for answer in (
        await seller.send("POST", ORDERS, body, worker),
        await seller.edit(order, worker, notes="x"),
        await seller.act(order, "confirm", worker),
        await seller.act(order, "cancel", worker),
        await seller.delete(order, worker, path=ORDERS),
    ):
        assert code_of(answer) == FORBIDDEN


async def test_changing_orders_needs_their_prices(seller):
    rights = ["customer_orders:update", "customer_orders:read"]
    role = (await seller.send("POST", "/roles", {"name": "X", "permissions": rights})).json()
    seller.company.roles["x"] = role["id"]
    person = await seller.member("x")
    order = await seller.order(seller.want())
    assert code_of(await seller.edit(order, person, notes="x")) == FORBIDDEN


async def test_ac_sal_33_another_company(seller):
    quotation = await seller.accepted(seller.offer(prices=prices(q1="5")))
    order = await seller.begin(quotation_id=quotation["id"])
    b, bob = await seller.api.company("B", BOB)
    path = f"{ORDERS}/{order['id']}"
    for method, address, body in (
        ("GET", path, None),
        ("PATCH", path, {"notes": "x"}),
        ("POST", f"{path}/confirm", None),
        ("POST", ORDERS, {"quotation_id": quotation["id"]}),
        ("POST", ORDERS, {"copy_of_id": order["id"]}),
    ):
        answer = await bob.inside(b, method, address, body, If_Match='"1"')
        assert answer.status_code == 404
    assert (await bob.inside(b, "GET", ORDERS)).json()["total"] == 0
