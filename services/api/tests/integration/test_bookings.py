"""Goods for customer orders (FR-INV-04, 05, 22, FR-SAL-04, 07, 13)."""

import asyncio

import pytest

from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_inventory import NOT_ENOUGH, PLACES, Store, is_consistent
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_orders import ORDERS, Seller, day, same_lines

WRONG_STATUS = (409, "wrong_status")


class Keeper(Seller, Store):
    async def confirmed(self, *lines: dict, **terms) -> dict:
        terms.setdefault("customer", await self.customer(f"C{len(await self.codes())}"))
        return await self.acted(await self.order(*lines, **terms), "confirm")

    async def book(self, order: dict, person=None, **body) -> dict:
        response = await self.send("POST", f"{ORDERS}/{order['id']}/book", body, person)
        assert response.status_code == 200, response.text
        return response.json()

    async def pick(self, order: dict, lot: dict, quantity: str, person=None, line: int = 0, **more):
        body = {"line_id": order["lines"][line]["id"], "lot_id": lot["id"], "quantity": quantity}
        return await self.send("POST", f"{ORDERS}/{order['id']}/bookings", body, person, **more)

    async def release(self, order: dict, person=None, **body):
        return await self.send("POST", f"{ORDERS}/{order['id']}/release", body, person)

    async def shown(self, order: dict) -> dict:
        return await self.get(f"{ORDERS}/{order['id']}")

    async def goods(self, order: dict) -> list[tuple]:
        """(state, booked, missing) of each line"""
        lines = (await self.shown(order))["lines"]
        return [(line["goods"], line["booked"], line["missing"]) for line in lines]

    async def level(self, item: dict) -> tuple[str, str, str, str]:
        [row] = (await self.get(f"/stock?item_id={item['id']}&also_empty=true"))["items"]
        return row["on_hand"], row["booked"], row["missing"], row["available"]


async def bookings_fit(keeper: Keeper) -> None:
    """INV-03: no lot is promised twice; INV-07; the status of each order follows its goods, and
    nobody has more than was ordered."""
    wrong = await keeper.api.sql(
        """
        SELECT 'lot', code FROM mrp.lot WHERE (
            SELECT coalesce(sum(b.quantity), 0) FROM mrp.booking b WHERE b.lot_id = lot.id
          ) > CASE status WHEN 'canceled' THEN 0
            ELSE coalesce(expected_quantity, quantity - quantity_consumed) END
        UNION ALL
        SELECT 'item', b.id::text FROM mrp.booking b LEFT JOIN mrp.customer_order_line l
          ON l.id = b.line_id AND l.item_id = b.item_id AND l.order_id = b.order_id
          LEFT JOIN mrp.lot ON lot.id = b.lot_id
          WHERE l.id IS NULL OR lot.item_id <> b.item_id
        UNION ALL
        SELECT 'line', l.id::text FROM mrp.customer_order_line l WHERE quantity < (
            SELECT sum(b.quantity) FROM mrp.booking b WHERE b.line_id = l.id)
        UNION ALL
        SELECT 'covered', o.code FROM mrp.customer_order o WHERE o.status = 'confirmed'
          AND o.goods_booked <> (
            SELECT count(*) > 0 AND coalesce(bool_and(l.quantity <= (
                SELECT coalesce(sum(b.quantity), 0) FROM mrp.booking b
                WHERE b.line_id = l.id AND b.lot_id IS NOT NULL)), false)
            FROM mrp.customer_order_line l JOIN mrp.item i ON i.id = l.item_id AND i.is_stocked
            WHERE l.order_id = o.id)
        UNION ALL
        SELECT 'order', o.code FROM mrp.customer_order o WHERE o.status = 'confirmed'
          AND o.goods_ready <> (
            SELECT count(*) > 0 AND coalesce(bool_and(l.quantity <= (
                SELECT coalesce(sum(b.quantity), 0) FROM mrp.booking b
                JOIN mrp.lot ON lot.id = b.lot_id AND lot.expected_quantity IS NULL
                WHERE b.line_id = l.id)), false)
            FROM mrp.customer_order_line l JOIN mrp.item i ON i.id = l.item_id AND i.is_stocked
            WHERE l.order_id = o.id)
        UNION ALL
        SELECT 'idle', o.code FROM mrp.customer_order o JOIN mrp.booking b ON b.order_id = o.id
          WHERE o.status <> 'confirmed'
        UNION ALL
        SELECT 'state', o.code FROM mrp.customer_order o
          WHERE (o.goods_ready OR o.goods_booked) AND o.status <> 'confirmed'
        """
    )
    assert wrong == []


