"""Manufacturing orders (FR-MFG). The fixture checks in the end that stock, bookings and orders
agree (AC-INV-11)."""

import asyncio

import pytest

from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_inventory import PLACES, is_consistent
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_purchase_orders import Buyer, soon
from tests.integration.test_recipes import BOMS, Factory, operation

MADE = "/manufacturing-orders"
WRONG_STATUS = (409, "wrong_status")


class Maker(Buyer, Factory):
    async def table(self) -> tuple[dict, dict, dict, dict, dict]:
        """(table, top, leg, varnish, BOM) of the example factory: 10 tables take 100 minutes and
        cost 150 to make."""
        table = await self.add("Table")
        top, leg = await self.part("Top"), await self.part("Leg")
        varnish = await self.add("Varnish", unit="l", source="purchased")
        vendor = await self.vendor()
        for item, price in ((top, "5"), (leg, "2"), (varnish, "3")):
            await self.term(item, vendor, price)
        work = operation(await self.center(hourly_rate="90"), setup_minutes="30", cycle_minutes="7")
        routing = await self.routing(table, work)
        lines = ((top, "1"), (leg, "4"), (varnish, "0.5"))
        bom = await self.bom(table, *lines, routing_ids=[routing["id"]])
        return table, top, leg, varnish, bom

    async def make(self, item: dict, quantity="10", person=None, **more):
        body = {"item_id": item["id"], "quantity": quantity, "due_on": soon(7), **more}
        return await self.send("POST", MADE, body, person)

    async def made(self, item: dict, quantity="10", **more) -> dict:
        response = await self.make(item, quantity, **more)
        assert response.status_code == 201, response.text
        return response.json()

    async def do(self, order: dict, action: str, body=None, person=None):
        body = {} if body is None and action in ("book", "release", "use") else body
        version = f'"{order["version"]}"'
        path = f"{MADE}/{order['id']}/{action}"
        return await self.send("POST", path, body, person, If_Match=version)

    async def done(self, order: dict, action: str, body=None) -> dict:
        response = await self.do(order, action, body)
        assert response.status_code == 200, response.text
        return response.json()

    async def finish(self, order: dict, quantity: str = "10") -> dict:
        return await self.done(order, "finish", {"quantity": quantity, "location_id": self.main})

    async def order_of(self, order: dict) -> dict:
        return await self.get(f"{MADE}/{order['id']}")

    async def altered(self, order: dict, **body) -> dict:
        response = await self.change(order, body, path=MADE)
        assert response.status_code == 200, response.text
        return response.json()


def parts(order: dict, *names: str) -> dict[str, tuple]:
    names = names or ("quantity", "booked", "missing", "used")
    return {one["item_name"]: tuple(one[name] for name in names) for one in order["parts"]}


