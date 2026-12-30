"""Items, groups, units and number settings (FR-ITM, FR-COM-09, FR-SET-12)."""

import asyncio
import json
from dataclasses import dataclass

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.main import create_app
from tests.integration.conftest import Api, Company, Person, code_of

ANN, BOB = "ann@example.com", "bob@example.com"
FORBIDDEN = (403, "forbidden")
WRONG = (422, "validation_error")


@dataclass
class Office:
    """Company A with the units and the group that every company starts with."""

    api: Api
    company: Company
    ann: Person
    units: dict[str, str]
    group: str

    async def send(self, method: str, path: str, body=None, person: Person | None = None, **more):
        return await (person or self.ann).inside(self.company, method, path, body, **more)

    async def get(self, path: str, person: Person | None = None):
        response = await self.send("GET", path, person=person)
        assert response.status_code == 200, response.text
        return response.json()

    async def add(self, name: str, unit: str = "pcs", **more) -> dict:
        body = {"name": name, "group_id": self.group, "unit_id": self.units[unit], **more}
        response = await self.send("POST", "/items", body)
        assert response.status_code == 201, response.text
        return response.json()

    async def change(self, record: dict, body: dict, person=None, path="/items"):
        version = f'"{record["version"]}"'
        return await self.send("PATCH", f"{path}/{record['id']}", body, person, If_Match=version)

    async def delete(self, record: dict, person=None, path="/items"):
        version = f'"{record["version"]}"'
        return await self.send("DELETE", f"{path}/{record['id']}", None, person, If_Match=version)

    async def restore(self, record: dict, person=None):
        version = f'"{record["version"]}"'
        path = f"/items/{record['id']}/restore"
        return await self.send("POST", path, None, person, If_Match=version)

    async def member(self, role: str) -> Person:
        return await self.api.add(self.company, self.ann, f"{role}@example.com", role)

    async def names(self, query: str = "") -> list[str]:
        return [item["name"] for item in (await self.get(f"/items?{query}"))["items"]]

    async def log(self, query: str) -> list[dict]:
        return (await self.get(f"/action-log?{query}"))["items"]