@pytest.fixture
async def keeper(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Keeper(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)
    await bookings_fit(one)


# ---- booking


async def test_ac_sal_02_all_goods_are_there(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "20")
    order = await keeper.confirmed(keeper.want(table, "5"))
    assert (order["status"], order["lines"][0]["goods"]) == ("confirmed", "not_booked")
    booked = await keeper.book(order)
    assert (booked["status"], booked["version"]) == ("ready", order["version"])
    [line] = booked["lines"]
    assert (line["goods"], line["booked"], line["missing"]) == ("ready", "5", "0")
    [kept] = line["bookings"]
    assert (kept["lot_code"], kept["location_code"], kept["quantity"]) == ("L00001", "MAIN", "5")
    assert await keeper.level(table) == ("20", "5", "0", "15")
    seen = await keeper.see(lot)
    assert (seen["remaining"], seen["booked"], seen["free"]) == ("20", "5", "15")
    [found] = await keeper.get(f"/lots/{lot['id']}/bookings")
    assert (found["order_code"], found["quantity"]) == ("CO00001", "5")
    [goods, status, *_] = await keeper.log("kind=customer_order")
    assert goods["changes"] == {"goods": [None, "Table: 5 / 5 pcs"]}
    assert (status["action"], status["changes"]) == ("status", {"status": ["confirmed", "ready"]})
    # again changes nothing
    assert await keeper.book(booked) == booked


async def test_ac_inv_05_ac_inv_42_ac_inv_47_the_oldest_first(keeper):
    table = await keeper.add("Table")
    later = await keeper.lot(table, "30")
    first = await keeper.lot(table, "50", received_on=day(-400))
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "60")))
    assert [(b["lot_id"], b["quantity"]) for b in order["lines"][0]["bookings"]] == [
        (first["id"], "50"),
        (later["id"], "10"),
    ]
    other = await keeper.confirmed(keeper.want(table, "100"))
    await keeper.book(other)
    assert await keeper.goods(other) == [("missing", "20", "80")]
    assert await keeper.level(table) == ("80", "80", "80", "-80")


async def test_ac_sal_03_a_part_is_there(keeper):
    table = await keeper.add("Table")
    await keeper.lot(table, "20")
    lines = [keeper.want(table, "50"), keeper.want()]
    order = await keeper.book(await keeper.confirmed(*lines))
    assert order["status"] == "confirmed"
    assert await keeper.goods(order) == [("missing", "20", "30"), (None, "0", "0")]
    [row] = (await keeper.get(ORDERS))["items"]
    assert (row["stocked_lines"], row["ready_lines"]) == (1, 0)


async def test_ac_inv_03_not_more_than_is_free(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table)
    await keeper.book(await keeper.confirmed(keeper.want(table, "35")))
    order = await keeper.confirmed(keeper.want(table, "90"))
    refused = await keeper.pick(order, lot, "80")
    assert code_of(refused) == (409, "not_free")
    assert refused.json()["details"] == {"free": "65"}
    assert await keeper.goods(order) == [("not_booked", "0", "0")]
    refused = await keeper.pick(order, lot, "101")
    assert code_of(refused) == NOT_ENOUGH and refused.json()["details"] == {"left": "100"}


async def test_ac_inv_04_two_at_the_same_moment(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "65")
    orders = [await keeper.confirmed(keeper.want(table, "40")) for _ in range(2)]
    results = await asyncio.gather(*(keeper.pick(one, lot, "40") for one in orders))
    assert sorted(r.status_code for r in results) == [201, 409]
    [refused] = [r for r in results if r.status_code == 409]
    assert refused.json()["details"] == {"free": "25"}


