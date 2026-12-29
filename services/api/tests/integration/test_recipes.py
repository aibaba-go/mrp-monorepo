"""Work centers, routings, BOMs and versions (FR-MFD, FR-ITM-06)."""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from tests.integration.conftest import code_of
from tests.integration.test_items import ANN, FORBIDDEN, WRONG, Office

CENTERS, ROUTINGS, BOMS = "/work-centers", "/routings", "/boms"


class Factory(Office):
    async def center(self, name: str = "Assembling", **more) -> dict:
        response = await self.send("POST", CENTERS, {"name": name, **more})
        assert response.status_code == 201, response.text
        return response.json()

    async def routing(self, item: dict, *operations: dict, **more) -> dict:
        body = {"item_id": item["id"], "operations": list(operations), **more}
        response = await self.send("POST", ROUTINGS, body)
        assert response.status_code == 201, response.text
        return response.json()

    def bom_body(self, item: dict, *lines: tuple, **more) -> dict:
        return {"item_id": item["id"], "lines": [line(*one) for one in lines], **more}

    async def bom(self, item: dict, *lines: tuple, **more) -> dict:
        response = await self.send("POST", BOMS, self.bom_body(item, *lines, **more))
        assert response.status_code == 201, response.text
        return response.json()

    async def part(self, name: str, unit: str = "pcs") -> dict:
        return await self.add(name, unit, source="purchased")

    async def tree(self, bom: dict, quantity: str = "10") -> list[tuple]:
        found = await self.get(f"/boms/{bom['id']}/tree?quantity={quantity}")
        return [(r["number"], r["item_name"], r["quantity"], r["unit_name"]) for r in found["rows"]]


def line(item: dict, quantity: str, sub_unit: str | None = None) -> dict:
    return {"item_id": item["id"], "quantity": quantity, "sub_unit": sub_unit}


def operation(center: dict, description: str = "Assemble", **more) -> dict:
    return {"work_center_id": center["id"], "description": description, **more}


@pytest.fixture
async def office(api) -> Factory:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    return Factory(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


async def millilitres(office: Factory) -> dict:
    [litre] = [unit for unit in await office.get("/units") if unit["name"] == "l"]
    body = {"conversions": [{"name": "ml", "quantity": "1000"}]}
    return (await office.change(litre, body, path="/units")).json()


async def tables(office: Factory) -> tuple[dict, dict, dict, dict, dict]:
    """The example factory: a wooden table and its parts."""
    await millilitres(office)
    top, leg = await office.part("Table top"), await office.part("Table leg")
    varnish, table = await office.part("Varnish", "l"), await office.add("Wooden table")
    bom = await office.bom(table, (top, "1"), (leg, "4"), (varnish, "500", "ml"))
    return table, top, leg, varnish, bom


# ---- work centers


async def test_ac_mfd_10_a_work_center(office):
    center = await office.center(hourly_rate="90")
    assert (center["code"], center["kind"], center["hourly_rate"]) == ("WCT00001", "work", "90")
    assert await office.get(CENTERS) == [center]
    refused = await office.send(
        "POST", CENTERS, {"name": "Dry", "kind": "wait", "hourly_rate": "1"}
    )
    assert code_of(refused) == (422, "not_applicable")
    refused = await office.send("POST", CENTERS, {"name": "Dry", "code": "WCT00001"})
    assert code_of(refused) == (409, "number_taken")


async def test_ac_mfd_11_a_work_center_in_use(office):
    center, table = await office.center(), await office.add("Table")
    routing = await office.routing(table, operation(center))
    refused = await office.delete(center, path=CENTERS)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "R00001 Table"}
    refused = await office.change(center, {"kind": "wait"}, path=CENTERS)
    assert code_of(refused) == (409, "in_use")
    assert (await office.change(center, {"name": "Assembly"}, path=CENTERS)).status_code == 200
    await office.delete(routing, path=ROUTINGS)
    [center] = await office.get(CENTERS)
    refused = await office.delete(center, path=CENTERS)
    assert code_of(refused) == (409, "in_use_by_deleted")
    unused = await office.center("Painting")
    assert (await office.delete(unused, path=CENTERS)).status_code == 204