@pytest.fixture
async def office(api) -> Office:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    return Office(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


async def factory(office: Office) -> list[dict]:
    """The items of the example factory."""
    bought = {"source": "purchased", "is_sellable": False}
    return [
        await office.add("Table top", reorder_point="10", **bought),
        await office.add("Table leg", reorder_point="40", **bought),
        await office.add("Varnish", "l", **bought),
        await office.add("Wooden table", reorder_point="5", selling_price="70", barcode="TBL-01"),
    ]


# ---- items


async def test_ac_itm_02_only_what_is_needed(office):
    await factory(office)
    fifth = await office.add("Stool")
    assert fifth["code"] == "A00005"
    assert (await office.delete(fifth)).status_code == 204
    chair = await office.add("Chair")
    assert chair["code"] == "A00006"
    assert (chair["is_stocked"], chair["source"], chair["is_sellable"]) == (True, "made", True)
    assert (chair["state"], chair["group_name"], chair["unit_name"]) == ("active", "General", "pcs")
    assert (chair["reorder_point"], chair["selling_price"], chair["notes"]) == (None, None, None)


async def test_ac_itm_03_without_a_name(office):
    for name in ("", "  ", None):
        body = {"name": name, "group_id": office.group, "unit_id": office.units["pcs"]}
        refused = await office.send("POST", "/items", body)
        assert code_of(refused) == WRONG and refused.json()["fields"] == ["name"]
    assert await office.names() == []
    assert (await office.add("Chair"))["code"] == "A00001"


async def test_ac_itm_07_too_many_decimals(office):
    item = await office.add("Table", selling_price="70")
    for price in ("70.12345", "-1", 70.5, "1e3"):
        refused = await office.change(item, {"selling_price": price})
        assert code_of(refused) == WRONG and refused.json()["fields"] == ["selling_price"]
    assert (await office.get(f"/items/{item['id']}"))["selling_price"] == "70"


async def test_ac_itm_09_exact(office):
    item = await office.add("Table")
    values = {"selling_price": "1234567890.1234", "reorder_point": "0.1"}
    assert (await office.change(item, values)).status_code == 200
    stored = await office.get(f"/items/{item['id']}")
    assert {name: stored[name] for name in values} == values


async def test_reorder_point_zero_is_not_empty(office):
    item = await office.add("Table", reorder_point="0")
    assert item["reorder_point"] == "0"
    emptied = (await office.change(item, {"reorder_point": None})).json()
    assert emptied["reorder_point"] is None


async def test_ac_itm_10_what_has_no_meaning(office):
    item = await office.add("Leg", reorder_point="5", min_production_quantity="10")
    item = (await office.change(item, {"source": "purchased", "is_stocked": False})).json()
    assert (item["reorder_point"], item["min_production_quantity"]) == (None, None)
    [entry, _] = await office.log("kind=item")
    assert entry["changes"] == {
        "source": ["made", "purchased"],
        "is_stocked": [True, False],
        "reorder_point": ["5", None],
        "min_production_quantity": ["10", None],
    }


async def test_asking_for_what_does_not_apply(office):
    """Somebody else has changed the kind of item: what one asks for is not dropped silently."""
    item = await office.add("Screw", source="purchased", is_stocked=False)
    for field, value in {
        "reorder_point": "0",
        "min_production_quantity": "1",
        "separate_order": True,
    }.items():
        refused = await office.change(item, {field: value})
        assert code_of(refused) == (422, "not_applicable")
        assert refused.json()["fields"] == [field]
    nothing = {"reorder_point": None, "separate_order": False}
    assert (await office.change(item, nothing)).status_code == 200


async def test_from_one_group_to_another_with_the_same_name(office):
    first, second = [
        (await office.send("POST", "/item-groups", {"name": "Parts"})).json() for _ in range(2)
    ]
    item = await office.add("Leg", group_id=first["id"])
    moved = await office.change(item, {"group_id": second["id"]})
    assert moved.json()["group_id"] == second["id"]
    [entry, _] = await office.log("kind=item")
    assert entry["changes"] == {"group": ["AG00001 Parts", "AG00002 Parts"]}


async def test_ac_itm_11_a_draft_becomes_active(office):
    draft = await office.add("Idea", state="draft")
    active = await office.change(draft, {"state": "active"})
    assert active.json()["state"] == "active"
    refused = await office.change(active.json(), {"state": "draft"})
    assert code_of(refused) == (409, "item_not_draft")
    assert (await office.log("action=status"))[0]["changes"] == {"state": ["draft", "active"]}
    assert await office.names("state=draft") == []


async def test_typed_numbers(office):
    await office.add("Chair", code="A00001")
    body = {"name": "Stool", "group_id": office.group, "unit_id": office.units["pcs"]}
    refused = await office.send("POST", "/items", body | {"code": "A00001"})
    assert code_of(refused) == (409, "number_taken") and refused.json()["fields"] == ["code"]
    stool = await office.add("Stool")
    assert stool["code"] == "A00002"
    assert code_of(await office.change(stool, {"code": "A00001"})) == (409, "number_taken")


async def test_group_and_unit_must_exist(office):
    unknown = "00000000-0000-0000-0000-000000000000"
    item = await office.add("Chair")
    for field in ("group_id", "unit_id"):
        refused = await office.change(item, {field: unknown})
        assert code_of(refused) == WRONG and refused.json()["fields"] == [field]
        assert code_of(await office.change(item, {field: None})) == WRONG


async def test_another_company_sees_nothing(office):
    item = await office.add("Chair")
    b, bob = await office.api.company("B", BOB)
    assert (await bob.inside(b, "GET", "/items")).json()["total"] == 0
    path = f"/items/{item['id']}"
    assert code_of(await bob.inside(b, "GET", path)) == (404, "not_found")
    patched = await bob.inside(b, "PATCH", path, {"name": "Mine"}, If_Match='"1"')
    assert code_of(patched) == (404, "not_found")
    # the group of another company does not exist here
    [unit, *_] = (await bob.inside(b, "GET", "/units")).json()
    body = {"name": "Mine", "group_id": office.group, "unit_id": unit["id"]}
    assert (await bob.inside(b, "POST", "/items", body)).json()["fields"] == ["group_id"]


async def test_the_same_submission_creates_one_item(office):
    body = {"name": "Chair", "group_id": office.group, "unit_id": office.units["pcs"]}
    key = {"Idempotency_Key": "0190a000-0000-7000-8000-000000000001"}
    first, second = [await office.send("POST", "/items", body, **key) for _ in range(2)]
    assert (second.status_code, second.json()) == (201, first.json())
    assert await office.names() == ["Chair"]


async def test_two_people_change_the_same_item(office):
    item = await office.add("Chair")
    results = await asyncio.gather(*(office.change(item, {"name": f"Chair {n}"}) for n in "ab"))
    assert sorted(r.status_code for r in results) == [200, 409]


# ---- barcodes


async def test_ac_itm_15_check_digit(office):
    item = await office.add("Table")
    item = (await office.change(item, {"barcode": "4006381333931"})).json()
    refused = await office.change(item, {"barcode": "4006381333932"})
    assert code_of(refused) == (422, "barcode_check_digit")
    assert refused.json()["fields"] == ["barcode"]
    item = (await office.change(item, {"barcode": " TBL-01 "})).json()
    assert item["barcode"] == "TBL-01"
    assert code_of(await office.change(item, {"barcode": "x" * 21})) == WRONG
    # empty is no barcode, and many items may have none
    await office.add("Chair", barcode="")
    assert (await office.change(item, {"barcode": ""})).json()["barcode"] is None


async def test_ac_itm_17_barcode_taken_meanwhile(office):
    first = await office.add("Old table", barcode="TBL-01")
    assert (await office.delete(first)).status_code == 204
    await office.add("New table", barcode="TBL-01")
    first = await office.get(f"/items/{first['id']}")
    refused = await office.restore(first)
    assert code_of(refused) == (409, "barcode_taken")
    assert refused.json()["details"] == {"item": "A00002 New table"}
    assert (await office.get(f"/items/{first['id']}"))["deleted"] is True
    chair = await office.add("Chair")
    assert code_of(await office.change(chair, {"barcode": "TBL-01"})) == (409, "barcode_taken")


# ---- deleting and restoring


async def test_ac_itm_16_ac_com_06_delete_and_restore(office):
    varnish = (await factory(office))[2]
    assert (await office.delete(varnish)).status_code == 204
    assert "Varnish" not in await office.names()
    assert await office.names("deleted=true") == ["Varnish"]
    deleted = await office.get(f"/items/{varnish['id']}")
    restored = await office.restore(deleted)
    assert restored.status_code == 200
    assert restored.json() == varnish | {"version": restored.json()["version"]}
    assert "Varnish" in await office.names()
    entries = await office.log("q=Varnish")
    assert [e["action"] for e in entries] == ["restore", "delete", "create"]
    assert entries[0]["record_name"] == "A00003 Varnish"


async def test_ac_com_40_a_deleted_item_cannot_be_changed(office):
    item = await office.add("Chair")
    await office.delete(item)
    item = await office.get(f"/items/{item['id']}")
    assert code_of(await office.change(item, {"name": "x"})) == (409, "record_deleted")
    assert code_of(await office.delete(item)) == (409, "record_deleted")
    buyer = await office.member("purchasing")
    assert (await office.get(f"/items/{item['id']}", buyer))["deleted"] is True
    assert code_of(await office.restore(item, buyer)) == FORBIDDEN
    assert code_of(await office.restore(item | {"version": 1})) == (409, "version_conflict")
    assert (await office.restore(item)).status_code == 200


# ---- lists


async def test_ac_itm_19_search_and_filters(office):
    await factory(office)
    assert await office.names("source=purchased&q=Table %26%26 -leg") == ["Table top"]
    assert await office.names("q=tbl-01") == ["Wooden table"]
    assert await office.names("q=a00003") == ["Varnish"]
    assert await office.names("is_sellable=true") == ["Wooden table"]
    assert await office.names("is_stocked=false") == []
    assert await office.names("sort=name") == ["Table leg", "Table top", "Varnish", "Wooden table"]
    assert (await office.names("sort=-code"))[0] == "Wooden table"
    assert await office.names(f"group_id={office.group}&page_size=2&page=2") == [
        "Varnish",
        "Wooden table",
    ]


# ---- who may see and change what


async def test_ac_itm_21_without_prices(office):
    table = (await factory(office))[3]
    clerk = await office.member("warehouse")
    path = f"/items/{table['id']}"
    for person, sees in ((office.ann, True), (clerk, False)):
        item, page = await office.get(path, person), await office.get("/items", person)
        assert ("selling_price" in item) is sees
        assert ("selling_price" in page["items"][3]) is sees
        assert ('"70"' in json.dumps([item, page])) is sees
    assert code_of(await office.send("GET", "/items?sort=selling_price", person=clerk)) == WRONG
    assert code_of(await office.change(table, {"selling_price": "1"}, clerk)) == FORBIDDEN
    # somebody who may change items, but not prices
    engineer = await office.member("engineering")
    for price in ("1", None):
        refused = await office.change(table, {"selling_price": price}, engineer)
        assert code_of(refused) == FORBIDDEN
    body = {"name": "x", "group_id": office.group, "unit_id": office.units["pcs"]}
    refused = await office.send("POST", "/items", body | {"selling_price": "1"}, engineer)
    assert code_of(refused) == FORBIDDEN
    seller = await office.member("sales")
    assert (await office.get("/items?sort=-selling_price", seller))["items"][0]["name"] == (
        "Wooden table"
    )


async def test_ac_itm_22_other_changes_keep_the_price(office):
    table = (await factory(office))[3]
    engineer = await office.member("engineering")
    changed = await office.change(table, {"name": "Oak table"}, engineer)
    assert changed.status_code == 200 and "selling_price" not in changed.json()
    table = await office.get(f"/items/{table['id']}")
    assert (table["name"], table["selling_price"]) == ("Oak table", "70")
    # an answer that is sent again hides it as well
    body = {"name": "x", "group_id": office.group, "unit_id": office.units["pcs"]}
    assert "selling_price" not in (await office.send("POST", "/items", body, engineer)).json()


async def test_ac_itm_23_the_log_has_no_prices(office):
    table = await office.add("Table", selling_price="70")
    await office.change(table, {"selling_price": "75"})
    entries = await office.log("kind=item")
    assert entries[0]["changes"] == {"selling_price": None}
    assert entries[1]["changes"]["selling_price"] is None
    stored = await office.api.sql("SELECT changes::text FROM mrp.action_log")
    assert not any("70" in str(row) or "75" in str(row) for row in stored)


async def test_preset_roles(office):
    item = await office.add("Chair")
    body = {"group_id": office.group, "unit_id": office.units["pcs"]}
    for role, rights in {
        "manager": "RCUD",
        "engineering": "RCUD",
        "planning": "RCUD",
        "purchasing": "RCU",
        "sales": "R",
        "warehouse": "R",
        "viewer": "R",
    }.items():
        person = await office.member(role)
        await office.get("/items", person)
        created = await office.send("POST", "/items", body | {"name": role}, person)
        assert (created.status_code == 201) is ("C" in rights), role
        item = await office.get(f"/items/{item['id']}")
        changed = await office.change(item, {"notes": role}, person)
        assert (changed.status_code == 200) is ("U" in rights), role
        victim = await office.add("Victim")
        assert ((await office.delete(victim, person)).status_code == 204) is ("D" in rights), role


# ---- groups and units


async def test_groups(office):
    path = "/item-groups"
    parts = (await office.send("POST", path, {"name": "Parts"})).json()
    assert parts["code"] == "AG00001"
    renamed = (await office.change(parts, {"name": "Components"}, path=path)).json()
    assert renamed["name"] == "Components" and renamed["version"] == parts["version"] + 1
    assert [g["name"] for g in await office.get(path)] == ["Components", "General"]
    taken = await office.change(renamed, {"code": "GEN"}, path=path)
    assert code_of(taken) == (409, "number_taken")
    item = await office.add("Leg", group_id=renamed["id"])
    refused = await office.delete(renamed, path=path)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "A00001 Leg"}
    # it is needed to restore the item, so it stays, and the answer says which item it is
    await office.delete(item)
    assert code_of(await office.delete(renamed, path=path)) == (409, "in_use_by_deleted")
    empty = (await office.send("POST", path, {"name": "Empty"})).json()
    assert (await office.delete(empty, path=path)).status_code == 204
    actions = [e["action"] for e in await office.log("kind=item_group")]
    assert actions == ["delete", "create", "update", "create"]


