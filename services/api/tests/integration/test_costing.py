"""Cost estimates and exchange rates (FR-CST, FR-VEN-08)."""

import pytest

from tests.integration.conftest import code_of
from tests.integration.test_items import ANN, FORBIDDEN, WRONG
from tests.integration.test_purchasing import VENDORS, Buyers
from tests.integration.test_recipes import BOMS, Factory, operation, tables

RATES = "/exchange-rates"


class Office(Factory, Buyers):
    async def cost(self, bom: dict, *quantities: str) -> list[dict]:
        query = "&".join(f"quantity={q}" for q in quantities or ("1",))
        return await self.get(f"/boms/{bom['id']}/cost?{query}")

    async def rate(self, currency: str, rate: str | None):
        response = await self.send("PUT", f"{RATES}/{currency}", {"rate": rate})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
async def office(api) -> Office:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    return Office(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


async def priced(office: Office) -> tuple[dict, dict, dict]:
    """(table, BOM, vendor): the example factory with its prices: 5.00, 2.00 and 3.00"""
    table, top, leg, varnish, bom = await tables(office)
    vendor = await office.vendor()
    for item, price, days in ((top, "5", 3), (leg, "2", None), (varnish, "3", 21)):
        await office.term(item, vendor, price, lead_time_days=days)
    return table, bom, vendor


async def assembled(office: Office, table: dict, bom: dict, **more) -> dict:
    work = operation(
        await office.center(hourly_rate="90"), setup_minutes="30", cycle_minutes="2", **more
    )
    routing = await office.routing(table, work)
    return (await office.change(bom, {"routing_ids": [routing["id"]]}, path=BOMS)).json()


async def test_ac_cst_01_a_table(office):
    _, bom, vendor = await priced(office)
    [found] = await office.cost(bom)
    assert (found["materials"], found["operations"], found["total"]) == ("14.5", "0", "14.5")
    assert found["complete"] and found["without_routing"] == ["A00004 Wooden table"]
    varnish = found["part_costs"][2]
    assert (varnish["quantity"], varnish["unit_name"], varnish["cost"]) == ("0.5", "l", "1.5")
    assert (varnish["vendor_id"], varnish["price"], varnish["price_unit"]) == (
        vendor["id"],
        "3",
        "l",
    )


async def test_ac_cst_02_two_quantities(office):
    table, bom, _ = await priced(office)
    bom = await assembled(office, table, bom)
    one, ten = await office.cost(bom, "1", "10")
    sums = ("materials", "operations", "total", "per_piece")
    assert [one[name] for name in sums] == ["14.5", "48", "62.5", "62.5"]
    assert [ten[name] for name in sums] == ["145", "75", "220", "22"]
    [work] = ten["operation_costs"]
    assert (work["minutes"], work["routing_code"], work["work_center_name"]) == (
        "50",
        "R00001",
        "Assembling",
    )
    for wrong in ("0", "-1", "x"):
        refused = await office.send("GET", f"/boms/{bom['id']}/cost?quantity={wrong}")
        assert code_of(refused) == WRONG
    many = "&".join(["quantity=1"] * 6)
    assert code_of(await office.send("GET", f"/boms/{bom['id']}/cost?{many}")) == WRONG


async def test_ac_cst_03_a_part_that_is_made(office):
    wood, leg = await office.bought("Wood", "kg"), await office.add("Table leg")
    table, vendor = await office.add("Wooden table"), await office.vendor()
    await office.term(wood, vendor, "10")
    turning = await office.routing(
        leg, operation(await office.center("Turning"), "Turn", variable_cost="1", cycle_minutes="3")
    )
    await office.bom(leg, (wood, "0.5"), routing_ids=[turning["id"]])
    bom = await office.bom(table, (leg, "4"))
    [found] = await office.cost(bom, "10")
    [only] = found["part_costs"]
    assert (only["item_name"], only["quantity"], only["cost"]) == ("Wood", "20", "200")
    [turned] = found["operation_costs"]
    assert (turned["quantity"], turned["minutes"], turned["cost"]) == ("40", "120", "40")


async def test_ac_cst_05_the_sum_decides_the_price(office):
    bolt, frame, table = (
        await office.bought("Bolt"),
        await office.add("Frame"),
        await office.add("Table"),
    )
    vendor = await office.vendor()
    await office.term(bolt, vendor, "1", min_quantity="20", priority=20)
    await office.term(bolt, vendor, "2")
    await office.bom(frame, (bolt, "10"))
    bom = await office.bom(table, (bolt, "10"), (frame, "1"))
    [found] = await office.cost(bom)
    assert [(p["quantity"], p["price"], p["cost"]) for p in found["part_costs"]] == [
        ("20", "1", "20")
    ]


async def test_a_deleted_bom_has_no_estimate(office):
    """Its product may be a part of its own parts now."""
    a, b = await office.add("a"), await office.add("b")
    first = await office.bom(a, (b, "2"))
    await office.delete(first, path=BOMS)
    await office.bom(b, (a, "3"))
    refused = await office.send("GET", f"/boms/{first['id']}/cost?quantity=1")
    assert code_of(refused) == (409, "record_deleted")


async def test_ac_cst_09_ac_cst_10_what_is_not_known(office):
    table, top, leg, _, bom = await tables(office)
    leg = (await office.change(leg, {"source": "made"})).json()
    chinese = await office.vendor("Shenzhen", country="CN", currency="CNY")
    await office.term(top, chinese, "400", vendor_unit="box", conversion="40")
    [found] = await office.cost(bom, "10")
    assert not found["complete"] and found["total"] == "0"
    assert [(p["item_name"], p["problem"], p["cost"]) for p in found["part_costs"]] == [
        ("Table top", "no_rate", None),
        ("Table leg", "no_bom", None),
        ("Varnish", "no_terms", None),
    ]
    assert found["part_costs"][0]["currency"] == "CNY"
    await office.rate("CNY", "4.85")
    [found] = await office.cost(bom, "10")
    assert (found["part_costs"][0]["cost"], found["total"]) == ("485", "485")
    assert not found["complete"]


async def test_ac_cst_11_the_longest_lead_time(office):
    _, bom, vendor = await priced(office)
    [found] = await office.cost(bom)
    assert (found["lead_time_days"], found["lead_time_complete"]) == (21, False)
    await office.change(vendor, {"lead_time_days": 30}, path=VENDORS)
    [found] = await office.cost(bom)
    assert (found["lead_time_days"], found["lead_time_complete"]) == (30, True)


async def test_ac_cst_12_a_rate(office):
    rates = await office.get(RATES)
    assert len(rates) == 9 and rates[0] == {"currency": "USD", "rate": None}
    changed = await office.rate("CNY", "4.85")
    assert {"currency": "CNY", "rate": "4.85"} in changed
    await office.rate("CNY", "4.850000")  # the same
    await office.rate("CNY", "4.9")
    await office.rate("CNY", None)
    await office.rate("CNY", None)
    entries = await office.log("kind=exchange_rate")
    assert [entry["changes"]["rate"] for entry in entries] == [
        ["4.9", None],
        ["4.85", "4.9"],
        [None, "4.85"],
    ]
    assert entries[0]["record_name"] == "CNY"
    for currency, rate in (("CNY", "0"), ("CNY", "1.1234567"), ("XXX", "1"), ("THB", "2")):
        refused = await office.send("PUT", f"{RATES}/{currency}", {"rate": rate})
        assert refused.status_code in (404, 422)


async def test_ac_ven_21_the_best_term_in_two_currencies(office):
    thai, chinese = (
        await office.vendor("Thai"),
        await office.vendor("Chinese", country="CN", currency="CNY"),
    )
    item = await office.bought()
    await office.term(item, thai, "12")
    await office.term(item, chinese, "2.10")

    async def best() -> list[str]:
        return [t["vendor_name"] for t in await office.terms(item) if t["is_best"]]

    assert await best() == ["Thai"]
    await office.rate("CNY", "4.85")
    assert await best() == ["Chinese"]
    [seen] = (await office.get(f"/vendors/{thai['id']}/purchase-terms"))["items"]
    assert not seen["is_best"]
    await office.rate("CNY", None)
    assert await best() == ["Thai"]


async def test_ac_cst_13_no_costs(office):
    _, bom, _ = await priced(office)
    keeper = await office.member("warehouse")
    for path in (f"/boms/{bom['id']}/cost?quantity=1", RATES):
        assert code_of(await office.send("GET", path, person=keeper)) == FORBIDDEN
    refused = await office.send("PUT", f"{RATES}/CNY", {"rate": "5"}, keeper)
    assert code_of(refused) == FORBIDDEN
    permissions = ["costs:read"]
    role = await office.send("POST", "/roles", {"name": "Only costs", "permissions": permissions})
    clerk = await office.member(role.json()["id"])
    path = f"/boms/{bom['id']}/cost?quantity=1"
    assert code_of(await office.send("GET", path, person=clerk)) == FORBIDDEN
    assert code_of(await office.send("PUT", f"{RATES}/CNY", {"rate": "5"}, clerk)) == FORBIDDEN
    other, bob = await office.api.company("B", "bob@example.com")
    await office.rate("CNY", "4.85")
    assert {"currency": "CNY", "rate": None} in (await bob.inside(other, "GET", RATES)).json()
    assert (await bob.inside(other, "GET", path)).status_code == 404