# ---- routings


async def test_ac_mfd_12_a_routing(office):
    center, table = await office.center(), await office.add("Wooden table")
    routing = await office.routing(table, operation(center, setup_minutes="30", cycle_minutes="2"))
    assert (routing["code"], routing["name"], routing["item_name"]) == (
        "R00001",
        None,
        "Wooden table",
    )
    assert routing["revision"] == 1
    [only] = routing["operations"]
    assert (only["setup_minutes"], only["cycle_minutes"], only["capacity"]) == ("30", "2", "1")
    assert (only["fixed_cost"], only["work_center_name"]) == ("0", "Assembling")
    [listed] = (await office.get("/routings?q=wooden"))["items"]
    assert (listed["code"], listed["parts"]) == ("R00001", 1)


async def test_a_routing_needs_operations_and_a_product_that_is_made(office):
    center, table = await office.center(), await office.add("Table")
    top = await office.part("Table top")
    body = {"item_id": table["id"], "operations": []}
    assert code_of(await office.send("POST", ROUTINGS, body)) == WRONG
    body = {"item_id": top["id"], "operations": [operation(center)]}
    refused = await office.send("POST", ROUTINGS, body)
    assert code_of(refused) == (422, "not_applicable")
    body = {"item_id": table["id"], "operations": [operation(table)]}
    refused = await office.send("POST", ROUTINGS, body)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["operations"]


async def test_ac_mfd_13_waiting_has_only_a_time(office):
    dry, table = await office.center("Drying", kind="wait"), await office.add("Table")
    routing = await office.routing(table, operation(dry, "Dry", cycle_minutes="480"))
    assert routing["operations"][0]["kind"] == "wait"
    for field in ("setup_minutes", "fixed_cost"):
        body = {
            "item_id": table["id"],
            "operations": [operation(dry, cycle_minutes="1", **{field: "10"})],
        }
        refused = await office.send("POST", ROUTINGS, body)
        assert code_of(refused) == (422, "not_applicable")


async def test_ac_mfd_14_another_order(office):
    center, table = await office.center(), await office.add("Table")
    cut = operation(center, "Cut", fixed_cost="5")
    routing = await office.routing(table, cut, operation(center, "Assemble", variable_cost="2"))
    first, second = routing["operations"]
    changed = await office.change(routing, {"operations": [second, first]}, path=ROUTINGS)
    assert changed.json()["operations"] == [second, first]
    assert changed.json()["revision"] == 2
    again = await office.change(changed.json(), {"operations": [second, first]}, path=ROUTINGS)
    assert again.json() == changed.json()  # nothing has changed
    twice = await office.change(changed.json(), {"operations": [first, first]}, path=ROUTINGS)
    assert code_of(twice) == WRONG


async def test_ac_mfd_28_costs_that_somebody_does_not_see_stay(office):
    center, table = await office.center(hourly_rate="90"), await office.add("Table")
    routing = await office.routing(table, operation(center, fixed_cost="5", cycle_minutes="2"))
    permissions = ["items:read", "routings:read", "routings:update", "work_centers:read"]
    role = await office.send("POST", "/roles", {"name": "Clerk", "permissions": permissions})
    clerk = await office.member(role.json()["id"])
    seen = await office.get(f"/routings/{routing['id']}", clerk)
    assert "fixed_cost" not in seen["operations"][0]
    assert "hourly_rate" not in (await office.get(CENTERS, clerk))[0]
    faster = [{**seen["operations"][0], "cycle_minutes": "3"}]
    changed = await office.change(seen, {"operations": faster}, clerk, path=ROUTINGS)
    assert changed.status_code == 200 and "fixed_cost" not in changed.json()["operations"][0]
    [stored] = (await office.get(f"/routings/{routing['id']}"))["operations"]
    assert (stored["cycle_minutes"], stored["fixed_cost"]) == ("3", "5")
    dear = [{**faster[0], "fixed_cost": "6"}]
    refused = await office.change(changed.json(), {"operations": dear}, clerk, path=ROUTINGS)
    assert code_of(refused) == FORBIDDEN
    past = await office.get(f"/routings/{routing['id']}/versions/1", clerk)
    assert "fixed_cost" not in past["operations"][0]
    past = await office.get(f"/routings/{routing['id']}/versions/1")
    assert past["operations"][0]["fixed_cost"] == "5"


