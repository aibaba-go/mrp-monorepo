"""Quotations and the settings that they begin with (FR-INQ-08 to 15, FR-SET-13)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core import clock
from tests.integration.conftest import code_of
from tests.integration.test_crm import CUSTOMERS
from tests.integration.test_inquiries import INQUIRIES, Desk
from tests.integration.test_items import ANN, FORBIDDEN, WRONG

QUOTATIONS = "/quotations"
NOW = datetime(2026, 12, 29, 18, 30, tzinfo=UTC)  # already the 30th in Thailand
TODAY = date(2026, 12, 30)


def day(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def prices(**of: str) -> list[dict]:
    """q100="10.5": 100 pieces at 10.5; an empty text is no price."""
    return [{"quantity": q[1:], "price": price or None} for q, price in of.items()]


class Offers(Desk):
    def offer(self, description="Oak table", *, unit="pcs", **more) -> dict:
        body = {"description": description, "unit_id": self.units[unit]}
        return {**body, "prices": prices(q100="10", q200="9"), **more}

    async def quotation(self, person=None, **body) -> dict:
        response = await self.send("POST", QUOTATIONS, body, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def draft(self, *lines: dict, customer=None, **terms) -> dict:
        customer = customer or await self.customer()
        made = await self.quotation(customer_id=customer["id"], title="Tables")
        changed = await self.change(made, {"lines": list(lines), **terms}, path=QUOTATIONS)
        assert changed.status_code == 200, changed.text
        return changed.json()

    async def do(self, quotation: dict, action: str, body=None, person=None, method="POST"):
        path = f"/quotations/{quotation['id']}/{action}"
        version = f'"{quotation["version"]}"'
        return await self.send(method, path, body, person, If_Match=version)

    async def done(self, quotation: dict, action: str, body=None, method="POST") -> dict:
        response = await self.do(quotation, action, body, method=method)
        assert response.status_code == 200, response.text
        return response.json()

    async def cost(self, item: dict, price: str, **more) -> dict:
        """A purchase term of an item."""
        vendor = (await self.send("POST", "/vendors", {"name": f"V {item['code']}"})).json()
        body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": price, **more}
        response = await self.send("POST", "/purchase-terms", body)
        assert response.status_code == 201, response.text
        return response.json()

    async def made(self) -> tuple[dict, dict, dict]:
        """(table, its BOM, the purchase term of its part): one table costs 14.50"""
        table, kit = await self.add("Table"), await self.add("Kit", source="purchased")
        term = await self.cost(kit, "14.5")
        body = {"item_id": table["id"], "lines": [{"item_id": kit["id"], "quantity": "1"}]}
        bom = (await self.send("POST", "/boms", body)).json()
        return table, bom, term


@pytest.fixture
async def offers(api, monkeypatch) -> Offers:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    monkeypatch.setattr(clock, "utcnow", lambda: NOW)
    return Offers(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


# ---- drafts


async def test_ac_inq_13_from_an_inquiry(offers):
    world = await offers.customer(discount="5", payment_days=30, payment_from="end_of_month")
    inquiry = await offers.inquiry(
        world, offers.line("Oak table", "100", "200"), contact_name="Mali"
    )
    made = await offers.quotation(inquiry_id=inquiry["id"])
    assert (made["code"], made["number"], made["status"]) == ("QT00001", 1, "draft")
    assert (made["title"], made["contact_name"]) == ("200 oak tables", "Mali")
    assert (made["tax_rate"], made["discount"]) == ("7", "5")
    assert (made["payment_days"], made["payment_from"]) == (30, "end_of_month")
    assert (made["valid_until"], made["manager_name"]) == (day(30), "Ann")
    [line] = made["lines"]
    assert (line["description"], line["unit_name"]) == ("Oak table", "pcs")
    assert [(p["quantity"], p["price"]) for p in line["prices"]] == [("100", None), ("200", None)]
    assert made["totals"] is None


async def test_ac_inq_14_a_customer_abroad(offers):
    lion = await offers.customer("Lion", country="SG", currency="SGD", language="en")
    made = await offers.quotation(customer_id=lion["id"], title="Tables")
    assert (made["currency"], made["tax_rate"], made["language"]) == ("SGD", "0", "en")
    assert made["lines"] == []


async def test_the_selling_price_is_proposed(offers):
    table = await offers.add("Table", selling_price="70")
    for currency, price in (("THB", "70"), ("USD", None)):
        customer = await offers.customer(currency, currency=currency)
        inquiry = await offers.inquiry(customer, offers.line("T", "5", item_id=table["id"]))
        made = await offers.quotation(inquiry_id=inquiry["id"])
        assert made["lines"][0]["prices"][0]["price"] == price


async def test_for_whom_and_what(offers):
    world = await offers.customer()
    for body, field in (({"title": "x"}, "customer_id"), ({"customer_id": world["id"]}, "title")):
        refused = await offers.send("POST", QUOTATIONS, body)
        assert code_of(refused) == WRONG and refused.json()["fields"] == [field]
    inquiry = await offers.inquiry(world)
    await offers.delete(inquiry, path=INQUIRIES)
    refused = await offers.send("POST", QUOTATIONS, {"inquiry_id": inquiry["id"]})
    assert code_of(refused) == (409, "record_deleted")


async def test_ac_inq_15_two_people_edit(offers):
    draft = await offers.draft(offers.offer())
    first = {"lines": [offers.offer(prices=prices(q100="8"))]}
    assert (await offers.change(draft, first, path=QUOTATIONS)).status_code == 200
    late = await offers.change(draft, {"lines": [offers.offer()]}, path=QUOTATIONS)
    assert code_of(late) == (409, "version_conflict")


async def test_the_same_again_is_no_change(offers):
    draft = await offers.draft(offers.offer(), notes="Thanks")
    same = await offers.change(
        draft, {"lines": [offers.offer()], "notes": "Thanks"}, path=QUOTATIONS
    )
    assert same.json() == draft
    [entry, _] = await offers.log("kind=quotation")
    assert entry["changes"]["lines"] == [None, "Oak table: 100 × 10 / 200 × 9 pcs"]


async def test_lines_are_checked(offers):
    draft = await offers.draft()
    for line, code in (
        (offers.offer(prices=[*prices(q100="1"), *prices(q100="2")]), "quantity_twice"),
        ({**offers.offer(), "unit_id": None}, "unknown_unit"),
        ({**offers.offer(), "unit_id": draft["id"]}, "unknown_unit"),
    ):
        refused = await offers.change(draft, {"lines": [line]}, path=QUOTATIONS)
        assert code_of(refused) == (422, code)
    kilos = await offers.add("Varnish", "kg")
    line = offers.offer(item_id=kilos["id"])
    changed = (await offers.change(draft, {"lines": [line]}, path=QUOTATIONS)).json()
    assert changed["lines"][0]["unit_name"] == "kg"


# ---- sums


async def calculated(offers: Offers, *lines: dict, person=None, **more) -> dict:
    body = {"currency": "THB", "discount": "0", "tax_rate": "0", "lines": list(lines), **more}
    response = await offers.send("POST", "/quotations/calculate", body, person)
    assert response.status_code == 200, response.text
    return response.json()


async def test_ac_inq_16_sums(offers):
    line = offers.offer(prices=prices(q2="50"))
    expected = {"lines_total": "100", "discount": "10", "net": "90", "tax": "18", "gross": "108"}
    found = await calculated(offers, line, discount="10", tax_rate="20")
    assert found["totals"] == expected
    draft = await offers.draft(line, discount="10", tax_rate="20")
    assert draft["totals"] == expected
    [listed] = (await offers.get(QUOTATIONS))["items"]
    assert listed["gross"] == "108"


async def test_ac_inq_17_the_tax_is_rounded_for_each_line(offers):
    line = offers.offer(prices=prices(q1="95"))
    found = await calculated(offers, line, line, tax_rate="6.75")
    assert (found["totals"]["tax"], found["totals"]["gross"]) == ("12.82", "202.82")


async def test_ac_inq_18_several_quantities_have_no_sum(offers):
    several = offers.offer(discount="10")
    found = await calculated(offers, several, offers.offer(prices=prices(q1="5")))
    assert [p["amount"] for p in found["lines"][0]["prices"]] == ["900", "1620"]
    assert found["totals"] is None
    without = await calculated(offers, offers.offer(prices=prices(q1="")))
    assert without["totals"] is None and without["lines"][0]["prices"][0]["amount"] is None


# ---- costs


async def test_ac_inq_19_costs_and_proposed_prices(offers):
    table, _, _ = await offers.made()
    line = offers.offer(item_id=table["id"], prices=prices(q10="20.30", q20=""))
    first, second = (await calculated(offers, line, markup="40"))["lines"][0]["prices"]
    assert (first["unit_cost"], first["cost_complete"]) == ("14.5", True)
    assert (first["margin"], first["suggested"]) == ("28.6", "20.3")
    # nobody has said how the table is made, nor when the kit comes
    assert (first["without_routing"], first["lead_time_complete"]) == (True, False)
    assert (second["margin"], second["suggested"]) == (None, "20.3")
    dollars = await calculated(offers, line, markup="40", currency="USD")
    assert dollars["rate_missing"] is True
    assert dollars["lines"][0]["prices"][0]["margin"] is None


async def test_costs_that_are_not_known(offers):
    kit = await offers.add("Kit", source="purchased")
    table = await offers.add("Table")
    lines = [offers.offer(item_id=i["id"], prices=prices(q1="5")) for i in (kit, table)]
    found = await calculated(offers, *lines, offers.offer(prices=prices(q1="5")), markup="10")
    for line in found["lines"][:2]:
        [price] = line["prices"]
        assert (price["unit_cost"], price["cost_complete"]) == (None, False)
        assert (price["margin"], price["suggested"]) == (None, None)
    assert "unit_cost" not in found["lines"][2]["prices"][0]  # there is nothing to ask about


async def test_costs_of_what_is_bought(offers):
    kit = await offers.add("Kit", source="purchased")
    await offers.cost(kit, "400", vendor_unit="box", conversion="40")
    line = offers.offer(item_id=kit["id"], prices=prices(q10="20"))
    [price] = (await calculated(offers, line))["lines"][0]["prices"]
    assert (price["unit_cost"], price["margin"]) == ("10", "50.0")


async def test_ac_inq_20_sales_see_no_costs(offers):
    table, _, _ = await offers.made()
    seller = await offers.member("sales")
    line = offers.offer(item_id=table["id"], prices=prices(q10="20"))
    found = await calculated(offers, line, person=seller, markup="40")
    assert found["lines"][0]["prices"] == [{"amount": "200"}] and "rate_missing" not in found
    sent = await offers.done(await offers.draft(line), "send")
    hidden = await offers.get(f"/quotations/{sent['id']}", seller)
    for one in (hidden, await offers.get(f"/quotations/{sent['id']}/versions/1", seller)):
        assert not {"unit_cost", "margin", "cost_complete"} & one["lines"][0]["prices"][0].keys()
    assert "14.5" not in str(await offers.log("kind=quotation"))


# ---- versions


async def test_ac_inq_21_costs_of_that_day(offers):
    table, bom, term = await offers.made()
    line = offers.offer(item_id=table["id"], prices=prices(q10="20"))
    sent = await offers.done(await offers.draft(line), "send")
    assert sent["lines"][0]["prices"][0]["unit_cost"] == "14.5"
    assert sent["lines"][0]["bom_revision"] == 1
    assert sent["lines"][0]["prices"][0]["without_routing"] is True
    await offers.change(term, {"price": "18"}, path="/purchase-terms")
    lines = [{"item_id": bom["lines"][0]["item_id"], "quantity": "2"}]
    assert (await offers.change(bom, {"lines": lines}, path="/boms")).status_code == 200
    again = await offers.get(f"/quotations/{sent['id']}")
    assert again == sent
    draft = await offers.done(sent, "versions")
    assert "unit_cost" not in draft["lines"][0]["prices"][0]  # the page works it out
    second = await offers.done(draft, "send")
    assert second["lines"][0]["prices"][0]["unit_cost"] == "36"
    assert second["lines"][0]["bom_revision"] == 2


async def test_ac_inq_22_a_new_version(offers):
    sent = await offers.done(await offers.draft(offers.offer(prices=prices(q1="100"))), "send")
    refused = await offers.change(sent, {"notes": "x"}, path=QUOTATIONS)
    assert code_of(refused) == (409, "wrong_status")
    draft = await offers.done(sent, "versions")
    assert (draft["number"], draft["status"], draft["sent_at"]) == (2, "draft", None)
    assert [v["status"] for v in draft["versions"]] == ["draft", "sent"]
    line = offers.offer(prices=prices(q1="90"))
    draft = (await offers.change(draft, {"lines": [line]}, path=QUOTATIONS)).json()
    second = await offers.done(draft, "send")
    assert [v["status"] for v in second["versions"]] == ["sent", "replaced"]
    first = await offers.get(f"/quotations/{sent['id']}/versions/1")
    assert (first["status"], first["lines"][0]["prices"][0]["price"]) == ("replaced", "100")
    assert (await offers.send("GET", f"/quotations/{sent['id']}/versions/3")).status_code == 404


async def test_a_new_version_is_given_up(offers):
    sent = await offers.done(await offers.draft(offers.offer()), "send")
    draft = await offers.done(sent, "versions")
    back = await offers.done(draft, "draft", method="DELETE")
    assert (back["number"], back["status"]) == (1, "sent")
    assert back["lines"] == sent["lines"]
    first = await offers.draft(offers.offer(), customer=await offers.customer("B"))
    assert code_of(await offers.do(first, "draft", method="DELETE")) == (409, "wrong_status")


async def test_ac_inq_23_prices_are_missing(offers):
    for lines in ([], [offers.offer(prices=prices(q1="5", q2=""))]):
        draft = await offers.draft(*lines)
        refused = await offers.do(draft, "send")
        assert code_of(refused) == (409, "prices_missing")
    draft = await offers.draft(offers.offer(), valid_until=day(-1))
    assert code_of(await offers.do(draft, "send")) == (422, "in_past")


async def test_ac_inq_24_one_quantity_is_accepted(offers):
    single = offers.offer("Delivery", prices=prices(q1="50"))
    sent = await offers.done(await offers.draft(offers.offer(), single, tax_rate="0"), "send")
    first, second = sent["lines"][0]["prices"]
    foreign = sent["id"]
    for chosen in ([], [first["id"], second["id"]]):
        assert code_of(await offers.do(sent, "accept", {"chosen": chosen})) == (
            422,
            "choose_quantity",
        )
    wrong = {"chosen": [second["id"], foreign]}
    assert code_of(await offers.do(sent, "accept", wrong)) == WRONG
    accepted = await offers.done(sent, "accept", {"chosen": [second["id"]]})
    assert (accepted["status"], accepted["totals"]["gross"]) == ("accepted", "1850")
    assert [p["chosen"] for p in accepted["lines"][0]["prices"]] == [False, True]
    assert code_of(await offers.do(accepted, "versions")) == (409, "wrong_status")
    assert code_of(await offers.delete(accepted, path=QUOTATIONS)) == (409, "wrong_status")
    back = await offers.done(accepted, "reopen")
    assert (back["status"], back["totals"]) == ("sent", None)
    assert not any(p["chosen"] for line in back["lines"] for p in line["prices"])


async def test_rejected_and_offered_again(offers):
    sent = await offers.done(await offers.draft(offers.offer()), "send")
    assert code_of(await offers.do(sent, "reject", {"reason": " "})) == WRONG
    rejected = await offers.done(sent, "reject", {"reason": "Too expensive"})
    assert (rejected["status"], rejected["reject_reason"]) == ("rejected", "Too expensive")
    draft = await offers.done(rejected, "versions")
    second = await offers.done(draft, "send")
    assert [v["status"] for v in second["versions"]] == ["sent", "rejected"]


async def test_ac_inq_25_expired(offers, monkeypatch):
    sent = await offers.done(await offers.draft(offers.offer(), valid_until=day(0)), "send")
    assert sent["is_expired"] is False
    monkeypatch.setattr(clock, "utcnow", lambda: NOW + timedelta(days=1))
    [listed] = (await offers.get(QUOTATIONS))["items"]
    assert listed["is_expired"] is True
    chosen = {"chosen": [sent["lines"][0]["prices"][0]["id"]]}
    assert (await offers.done(sent, "accept", chosen))["is_expired"] is False


# ---- inquiries, lists, rights


async def test_ac_inq_26_the_inquiry_follows(offers):
    inquiry = await offers.inquiry(await offers.customer(), status="evaluating")
    made = await offers.quotation(inquiry_id=inquiry["id"])
    body = {"lines": [offers.offer(prices=prices(q1="5"))]}
    draft = (await offers.change(made, body, path=QUOTATIONS)).json()

    async def status() -> str:
        return (await offers.get(f"/inquiries/{inquiry['id']}"))["status"]

    sent = await offers.done(draft, "send")
    assert await status() == "quoted"
    accepted = await offers.done(sent, "accept", {})
    assert await status() == "won"
    [entry, *_] = await offers.log("kind=inquiry")
    assert entry["changes"] == {"status": ["quoted", "won"]}
    await offers.done(accepted, "reopen")
    assert await status() == "quoted"


async def test_a_lost_inquiry_is_won_after_all(offers):
    inquiry = await offers.inquiry(await offers.customer(), status="lost", lost_reason="Price")
    made = await offers.quotation(inquiry_id=inquiry["id"])
    body = {"lines": [offers.offer(prices=prices(q1="5"))]}
    sent = await offers.done((await offers.change(made, body, path=QUOTATIONS)).json(), "send")
    assert (await offers.get(f"/inquiries/{inquiry['id']}"))["status"] == "lost"
    await offers.done(sent, "accept", {})
    found = await offers.get(f"/inquiries/{inquiry['id']}")
    assert (found["status"], found["lost_reason"]) == ("won", None)


async def test_another_accepted_quotation_keeps_the_inquiry_won(offers):
    inquiry = await offers.inquiry(await offers.customer())
    accepted = []
    for _ in range(2):
        made = await offers.quotation(inquiry_id=inquiry["id"])
        body = {"lines": [offers.offer()]}
        draft = (await offers.change(made, body, path=QUOTATIONS)).json()
        sent = await offers.done(draft, "send")
        chosen = {"chosen": [sent["lines"][0]["prices"][1]["id"]]}
        accepted.append(await offers.done(sent, "accept", chosen))
    [entry, *_] = await offers.log("kind=quotation")
    assert entry["changes"]["accepted"] == [None, "Oak table: 200 pcs"]
    for one, status in zip(accepted, ("won", "quoted"), strict=True):
        await offers.done(one, "reopen")
        assert (await offers.get(f"/inquiries/{inquiry['id']}"))["status"] == status


async def test_ac_inq_27_what_a_quotation_uses_stays(offers):
    world, table = await offers.customer(), await offers.add("Table")
    inquiry = await offers.inquiry(world, offers.line("T", "5", item_id=table["id"]))
    made = await offers.quotation(inquiry_id=inquiry["id"])
    refused = await offers.delete(inquiry, path=INQUIRIES)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"]["users"] == "QT00001 200 oak tables"
    for record, path in ((world, CUSTOMERS), (table, "/items")):
        users = (await offers.delete(record, path=path)).json()["details"]["users"]
        assert "QT00001" in users and "IQ00001" in users
    assert (await offers.delete(made, path=QUOTATIONS)).status_code == 204
    assert (await offers.delete(inquiry, path=INQUIRIES)).status_code == 204
    gone = await offers.get(f"/quotations/{made['id']}")
    refused = await offers.do(gone, "restore")
    assert code_of(refused) == (409, "uses_deleted")
    asked = await offers.get(f"/inquiries/{inquiry['id']}")
    path = f"/inquiries/{inquiry['id']}/restore"
    await offers.send("POST", path, If_Match=f'"{asked["version"]}"')
    back = await offers.done(gone, "restore")
    assert back["lines"] == made["lines"] and not back["deleted"]


async def test_the_list(offers):
    world, alley = await offers.customer(), await offers.customer("Alley")
    first = await offers.draft(offers.offer(), customer=world, valid_until=day(9))
    second = await offers.draft(offers.offer(), customer=alley, valid_until=day(5))
    await offers.done(second, "send")

    async def codes(query: str) -> list[str]:
        return [q["code"] for q in (await offers.get(f"/quotations?{query}"))["items"]]

    assert await codes("") == ["QT00002", "QT00001"]
    assert await codes("sort=-valid_until") == ["QT00001", "QT00002"]
    assert await codes("status=sent") == ["QT00002"]
    assert await codes(f"customer_id={world['id']}") == ["QT00001"]
    assert await codes("q=alley") == ["QT00002"]
    assert await codes(f"manager_id={first['manager_id']}&status=draft") == ["QT00001"]


async def test_ac_inq_28_rights(offers):
    sent = await offers.done(await offers.draft(offers.offer()), "send")
    engineer = await offers.member("engineering")
    for method, path in (
        ("GET", QUOTATIONS),
        ("GET", f"/quotations/{sent['id']}"),
        ("GET", f"/quotations/{sent['id']}/versions/1"),
    ):
        assert code_of(await offers.send(method, path, person=engineer)) == FORBIDDEN
    other, bob = await offers.api.company("B", "bob@example.com")
    for path in (f"/quotations/{sent['id']}", f"/quotations/{sent['id']}/versions/1"):
        assert (await bob.inside(other, "GET", path)).status_code == 404


async def test_the_same_submission_twice(offers):
    world = await offers.customer()
    body = {"customer_id": world["id"], "title": "x"}
    key = {"Idempotency_Key": "11111111-1111-4111-8111-111111111111"}
    first, second = [await offers.send("POST", QUOTATIONS, body, **key) for _ in range(2)]
    assert first.json() == second.json()


# ---- settings


async def test_ac_set_15_the_tax_of_new_quotations(offers):
    world = await offers.customer()
    before = await offers.quotation(customer_id=world["id"], title="Before")
    first = await offers.get("/company-settings")
    known = {name: value for name, value in first.items() if value is not None}
    assert known == {"tax_rate": "7", "quotation_days": 30, "version": 0}

    async def change(version: int, **body):
        etag = f'"{version}"'
        return await offers.send("PATCH", "/company-settings", body, If_Match=etag)

    changed = await change(0, tax_rate="10")
    assert changed.json() == {**first, "tax_rate": "10", "version": 1}
    assert code_of(await change(0, tax_rate="11")) == (409, "version_conflict")
    assert (await change(1, quotation_days=14)).json()["version"] == 2
    after = await offers.quotation(customer_id=world["id"], title="After")
    assert (after["tax_rate"], after["valid_until"]) == ("10", day(14))
    assert (await offers.get(f"/quotations/{before['id']}"))["tax_rate"] == "7"
    [_, entry] = await offers.log("kind=company_settings")
    assert entry["changes"] == {"tax_rate": ["7", "10"]}
    for wrong in ({"tax_rate": "100.01"}, {"quotation_days": 0}):
        assert code_of(await change(2, **wrong)) == WRONG
    seller = await offers.member("sales")
    refused = await offers.send("GET", "/company-settings", person=seller)
    assert code_of(refused) == FORBIDDEN