async def test_ac_itm_12_conversions(office):
    [litre] = [u for u in await office.get("/units") if u["name"] == "l"]
    ml, cl = {"name": "ml", "quantity": "1000"}, {"name": "cl", "quantity": "0"}
    saved = (await office.change(litre, {"conversions": [ml]}, path="/units")).json()
    assert saved["conversions"] == [ml]
    assert saved["version"] == litre["version"] + 1
    refused = await office.change(saved, {"conversions": [ml, cl]}, path="/units")
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["quantity"]
    for wrong in ([ml, ml], [{"name": "l", "quantity": "1"}]):
        refused = await office.change(saved, {"conversions": wrong}, path="/units")
        assert code_of(refused) == (422, "conversion_twice")
    small = [{"name": "ml", "quantity": "999.5"}, {"name": "gal", "quantity": "0.26417205"}]
    saved = (await office.change(saved, {"conversions": small}, path="/units")).json()
    assert saved["conversions"] == [small[1], small[0]]
    saved = (await office.change(saved, {"name": "litre"}, path="/units")).json()
    assert len(saved["conversions"]) == 2
    saved = (await office.change(saved, {"conversions": []}, path="/units")).json()
    assert saved["conversions"] == []
    entries = await office.log("kind=unit")
    assert entries[-1]["changes"] == {"conversions": [None, "1000 ml"]}
    assert entries[0]["changes"] == {"conversions": ["0.26417205 gal, 999.5 ml", None]}