async def test_costs_do_not_get_lost_without_the_right_to_change_them(office):
    center, dry = await office.center(hourly_rate="90"), await office.center("Dry", kind="wait")
    table = await office.add("Table")
    routing = await office.routing(table, operation(center, fixed_cost="5"))
    permissions = ["routings:read", "routings:update", "work_centers:read", "work_centers:update"]
    role = await office.send("POST", "/roles", {"name": "Clerk", "permissions": permissions})
    clerk = await office.member(role.json()["id"])
    path = f"/routings/{routing['id']}"
    seen = await office.get(path, clerk)
    waits = {"id": seen["operations"][0]["id"], **operation(dry)}
    refused = await office.change(seen, {"operations": [waits]}, clerk, path=ROUTINGS)
    assert code_of(refused) == FORBIDDEN
    unused = await office.center("Painting", hourly_rate="80")
    refused = await office.change(unused, {"kind": "wait"}, clerk, path=CENTERS)
    assert code_of(refused) == FORBIDDEN
    # an old version again: the operations are others now
    again = [operation(center, fixed_cost="5", variable_cost="0", cycle_minutes="1")]
    newer = (await office.change(routing, {"operations": again}, path=ROUTINGS)).json()
    refused = await office.change(newer, {"operations": seen["operations"]}, clerk, path=ROUTINGS)
    assert code_of(refused) == (409, "conflict")
    assert (await office.get(path))["operations"][0]["fixed_cost"] == "5"


async def test_ac_mfd_29_the_log_has_no_costs(office):
    center = await office.center(hourly_rate="90")
    await office.change(center, {"hourly_rate": "95"}, path=CENTERS)
    entries = await office.log("kind=work_center")
    assert [entry["changes"]["hourly_rate"] for entry in entries] == [None, None]


# ---- BOMs


async def test_ac_mfd_15_a_bom(office):
    table, *_, varnish, bom = await tables(office)
    assert (bom["code"], bom["name"], bom["item_name"]) == ("BO00001", None, "Wooden table")
    assert [(li["item_name"], li["quantity"], li["sub_unit"]) for li in bom["lines"]] == [
        ("Table top", "1", None),
        ("Table leg", "4", None),
        ("Varnish", "500", "ml"),
    ]
    refused = await office.send("POST", BOMS, office.bom_body(table, (varnish, "1", "cl")))
    assert code_of(refused) == (422, "unknown_unit")
    # the unit of the item itself is no unit of its own
    second = await office.bom(table, (varnish, "1", "l"))
    assert second["lines"][0]["sub_unit"] is None
    [entry] = await office.log(f"kind=bom&q={bom['code']}")
    assert entry["changes"]["product"] == [None, "A00004 Wooden table"]


async def test_ac_mfd_16_no_quantity(office):
    table, top, *_ = await tables(office)
    for quantity in ("0", "-1", "0.00001"):
        refused = await office.send("POST", BOMS, office.bom_body(table, (top, quantity)))
        assert code_of(refused) == WRONG and refused.json()["fields"] == ["quantity"]
    assert code_of(await office.send("POST", BOMS, office.bom_body(table))) == WRONG


