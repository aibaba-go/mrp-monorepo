"""Customers, contacts and interactions (FR-CRM)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core import clock
from tests.integration.conftest import code_of
from tests.integration.test_items import ANN, FORBIDDEN, WRONG, Office

CUSTOMERS = "/customers"
NOW = datetime(2026, 12, 29, 18, 30, tzinfo=UTC)  # already the 30th in Thailand
TODAY = date(2026, 12, 30)


class Sales(Office):
    async def customer(self, name: str = "Furniture World", person=None, **more) -> dict:
        response = await self.send("POST", CUSTOMERS, {"name": name, **more}, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def talk(self, customer: dict, person=None, **more) -> dict:
        body = {"kind": "call", "text": "Wants 200 tables", **more}
        path = f"/customers/{customer['id']}/interactions"
        response = await self.send("POST", path, body, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def talks(self, customer: dict) -> list[dict]:
        return (await self.get(f"/customers/{customer['id']}/interactions"))["items"]

    async def found(self, query: str = "", person=None) -> list[str]:
        return [c["name"] for c in (await self.get(f"/customers?{query}", person))["items"]]


@pytest.fixture
async def office(api, monkeypatch) -> Sales:
    company, ann = await api.company("A", ANN)
    monkeypatch.setattr(clock, "utcnow", lambda: NOW)
    monkeypatch.setattr("app.modules.crm.service.utcnow", lambda: NOW)
    return Sales(api, company, ann, {}, "")


def day(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


# ---- customers


async def test_ac_crm_08_only_a_name(office):
    customer = await office.customer()
    assert (customer["code"], customer["status"]) == ("CU00001", "no_contact")
    assert (customer["manager_name"], customer["country"]) == ("Ann", "TH")
    assert (customer["currency"], customer["language"]) == ("THB", "th")
    assert (customer["last_contact_at"], customer["is_due"]) == (None, False)
    [entry] = await office.log("kind=customer")
    assert entry["changes"]["manager"] == [None, "Ann"]
    refused = await office.send("POST", CUSTOMERS, {"name": "X", "code": "CU00001"})
    assert code_of(refused) == (409, "number_taken")


async def test_ac_crm_09_the_same_name(office):
    await office.customer()
    [same] = (await office.get("/customers?name=furniture%20WORLD"))["items"]
    assert same["code"] == "CU00001"
    assert await office.found("name=Furniture") == []
    assert (await office.customer("furniture world"))["code"] == "CU00002"


async def test_ac_crm_10_a_manager_leaves(office):
    bob = await office.member("sales")
    customer = await office.customer(person=bob)
    assert customer["manager_name"] == "Sales"
    members = await office.get("/members")
    [member] = [m for m in members if m["email"] == "sales@example.com"]
    assert (await office.send("DELETE", f"/members/{member['id']}")).status_code == 204
    left = await office.get(f"/customers/{customer['id']}")
    assert (left["manager_id"], left["manager_name"]) == (None, None)
    assert left["name"] == "Furniture World"
    refused = await office.change(left, {"manager_id": member["id"]}, path=CUSTOMERS)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["manager_id"]


async def test_somebody_inactive_becomes_no_manager_but_stays_one(office):
    bob = await office.member("sales")
    customer = await office.customer(person=bob)
    path = f"/members/{customer['manager_id']}"
    assert (await office.send("PATCH", path, {"status": "inactive"})).status_code == 200
    changed = await office.change(
        customer, {"manager_id": customer["manager_id"], "notes": "x"}, path=CUSTOMERS
    )
    assert changed.status_code == 200 and changed.json()["manager_name"] == "Sales"
    other = await office.customer("Other")
    refused = await office.change(other, {"manager_id": customer["manager_id"]}, path=CUSTOMERS)
    assert code_of(refused) == WRONG
    managers = await office.get("/customer-managers")
    assert [(m["name"], m["active"]) for m in managers] == [("Ann", True), ("Sales", False)]


async def test_an_operator_is_no_manager(office):
    customer = await office.customer(manager_id=None)
    assert customer["manager_id"] is None


async def test_ac_crm_11_tax_id(office):
    refused = await office.send("POST", CUSTOMERS, {"name": "A", "tax_id": "0105536000316"})
    assert code_of(refused) == (422, "tax_id_check_digit")
    customer = await office.customer(tax_id="0105536000313", branch_code="00000")
    moved = await office.change(customer, {"country": "SG"}, path=CUSTOMERS)
    assert moved.json()["branch_code"] is None


async def test_wrong_values_name_their_field(office):
    for field, value in {
        "status": "friend",
        "discount": "100.01",
        "language": "de",
        "next_contact_on": "tomorrow",
        "addresses": [{"kind": "billing", "line1": str(n)} for n in range(51)],
    }.items():
        refused = await office.send("POST", CUSTOMERS, {"name": "A", field: value})
        assert code_of(refused) == WRONG and refused.json()["fields"] == [field]


ROAD = {"kind": "shipping", "line1": "99/1 Bang Na-Trat Road", "province": "Samut Prakan"}


async def test_ac_crm_12_two_places_to_ship_to(office):
    customer = await office.customer(addresses=[ROAD, {"kind": "billing", "line1": "Box 5"}])
    assert [a["is_default"] for a in customer["addresses"]] == [True, True]
    first, billing = customer["addresses"]
    second = {"kind": "shipping", "line1": "Gate 2", "is_default": True}
    wanted = [{**first, "is_default": False}, billing, second]
    changed = (await office.change(customer, {"addresses": wanted}, path=CUSTOMERS)).json()
    assert [(a["line1"], a["is_default"]) for a in changed["addresses"]] == [
        ("99/1 Bang Na-Trat Road", False),
        ("Box 5", True),
        ("Gate 2", True),
    ]
    assert changed["version"] > customer["version"]
    same = await office.change(changed, {"addresses": changed["addresses"]}, path=CUSTOMERS)
    assert same.json() == changed
    [entry, _] = await office.log("kind=customer")
    assert "shipping *: Gate 2" in entry["changes"]["addresses"][1]


async def test_ac_crm_13_two_defaults(office):
    both = [{**ROAD, "is_default": True}, {**ROAD, "is_default": True}]
    refused = await office.send("POST", CUSTOMERS, {"name": "A", "addresses": both})
    assert code_of(refused) == (422, "one_default")
    assert refused.json()["fields"] == ["addresses"]


async def test_ac_crm_14_find_a_contact(office):
    mali = {"name": "Mali", "job_title": "Buyer", "phone": "081 234 5678"}
    world = await office.customer(contacts=[mali, {"name": "Anan"}])
    await office.customer("Furniture Alley", contacts=[{"name": "Bua"}])
    found = await office.get("/customer-contacts?q=081%20234")
    assert [(c["name"], c["customer_name"]) for c in found["items"]] == [
        ("Mali", "Furniture World")
    ]
    names = [c["name"] for c in (await office.get("/customer-contacts"))["items"]]
    assert names == ["Anan", "Bua", "Mali"]
    await office.delete(world, path=CUSTOMERS)
    names = [c["name"] for c in (await office.get("/customer-contacts"))["items"]]
    assert names == ["Bua"]


# ---- interactions


async def test_ac_crm_01_ac_crm_02_a_call(office):
    world = await office.customer(next_contact_on=day(-1))
    await office.customer("Furniture Alley", next_contact_on=day(3))
    today = await office.customer("Today", next_contact_on=day(0))
    assert today["is_due"]
    assert await office.found("due=true&sort=next_contact_on") == ["Furniture World", "Today"]
    called = await office.talk(world, next_contact_on=day(7), status="interested")
    assert (called["next_contact_on"], called["status"]) == (day(7), "interested")
    assert datetime.fromisoformat(called["last_contact_at"]) == NOW
    assert await office.found("due=true") == ["Today"]
    [listed] = (await office.get("/customers?q=World"))["items"]
    assert listed["last_note"] == "Wants 200 tables"
    [talk] = await office.talks(world)
    assert await office.get(f"/interactions/{talk['id']}") == talk
    assert (talk["kind"], talk["author_name"], talk["text"]) == ("call", "Ann", "Wants 200 tables")
    [entry] = await office.log("kind=interaction")
    assert entry["record_name"] == "CU00001 Furniture World"
    assert "next_contact_on" not in entry["changes"]
    [entry, *_] = await office.log("kind=customer")
    assert entry["record_name"] == "CU00001 Furniture World"
    assert entry["changes"] == {
        "status": ["no_contact", "interested"],
        "next_contact_on": [day(-1), day(7)],
    }


async def test_a_day_to_come_stays_and_one_that_has_come_is_over(office):
    world = await office.customer(next_contact_on=day(3), status="regular")
    called = await office.talk(world)
    assert (called["next_contact_on"], called["status"]) == (day(3), "regular")
    assert (await office.talk(world, next_contact_on=None))["next_contact_on"] is None
    today = await office.customer("Today", next_contact_on=day(0))
    assert (await office.talk(today))["next_contact_on"] is None


async def test_ac_crm_16_a_call_is_no_conflict_for_somebody_who_edits(office):
    world = await office.customer()
    called = await office.talk(world)
    assert called["version"] == world["version"] and called["last_contact_at"]
    changed = await office.change(world, {"notes": "Pays late"}, path=CUSTOMERS)
    assert changed.status_code == 200
    # what comes next is a change of the customer, and the conflict names who made it
    bob = await office.member("sales")
    await office.talk(world, bob, next_contact_on=day(7))
    late = await office.change(changed.json(), {"notes": "x"}, path=CUSTOMERS)
    assert code_of(late) == (409, "version_conflict")
    assert late.json()["details"]["name"] == "Sales"


async def test_no_discount_is_a_discount_too(office):
    world = await office.customer(discount="0")
    assert world["discount"] == "0"
    world = (await office.change(world, {"discount": "5.5"}, path=CUSTOMERS)).json()
    world = (await office.change(world, {"discount": "0"}, path=CUSTOMERS)).json()
    assert world["discount"] == "0"
    [entry, *_] = await office.log("kind=customer")
    assert entry["changes"]["discount"] == ["5.5", "0"]


async def test_no_name_has_a_nul(office):
    assert await office.found("name=%00") == []


async def test_ac_crm_15_an_earlier_one_later(office):
    world = await office.customer()
    await office.talk(world, text="Today")
    yesterday = (NOW - timedelta(days=1)).isoformat()
    after = await office.talk(world, text="Visit", kind="visit", happened_at=yesterday)
    assert datetime.fromisoformat(after["last_contact_at"]) == NOW
    newest, visit = await office.talks(world)
    assert [newest["text"], visit["text"]] == ["Today", "Visit"]
    left = (await office.delete(newest, path="/interactions")).json()
    assert datetime.fromisoformat(left["last_contact_at"]) == NOW - timedelta(days=1)
    earlier = (NOW - timedelta(days=9)).isoformat()
    moved = (await office.change(visit, {"happened_at": earlier}, path="/interactions")).json()
    assert datetime.fromisoformat(moved["last_contact_at"]) == NOW - timedelta(days=9)
    [visit] = await office.talks(world)
    assert (await office.delete(visit, path="/interactions")).json()["last_contact_at"] is None
    gone = await office.delete(visit, path="/interactions")
    assert gone.status_code == 404


async def test_not_in_the_future_and_with_words(office):
    world = await office.customer()
    path = f"/customers/{world['id']}/interactions"
    later = {"kind": "call", "text": "x", "happened_at": (NOW + timedelta(hours=1)).isoformat()}
    refused = await office.send("POST", path, later)
    assert code_of(refused) == (422, "in_future")
    assert refused.json()["fields"] == ["happened_at"]
    for body in ({"kind": "call", "text": " "}, {"kind": "smoke", "text": "x"}):
        assert code_of(await office.send("POST", path, body)) == WRONG
    unzoned = {"kind": "call", "text": "x", "happened_at": "2026-12-01T10:00:00"}
    assert code_of(await office.send("POST", path, unzoned)) == WRONG


async def test_two_people_change_an_interaction(office):
    world = await office.customer()
    await office.talk(world)
    [talk] = await office.talks(world)
    assert (await office.change(talk, {"text": "One"}, path="/interactions")).status_code == 200
    late = await office.change(talk, {"text": "Two"}, path="/interactions")
    assert code_of(late) == (409, "version_conflict")


async def test_the_same_submission_twice(office):
    world = await office.customer()
    path, body = f"/customers/{world['id']}/interactions", {"kind": "call", "text": "x"}
    key = {"Idempotency_Key": "11111111-1111-4111-8111-111111111111"}
    first, second = [await office.send("POST", path, body, **key) for _ in range(2)]
    assert first.json() == second.json() and len(await office.talks(world)) == 1


async def test_ac_crm_17_only_ones_own(office):
    bob = await office.member("sales")
    await office.customer("Of Ann", next_contact_on=day(0))
    await office.customer("Of Bob", bob, next_contact_on=day(0))
    await office.customer("Of nobody", next_contact_on=day(0), manager_id=None)
    assert await office.found("due=true&mine=true") == ["Of Ann", "Of nobody"]
    assert await office.found("due=true&mine=true", bob) == ["Of Bob", "Of nobody"]
    assert len(await office.found("due=true")) == 3


async def test_ac_crm_18_filters(office):
    bob = await office.member("sales")
    await office.customer("Of Ann")
    theirs = await office.customer("Of Bob", bob, status="regular", next_contact_on=day(1))
    assert await office.found(f"manager_id={theirs['manager_id']}") == ["Of Bob"]
    assert await office.found("status=regular") == ["Of Bob"]
    assert await office.found("sort=next_contact_on") == ["Of Bob", "Of Ann"]


async def test_ac_crm_19_delete_and_restore(office):
    world = await office.customer(contacts=[{"name": "Mali"}], addresses=[ROAD])
    world = await office.talk(world)
    assert (await office.delete(world, path=CUSTOMERS)).status_code == 204
    assert await office.found() == [] and await office.found("deleted=true") == ["Furniture World"]
    gone = await office.get(f"/customers/{world['id']}")
    refused = await office.change(gone, {"name": "X"}, path=CUSTOMERS)
    assert code_of(refused) == (409, "record_deleted")
    path = f"/customers/{world['id']}/interactions"
    refused = await office.send("POST", path, {"kind": "call", "text": "x"})
    assert code_of(refused) == (409, "record_deleted")
    version = f'"{gone["version"]}"'
    back = await office.send("POST", f"/customers/{world['id']}/restore", If_Match=version)
    assert {**back.json(), "version": 0} == {**world, "version": 0}
    assert len(await office.talks(world)) == 1
    actions = [entry["action"] for entry in await office.log("kind=customer")]
    assert actions == ["restore", "delete", "create"]


async def test_ac_crm_20_rights(office):
    world = await office.customer()
    buyer = await office.member("purchasing")
    for path in (CUSTOMERS, "/customer-contacts", "/customer-managers"):
        assert code_of(await office.send("GET", path, person=buyer)) == FORBIDDEN
    keeper = await office.member("warehouse")
    assert (await office.get(f"/customers/{world['id']}", keeper))["name"] == "Furniture World"
    path = f"/customers/{world['id']}/interactions"
    refused = await office.send("POST", path, {"kind": "call", "text": "x"}, keeper)
    assert code_of(refused) == FORBIDDEN
    other, bob = await office.api.company("B", "bob@example.com")
    for hidden in (f"/customers/{world['id']}", path):
        assert (await bob.inside(other, "GET", hidden)).status_code == 404
