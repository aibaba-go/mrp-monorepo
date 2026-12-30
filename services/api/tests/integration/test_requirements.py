"""What has to be bought (FR-PUR-08, 09, 19, FR-INV-13)."""

import asyncio

import pytest

from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_inventory import PLACES
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_purchase_orders import PURCHASES, Buyer, soon

LISTS = "/requirements"


class Planner(Buyer):
    async def lists(self, q: str = "", person=None) -> tuple[list[dict], list[dict]]:
        found = await self.get(f"{LISTS}?q={q}", person)
        return found["requirements"], found["reorders"]

    async def missing(self, item: dict, quantity: str, **terms) -> dict:
        """An order that waits for so many."""
        return await self.book(await self.confirmed(self.want(item, quantity), **terms))

    def line(self, row: dict, **more) -> dict:
        body = {name: row[name] for name in ("id", "seen", "suggested")}
        body["quantity"] = row["suggested"]
        body["is_reorder"] = "reorder_point" in row
        vendor = row["offers"][0]["vendor_id"] if row["offers"] else None
        return body | {"vendor_id": vendor} | more

    async def buy_all(self, *lines: dict, person=None, **more):
        return await self.send("POST", f"{LISTS}/order", {"lines": list(lines)}, person, **more)

    async def bought_all(self, *lines: dict) -> list[dict]:
        response = await self.buy_all(*lines)
        assert response.status_code == 201, response.text
        return [await self.bought_order(one) for one in response.json()]