async def test_ac_mfd_17_routings_of_the_same_product(office):
    table, top, *_, bom = await tables(office)
    center, chair = await office.center(), await office.add("Chair")
    other = await office.routing(chair, operation(center))
    own = await office.routing(table, operation(center))
    refused = await office.change(bom, {"routing_ids": [other["id"]]}, path=BOMS)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["routing_ids"]
    changed = (await office.change(bom, {"routing_ids": [own["id"]]}, path=BOMS)).json()
    assert changed["routings"] == [{"id": own["id"], "code": "R00002", "name": "Wooden table"}]
    assert changed["revision"] == 2


async def test_ac_mfd_02_a_loop(office):
    leg, table = await office.add("Table leg"), await office.add("Wooden table")
    await office.bom(table, (leg, "4"))
    refused = await office.send("POST", BOMS, office.bom_body(leg, (table, "1")))
    assert code_of(refused) == (409, "bom_loop")
    path = "Table leg → Wooden table → Table leg"
    assert refused.json()["details"] == {"path": path}
    assert (await office.get(f"/boms?item_id={leg['id']}"))["total"] == 0
    refused = await office.send("POST", BOMS, office.bom_body(leg, (leg, "1")))
    assert refused.json()["details"] == {"path": "Table leg → Table leg"}


async def test_a_loop_over_three_levels_and_by_restoring(office):
    a, b, c = [await office.add(name) for name in "abc"]
    first = await office.bom(a, (b, "1"))
    await office.bom(b, (c, "1"))
    refused = await office.send("POST", BOMS, office.bom_body(c, (a, "1")))
    assert refused.json()["details"] == {"path": "c → a → b → c"}
    assert (await office.delete(first, path=BOMS)).status_code == 204
    await office.bom(c, (a, "1"))
    first = await office.get(f"/boms/{first['id']}")
    refused = await restore(office, first)
    assert refused.json()["details"] == {"path": "a → b → c → a"}
    assert (await office.get(f"/boms/{first['id']}"))["deleted"]


async def restore(office: Factory, record: dict, path: str = BOMS):
    version = f'"{record["version"]}"'
    return await office.send("POST", f"{path}/{record['id']}/restore", If_Match=version)


async def test_ac_mfd_18_two_halves_of_a_loop(office):
    for n in range(5):
        a, b = await office.add(f"a{n}"), await office.add(f"b{n}")
        both = await asyncio.gather(
            office.send("POST", BOMS, office.bom_body(a, (b, "1"))),
            office.send("POST", BOMS, office.bom_body(b, (a, "1"))),
        )
        assert sorted(answer.status_code for answer in both) == [201, 409]


async def test_ac_mfd_19_all_levels(office):
    wood, leg = await office.part("Wood", "kg"), await office.add("Table leg")
    table = await office.add("Wooden table")
    legs = await office.bom(leg, (wood, "0.5"))
    bom = await office.bom(table, (leg, "4"), (wood, "1"))
    rows = [
        ("1", "Table leg", "40", "pcs"),
        ("1.1", "Wood", "20", "kg"),
        ("2", "Wood", "10", "kg"),
    ]
    assert await office.tree(bom) == rows
    found = await office.get(f"/boms/{bom['id']}/tree?quantity=10")
    assert (found["rows"][0]["bom_code"], found["more"]) == ("BO00001", False)
    # the first by number counts; one that is bought has no levels below
    await office.bom(leg, (wood, "9"), code="BO99999")
    assert await office.tree(bom) == rows
    await office.delete(legs, path=BOMS)
    assert ("1.1", "Wood", "360", "kg") in await office.tree(bom)
    leg = await office.get(f"/items/{leg['id']}")
    await office.change(leg, {"source": "purchased"})
    assert await office.tree(bom) == [rows[0], ("2", "Wood", "10", "kg")]


async def test_ac_mfd_20_units_in_the_tree(office):
    *_, bom = await tables(office)
    assert (await office.tree(bom))[2] == ("3", "Varnish", "5", "l")
    assert (await office.tree(bom, "0.001"))[2] == ("3", "Varnish", "0.0005", "l")
    refused = await office.send("GET", f"/boms/{bom['id']}/tree?quantity=0")
    assert code_of(refused) == WRONG