async def test_a_chosen_lot(keeper):
    table, leg = await keeper.add("Table"), await keeper.add("Leg")
    lots = [await keeper.lot(table, "10") for _ in range(2)]
    other = await keeper.lot(leg)
    order = await keeper.confirmed(keeper.want(table, "15"), keeper.want())
    key = "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a31"
    for _ in range(2):  # the same press
        done = await keeper.pick(order, lots[1], "4", Idempotency_Key=key)
        assert done.status_code == 201
    assert await keeper.goods(order) == [("not_booked", "4", "0"), (None, "0", "0")]
    refused = await keeper.pick(order, lots[0], "12")
    assert code_of(refused) == NOT_ENOUGH
    await keeper.pick(order, lots[1], "6")
    refused = await keeper.pick(order, lots[0], "6")
    assert code_of(refused) == (409, "more_than_ordered")
    assert refused.json()["details"] == {"open": "5"}
    for lot in (other, {"id": UNKNOWN_ID}):
        refused = await keeper.pick(order, lot, "1")
        assert code_of(refused) == WRONG and refused.json()["fields"] == ["lot_id"]
    assert code_of(await keeper.pick(order, lots[0], "1", line=1)) == (422, "item_not_stocked")
    assert code_of(await keeper.pick(order, lots[0], "0")) == WRONG
    # a gap gets smaller by what is chosen
    await keeper.off(lots[0], "10")
    await keeper.book(order)
    assert await keeper.goods(order) == [("missing", "10", "5"), (None, "0", "0")]


async def test_only_confirmed_orders_are_booked(keeper):
    table = await keeper.add("Table")
    draft = await keeper.order(keeper.want(table))
    assert code_of(await keeper.send("POST", f"{ORDERS}/{draft['id']}/book", {})) == WRONG_STATUS
    order = await keeper.acted(await keeper.acted(draft, "confirm"), "cancel")
    assert code_of(await keeper.release(order)) == WRONG_STATUS
    unknown = await keeper.send("POST", f"{ORDERS}/{UNKNOWN_ID}/book", {})
    assert unknown.status_code == 404


async def test_ac_sal_37_services_only(keeper):
    transport = await keeper.add("Transport", is_stocked=False)
    order = await keeper.confirmed(keeper.want(), keeper.want(transport))
    assert await keeper.book(order) == order
    assert order["status"] == "confirmed" and [x["goods"] for x in order["lines"]] == [None, None]


# ---- releasing


async def test_ac_inv_43_released_by_hand(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "10")
    first = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    second = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    released = (await keeper.release(first)).json()
    assert (released["status"], released["lines"][0]["goods"]) == ("confirmed", "not_booked")
    assert await keeper.goods(second) == [("missing", "0", "10")]
    assert await keeper.level(table) == ("10", "0", "10", "0")
    assert (await keeper.pick(second, lot, "10")).json()["status"] == "ready"


async def test_saving_another_order_does_not_take_what_was_released(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "10")
    first = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    second = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    await keeper.release(first)
    [line] = same_lines(second)
    changed = await keeper.edit(
        second, deliver_on=day(2), lines=[{**line, "description": "Oak", "quantity": "9"}]
    )
    assert changed.status_code == 200
    assert await keeper.goods(second) == [("missing", "0", "9")]
    assert (await keeper.see(lot))["free"] == "10"


async def test_one_line_or_one_booking_is_released(keeper):
    table, leg = await keeper.add("Table"), await keeper.add("Leg")
    for item in (table, table, leg):
        await keeper.lot(item, "10")
    order = await keeper.confirmed(keeper.want(table, "20"), keeper.want(leg, "10"))
    order = await keeper.book(order)
    booking = order["lines"][0]["bookings"][1]
    assert (await keeper.release(order, booking_id=booking["id"])).status_code == 200
    assert await keeper.goods(order) == [("not_booked", "10", "0"), ("ready", "10", "0")]
    assert code_of(await keeper.release(order, booking_id=booking["id"])) == WRONG
    await keeper.release(order, line_id=order["lines"][1]["id"])
    assert await keeper.goods(order) == [("not_booked", "10", "0"), ("not_booked", "0", "0")]
    assert code_of(await keeper.release(order, line_id=UNKNOWN_ID)) == WRONG
    assert (await keeper.book(order, line_id=order["lines"][1]["id"]))["lines"][1]["booked"] == "10"


async def test_ac_sal_38_a_draft_again(keeper):
    table = await keeper.add("Table")
    await keeper.lot(table, "10")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "5")))
    draft = await keeper.acted(order, "reopen")
    assert (draft["status"], draft["lines"][0]["booked"]) == ("draft", "0")
    assert await keeper.level(table) == ("10", "0", "0", "10")
    [entry, *_] = await keeper.log("kind=customer_order")
    assert entry["changes"]["status"] == ["ready", "draft"]
    assert entry["changes"]["goods"] == ["Table: 5 / 5 pcs", None]


# ---- goods arrive or become free


async def waiting_orders(keeper: Keeper, table: dict) -> tuple[dict, dict]:
    """20 for the 20th day, asked first; 10 for the 10th day, asked later."""
    first = await keeper.confirmed(keeper.want(table, "20"), deliver_on=day(20))
    second = await keeper.confirmed(keeper.want(table, "10", deliver_on=day(10)))
    return await keeper.book(first), await keeper.book(second)


