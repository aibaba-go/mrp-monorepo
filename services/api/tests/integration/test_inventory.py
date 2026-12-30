"""Locations, lots, write-offs, counting and the ledger (FR-INV)."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.clock import local_today
from app.core.tenancy import company_scope
from app.modules.inventory import repository
from tests.integration.conftest import UNKNOWN_ID, Person, code_of
from tests.integration.test_imports import Loader
from tests.integration.test_items import ANN, BOB, FORBIDDEN, WRONG
from tests.integration.test_purchasing import Buyers

LOTS, PLACES, OFFS, COUNTS = "/lots", "/locations", "/write-offs", "/stock-counts"
NOT_ENOUGH = (409, "insufficient_stock")


def day(days_ago: int = 0) -> str:
    return (local_today() - timedelta(days=days_ago)).isoformat()


class Store(Loader, Buyers):
    main: str = ""

    async def place(self, code: str = "General") -> str:
        response = await self.send("POST", PLACES, {"code": code})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def lot(self, item: dict, quantity: str = "100", cost: str | None = "5", **more) -> dict:
        body = {"item_id": item["id"], "location_id": self.main, "quantity": quantity}
        body |= {"unit_cost": cost} if cost is not None else {}
        response = await self.send("POST", LOTS, body | more)
        assert response.status_code == 201, response.text
        return response.json()

    async def see(self, lot: dict) -> dict:
        return await self.get(f"{LOTS}/{lot['id']}")

    async def move(self, lot: dict, quantity: str, place: str, person=None):
        body = {"quantity": quantity, "location_id": place}
        return await self.send("POST", f"{LOTS}/{lot['id']}/move", body, person)

    async def off(self, lot: dict, quantity: str, kind: str = "damaged", person=None, **more):
        body = {"lot_id": lot["id"], "quantity": quantity, "kind": kind, **more}
        return await self.send("POST", OFFS, body, person)

    async def undo(self, write_off: dict, person=None):
        return await self.send("POST", f"{OFFS}/{write_off['id']}/undo", None, person)

    async def cancel(self, lot: dict, person=None):
        version = f'"{lot.get("version", 1)}"'
        path = f"{LOTS}/{lot['id']}/cancel"
        return await self.send("POST", path, None, person, If_Match=version)

    async def count(self, item: dict, on_hand: str, counted: str, person=None, **more):
        body = {"item_id": item["id"], "location_id": self.main, "on_hand": on_hand}
        return await self.send("POST", COUNTS, body | {"counted": counted} | more, person)

    async def moves(self, query: str = "", person: Person | None = None) -> list[dict]:
        """The newest last."""
        return (await self.get(f"/stock-moves?sort=at&page_size=200&{query}", person))["items"]

    async def stock(self, query: str = "") -> dict[str, tuple[str, str]]:
        rows = (await self.get(f"/stock?{query}"))["items"]
        return {row["name"]: (row["on_hand"], row["value"]) for row in rows}


async def is_consistent(store: Store) -> None:
    """INV-02, INV-04 and INV-05 of every lot."""
    wrong = await store.api.sql(
        """
        SELECT lot.code FROM mrp.lot
        LEFT JOIN (SELECT lot_id, sum(quantity) AS quantity, sum(value) AS value
                   FROM mrp.stock_move GROUP BY 1) AS moved ON moved.lot_id = lot.id
        LEFT JOIN (SELECT lot_id, sum(quantity) AS quantity FROM mrp.write_off
                   WHERE status = 'valid' GROUP BY 1) AS gone ON gone.lot_id = lot.id
        WHERE moved.quantity IS DISTINCT FROM
            CASE status WHEN 'canceled' THEN 0 ELSE lot.quantity - quantity_consumed END
          OR moved.value IS DISTINCT FROM remaining_value
          OR coalesce(gone.quantity, 0) <> quantity_consumed
        """
    )
    assert wrong == []


@pytest.fixture
async def store(api):
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Store(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    yield one
    await is_consistent(one)


# ---- lots


async def test_ac_inv_17_opening_stock(store):
    top = await store.bought()
    lot = await store.lot(top)
    assert (lot["code"], lot["remaining"], lot["value"]) == ("L00001", "100", "500")
    assert (lot["location_code"], lot["source"], lot["unit_name"]) == ("MAIN", "manual", "pcs")
    [move] = await store.moves(f"lot_id={lot['id']}")
    assert (move["quantity"], move["value"], move["reason"]) == ("100", "500", "manual")
    assert (move["balance"], move["actor_name"], move["location_code"]) == ("100", "Ann", "MAIN")
    [entry] = await store.log("kind=lot")
    assert (entry["action"], entry["record_name"]) == ("create", "L00001")
    assert entry["changes"]["unit_cost"] is None and entry["changes"]["quantity"] == [None, "100"]


async def test_wrong_values_name_their_field(store):
    top = await store.bought()
    body = {"item_id": top["id"], "location_id": store.main, "quantity": "1"}
    for field, value, reason in (
        ("quantity", "0", "validation_error"),
        ("quantity", "1.23456", "validation_error"),
        ("unit_cost", "-1", "validation_error"),
        ("received_on", day(-1), "in_future"),
        ("received_on", "0001-01-01", "validation_error"),
        ("item_id", UNKNOWN_ID, "validation_error"),
        ("location_id", UNKNOWN_ID, "validation_error"),
    ):
        refused = await store.send("POST", LOTS, body | {field: value})
        assert code_of(refused) == (422, reason) and refused.json()["fields"] == [field]
    await store.lot(top, code="X-1")
    refused = await store.send("POST", LOTS, body | {"code": "X-1"})
    assert code_of(refused) == (409, "number_taken")
    huge = await store.lot(top, "99999999999999", "999999999999")
    assert (await store.off(huge, "1")).status_code == 201


async def test_ac_inv_18_what_cannot_be_kept(store):
    draft = await store.add("Draft", state="draft")
    service = await store.add("Service", is_stocked=False)
    gone = await store.add("Gone")
    await store.delete(gone)
    for item, answer in (
        (draft, (422, "item_is_draft")),
        (service, (422, "item_not_stocked")),
        (gone, (409, "uses_deleted")),
    ):
        body = {"item_id": item["id"], "location_id": store.main, "quantity": "1"}
        assert code_of(await store.send("POST", LOTS, body)) == answer


async def test_ac_inv_19_entered_by_mistake(store):
    top = await store.bought()
    lot = await store.lot(top)
    canceled = (await store.cancel(lot)).json()
    assert (canceled["status"], canceled["remaining"], canceled["value"]) == ("canceled", "0", "0")
    assert [m["quantity"] for m in await store.moves()] == ["100", "-100"]
    assert code_of(await store.cancel(canceled)) == (409, "wrong_status")
    refused = await store.change(canceled, {"unit_cost": "9"}, path=LOTS)
    assert code_of(refused) == (409, "wrong_status")
    assert code_of(await store.off(canceled, "1")) == NOT_ENOUGH
    used = await store.lot(top)
    await store.off(used, "1")
    assert code_of(await store.cancel(await store.see(used))) == (409, "lot_in_use")
    split = await store.lot(top)
    part = (await store.move(split, "1", await store.place())).json()
    for one in (await store.see(split), part):  # goods never vanish as an entry of their own
        assert code_of(await store.cancel(one)) == (409, "lot_in_use")
    stale = await store.lot(top)
    await store.change(stale, {"notes": "x"}, path=LOTS)
    assert code_of(await store.cancel(stale)) == (409, "version_conflict")


async def test_ac_inv_20_without_a_cost(store):
    top, vendor = await store.bought(), await store.vendor()
    await store.term(top, vendor, "8")
    first = await store.lot(top, "10", None)
    await store.lot(top, "10", "10")
    third = await store.lot(top, "5", None)
    assert (first["unit_cost"], third["unit_cost"]) == ("8", "9")
    unknown = await store.lot(await store.bought("Leg"), "5", None)
    assert unknown["unit_cost"] == "0"


async def test_ac_inv_21_a_cost_is_corrected(store):
    lot = await store.lot(await store.bought())
    gone = (await store.off(lot, "40")).json()
    assert gone["value"] == "200"
    changed = await store.change(await store.see(lot), {"unit_cost": "6"}, path=LOTS)
    assert (changed.json()["remaining"], changed.json()["value"]) == ("60", "360")
    move = (await store.moves())[-1]
    assert (move["quantity"], move["value"], move["reason"]) == ("0", "60", "revaluation")
    [kept] = (await store.get(OFFS))["items"]
    assert kept["value"] == "200"
    assert (await store.log("kind=lot"))[0]["changes"] == {"unit_cost": None}
    # what comes back costs what the others cost now
    await store.undo(gone)
    assert (await store.see(lot))["value"] == "600"
    # nothing changes without a change
    same = await store.see(lot)
    assert (await store.change(same, {"unit_cost": "6"}, path=LOTS)).json() == same


# ---- moving


async def test_ac_inv_07_a_part_is_moved(store):
    lot = await store.lot(await store.bought(), "300", received_on=day(3), notes="Batch 7")
    await store.off(lot, "100")
    general = await store.place()
    part = (await store.move(lot, "50", general)).json()
    assert (part["code"], part["remaining"], part["value"]) == ("L00002", "50", "250")
    assert (part["split_from_code"], part["location_code"]) == ("L00001", "General")
    assert (part["received_at"], part["notes"]) == (lot["received_at"], "Batch 7")
    assert (await store.see(lot))["remaining"] == "150"
    moved = [m for m in await store.moves() if m["reason"] == "relocation"]
    assert [(m["quantity"], m["location_code"]) for m in moved] == [
        ("-50", "MAIN"),
        ("50", "General"),
    ]
    names = [(e["action"], e["record_name"]) for e in await store.log("kind=lot")]
    assert names[:2] == [("create", "L00002"), ("update", "L00001 Table top")]


async def test_ac_inv_22_all_of_it_is_moved(store):
    top = await store.bought()
    lot, general = await store.lot(top, "200"), await store.place()
    refused = await store.move(lot, "201", general)
    assert code_of(refused) == NOT_ENOUGH
    assert refused.json()["details"] == {"left": "200"}
    assert refused.json()["fields"] == ["quantity"]
    assert code_of(await store.move(lot, "1", store.main)) == (422, "same_location")
    moved = (await store.move(lot, "200", general)).json()
    assert (moved["code"], moved["location_code"]) == ("L00001", "General")
    assert await store.stock(f"location_id={general}") == {"Table top": ("200", "1000")}
    assert await store.stock(f"location_id={store.main}") == {}


async def test_the_same_press_moves_once(store):
    lot, general = await store.lot(await store.bought()), await store.place()
    body, key = {"quantity": "30", "location_id": general}, "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a11"
    path = f"{LOTS}/{lot['id']}/move"
    first, second = [await store.send("POST", path, body, Idempotency_Key=key) for _ in range(2)]
    assert first.json() == second.json()
    assert (await store.see(lot))["remaining"] == "70"


# ---- write-offs


async def test_ac_inv_23_written_off_and_undone(store):
    lot = await store.lot(await store.bought())
    gone = (await store.off(lot, "30", note="Fell down")).json()
    assert (gone["code"], gone["value"], gone["kind"]) == ("WO00001", "150", "damaged")
    assert (await store.see(lot))["remaining"] == "70"
    back = await store.undo(gone)
    assert back.json()["status"] == "canceled"
    seen = await store.see(lot)
    assert (seen["remaining"], seen["value"]) == ("100", "500")
    moves = await store.moves()
    assert [(m["quantity"], m["document_code"]) for m in moves] == [
        ("100", None),
        ("-30", "WO00001"),
        ("30", "WO00001"),
    ]
    assert code_of(await store.undo(gone)) == (409, "wrong_status")
    refused = await store.off(lot, "1", "other")
    assert code_of(refused) == (422, "reason_required") and refused.json()["fields"] == ["note"]
    assert code_of(await store.off(lot, "1", "count")) == WRONG


async def test_ac_inv_24_more_than_there_is(store):
    lot = await store.lot(await store.bought(), "70")
    refused = await store.off(lot, "80")
    assert code_of(refused) == NOT_ENOUGH and refused.json()["details"] == {"left": "70"}
    assert await store.see(lot) == lot and len(await store.moves()) == 1


async def test_ac_inv_25_two_at_the_same_moment(store):
    lot = await store.lot(await store.bought())
    results = await asyncio.gather(*(store.off(lot, "60") for _ in range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    [refused] = [r for r in results if r.status_code == 409]
    assert refused.json()["details"] == {"left": "40"}


async def test_many_at_once_do_not_block_each_other(store):
    """Moves, write-offs and counts of the same goods (A-01)."""
    top, general = await store.bought(), await store.place()
    lots = [await store.lot(top) for _ in range(3)]
    work = [store.move(lot, "10", general) for lot in lots]
    work += [store.off(lot, "5") for lot in reversed(lots)]
    work += [store.count(top, "300", "299") for _ in range(2)]
    results = await asyncio.gather(*work)
    assert {r.status_code for r in results[:6]} == {201}
    assert {r.status_code for r in results[6:]} <= {201, 409}


async def test_ac_inv_26_nothing_is_left_over(store):
    lot = await store.lot(await store.bought(), "3", "33.333333")
    assert lot["value"] == "100"
    values = [(await store.off(lot, "1")).json()["value"] for _ in range(3)]
    assert values == ["33.33", "33.33", "33.34"]
    assert (await store.see(lot))["value"] == "0"


async def test_goods_come_back_although_their_place_was_deleted(store):
    top, general = await store.bought(), await store.place()
    lot = await store.lot(top, location_id=general)
    gone = (await store.off(lot, "100")).json()
    [place] = [p for p in await store.get(PLACES) if p["code"] == "General"]
    assert (await store.delete(place, path=PLACES)).status_code == 204
    other = await store.place()  # another one with its number
    assert (await store.undo(gone)).json()["status"] == "canceled"
    assert (await store.see(lot))["location_code"] == "General"
    assert await store.stock(f"location_id={other}") == {"Table top": ("100", "500")}
    # and without another one it is there again
    gone = (await store.off(lot, "100")).json()
    [place] = [p for p in await store.get(PLACES) if p["code"] == "General"]
    assert (await store.delete(place, path=PLACES)).status_code == 204
    assert (await store.undo(gone)).status_code == 200
    assert {p["code"]: p["lots"] for p in await store.get(PLACES)} == {"General": 1, "MAIN": 0}
    assert (await store.log("kind=location"))[0]["action"] == "restore"


async def test_a_number_that_somebody_typed_meanwhile(store, monkeypatch):
    top, general = await store.bought(), await store.place()
    lot = await store.lot(top)
    for code in ("L00002", "L00003"):
        await store.lot(top, "1", code=code, location_id=general)

    async def not_yet(*_) -> bool:
        return False

    monkeypatch.setattr(repository, "lot_has_code", not_yet)
    assert code_of(await store.move(lot, "1", general)) == (409, "conflict")
    assert code_of(await store.count(top, "100", "101")) == (409, "conflict")
    assert (await store.see(lot))["remaining"] == "100"
    assert (await store.move(lot, "1", general)).json()["code"] == "L00004"


# ---- counting


async def test_ac_inv_27_less_than_expected(store):
    top = await store.bought()
    later = await store.lot(top, "30")
    earlier = await store.lot(top, "50", received_on=day(5))
    assert (await store.count(top, "80", "20", note="Year end")).json() == {"on_hand": "20"}
    assert [(await store.see(x))["remaining"] for x in (earlier, later)] == ["0", "20"]
    offs = (await store.get(f"{OFFS}?sort=code"))["items"]
    assert [(o["quantity"], o["kind"], o["note"]) for o in offs] == [
        ("50", "count", "Year end"),
        ("10", "count", "Year end"),
    ]


async def test_ac_inv_28_more_than_expected(store):
    top = await store.bought()
    await store.lot(top, "50", "6")
    assert (await store.count(top, "50", "53")).json() == {"on_hand": "53"}
    found = (await store.get(LOTS))["items"][0]
    assert (found["remaining"], found["unit_cost"], found["source"]) == ("3", "6", "count")
    assert (await store.count(top, "53", "54", unit_cost="7")).status_code == 201
    assert (await store.get(LOTS))["items"][0]["unit_cost"] == "7"
    # the first ever: nothing was there
    leg = await store.bought("Table leg")
    assert (await store.count(leg, "0", "9")).json() == {"on_hand": "9"}
    assert (await store.count(leg, "9", "9")).json() == {"on_hand": "9"}
    assert len(await store.moves(f"item_id={leg['id']}")) == 1


async def test_ac_inv_29_somebody_was_faster(store):
    top = await store.bought()
    lot = await store.lot(top, "50")
    await store.off(lot, "10")
    for counted in ("50", "49", "51"):
        refused = await store.count(top, "50", counted)
        assert code_of(refused) == (409, "stock_changed")
        assert refused.json()["details"] == {"on_hand": "40"}


async def test_the_same_count_twice(store):
    top = await store.bought()
    await store.lot(top, "50")
    key = "3e0c1a52-5f0c-4b2e-9c41-6b1f7a3f1a12"
    body = {"item_id": top["id"], "location_id": store.main, "on_hand": "50", "counted": "30"}
    for _ in range(2):
        done = await store.send("POST", COUNTS, body, Idempotency_Key=key)
        assert (done.status_code, done.json()) == (201, {"on_hand": "30"})
    assert len((await store.get(OFFS))["items"]) == 1


# ---- what there is and was


async def test_ac_inv_15_two_lots_of_an_item(store):
    top, leg = await store.bought(), await store.bought("Table leg")
    await store.lot(top, "20", "5")
    await store.lot(top, "30", "6")
    await store.lot(leg, "1", "2")
    page = await store.get("/stock")
    assert (page["total"], page["value"]) == (2, "282")
    first = page["items"][0]
    assert (first["on_hand"], first["value"], first["average_cost"]) == ("50", "280", "5.6")
    assert (await store.get("/stock?q=leg"))["value"] == "2"
    assert [r["name"] for r in (await store.get("/stock?sort=-value"))["items"]] == [
        "Table top",
        "Table leg",
    ]
    await store.bought("Varnish")
    assert "Varnish" not in await store.stock()
    assert (await store.stock("also_empty=true"))["Varnish"] == ("0", "0")
    assert await store.stock(f"item_id={leg['id']}") == {"Table leg": ("1", "2")}


async def test_ac_inv_16_a_lot_that_is_used_up(store):
    top = await store.bought()
    empty, five = await store.lot(top), await store.lot(top, "5")
    await store.off(empty, "100")

    async def codes(query: str) -> list[str]:
        return [lot["code"] for lot in (await store.get(f"{LOTS}?{query}"))["items"]]

    assert await codes("") == [five["code"]]
    assert await codes("state=used_up") == [empty["code"]]
    assert await codes("state=canceled") == []
    assert await codes("q=table&sort=value") == [five["code"]]
    assert await codes(f"location_id={UNKNOWN_ID}") == []


async def test_ac_inv_09_an_earlier_day(store):
    top = await store.bought()
    lot = await store.lot(top, "50", received_on=day(10))
    await store.off(lot, "10")
    assert await store.stock(f"on={day(11)}") == {}
    assert await store.stock(f"on={day(10)}") == {"Table top": ("50", "250")}
    assert await store.stock(f"on={day(1)}") == {"Table top": ("50", "250")}
    assert await store.stock(f"on={day()}") == {"Table top": ("40", "200")}
    refused = await store.send("GET", f"/stock?on={day(-1)}")
    assert code_of(refused) == (422, "in_future")


async def test_ac_inv_10_a_period(store):
    top = await store.bought()
    old = await store.lot(top, received_on=day(40))
    await store.lot(top, "20", received_on=day(2))
    await store.off(old, "30")
    await store.move(old, "10", await store.place())
    found = await store.get(f"/stock-movement?since={day(30)}&until={day()}")
    assert (found["start"], found["end"]) == ("500", "450")
    assert found["rows"] == [
        {"reason": "manual", "value_in": "100", "value_out": "0"},
        {"reason": "write_off", "value_in": "0", "value_out": "150"},
    ]
    before = await store.get(f"/stock-movement?since={day(50)}&until={day(30)}")
    assert (before["start"], before["end"]) == ("0", "500")
    refused = await store.send("GET", f"/stock-movement?since={day()}&until={day(1)}")
    assert code_of(refused) == WRONG
    ever = await store.get("/stock-movement?since=0001-01-01&until=9999-12-31")
    assert (ever["start"], ever["end"]) == ("0", "450")
    assert len(await store.moves("since=0001-01-01&until=9999-12-31")) == 5
    assert await store.stock("on=0001-01-01") == {}
    # each sum opens its moves
    [move] = await store.moves(f"reason=write_off&since={day(30)}&until={day()}")
    assert move["value"] == "-150"


async def test_ac_inv_11_the_ledger_adds_up(store):
    """Everything that can happen to a lot; the fixture compares each with its moves."""
    top, general = await store.bought(), await store.place()
    lot = await store.lot(top, "77.7777", "3.141593")
    gone = (await store.off(lot, "7.7")).json()
    part = (await store.move(lot, "33.3333", general)).json()
    await store.change(await store.see(part), {"unit_cost": "2.718282"}, path=LOTS)
    await store.undo(gone)
    await store.move(part, "33.3333", store.main)
    await store.count(top, "77.7777", "11.1")
    await store.count(top, "11.1", "12")
    assert await store.stock() == {"Table top": ("12", (await store.get("/stock"))["value"])}
    balances = [m["balance"] for m in await store.moves(f"item_id={top['id']}")]
    assert (balances[0], balances[-1]) == ("77.7777", "12")
    assert (await store.moves())[0]["balance"] is None  # of all items there is no sum


async def test_ac_inv_30_the_ledger_is_never_changed(store):
    await store.lot(await store.bought())
    app = store.api.apps[0].state.sessionmaker
    for statement in ("UPDATE mrp.stock_move SET quantity = 1", "DELETE FROM mrp.stock_move"):
        with company_scope(uuid.UUID(store.company.id)):
            async with app() as db:
                with pytest.raises(ProgrammingError, match="permission denied"):
                    await db.execute(text(statement))


# ---- locations


async def test_ac_inv_32_a_code_is_there_once(store):
    refused = await store.send("POST", PLACES, {"code": "MAIN"})
    assert code_of(refused) == (409, "number_taken") and refused.json()["fields"] == ["code"]
    await store.place()
    [general, _] = await store.get(PLACES)
    refused = await store.change(general, {"code": "MAIN"}, path=PLACES)
    assert code_of(refused) == (409, "number_taken")
    changed = await store.change(general, {"code": "A-01", "notes": "Left"}, path=PLACES)
    assert (changed.json()["code"], changed.json()["notes"]) == ("A-01", "Left")


async def test_ac_inv_33_a_place_with_goods_stays(store):
    general = await store.place()
    lot = await store.lot(await store.bought(), location_id=general)
    [place, _] = await store.get(PLACES)
    assert (place["code"], place["lots"]) == ("General", 1)
    refused = await store.delete(place, path=PLACES)
    assert code_of(refused) == (409, "in_use") and refused.json()["details"] == {"users": "L00001"}
    await store.move(lot, "100", store.main)
    assert (await store.delete(place, path=PLACES)).status_code == 204
    assert [p["code"] for p in await store.get(PLACES)] == ["MAIN"]
    assert code_of(await store.move(lot, "1", general)) == (409, "uses_deleted")
    await store.place()  # again


async def test_ac_inv_34_a_new_company_has_a_place(store):
    assert [p["code"] for p in await store.get(PLACES)] == ["MAIN"]


# ---- opening stock from a table


async def test_ac_inv_36_ac_inv_37_opening_stock_from_a_table(store):
    await store.bought()
    await store.bought("Table leg")
    table = "Item,Quantity,Unit cost,Received on\nTable top,100,5,{day}\nA00002,400,2,\nTabel,1,,\n"
    job = await store.load("stock", table.format(day=day(3)))
    assert job["counts"] == {"created": 2, "refused": 1}
    assert await store.reasons(job) == [(4, "item", "not_there")]
    assert await store.stock() == {"Table top": ("100", "500"), "Table leg": ("400", "800")}
    again = "Lot,Item,Quantity\nL00001,Table top,100\nL00002,A00002,400\n,Table leg,1\n"
    job = await store.load("stock", again)
    assert job["counts"] == {"created": 1, "unchanged": 2}
    job = await store.check("stock", "Lot,Item,Quantity\nL00001,Table top,99\n")
    assert await store.reasons(job) == [(2, "code", "number_taken")]
    # neither what was used nor what was moved makes another lot of it
    lot = (await store.get(f"{LOTS}?q=L00001"))["items"][0]
    await store.off(lot, "10")
    await store.move(lot, "30", await store.place())
    job = await store.check("stock", "Lot,Item,Quantity\nL00001,Table top,100\n")
    assert job["counts"] == {"unchanged": 1}
    twice = "Lot,Item,Quantity,Location\nX,Table top,1,MAIN\nX,Table top,1,MAIN\n"
    job = await store.check("stock", twice)
    assert await store.reasons(job) == [(3, "code", "line_twice")]
    kind = await store.get("/imports/kinds/stock")
    assert kind["identifies"] is None  # so that the item and the quantity are always asked for


async def test_places_of_a_table(store):
    await store.bought()
    table = "Item,Quantity,Location\nTable top,1,Shelf 1\nTable top,2,Shelf 1\n"
    job = await store.check("stock", table)
    assert await store.reasons(job) == [(2, "location", "not_there"), (3, "location", "not_there")]
    job = await store.load("stock", table, create_missing=True)
    assert job["counts"] == {"created": 2}
    # with two of them a table must say which
    job = await store.check("stock", "Item,Quantity\nTable top,1\n,1\n")
    assert await store.reasons(job) == [
        (2, "location", "cell_required"),
        (3, "item", "cell_required"),
    ]


# ---- rights


async def test_ac_inv_38_somebody_who_only_looks(store):
    top = await store.bought()
    lot = await store.lot(top)
    gone = (await store.off(lot, "1")).json()
    sales, general = await store.member("sales"), await store.place()
    assert (await store.get(LOTS, sales))["total"] == 1
    body = {"item_id": top["id"], "location_id": store.main, "quantity": "1"}
    for answer in (
        await store.send("POST", LOTS, body, sales),
        await store.move(lot, "1", general, sales),
        await store.off(lot, "1", person=sales),
        await store.count(top, "99", "98", sales),
        await store.cancel(lot, sales),
        await store.undo(gone, sales),
        await store.send("POST", PLACES, {"code": "X"}, sales),
    ):
        assert code_of(answer) == FORBIDDEN
    planner = await store.member("planning")
    assert (await store.off(lot, "1", person=planner)).status_code == 201
    assert code_of(await store.cancel(lot, planner)) == FORBIDDEN


async def test_ac_inv_39_somebody_who_sees_no_costs(store):
    top = await store.bought()
    lot = await store.lot(top)
    worker = await store.member("warehouse")
    await store.off(lot, "1", person=worker)
    body = {"item_id": top["id"], "location_id": store.main, "quantity": "1"}
    made = await store.send("POST", LOTS, body, worker)
    assert made.status_code == 201
    seen = [made.json(), await store.get("/stock", worker)]
    for path in ("/stock", LOTS, f"{LOTS}?q=L00001", OFFS, "/stock-moves"):
        seen += (await store.get(path, worker))["items"]
    for one in seen:
        assert not {"unit_cost", "value", "average_cost"} & one.keys(), one
    assert (await store.see(made.json()))["unit_cost"] == "5"
    assert code_of(await store.send("GET", f"{LOTS}?sort=value", None, worker)) == WRONG
    assert code_of(await store.send("GET", "/stock?sort=value", None, worker)) == WRONG
    assert code_of(await store.send("POST", LOTS, body | {"unit_cost": "1"}, worker)) == FORBIDDEN
    assert code_of(await store.count(top, "100", "101", worker, unit_cost="1")) == FORBIDDEN
    path = f"/stock-movement?since={day()}&until={day()}"
    assert code_of(await store.send("GET", path, None, worker)) == FORBIDDEN


async def test_ac_inv_40_another_company(store):
    top = await store.bought()
    lot = await store.lot(top)
    gone = (await store.off(lot, "1")).json()
    b, bob = await store.api.company("B", BOB)
    [place] = (await bob.inside(b, "GET", PLACES)).json()
    assert place["id"] != store.main
    for method, path, body in (
        ("GET", f"{LOTS}/{lot['id']}", None),
        ("POST", f"{LOTS}/{lot['id']}/move", {"quantity": "1", "location_id": place["id"]}),
        ("POST", OFFS, {"lot_id": lot["id"], "quantity": "1", "kind": "lost"}),
        ("POST", f"{OFFS}/{gone['id']}/undo", None),
    ):
        assert (await bob.inside(b, method, path, body)).status_code == 404
    body = {"item_id": top["id"], "location_id": place["id"], "quantity": "1"}
    assert (await bob.inside(b, "POST", LOTS, body)).json()["fields"] == ["item_id"]
    unit = (await bob.inside(b, "GET", "/units")).json()[0]["id"]
    group = (await bob.inside(b, "GET", "/item-groups")).json()[0]["id"]
    own = {"name": "Own", "unit_id": unit, "group_id": group}
    own = (await bob.inside(b, "POST", "/items", own)).json()
    body = {"item_id": own["id"], "location_id": store.main, "quantity": "1"}
    assert (await bob.inside(b, "POST", LOTS, body)).json()["fields"] == ["location_id"]
    for path in ("/stock", LOTS, OFFS, "/stock-moves"):
        assert (await bob.inside(b, "GET", path)).json()["total"] == 0


async def test_ac_inv_41_an_item_that_is_in_stock(store):
    top = await store.bought()
    lot = await store.lot(top)
    for refused in (await store.delete(top), await store.change(top, {"is_stocked": False})):
        assert code_of(refused) == (409, "in_use")
        assert refused.json()["details"] == {"users": "L00001"}
    refused = await store.change(top, {"unit_id": store.units["kg"]})
    assert code_of(refused) == (409, "unit_in_use")
    gone = (await store.off(lot, "100")).json()
    assert (await store.delete(top)).status_code == 204
    assert code_of(await store.undo(gone)) == (409, "uses_deleted")
    assert (await store.get(f"{LOTS}?state=used_up"))["items"][0]["item_name"] == "Table top"