async def test_a_tree_has_an_end(office):
    """Ten parts, each made of ten of the next, five levels: more than anybody reads."""
    below = await office.part("Bolt")
    for level in range(5):
        item = await office.add(f"Level {level}")
        bom = await office.bom(item, *[(below, "99999999999999")] * 10)
        below = item
    found = await office.get(f"/boms/{bom['id']}/tree?quantity=99999999999999")
    assert (len(found["rows"]), found["more"]) == (2000, True)


async def test_ac_mfd_06_replace_a_part(office):
    _, _, leg, varnish, bom = await tables(office)
    oil = await office.part("Oil", "l")
    body = {
        "old_item_id": varnish["id"],
        "new_item_id": oil["id"],
        "factor": "2",
        "bom_ids": [bom["id"]],
    }
    answer = await office.send("POST", "/boms/replace-part", body)
    assert answer.json() == {"boms": 1}
    changed = await office.get(f"/boms/{bom['id']}")
    assert changed["revision"] == 2
    last = changed["lines"][2]
    assert (last["item_name"], last["quantity"], last["sub_unit"]) == ("Oil", "1", None)
    assert (await office.send("POST", "/boms/replace-part", body)).json() == {"boms": 0}
    tiny = body | {"old_item_id": leg["id"], "factor": "0.00001"}
    assert code_of(await office.send("POST", "/boms/replace-part", tiny)) == (422, "too_small")
    same = body | {"old_item_id": oil["id"]}
    assert code_of(await office.send("POST", "/boms/replace-part", same)) == WRONG


async def test_ac_mfd_21_all_or_none(office):
    bolt, frame = await office.part("Bolt"), await office.add("Frame")
    table = await office.add("Table")
    frames = await office.bom(frame, (bolt, "4"))
    of_table = await office.bom(table, (bolt, "2"), (frame, "1"))
    body = {
        "old_item_id": bolt["id"],
        "new_item_id": table["id"],
        "bom_ids": [of_table["id"], frames["id"]],
    }
    refused = await office.send("POST", "/boms/replace-part", body)
    assert code_of(refused) == (409, "bom_loop")
    assert refused.json()["details"]["path"] in (
        "Table → Table",
        "Frame → Table → Frame",
    )
    body |= {"new_item_id": frame["id"], "bom_ids": [frames["id"]]}
    refused = await office.send("POST", "/boms/replace-part", body)
    assert refused.json()["details"] == {"path": "Frame → Frame"}
    for bom in (frames, of_table):
        assert await office.get(f"/boms/{bom['id']}") == bom


async def test_ac_mfd_22_versions(office):
    _, top, leg, varnish, bom = await tables(office)
    lines = [line(top, "1"), line(leg, "5"), line(varnish, "500", "ml")]
    second = (await office.change(bom, {"lines": lines}, path=BOMS)).json()
    third = (await office.change(second, {"notes": "New legs"}, path=BOMS)).json()
    assert (second["revision"], third["revision"], third["notes"]) == (2, 2, "New legs")
    assert third["version"] > second["version"]
    found = await office.get(f"/boms/{bom['id']}/versions")
    assert [(v["number"], v["actor_name"]) for v in found] == [(2, "Ann"), (1, "Ann")]
    first = await office.get(f"/boms/{bom['id']}/versions/1")
    assert [li["quantity"] for li in first["lines"]] == ["1", "4", "500"]
    assert code_of(await office.send("GET", f"/boms/{bom['id']}/versions/9"))[0] == 404
    [notes, legs, _] = await office.log("kind=bom")
    assert (legs["changes"], notes["changes"]) == (
        {"revision": [1, 2]},
        {"notes": [None, "New legs"]},
    )