async def test_ac_inv_06_the_most_urgent_first(keeper):
    table = await keeper.add("Table")
    first, second = await waiting_orders(keeper, table)
    whenever = await keeper.book(await keeper.confirmed(keeper.want(table, "1")))
    await keeper.lot(table, "25")
    assert await keeper.goods(second) == [("ready", "10", "0")]
    assert await keeper.goods(first) == [("missing", "15", "5")]
    assert await keeper.goods(whenever) == [("missing", "0", "1")]
    assert (await keeper.shown(second))["status"] == "ready"


async def test_who_gives_way_keeps_the_place_in_the_queue(keeper):
    table = await keeper.add("Table")
    await keeper.lot(table, "10")
    first = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    second = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    assert (await keeper.count(table, "10", "6", also_booked=True)).status_code == 201
    await keeper.lot(table, "5")
    assert await keeper.goods(first) == [("ready", "10", "0")]
    assert await keeper.goods(second) == [("missing", "1", "9")]


async def test_another_day_changes_who_is_first(keeper):
    table = await keeper.add("Table")
    first, second = await waiting_orders(keeper, table)
    assert (await keeper.edit(first, deliver_on=day(3))).status_code == 200
    await keeper.lot(table, "25")
    assert await keeper.goods(first) == [("ready", "20", "0")]
    assert await keeper.goods(second) == [("missing", "5", "5")]


async def test_ac_inv_44_a_canceled_order(keeper):
    table = await keeper.add("Table")
    await keeper.lot(table, "10")
    first = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    second = await keeper.book(await keeper.confirmed(keeper.want(table, "6")))
    await keeper.acted(first, "cancel")
    assert await keeper.goods(second) == [("ready", "6", "0")]
    assert (await keeper.shown(second))["status"] == "ready"
    assert await keeper.level(table) == ("10", "6", "0", "4")


async def test_ac_sal_36_goods_arrive_while_somebody_edits(keeper):
    table = await keeper.add("Table")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "30")))
    await keeper.lot(table, "30")
    saved = await keeper.edit(order, notes="Careful")
    assert saved.status_code == 200 and saved.json()["status"] == "ready"


async def test_found_goods_and_undone_write_offs_go_to_who_waits(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "10")
    gone = (await keeper.off(lot, "4")).json()
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "12")))
    assert await keeper.goods(order) == [("missing", "6", "6")]
    await keeper.undo(gone)
    assert await keeper.goods(order) == [("missing", "10", "2")]
    assert (await keeper.count(table, "10", "13")).status_code == 201
    assert (await keeper.shown(order))["status"] == "ready"
    assert await keeper.level(table) == ("13", "12", "0", "1")


# ---- the order changes


async def test_ac_sal_39_less_or_more_is_ordered(keeper):
    table = await keeper.add("Table")
    for _ in range(2):
        await keeper.lot(table, "10")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "15")))
    other = await keeper.book(await keeper.confirmed(keeper.want(table, "9")))
    [line] = same_lines(order)
    order = (await keeper.edit(order, lines=[{**line, "quantity": "12"}])).json()
    assert [b["quantity"] for b in order["lines"][0]["bookings"]] == ["10", "2"]
    assert (order["status"], await keeper.goods(other)) == ("ready", [("missing", "8", "1")])
    order = (await keeper.edit(order, lines=[{**line, "quantity": "16"}])).json()
    assert (order["status"], await keeper.goods(order)) == ("confirmed", [("missing", "12", "4")])
    # a line that goes gives everything back
    order = (await keeper.edit(order, lines=[keeper.want(table, "1")])).json()
    assert await keeper.goods(order) == [("not_booked", "0", "0")]
    assert (await keeper.shown(other))["status"] == "ready"


async def test_another_item_in_a_line(keeper):
    table, leg = await keeper.add("Table"), await keeper.add("Leg")
    await keeper.lot(table, "10")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "5")))
    changed = {**same_lines(order)[0], "item_id": leg["id"]}
    order = (await keeper.edit(order, lines=[changed])).json()
    assert (order["status"], await keeper.goods(order)) == ("confirmed", [("not_booked", "0", "0")])
    assert await keeper.level(table) == ("10", "0", "0", "10")