async def test_ac_itm_13_unit_in_use(office):
    await office.add("Varnish", "l")
    [litre] = [u for u in await office.get("/units") if u["name"] == "l"]
    refused = await office.delete(litre, path="/units")
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "A00001 Varnish"}
    assert "l" in [u["name"] for u in await office.get("/units")]
    for n in range(11):
        await office.add(f"Oil {n}", "l")
    users = (await office.delete(litre, path="/units")).json()["details"]["users"]
    assert users.count("Oil") == 9 and users.endswith(", …")


async def test_units(office):
    box = {"name": "box", "conversions": [{"name": "layer", "quantity": "4"}]}
    created = (await office.send("POST", "/units", box)).json()
    assert created["conversions"] == box["conversions"]
    again = await office.send("POST", "/units", {"name": "box"})
    assert code_of(again) == (409, "name_taken") and again.json()["fields"] == ["name"]
    assert (await office.delete(created, path="/units")).status_code == 204
    assert [u["name"] for u in await office.get("/units")] == ["kg", "l", "m2", "pcs"]


async def test_ac_itm_14_a_new_company_can_begin_at_once(office):
    assert set(office.units) == {"pcs", "kg", "l", "m2"}
    [group] = await office.get("/item-groups")
    assert group["name"] == "General"
    assert (await office.add("Chair"))["code"] == "A00001"