async def test_ac_mfd_23_ac_mfd_24_back_to_an_old_version(office):
    _, top, leg, varnish, bom = await tables(office)
    fewer = {"lines": [line(top, "1"), line(leg, "4")]}
    second = (await office.change(bom, fewer, path=BOMS)).json()
    old = (await office.get(f"/boms/{bom['id']}/versions/1"))["lines"]
    third = (await office.change(second, {"lines": old}, path=BOMS)).json()
    assert third["revision"] == 3 and third["lines"] == bom["lines"]
    fourth = (await office.change(third, fewer, path=BOMS)).json()
    assert (await office.delete(varnish)).status_code == 204
    refused = await office.change(fourth, {"lines": old}, path=BOMS)
    assert code_of(refused) == (409, "uses_deleted")
    assert refused.json()["details"] == {"names": "A00003 Varnish"}
    old = await office.get(f"/boms/{bom['id']}/versions/1")
    assert old["lines"][2]["item_name"] == "Varnish"


async def test_an_old_version_in_another_unit(office):
    """2 kg must not become 2 pcs, because the item has another unit since."""
    wood, glue = await office.part("Wood", "kg"), await office.part("Glue")
    table = await office.add("Table")
    bom = await office.bom(table, (wood, "2"))
    bom = (await office.change(bom, {"lines": [line(glue, "1")]}, path=BOMS)).json()
    assert (await office.change(wood, {"unit_id": office.units["pcs"]})).status_code == 200
    old = (await office.get(f"/boms/{bom['id']}/versions/1"))["lines"]
    refused = await office.change(bom, {"lines": old}, path=BOMS)
    assert code_of(refused) == (409, "other_unit")
    assert refused.json()["details"] == {"item": "A00001 Wood", "unit": "kg"}


async def test_all_versions_can_be_reached(office):
    table, top, *_, bom = await tables(office)
    for n in range(2, 12):
        bom = (await office.change(bom, {"lines": [line(top, str(n))]}, path=BOMS)).json()
    found = await office.get(f"/boms/{bom['id']}/versions")
    assert [v["number"] for v in found] == list(range(11, 0, -1))
    for number in ("0", "99999999999", "x"):
        answer = await office.send("GET", f"/boms/{bom['id']}/versions/{number}")
        assert answer.status_code == 404


async def test_versions_never_change(office, migrated):
    await tables(office)
    async with office.api.apps[0].state.engine.connect() as db:
        for change in ("UPDATE {} SET number = 9", "DELETE FROM {}"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                await db.execute(text(change.format("mrp.recipe_version")))
            await db.rollback()


async def test_ac_mfd_25_a_copy_for_another_product(office):
    *_, bom = await tables(office)
    small = await office.add("Small table")
    copied = [{k: li[k] for k in ("item_id", "quantity", "sub_unit")} for li in bom["lines"]]
    second = await office.send("POST", BOMS, {"item_id": small["id"], "lines": copied})
    assert (second.json()["code"], second.json()["revision"]) == ("BO00002", 1)
    assert second.json()["lines"] == bom["lines"]


async def test_ac_mfd_26_where_used(office):
    table, top, leg, _, bom = await tables(office)
    await office.bom(table, (top, "2"))
    found = await office.get(f"/boms?part_id={leg['id']}")
    assert [b["code"] for b in found["items"]] == ["BO00001"]
    assert found["items"][0]["parts"] == 3
    by_name = await office.get(f"/boms?item_id={table['id']}&sort=-code")
    assert [b["code"] for b in by_name["items"]] == ["BO00002", "BO00001"]


async def test_ac_mfd_27_a_routing_in_use(office):
    table, *_, bom = await tables(office)
    routing = await office.routing(table, operation(await office.center()))
    bom = (await office.change(bom, {"routing_ids": [routing["id"]]}, path=BOMS)).json()
    refused = await office.delete(routing, path=ROUTINGS)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "BO00001 Wooden table"}
    await office.delete(bom, path=BOMS)
    assert (await office.delete(routing, path=ROUTINGS)).status_code == 204
    bom = await office.get(f"/boms/{bom['id']}")
    refused = await restore(office, bom)
    assert code_of(refused) == (409, "uses_deleted")
    assert refused.json()["details"] == {"names": "R00001 Wooden table"}
    again = await office.bom(table, (await office.part("Glue"), "1"))
    refused = await office.change(again, {"routing_ids": [routing["id"]]}, path=BOMS)
    assert refused.json()["details"] == {"names": "R00001 Wooden table"}
    routing = await office.get(f"/routings/{routing['id']}")
    assert (await restore(office, routing, ROUTINGS)).status_code == 200
    restored = await restore(office, bom)
    assert restored.status_code == 200 and restored.json()["routings"][0]["code"] == "R00001"