async def test_a_part_that_was_booked_by_hand_stays_a_part(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "10")
    order = await keeper.confirmed(keeper.want(table, "8"))
    order = (await keeper.pick(order, lot, "3")).json()
    [line] = same_lines(order)
    order = (await keeper.edit(order, lines=[{**line, "quantity": "9"}])).json()
    assert await keeper.goods(order) == [("not_booked", "3", "0")]
    order = (await keeper.edit(order, lines=[{**line, "quantity": "2"}])).json()
    assert (order["status"], await keeper.goods(order)) == ("ready", [("ready", "2", "0")])


# ---- the stock changes


async def test_booked_goods_are_not_written_off(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "10")
    await keeper.book(await keeper.confirmed(keeper.want(table, "7")))
    refused = await keeper.off(lot, "4")
    assert code_of(refused) == (409, "not_free") and refused.json()["details"] == {"free": "3"}
    assert (await keeper.off(lot, "3")).status_code == 201
    entered = await keeper.lot(table, "1")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "1")))
    assert code_of(await keeper.cancel(await keeper.see(entered))) == (409, "lot_in_use")
    await keeper.release(order)
    assert (await keeper.cancel(await keeper.see(entered))).status_code == 200


async def test_ac_inv_48_bookings_move_along(keeper):
    table = await keeper.add("Table")
    lot, general = await keeper.lot(table, "300"), await keeper.place()
    await keeper.off(lot, "100")
    urgent = await keeper.confirmed(keeper.want(table, "30"), deliver_on=day(1))
    later = await keeper.confirmed(keeper.want(table, "150"), deliver_on=day(9))
    for order in (later, urgent):
        await keeper.book(order)
    part = (await keeper.move(lot, "50", general)).json()  # 20 of them were free
    assert (part["booked"], part["free"]) == ("30", "20")
    [found] = await keeper.get(f"/lots/{part['id']}/bookings")
    assert (found["order_code"], found["needed_on"]) == (urgent["code"], day(1))
    assert (await keeper.see(lot))["free"] == "0"
    whole = (await keeper.move(part, "50", keeper.main)).json()
    assert (whole["booked"], whole["location_code"]) == ("30", "MAIN")
    assert (await keeper.shown(urgent))["status"] == "ready"


async def test_ac_inv_08_counted_less_than_is_booked(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table, "50")
    late = await keeper.book(
        await keeper.confirmed(keeper.want(table, "12"), deliver_on=day(9)),
    )
    soon = await keeper.book(
        await keeper.confirmed(keeper.want(table, "18"), deliver_on=day(2)),
    )
    refused = await keeper.count(table, "50", "25")
    assert code_of(refused) == (409, "stock_is_booked")
    assert refused.json()["details"] == {"booked": "5", "orders": late["code"]}
    assert (await keeper.see(lot))["remaining"] == "50"
    done = await keeper.count(table, "50", "25", also_booked=True)
    assert done.json() == {"on_hand": "25"}
    assert await keeper.goods(late) == [("missing", "7", "5")]
    assert await keeper.goods(soon) == [("ready", "18", "0")]
    assert (await keeper.shown(late))["status"] == "confirmed"


async def test_goods_elsewhere_replace_what_was_not_there(keeper):
    table, general = await keeper.add("Table"), await keeper.place()
    await keeper.lot(table, "10")
    order = await keeper.book(await keeper.confirmed(keeper.want(table, "10")))
    await keeper.lot(table, "10", location_id=general)
    assert (await keeper.count(table, "10", "0", also_booked=True)).status_code == 201
    shown = await keeper.shown(order)
    assert shown["status"] == "ready"
    assert [b["location_code"] for b in shown["lines"][0]["bookings"]] == ["General"]


async def test_an_item_that_orders_wait_for_stays_in_stock(keeper):
    table = await keeper.add("Table")
    order = await keeper.book(await keeper.confirmed(keeper.want(table)))
    refused = await keeper.change(table, {"is_stocked": False})
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": order["code"]}


async def test_an_item_that_begins_or_ends_to_be_stocked(keeper):
    table, extra = await keeper.add("Table"), await keeper.add("Cover", is_stocked=False)
    await keeper.lot(table, "5")
    order = await keeper.confirmed(keeper.want(table, "5"), keeper.want(extra, "1"))
    assert (await keeper.book(order))["status"] == "ready"
    extra = (await keeper.change(extra, {"is_stocked": True})).json()
    assert (await keeper.shown(order))["status"] == "confirmed"
    assert await keeper.codes("status=ready") == []
    assert (await keeper.change(extra, {"is_stocked": False})).status_code == 200
    assert (await keeper.shown(order))["status"] == "ready"
    assert await keeper.codes("status=ready") == [order["code"]]
    assert await keeper.codes("status=confirmed") == []