# ---- the numbers of records


async def test_ac_set_12_numbers_of_items(office):
    for _ in range(5):
        await office.add("Chair")
    series = {s["kind"]: s for s in await office.get("/number-series")}
    assert set(series) == {
        "item",
        "item_group",
        "customer",
        "inquiry",
        "quotation",
        "customer_order",
        "bom",
        "routing",
        "work_center",
        "vendor",
        "purchase_order",
        "manufacturing_order",
        "shipment",
        "feedback",
        "lot",
        "write_off",
    }
    assert series["item"] == {
        "kind": "item",
        "prefix": "A",
        "width": 5,
        "next_number": 6,
        "example": "A00006",
    }
    change = {"prefix": "ITM-", "width": 4, "next_number": 100}
    changed = await office.send("PATCH", "/number-series/item", change)
    assert changed.json()["example"] == "ITM-0100"
    assert (await office.add("Stool"))["code"] == "ITM-0100"
    [entry] = await office.log("kind=number_series")
    assert entry["record_name"] == "item"
    assert entry["changes"] == {
        "prefix": ["A", "ITM-"],
        "width": [5, 4],
        "next_number": [6, 100],
    }


async def test_ac_set_13_a_smaller_number(office):
    for _ in range(5):
        await office.add("Chair")
    refused = await office.send("PATCH", "/number-series/item", {"next_number": 5})
    assert code_of(refused) == (422, "number_used")
    assert refused.json()["fields"] == ["next_number"]
    # what is not sent stays, also when numbers were taken meanwhile
    changed = await office.send("PATCH", "/number-series/item", {"width": 3})
    assert changed.json()["example"] == "A006"
    for body in ({"width": 0}, {"next_number": 0}, {"prefix": "a b"}, {"prefix": "x" * 11}):
        assert code_of(await office.send("PATCH", "/number-series/item", body)) == WRONG
    unknown = await office.send("PATCH", "/number-series/ship", {"width": 3})
    assert code_of(unknown) == (404, "not_found")


async def test_ac_set_14_settings_need_a_permission(office):
    seller = await office.member("sales")
    assert code_of(await office.send("GET", "/number-series", person=seller)) == FORBIDDEN
    manager = await office.member("manager")
    await office.get("/number-series", manager)
    change = await office.send("PATCH", "/number-series/item", {"width": 3}, manager)
    assert code_of(change) == FORBIDDEN


def test_decimals_are_text_in_the_contract(settings):
    schemas = create_app(settings).openapi()["components"]["schemas"]
    [price, _] = schemas["NewItem"]["properties"]["selling_price"]["anyOf"]
    assert price["type"] == "string"


async def test_the_account_that_creates_companies_reads_no_items(office):
    for table in ("unit", "item_group", "item", "location", "lot"):
        async with office.api.auth() as session:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await session.execute(text(f"SELECT * FROM mrp.{table}"))