async def test_two_people_change_a_bom(office):
    *_, bom = await tables(office)
    assert (await office.change(bom, {"notes": "One"}, path=BOMS)).status_code == 200
    late = await office.change(bom, {"notes": "Two"}, path=BOMS)
    assert code_of(late) == (409, "version_conflict")


# ---- items in use


async def test_ac_itm_25_a_part_and_a_product_stay(office):
    table, _, leg, _, bom = await tables(office)
    await office.routing(table, operation(await office.center()))
    refused = await office.delete(leg)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "BO00001 Wooden table"}
    refused = await office.delete(table)
    users = "BO00001 Wooden table, R00001 Wooden table"
    assert refused.json()["details"] == {"users": users}
    await office.delete(bom, path=BOMS)
    assert (await office.delete(leg)).status_code == 204
    refused = await restore(office, await office.get(f"/boms/{bom['id']}"))
    assert refused.json()["details"] == {"names": "A00002 Table leg"}


async def test_deleting_a_part_while_somebody_restores_its_bom(office):
    for n in range(5):
        leg, table = await office.part(f"Leg {n}"), await office.add(f"Table {n}")
        bom = await office.bom(table, (leg, "4"))
        await office.delete(bom, path=BOMS)
        bom = await office.get(f"/boms/{bom['id']}")
        restored, deleted = await asyncio.gather(restore(office, bom), office.delete(leg))
        assert (restored.status_code, deleted.status_code) in ((200, 409), (409, 204))


async def test_deleting_a_part_while_somebody_uses_it(office):
    leg, table = await office.part("Leg"), await office.add("Table")
    used, deleted = await asyncio.gather(
        office.send("POST", BOMS, office.bom_body(table, (leg, "4"))), office.delete(leg)
    )
    assert (used.status_code, deleted.status_code) in ((201, 409), (409, 204))


async def test_ac_itm_27_a_conversion_in_use(office):
    *_, bom = await tables(office)
    [litre] = [unit for unit in await office.get("/units") if unit["name"] == "l"]
    refused = await office.change(litre, {"conversions": []}, path="/units")
    assert code_of(refused) == (409, "conversion_in_use")
    assert refused.json()["fields"] == ["conversions"]
    more = [{"name": "ml", "quantity": "1000"}, {"name": "cl", "quantity": "100"}]
    assert (await office.change(litre, {"conversions": more}, path="/units")).status_code == 200


async def test_the_unit_of_a_part_stays(office):
    _, _, leg, *_ = await tables(office)
    refused = await office.change(leg, {"unit_id": office.units["kg"]})
    assert code_of(refused) == (409, "unit_in_use")


# ---- rights


async def test_rights(office):
    table, *_, bom = await tables(office)
    keeper = await office.member("warehouse")
    assert (await office.get(f"/boms/{bom['id']}", keeper)) == bom
    refused = await office.change(bom, {"notes": "x"}, keeper, path=BOMS)
    assert code_of(refused) == FORBIDDEN
    for path in (ROUTINGS, CENTERS):
        assert code_of(await office.send("GET", path, person=keeper)) == FORBIDDEN
    other, bob = await office.api.company("B", "bob@example.com")
    for path in (f"/boms/{bom['id']}", f"/boms/{bom['id']}/tree?quantity=1"):
        assert (await bob.inside(other, "GET", path)).status_code == 404
    theirs = await bob.inside(other, "POST", BOMS, office.bom_body(table, (table, "1")))
    assert code_of(theirs) == WRONG