async def test_only_lots_with_something_free(keeper):
    table = await keeper.add("Table")
    for quantity in ("5", "9"):
        await keeper.lot(table, quantity)
    await keeper.book(await keeper.confirmed(keeper.want(table, "7")))
    [free] = (await keeper.get("/lots?state=bookable"))["items"]
    assert (free["code"], free["free"]) == ("L00002", "7")


async def test_the_stock_shows_what_is_promised(keeper):
    table, leg = await keeper.add("Table"), await keeper.add("Leg")
    await keeper.lot(leg, "3")
    await keeper.book(await keeper.confirmed(keeper.want(table, "5")))
    rows = (await keeper.get("/stock?sort=available"))["items"]
    assert [(r["name"], r["available"]) for r in rows] == [("Table", "-5"), ("Leg", "3")]
    [row] = (await keeper.get(f"/stock?location_id={keeper.main}"))["items"]
    assert (row["name"], row["missing"]) == ("Leg", "0")
    past = (await keeper.get(f"/stock?on={day(-1)}&also_empty=true"))["items"]
    assert past and all("booked" not in row for row in past)


# ---- all at once


async def test_everything_at_the_same_time(keeper):
    """A-01: whoever waits for goods, orders or items takes them in one order."""
    items = [await keeper.add(name) for name in ("Table", "Leg")]
    lots = [await keeper.lot(item, "30") for item in items]
    orders = [
        await keeper.confirmed(keeper.want(a, "8"), keeper.want(b, "8"), deliver_on=day(n))
        for n, (a, b) in enumerate([items, items[::-1]] * 3)
    ]
    for order in orders[:4]:
        await keeper.book(order)
    work = [keeper.send("POST", f"{ORDERS}/{one['id']}/book", {}) for one in orders]
    work += [keeper.act(one, "cancel") for one in orders[:2]]
    work += [keeper.release(one) for one in orders[2:4]]
    work += [keeper.off(lot, "1") for lot in lots]
    work += [keeper.count(item, "30", "29", also_booked=True) for item in items]
    work += [keeper.send("POST", "/lots", keeper_lot(keeper, item)) for item in items * 2]
    results = await asyncio.gather(*work)
    assert {r.status_code for r in results} <= {200, 201, 409}
    assert all(r.status_code == 201 for r in results[-4:])


def keeper_lot(keeper: Keeper, item: dict) -> dict:
    return {"item_id": item["id"], "location_id": keeper.main, "quantity": "4", "unit_cost": "1"}


# ---- rights


async def test_ac_inv_45_who_may_book(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table)
    order = await keeper.confirmed(keeper.want(table, "5"))
    for role in ("sales", "warehouse"):
        person = await keeper.member(role)
        assert (await keeper.book(order, person))["status"] == "ready"
        assert (await keeper.release(order, person)).status_code == 200
        assert (await keeper.pick(order, lot, "5", person)).status_code == 201
        await keeper.release(order)
    viewer = await keeper.member("viewer")
    for refused in (
        await keeper.send("POST", f"{ORDERS}/{order['id']}/book", {}, viewer),
        await keeper.release(order, viewer),
        await keeper.pick(order, lot, "5", viewer),
    ):
        assert code_of(refused) == FORBIDDEN


async def test_ac_inv_46_another_company(keeper):
    table = await keeper.add("Table")
    lot = await keeper.lot(table)
    order = await keeper.confirmed(keeper.want(table, "5"))
    b, bob = await keeper.api.company("B", BOB)
    for path, body in (("book", {}), ("release", {})):
        answer = await bob.inside(b, "POST", f"{ORDERS}/{order['id']}/{path}", body)
        assert answer.status_code == 404
    assert (await bob.inside(b, "GET", f"/lots/{lot['id']}/bookings")).status_code == 404
    unit = (await bob.inside(b, "GET", "/units")).json()[0]["id"]
    group = (await bob.inside(b, "GET", "/item-groups")).json()[0]["id"]
    own = {"name": "Own", "unit_id": unit, "group_id": group}
    own = (await bob.inside(b, "POST", "/items", own)).json()
    [place] = (await bob.inside(b, "GET", PLACES)).json()
    body = {"item_id": own["id"], "location_id": place["id"], "quantity": "9"}
    theirs = (await bob.inside(b, "POST", "/lots", body)).json()
    refused = await keeper.pick(order, theirs, "1")
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["lot_id"]
