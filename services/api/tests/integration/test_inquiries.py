"""Inquiries (FR-INQ)."""

from datetime import UTC, date, datetime

import pytest

from app.core import clock
from tests.integration.conftest import code_of
from tests.integration.test_crm import CUSTOMERS, Sales
from tests.integration.test_items import ANN, FORBIDDEN, WRONG

INQUIRIES = "/inquiries"
NOW = datetime(2026, 12, 29, 18, 30, tzinfo=UTC)  # already the 30th in Thailand
TODAY = date(2026, 12, 30)


class Desk(Sales):
    def line(self, requirement="Oak table 120 × 60", *quantities: str, **more) -> dict:
        body = {"requirement": requirement, "quantities": list(quantities) or ["200"]}
        return {**body, "unit_id": self.units["pcs"], **more}

    async def inquiry(self, customer: dict, *lines: dict, person=None, **more) -> dict:
        body = {"customer_id": customer["id"], "title": "200 oak tables", **more}
        body["lines"] = list(lines) or [self.line()]
        response = await self.send("POST", INQUIRIES, body, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def edit(self, inquiry: dict, person=None, **body):
        return await self.change(inquiry, body, person, path=INQUIRIES)

    async def listed(self, query: str = "") -> list[str]:
        return [i["code"] for i in (await self.get(f"/inquiries?{query}"))["items"]]


@pytest.fixture
async def desk(api, monkeypatch) -> Desk:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    monkeypatch.setattr(clock, "utcnow", lambda: NOW)
    return Desk(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


async def test_ac_inq_01_a_new_inquiry(desk):
    inquiry = await desk.inquiry(await desk.customer())
    assert (inquiry["code"], inquiry["status"]) == ("IQ00001", "new")
    assert (inquiry["received_on"], inquiry["manager_name"]) == (TODAY.isoformat(), "Ann")
    assert inquiry["customer_name"] == "Furniture World"
    [line] = inquiry["lines"]
    assert (line["quantities"], line["unit_name"], line["item_id"]) == (["200"], "pcs", None)
    [entry] = await desk.log("kind=inquiry")
    assert entry["changes"]["lines"] == [None, "Oak table 120 × 60: 200 pcs"]


async def test_ac_inq_02_a_deleted_customer(desk):
    world = await desk.customer()
    await desk.delete(world, path=CUSTOMERS)
    body = {"customer_id": world["id"], "title": "x", "lines": [desk.line()]}
    refused = await desk.send("POST", INQUIRIES, body)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["customer_id"]


async def test_the_customer_stays(desk):
    inquiry = await desk.inquiry(await desk.customer())
    other = await desk.customer("Other")
    same = (await desk.edit(inquiry, customer_id=other["id"])).json()
    assert same["customer_name"] == "Furniture World"


async def test_not_received_tomorrow(desk):
    inquiry = await desk.inquiry(await desk.customer())
    refused = await desk.edit(inquiry, received_on="2026-12-31")
    assert code_of(refused) == (422, "in_future")
    assert refused.json()["fields"] == ["received_on"]


async def test_ac_inq_03_ac_inq_04_quantities(desk):
    world = await desk.customer()
    inquiry = await desk.inquiry(world, desk.line("Table", "500", "100", "200.5"))
    assert inquiry["lines"][0]["quantities"] == ["100", "200.5", "500"]
    refused = await desk.edit(inquiry, lines=[desk.line("Table", "100", "100.0")])
    assert code_of(refused) == (422, "quantity_twice")
    for wrong in ([], ["0"], ["1", "2", "3", "4", "5", "6"]):
        line = {**desk.line(), "quantities": wrong}
        assert code_of(await desk.edit(inquiry, lines=[line])) == WRONG
    assert code_of(await desk.edit(inquiry, lines=[])) == WRONG


async def test_lines_stay_the_same_ones(desk):
    inquiry = await desk.inquiry(await desk.customer(), desk.line("Table"), desk.line("Chair"))
    table, chair = inquiry["lines"]
    changed = (
        await desk.edit(
            inquiry,
            lines=[
                desk.line("Chair with arms", "50", id=chair["id"]),
                desk.line("Bench"),
                desk.line("Table", id=table["id"]),
            ],
        )
    ).json()
    assert [line["requirement"] for line in changed["lines"]] == [
        "Chair with arms",
        "Bench",
        "Table",
    ]
    first, _, last = changed["lines"]
    assert (first["id"], last["id"]) == (chair["id"], table["id"])
    assert changed["version"] > inquiry["version"]
    again = [
        desk.line(one["requirement"], *one["quantities"], id=one["id"]) for one in changed["lines"]
    ]
    assert (await desk.edit(changed, lines=again)).json() == changed
    left = (await desk.edit(changed, lines=again[:1])).json()
    assert [line["id"] for line in left["lines"]] == [chair["id"]]


async def test_no_line_of_another_inquiry(desk):
    world = await desk.customer()
    one, other = await desk.inquiry(world), await desk.inquiry(world)
    [line] = other["lines"]
    changed = (await desk.edit(one, lines=[desk.line("Mine", id=line["id"])])).json()
    assert changed["lines"][0]["id"] not in (line["id"], one["lines"][0]["id"])
    assert (await desk.get(f"/inquiries/{other['id']}"))["lines"] == [line]
    twice = desk.line(id=changed["lines"][0]["id"])
    assert code_of(await desk.edit(changed, lines=[twice, twice])) == WRONG


async def test_keeping_a_line_that_somebody_has_removed(desk):
    inquiry = await desk.inquiry(await desk.customer(), desk.line("Table"), desk.line("Chair"))
    table, chair = inquiry["lines"]
    theirs = (await desk.edit(inquiry, lines=[desk.line("Table", id=table["id"])])).json()
    mine = [desk.line("Table", id=table["id"]), desk.line("Chair, red", id=chair["id"])]
    kept = (await desk.edit(theirs, lines=mine)).json()
    assert [line["requirement"] for line in kept["lines"]] == ["Table", "Chair, red"]


async def test_the_same_content_again_is_no_change(desk):
    inquiry = await desk.inquiry(await desk.customer(), desk.line(), desk.line())
    first, second = inquiry["lines"]
    for ids in ((None, None), (second["id"], first["id"])):
        lines = [desk.line(id=line_id) for line_id in ids]
        same = await desk.edit(inquiry, lines=lines)
        assert same.status_code == 200 and same.json() == inquiry


async def test_a_unit_that_only_an_inquiry_uses(desk):
    unit = (await desk.send("POST", "/units", {"name": "set"})).json()
    line = desk.line(unit_id=unit["id"])
    inquiry = await desk.inquiry(await desk.customer(), line)
    refused = await desk.delete(unit, path="/units")
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"]["users"] == "IQ00001 200 oak tables"
    assert (await desk.delete(inquiry, path=INQUIRIES)).status_code == 204
    refused = await desk.delete(unit, path="/units")
    assert code_of(refused) == (409, "in_use_by_deleted")
    assert "IQ00001" in refused.json()["details"]["users"]


async def test_ac_inq_05_ac_inq_06_a_draft_item(desk):
    inquiry = await desk.inquiry(await desk.customer())
    [line] = inquiry["lines"]
    # another unit than that of the item is not taken
    draft = await desk.add("Oak table 120 × 60", "kg", state="draft")
    lines = [desk.line(id=line["id"], item_id=draft["id"])]
    inquiry = (await desk.edit(inquiry, lines=lines)).json()
    [line] = inquiry["lines"]
    assert (line["item_code"], line["item_state"]) == (draft["code"], "draft")
    assert line["unit_name"] == "kg"
    assert (await desk.change(draft, {"state": "active"})).status_code == 200
    [line] = (await desk.get(f"/inquiries/{inquiry['id']}"))["lines"]
    assert line["item_state"] == "active"


async def test_an_item_that_is_asked_for_keeps_its_unit_and_stays(desk):
    table = await desk.add("Table")
    inquiry = await desk.inquiry(await desk.customer(), desk.line(item_id=table["id"]))
    refused = await desk.change(table, {"unit_id": desk.units["kg"]})
    assert code_of(refused) == (409, "unit_in_use")
    refused = await desk.delete(table)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"]["users"] == "IQ00001 200 oak tables"
    assert (await desk.delete(inquiry, path=INQUIRIES)).status_code == 204
    assert (await desk.delete(table)).status_code == 204
    refused = await desk.edit(
        await desk.inquiry(await desk.customer("B")), lines=[desk.line(item_id=table["id"])]
    )
    assert code_of(refused) == (409, "uses_deleted")
    gone = await desk.get(f"/inquiries/{inquiry['id']}")
    refused = await desk.send(
        "POST", f"/inquiries/{inquiry['id']}/restore", If_Match=f'"{gone["version"]}"'
    )
    assert code_of(refused) == (409, "uses_deleted")
    assert "Table" in refused.json()["details"]["names"]


async def test_a_line_needs_a_unit(desk):
    world = await desk.customer()
    for unit in (None, world["id"]):
        body = {"customer_id": world["id"], "title": "x", "lines": [desk.line(unit_id=unit)]}
        refused = await desk.send("POST", INQUIRIES, body)
        assert code_of(refused) == (422, "unknown_unit")


async def test_ac_inq_07_lost(desk):
    inquiry = await desk.inquiry(await desk.customer(), status="quoted")
    for reason in ({}, {"lost_reason": " "}):
        refused = await desk.edit(inquiry, status="lost", **reason)
        assert code_of(refused) == (422, "reason_required")
        assert refused.json()["fields"] == ["lost_reason"]
    lost = (await desk.edit(inquiry, status="lost", lost_reason="Price")).json()
    assert (lost["status"], lost["lost_reason"]) == ("lost", "Price")
    assert code_of(await desk.edit(lost, lost_reason=None)) == (422, "reason_required")
    back = (await desk.edit(lost, status="evaluating")).json()
    assert back["lost_reason"] is None


async def test_ac_inq_08_the_list(desk):
    world, alley = await desk.customer(), await desk.customer("Furniture Alley")
    await desk.inquiry(world, received_on="2026-12-01", wanted_on="2027-03-01")
    await desk.inquiry(alley, status="evaluating", customer_reference="PO-77")
    await desk.inquiry(alley, received_on="2026-12-05", manager_id=None, title="Chairs")
    assert await desk.listed() == ["IQ00002", "IQ00003", "IQ00001"]
    assert await desk.listed("sort=wanted_on") == ["IQ00001", "IQ00002", "IQ00003"]
    assert await desk.listed("status=evaluating") == ["IQ00002"]
    assert await desk.listed(f"customer_id={world['id']}") == ["IQ00001"]
    assert await desk.listed(f"manager_id={world['manager_id']}&sort=code") == [
        "IQ00001",
        "IQ00002",
    ]
    for q, codes in {"po-77": ["IQ00002"], "world": ["IQ00001"], "chairs": ["IQ00003"]}.items():
        assert await desk.listed(f"q={q}") == codes


async def test_ac_inq_10_a_customer_that_is_used(desk):
    world = await desk.customer()
    inquiry = await desk.inquiry(world)
    refused = await desk.delete(world, path=CUSTOMERS)
    assert code_of(refused) == (409, "in_use")
    assert "IQ00001" in refused.json()["details"]["users"]
    assert (await desk.delete(inquiry, path=INQUIRIES)).status_code == 204
    assert await desk.listed() == [] and await desk.listed("deleted=true") == ["IQ00001"]
    assert (await desk.delete(world, path=CUSTOMERS)).status_code == 204
    gone = await desk.get(f"/inquiries/{inquiry['id']}")
    assert code_of(await desk.edit(gone, title="x")) == (409, "record_deleted")
    path, version = f"/inquiries/{inquiry['id']}/restore", f'"{gone["version"]}"'
    refused = await desk.send("POST", path, If_Match=version)
    assert code_of(refused) == (409, "uses_deleted")
    world = await desk.get(f"/customers/{world['id']}")
    back = await desk.send(
        "POST", f"/customers/{world['id']}/restore", If_Match=f'"{world["version"]}"'
    )
    assert back.status_code == 200
    restored = await desk.send("POST", path, If_Match=version)
    assert restored.status_code == 200 and restored.json()["lines"] == inquiry["lines"]


async def test_two_people_edit(desk):
    inquiry = await desk.inquiry(await desk.customer())
    assert (await desk.edit(inquiry, lines=[desk.line("One")])).status_code == 200
    late = await desk.edit(inquiry, title="Two")
    assert code_of(late) == (409, "version_conflict")


async def test_the_same_submission_twice(desk):
    world = await desk.customer()
    body = {"customer_id": world["id"], "title": "x", "lines": [desk.line()]}
    key = {"Idempotency_Key": "11111111-1111-4111-8111-111111111111"}
    first, second = [await desk.send("POST", INQUIRIES, body, **key) for _ in range(2)]
    assert first.json() == second.json() and len(await desk.listed()) == 1


async def test_ac_inq_11_rights(desk):
    world = await desk.customer()
    inquiry = await desk.inquiry(world)
    engineer = await desk.member("engineering")
    changed = await desk.edit(inquiry, engineer, status="evaluating")
    assert changed.status_code == 200
    refused = await desk.delete(changed.json(), engineer, path=INQUIRIES)
    assert code_of(refused) == FORBIDDEN
    body = {"customer_id": world["id"], "title": "x", "lines": [desk.line()]}
    assert code_of(await desk.send("POST", INQUIRIES, body, engineer)) == FORBIDDEN
    keeper = await desk.member("warehouse")
    assert code_of(await desk.send("GET", INQUIRIES, person=keeper)) == FORBIDDEN
    other, bob = await desk.api.company("B", "bob@example.com")
    assert (await bob.inside(other, "GET", f"/inquiries/{inquiry['id']}")).status_code == 404