@pytest.fixture
async def maker(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Maker(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)


# ---- planning and creating


async def test_ac_mfg_01_a_plan(maker):
    table, *_ = await maker.table()
    response = await maker.send("POST", f"{MADE}/plan", {"item_id": table["id"], "quantity": "10"})
    [plan] = response.json()
    assert [(p["item_name"], p["quantity"], p["missing"]) for p in plan["parts"]] == [
        ("Top", "10", "10"),
        ("Leg", "40", "40"),
        ("Varnish", "5", "5"),
    ]
    assert (plan["minutes"], plan["cost"], plan["per_piece"]) == ("100", "295", "29.5")
    assert plan["cost_is_complete"] is True
    assert (await maker.get(MADE))["total"] == 0
    assert (await maker.get("/lots?state=expected"))["total"] == 0


async def test_ac_mfg_02_bookings_and_a_gap(maker):
    table, top, leg, varnish, bom = await maker.table()
    await maker.lot(leg, "40", "2")
    await maker.lot(varnish, "5", "3")
    order = await maker.made(table)
    assert (order["code"], order["status"], order["parts_state"]) == ("MO00001", "new", "missing")
    assert (order["bom_code"], order["bom_revision"]) == (bom["code"], 1)
    assert parts(order) == {
        "Top": ("10", "0", "10", "0"),
        "Leg": ("40", "40", "0", "0"),
        "Varnish": ("5", "5", "0", "0"),
    }
    assert order["costs"] == {
        "materials": "145",
        "operations": "150",
        "total": "295",
        "per_piece": "29.5",
    }
    [gap] = (await maker.get("/requirements"))["requirements"]
    assert (gap["item_name"], gap["missing"], gap["needed_on"]) == ("Top", "10", soon(7))
    assert (gap["order_kind"], gap["order_code"]) == ("manufacturing_order", "MO00001")
    assert await maker.coming(table) == ("0", "10", "0", "10")
    [lot] = (await maker.get("/lots?state=expected"))["items"]
    assert (lot["code"], lot["source"], lot["unit_cost"]) == (
        order["lot_code"],
        "production",
        "29.5",
    )
    [entry] = await maker.log("kind=manufacturing_order")
    assert (entry["action"], entry["record_name"]) == ("create", "MO00001 Table")


async def test_the_bom_of_then(maker):
    table, top, _, _, bom = await maker.table()
    order = await maker.made(table)
    await maker.change(bom, {"lines": maker.bom_body(table, (top, "2"))["lines"]}, path=BOMS)
    assert parts(await maker.order_of(order), "quantity")["Leg"] == ("40",)
    assert (await maker.altered(order, quantity="20"))["parts"][0]["quantity"] == "20"
    assert parts(await maker.made(table), "quantity") == {"Top": ("20",)}


async def test_ac_mfg_15_for_a_customer(maker):
    table, *_ = await maker.table()
    sold = await maker.book(await maker.confirmed(maker.want(table, "10")))
    [gap] = (await maker.get("/requirements"))["requirements"]
    assert (gap["is_made"], gap["missing"]) == (True, "10")
    order = await maker.made(table, due_on=soon(2))
    assert (await maker.shown(sold))["status"] == "preparing"
    rows = (await maker.get("/requirements"))["requirements"]
    assert "Table" not in {row["item_name"] for row in rows}
    refused = await maker.do(order, "cancel")
    assert code_of(refused) == (409, "in_use") and "CO00001" in refused.text
    await maker.finish(order)
    assert (await maker.shown(sold))["status"] == "ready"


async def test_ac_mfg_03_parts_that_are_made(maker):
    lamp, module, board = await maker.add("Lamp"), await maker.add("Module"), await maker.part()
    await maker.bom(module, (board, "1"))
    await maker.bom(lamp, (module, "1"))
    await maker.lot(module, "2", "9")
    # somebody else waits for modules too, and is more urgent
    await maker.book(await maker.confirmed(maker.want(module, "3"), deliver_on=soon(1)))
    await maker.lot(module, "3", "9")
    order = await maker.made(lamp, "5", with_parts=True, starts_on=soon(3))
    [child] = order["children"]
    assert parts(order) == {"Module": ("5", "5", "0", "0")}
    made = await maker.order_of(child)
    assert (made["quantity"], made["due_on"], made["parent"]["code"]) == (
        "3",
        soon(3),
        order["code"],
    )
    assert parts(made) == {"Table top": ("3", "0", "3", "0")}
    assert {one["lot_code"] for one in order["parts"][0]["booked_lots"]} >= {made["lot_code"]}
    alone = await maker.made(lamp, "5")
    assert alone["children"] == [] and parts(alone)["Module"] == ("5", "0", "5", "0")


async def test_what_can_be_made(maker):
    top = await maker.part()
    draft = await maker.add("Draft", state="draft")
    service = await maker.add("Painting", is_stocked=False)
    for item, reason in (
        (top, "item_is_bought"),
        (draft, "item_is_draft"),
        (service, "item_not_stocked"),
        ({"id": UNKNOWN_ID}, "validation_error"),
    ):
        assert code_of(await maker.make(item)) == (422, reason)
    lamp = await maker.add("Lamp")
    _, _, _, _, bom = await maker.table()
    assert code_of(await maker.make(lamp, bom_id=bom["id"])) == WRONG
    assert code_of(await maker.make(lamp, starts_on=soon(9))) == (422, "after_due")
    assert code_of(await maker.make(lamp, "0")) == WRONG
    order = await maker.made(lamp)  # people add the parts
    assert (order["parts"], order["parts_state"], order["bom_code"]) == ([], "ready", None)
    gone = await maker.add("Gone")
    await maker.delete(gone)
    assert code_of(await maker.make(gone))[0] in (409, 422)
    refused = await maker.delete(lamp)
    assert code_of(refused) == (409, "in_use") and "MO00001" in refused.text


async def test_the_same_press_and_two_at_once(maker):
    table, top, *_ = await maker.table()
    await maker.lot(top, "10")
    key = "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a41"
    body = {"item_id": table["id"], "quantity": "1", "due_on": soon(1)}
    twice = [await maker.send("POST", MADE, body, Idempotency_Key=key) for _ in range(2)]
    assert twice[0].json()["id"] == twice[1].json()["id"]
    results = await asyncio.gather(*(maker.make(table, "9") for _ in range(4)))
    assert {one.status_code for one in results} <= {201, 409}
    booked = [parts(one.json())["Top"][1] for one in results if one.status_code == 201]
    assert sorted(booked, key=int)[-1] == "9" and sum(map(int, booked)) == 9


# ---- what is there


async def test_ac_mfg_16_can_it_start(maker):
    table, top, leg = await maker.add("Table"), await maker.part(), await maker.part("Leg")
    await maker.bom(table, (top, "1"))
    stool = await maker.add("Stool")
    await maker.bom(stool, (leg, "1"))
    await maker.lot(top, "10")
    ready = await maker.made(table)
    missing = await maker.made(table)
    await maker.ordered(maker.buy(leg, "10"), expected_on=soon(1))
    late = await maker.made(stool, starts_on=soon(0))
    rows = (await maker.get(f"{MADE}?sort=code"))["items"]
    assert [(one["code"], one["parts_state"]) for one in rows] == [
        (ready["code"], "ready"),
        (missing["code"], "missing"),
        (late["code"], "delayed"),
    ]
    assert (await maker.altered(late, starts_on=soon(2)))["parts_state"] == "expected"
    assert (await maker.get(f"{MADE}?q=stool"))["total"] == 1
    assert (await maker.get(f"{MADE}?item_id={table['id']}"))["total"] == 2


async def test_ac_mfg_06_half_as_many(maker):
    table, top, leg, varnish, _ = await maker.table()
    for item, quantity in ((top, "200"), (leg, "800"), (varnish, "100")):
        await maker.lot(item, quantity)
    order = await maker.made(table, "200")
    waits = await maker.made(table, "50")
    assert parts(waits)["Top"] == ("50", "0", "50", "0")
    half = await maker.altered(order, quantity="100")
    assert parts(half, "quantity", "booked") == {
        "Top": ("100", "100"),
        "Leg": ("400", "400"),
        "Varnish": ("50", "50"),
    }
    assert half["operations"][0]["minutes"] == "730"
    assert await maker.coming(table) == ("0", "150", "0", "150")
    assert (await maker.order_of(waits))["parts_state"] == "ready"
    begun = await maker.done(half, "start")
    more = await maker.altered(begun, quantity="110")
    assert parts(more, "quantity")["Top"] == ("100",)
    assert await maker.coming(table) == ("0", "160", "0", "160")


async def test_ac_mfg_17_another_part(maker):
    table, top, _, varnish, _ = await maker.table()
    water = await maker.add("Water varnish", unit="l", source="purchased")
    await maker.lot(varnish, "5")
    await maker.lot(water, "9")
    order = await maker.made(table)
    kept = [
        {name: one[name] for name in ("id", "item_id", "quantity")}
        for one in order["parts"]
        if one["item_name"] != "Varnish"
    ]
    changed = await maker.altered(order, parts=[*kept, {"item_id": water["id"], "quantity": "5"}])
    assert parts(changed)["Water varnish"] == ("5", "5", "0", "0")
    assert (await maker.coming(varnish))[2] == "5"
    released = await maker.done(changed, "release")
    assert parts(released)["Water varnish"] == ("5", "0", "5", "0")
    [lot] = (await maker.get(f"/lots?item_id={water['id']}"))["items"]
    part = next(one for one in released["parts"] if one["item_name"] == "Water varnish")
    body = {"part_id": part["id"], "lot_id": lot["id"], "quantity": "3"}
    picked = await maker.done(released, "book-lot", body)
    assert parts(picked)["Water varnish"] == ("5", "3", "2", "0")
    used = await maker.done(picked, "use", {"part_id": part["id"]})
    assert (used["status"], parts(used)["Water varnish"]) == ("in_progress", ("5", "0", "2", "3"))
    for body in (kept, [*kept, {"id": part["id"], "item_id": water["id"], "quantity": "2"}]):
        refused = await maker.change(used, {"parts": body}, path=MADE)
        assert code_of(refused) == (409, "part_used")
    itself = {"parts": [{"item_id": table["id"], "quantity": "1"}]}
    assert code_of(await maker.change(used, itself, path=MADE)) == WRONG


# ---- finishing


async def test_ac_mfg_07_as_planned(maker):
    table, top, leg, varnish, _ = await maker.table()
    for item, quantity, cost in ((top, "250", "5"), (leg, "800", "2"), (varnish, "100", "3")):
        await maker.lot(item, quantity, cost)
    order = await maker.finish(await maker.made(table, "200"), "200")
    assert (order["status"], order["made_quantity"], order["parts_state"]) == ("done", "200", None)
    assert parts(order, "used", "booked") == {
        "Top": ("200", "0"),
        "Leg": ("800", "0"),
        "Varnish": ("100", "0"),
    }
    # 1000 + 1600 + 300, and 1430 minutes at 90 an hour
    assert (order["costs"]["total"], order["costs"]["per_piece"]) == ("5045", "25.225")
    assert (await maker.stock())["Top"] == ("50", "250")
    assert (await maker.stock())["Table"] == ("200", "5045")
    [out] = [one for one in await maker.moves(f"item_id={top['id']}") if one["document_code"]]
    assert (out["reason"], out["quantity"], out["document_code"]) == (
        "consumption",
        "-200",
        order["code"],
    )
    assert code_of(await maker.do(order, "cancel")) == WRONG_STATUS
    assert code_of(await maker.change(order, {"quantity": "5"}, path=MADE)) == WRONG_STATUS


async def test_ac_mfg_18_five_less(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.lot(top, "200", "5")
    order = await maker.made(table, "200")
    urgent = await maker.book(await maker.confirmed(maker.want(table, "190"), deliver_on=soon(1)))
    later = await maker.book(await maker.confirmed(maker.want(table, "10"), deliver_on=soon(9)))
    order = await maker.finish(order, "195")
    assert (order["costs"]["total"], order["costs"]["per_piece"]) == ("1000", "5.128205")
    assert (await maker.stock())["Table"] == ("195", "1000")
    assert (await maker.shown(urgent))["status"] == "ready"
    assert (await maker.shown(later))["lines"][0]["missing"] == "5"


async def test_ac_mfg_08_without_the_tops(maker):
    table, top, leg, varnish, _ = await maker.table()
    await maker.lot(leg, "40", "2")
    await maker.lot(varnish, "5", "3")
    order = await maker.finish(await maker.made(table))
    assert (order["parts_state"], parts(order)["Top"]) == ("owed", ("10", "0", "10", "0"))
    assert order["costs"]["total"] == "295"  # as far as the price is known
    assert (await maker.get(MADE))["items"][0]["parts_state"] == "owed"
    assert code_of(await maker.do(order, "catch-up")) == (409, "nothing_to_use")
    await maker.lot(top, "12", "8")
    order = await maker.done(await maker.order_of(order), "catch-up")
    assert (order["parts_state"], parts(order)["Top"]) == (None, ("10", "0", "0", "10"))
    assert (order["costs"]["total"], order["costs"]["per_piece"]) == ("325", "32.5")
    assert (await maker.stock())["Table"] == ("10", "325")
    assert (await maker.stock())["Top"] == ("2", "16")


async def test_ac_mfg_09_back_to_production(maker):
    table, top, *_ = await maker.table()
    lot = await maker.lot(top, "10", "5")
    order = await maker.finish(await maker.made(table), "8")
    back = await maker.done(order, "undo-finish")
    assert (back["status"], back["made_quantity"], back["quantity"]) == ("in_progress", None, "10")
    assert parts(back)["Top"] == ("10", "10", "0", "0")
    assert (await maker.see(lot))["remaining"] == "10"
    assert await maker.coming(table) == ("0", "10", "0", "10")
    again = await maker.finish(back)
    [made] = (await maker.get(f"/lots?item_id={table['id']}"))["items"]
    assert (await maker.off(made, "1")).status_code == 201
    assert code_of(await maker.do(again, "undo-finish")) == (409, "lot_in_use")
    assert code_of(await maker.cancel(made)) == WRONG_STATUS  # it belongs to its order


async def test_ac_mfg_14_canceled_after_it_began(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    lot = await maker.lot(top, "4")
    order = await maker.done(await maker.made(table), "use")
    assert (order["status"], parts(order)["Table top"]) == ("in_progress", ("10", "0", "6", "4"))
    assert (await maker.see(lot))["remaining"] == "0"
    waits = await maker.made(table, "3")
    canceled = await maker.done(order, "cancel")
    assert (canceled["status"], canceled["parts_state"]) == ("canceled", None)
    assert (await maker.see(lot))["remaining"] == "4"
    assert parts(await maker.order_of(waits))["Table top"] == ("3", "3", "0", "0")
    assert (await maker.get(MADE))["total"] == 1
    assert (await maker.get(f"{MADE}?status=canceled"))["total"] == 1


async def test_steps_that_do_not_fit(maker):
    table, *_ = await maker.table()
    order = await maker.made(table)
    assert code_of(await maker.do(order, "use")) == (409, "nothing_to_use")
    begun = await maker.done(order, "start")
    assert code_of(await maker.do(order, "start")) == (409, "version_conflict")
    for action in ("start", "catch-up", "undo-finish"):
        assert code_of(await maker.do(begun, action)) == WRONG_STATUS, action
    body = {"quantity": "1", "location_id": UNKNOWN_ID}
    assert code_of(await maker.do(begun, "finish", body)) == WRONG
    body = {"quantity": "1", "location_id": maker.main, "finished_on": soon(1)}
    assert code_of(await maker.do(begun, "finish", body)) == (422, "in_future")
    part = {"part_id": UNKNOWN_ID}
    assert code_of(await maker.do(begun, "book", part)) == WRONG


async def test_what_is_taken_out_goes_to_who_waits(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.lot(top, "10")
    order, waits = await maker.made(table), await maker.made(table, "5")
    assert parts(waits)["Table top"][1] == "0"
    await maker.altered(order, parts=[])
    assert parts(await maker.order_of(waits))["Table top"] == ("5", "5", "0", "0")


async def test_two_more_because_they_broke(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.lot(top, "10")
    order = await maker.done(await maker.made(table, "4"), "use")
    [part] = order["parts"]
    more = {"id": part["id"], "item_id": top["id"], "quantity": "6"}
    assert parts(await maker.altered(order, parts=[more]))["Table top"] == ("6", "2", "0", "4")


async def test_parts_that_were_released_are_owed_too(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.ordered(maker.buy(top, "10"))
    order = await maker.done(await maker.made(table), "release")
    cover = await maker.made(table, "10")  # has the goods now
    done = await maker.finish(order)
    assert (done["parts_state"], parts(done)["Table top"]) == ("owed", ("10", "0", "10", "0"))
    rows = (await maker.get("/requirements"))["requirements"]
    assert [row["order_code"] for row in rows] == [order["code"]]
    await maker.done(cover, "cancel")
    assert parts(await maker.order_of(done))["Table top"] == ("10", "10", "0", "0")


async def test_moved_goods_get_the_real_cost_too(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    order = await maker.finish(await maker.made(table))
    [lot] = (await maker.get(f"/lots?item_id={table['id']}"))["items"]
    assert (await maker.move(lot, "6", await maker.place("Elsewhere"))).status_code == 201
    await maker.lot(top, "10", "8")
    await maker.done(await maker.order_of(order), "catch-up")
    assert (await maker.stock())["Table"] == ("10", "80")


async def test_parts_without_a_bom_are_not_made(maker):
    lamp, module = await maker.add("Lamp"), await maker.add("Module")
    await maker.bom(lamp, (module, "1"))
    order = await maker.made(lamp, "5", with_parts=True)
    assert order["children"] == [] and parts(order)["Module"] == ("5", "0", "5", "0")
    [gap] = (await maker.get("/requirements"))["requirements"]
    assert gap["item_name"] == "Module"


async def test_a_little_of_a_dye(maker):
    table = await maker.add("Table")
    dye = await maker.add("Dye", unit="kg", source="purchased")
    await maker.bom(table, (dye, "0.0001"))
    order = await maker.made(table, "0.1")
    assert parts(order, "quantity") == {"Dye": ("0.0001",)}
    assert parts(await maker.altered(order, quantity="1000"), "quantity") == {"Dye": ("0.1",)}


async def test_an_overdue_delivery_shows(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.ordered(maker.buy(top, "5"), expected_on=soon(-1))
    await maker.ordered(maker.buy(top, "5"), expected_on=soon(3))
    assert (await maker.made(table))["parts_state"] == "delayed"


async def test_finished_on_an_earlier_day(maker):
    table, top = await maker.add("Table"), await maker.part()
    await maker.bom(table, (top, "1"))
    await maker.lot(top, "10", received_on=soon(-9))
    body = {"quantity": "10", "location_id": maker.main, "finished_on": soon(-3)}
    order = await maker.done(await maker.made(table), "finish", body)
    assert order["started_at"] == order["finished_at"]
    [out] = [one for one in await maker.moves() if one["reason"] == "consumption"]
    [came] = [one for one in await maker.moves() if one["reason"] == "production"]
    assert out["moved_at"] == came["moved_at"] == order["finished_at"]


async def test_an_item_that_is_kept_in_stock_since(maker):
    table, screw = await maker.add("Table"), await maker.part("Screw")
    glue = await maker.part("Glue", is_stocked=False)
    await maker.bom(table, (screw, "1"), (glue, "1"))
    await maker.lot(screw, "10")
    order = await maker.finish(await maker.made(table))
    assert order["parts_state"] is None
    for item, stocked in ((glue, True), (screw, False)):
        assert (await maker.change(item, {"is_stocked": stocked})).status_code == 200
    order = await maker.order_of(order)
    assert (order["parts_state"], parts(order)["Glue"]) == (None, ("10", "0", "0", "0"))
    assert code_of(await maker.do(order, "undo-finish")) == (409, "item_not_stocked")
    assert (await maker.change(screw | {"version": 2}, {"is_stocked": True})).status_code == 200
    assert (await maker.done(order, "undo-finish"))["status"] == "in_progress"


# ---- who may do what


async def test_ac_mfg_19_without_costs(maker):
    table, top, *_ = await maker.table()
    await maker.lot(top, "10")
    order = await maker.made(table)
    warehouse = await maker.member("warehouse")
    seen = await maker.get(f"{MADE}/{order['id']}", warehouse)
    assert "costs" not in seen
    assert not any("cost" in one for one in [*seen["parts"], *seen["operations"]])
    refused = await maker.change(order, {"quantity": "5"}, warehouse, path=MADE)
    assert code_of(refused) == FORBIDDEN
    assert code_of(await maker.make(table, person=warehouse)) == FORBIDDEN
    body = {"quantity": "10", "location_id": maker.main}
    finished = await maker.do(order, "finish", body, warehouse)
    assert finished.status_code == 200 and "cost" not in finished.text
    sales = await maker.member("sales")
    assert code_of(await maker.do(finished.json(), "undo-finish", person=sales)) == FORBIDDEN
    planner = await maker.member("planning")
    assert (await maker.make(table, person=planner)).status_code == 201


async def test_another_company(maker):
    table, *_ = await maker.table()
    order = await maker.made(table)
    other, bob = await maker.api.company("B", BOB)
    assert (await bob.inside(other, "GET", MADE)).json()["total"] == 0
    assert (await bob.inside(other, "GET", f"{MADE}/{order['id']}")).status_code == 404
    body = {"item_id": table["id"], "quantity": "1", "due_on": soon(1)}
    assert code_of(await bob.inside(other, "POST", MADE, body)) == WRONG