@pytest.fixture
async def planner(api) -> Planner:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Planner(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    return one


async def test_ac_pur_05_when_it_has_to_be_ordered(planner):
    top, wood = await planner.part(), await planner.vendor("Wood Inc.")
    await planner.term(top, wood, "5", lead_time_days=3)
    await planner.lot(top, "5")
    order = await planner.missing(top, "15", deliver_on=soon(4))
    [row] = (await planner.lists())[0]
    assert (row["item_name"], row["missing"], row["suggested"]) == ("Table top", "10", "10")
    assert (row["needed_on"], row["order_by"], row["is_late"]) == (soon(4), soon(1), False)
    assert (row["order_id"], row["order_code"]) == (order["id"], order["code"])
    [offer] = row["offers"]
    assert (offer["vendor_name"], offer["price"], offer["currency"]) == ("Wood Inc.", "5", "THB")


async def test_the_most_urgent_first(planner):
    slow, fast = await planner.part("Slow"), await planner.part("Fast")
    vendor = await planner.vendor()
    await planner.term(slow, vendor, "5", lead_time_days=20)
    await planner.term(fast, vendor, "5", lead_time_days=1)
    whenever = await planner.missing(fast, "1")
    await planner.missing(fast, "1", deliver_on=soon(5))
    await planner.missing(slow, "1", deliver_on=soon(10))
    rows = (await planner.lists())[0]
    assert [(r["item_name"], r["order_by"], r["is_late"]) for r in rows] == [
        ("Slow", soon(-10), True),
        ("Fast", soon(-1), True),
        ("Fast", soon(4), False),
    ]
    assert (rows[1]["order_code"], rows[1]["needed_on"]) == (whenever["code"], soon(0))
    for q, count in (("slow", 1), (whenever["code"], 1), ("fast %26%26 co", 2), ("nobody", 0)):
        assert len((await planner.lists(q))[0]) == count, q


async def test_ac_pur_29_what_is_made(planner):
    table = await planner.add("Table")
    await planner.missing(table, "5")
    [row] = (await planner.lists())[0]
    assert (row["is_made"], row["offers"]) == (True, [])
    vendor = await planner.vendor()
    refused = await planner.buy_all(planner.line(row, vendor_id=vendor["id"]))
    assert code_of(refused) == (422, "item_is_made")


async def test_ac_inv_12_below_the_reorder_point(planner):
    top, wood = await planner.part(reorder_point="10"), await planner.vendor()
    await planner.term(top, wood, "5")
    requirements, [row] = await planner.lists()
    assert requirements == []
    assert (row["projected"], row["reorder_point"], row["suggested"]) == ("0", "10", "10")
    [order] = await planner.bought_all(planner.line(row))
    [row] = (await planner.lists())[1]
    assert (row["in_orders"], row["suggested"]) == ("10", "0")
    await planner.did(order, "order")
    assert await planner.lists() == ([], [])


async def test_ac_inv_49_equal_is_enough(planner):
    top = await planner.part(reorder_point="40")
    await planner.part("Draft", reorder_point="40", state="draft")
    await planner.ordered(planner.buy(top, "40"))
    assert (await planner.lists())[1] == []


async def test_what_orders_wait_for_is_not_bought_twice(planner):
    top = await planner.part(reorder_point="10")
    await planner.lot(top, "4")
    await planner.missing(top, "24")
    [gap], [low] = await planner.lists()
    assert (gap["suggested"], low["projected"], low["missing"]) == ("20", "-20", "20")
    assert low["suggested"] == "10"
    vendor = await planner.vendor()
    lines = [planner.line(row, vendor_id=vendor["id"]) for row in (gap, low)]
    [order] = await planner.bought_all(*lines)
    [line] = order["lines"]
    assert (line["quantity"], line["price"], order["totals"]) == ("30", None, None)


async def test_ac_pur_06_one_order_for_each_vendor(planner):
    wood, chemicals = await planner.vendor("Wood Inc."), await planner.vendor("Chemicals Inc.")
    items = [await planner.part(name) for name in ("Top", "Leg", "Varnish")]
    for item, vendor in zip(items, (wood, wood, chemicals), strict=True):
        await planner.term(item, vendor, "5", lead_time_days=2, vendor_part_no=item["name"])
    wanted = await planner.confirmed(*(planner.want(item, "7") for item in items))
    await planner.book(wanted)
    rows = (await planner.lists())[0]
    made = await planner.bought_all(*(planner.line(row) for row in rows))
    assert sorted((one["vendor_name"], len(one["lines"])) for one in made) == [
        ("Chemicals Inc.", 1),
        ("Wood Inc.", 2),
    ]
    assert {one["status"] for one in made} == {"new"}
    [varnish] = next(one for one in made if len(one["lines"]) == 1)["lines"]
    assert (varnish["price"], varnish["vendor_part_no"]) == ("5", "Varnish")
    assert varnish["expected_on"] == soon(2)
    for one in made:
        await planner.did(one, "order")
    assert await planner.lists() == ([], [])
    assert (await planner.shown(wanted))["status"] == "preparing"
    assert len(await planner.log("kind=purchase_order&action=create")) == 2


async def test_ac_pur_30_rounded_once(planner):
    leg, vendor = await planner.part("Leg"), await planner.vendor()
    box = {"vendor_unit": "box", "conversion": "40", "whole_units_only": True}
    await planner.term(leg, vendor, "400", **box)
    for _ in range(2):
        await planner.missing(leg, "50")
    rows = (await planner.lists())[0]
    [order] = await planner.bought_all(*(planner.line(row) for row in rows))
    [line] = order["lines"]
    assert (line["quantity"], line["pieces"]) == ("3", "120")


async def test_ac_pur_31_in_an_order_that_was_not_sent(planner):
    top, vendor = await planner.part(), await planner.vendor()
    first = await planner.missing(top, "60", deliver_on=soon(1))
    await planner.missing(top, "40", deliver_on=soon(9))
    order = await planner.purchase(planner.buy(top, "70"), vendor=vendor)
    rows = (await planner.lists())[0]
    assert [(r["order_code"], r["in_orders"], r["suggested"], r["seen"]) for r in rows] == [
        (first["code"], "60", "0", "70"),
        (rows[1]["order_code"], "10", "30", "70"),
    ]
    await planner.delete(order, path=PURCHASES)
    assert [r["suggested"] for r in (await planner.lists())[0]] == ["60", "40"]


async def test_ac_pur_32_two_people_order(planner):
    top, vendor = await planner.part(), await planner.vendor()
    await planner.term(top, vendor, "5")
    await planner.missing(top, "10")
    [row] = (await planner.lists())[0]
    results = await asyncio.gather(*(planner.buy_all(planner.line(row)) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    [refused] = [r for r in results if r.status_code == 409]
    assert code_of(refused) == (409, "ordered_meanwhile")
    assert refused.json()["details"] == {"names": f"{top['code']} Table top"}
    assert (await planner.get(PURCHASES))["total"] == 1


async def test_somebody_has_ordered_and_sent_it_already(planner):
    top, vendor = await planner.part(reorder_point="30"), await planner.vendor()
    await planner.term(top, vendor, "5")
    await planner.missing(top, "100")
    [gap], [low] = await planner.lists()
    await planner.ordered(planner.buy(top, "60"), vendor=vendor)
    # the same gap is smaller now, although nothing is in a new order
    assert (await planner.lists())[0][0]["id"] == gap["id"]
    assert code_of(await planner.buy_all(planner.line(gap))) == (409, "requirements_changed")
    await planner.ordered(planner.buy(top, "50"), vendor=vendor)
    assert code_of(await planner.buy_all(planner.line(low))) == (409, "requirements_changed")


async def test_the_same_press_makes_its_orders_once(planner):
    items = [await planner.part(name) for name in ("Top", "Varnish")]
    for item in items:
        await planner.term(item, await planner.vendor(f"Of {item['name']}"), "5")
        await planner.missing(item, "10")
    lines = [planner.line(row) for row in (await planner.lists())[0]]
    key = "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a41"
    first, again = [await planner.buy_all(*lines, Idempotency_Key=key) for _ in range(2)]
    assert first.status_code == again.status_code == 201 and len(first.json()) == 2
    codes = [sorted(one["code"] for one in answer.json()) for answer in (first, again)]
    assert codes[0] == codes[1]
    assert (await planner.get(PURCHASES))["total"] == 2


async def test_an_item_that_is_made_since(planner):
    top, vendor = await planner.part(), await planner.vendor()
    await planner.term(top, vendor, "5", lead_time_days=30)
    await planner.missing(top, "10", deliver_on=soon(10))
    assert (await planner.change(top, {"source": "made"})).status_code == 200
    [row] = (await planner.lists())[0]
    assert (row["is_made"], row["offers"], row["is_late"]) == (True, [], False)


async def test_the_stock_page_says_the_same(planner):
    """BR-INV-004 is worked out in two places."""
    top = await planner.part(reorder_point="1000")
    await planner.lot(top, "30")
    await planner.ordered(planner.buy(top, "50"))
    for quantity in ("20", "45", "60"):
        await planner.missing(top, quantity)
    await planner.off((await planner.get("/lots"))["items"][0], "1")
    [low] = (await planner.lists())[1]
    [level] = (await planner.get(f"/stock?item_id={top['id']}"))["items"]
    assert low["projected"] == level["projected"] and low["projected"].startswith("-")


async def test_a_term_while_somebody_orders(planner):
    top, vendor = await planner.part(), await planner.vendor()
    await planner.term(top, vendor, "5")
    for _ in range(5):
        await planner.missing(top, "1")
    rows = (await planner.lists())[0]
    term = {"item_id": top["id"], "vendor_id": vendor["id"], "price": "4"}
    results = await asyncio.gather(
        *(planner.send("POST", "/purchase-terms", term) for _ in range(4)),
        *(planner.buy_all(planner.line(row)) for row in rows),
    )
    assert {r.status_code for r in results} <= {201, 409}


async def test_all_or_none(planner):
    top, leg = await planner.part(), await planner.part("Leg")
    vendor, gone = await planner.vendor(), await planner.vendor("Gone")
    await planner.delete(gone, path="/vendors")
    await planner.missing(top, "10")
    late = await planner.missing(leg, "10")
    rows = (await planner.lists())[0]
    lines = [planner.line(row, vendor_id=vendor["id"]) for row in rows]
    assert code_of(await planner.buy_all()) == WRONG
    assert code_of(await planner.buy_all(lines[0], lines[0])) == WRONG
    assert code_of(await planner.buy_all({**lines[0], "vendor_id": UNKNOWN_ID})) == WRONG
    refused = await planner.buy_all(lines[0], {**lines[1], "vendor_id": gone["id"]})
    assert code_of(refused) == (409, "uses_deleted")
    await planner.acted(late, "cancel")
    assert code_of(await planner.buy_all(*lines)) == (409, "requirements_changed")
    assert (await planner.get(PURCHASES))["total"] == 0


async def test_the_offer_fits_the_quantity(planner):
    """GC-PUR-01, for the vendors that a row shows"""
    top = await planner.part()
    big, small = await planner.vendor("Big"), await planner.vendor("Small")
    await planner.term(top, big, "4", priority=30, min_quantity="100")
    await planner.term(top, small, "6", priority=10)
    await planner.missing(top, "10")
    await planner.missing(top, "150")
    rows = (await planner.lists())[0]
    names = {r["missing"]: [o["vendor_name"] for o in r["offers"]] for r in rows}
    assert names == {"10": ["Small", "Big"], "150": ["Big", "Small"]}


async def test_ac_pur_33_who_may_order(planner):
    top, vendor = await planner.part(), await planner.vendor()
    await planner.term(top, vendor, "5")
    await planner.missing(top, "10")
    await planner.term(top, await planner.vendor("A dear one"), "9")
    viewer = await planner.member("viewer")
    [seen] = (await planner.lists(person=viewer))[0]
    assert not {"price", "currency"} & seen["offers"][0].keys()
    assert seen["offers"][0]["vendor_name"] == "A dear one"  # not the best one first
    [row] = (await planner.lists())[0]
    assert code_of(await planner.buy_all(planner.line(row), person=viewer)) == FORBIDDEN
    buyer = await planner.member("purchasing")
    assert (await planner.buy_all(planner.line(row), person=buyer)).status_code == 201
    b, bob = await planner.api.company("B", BOB)
    found = (await bob.inside(b, "GET", LISTS)).json()
    assert (found["requirements"], found["reorders"]) == ([], [])
    body = {"lines": [planner.line(row, vendor_id=vendor["id"])]}
    assert code_of(await bob.inside(b, "POST", f"{LISTS}/order", body)) == WRONG
