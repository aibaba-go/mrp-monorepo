"""Vendors and purchase terms (FR-VEN, FR-ITM-04, FR-ITM-07)."""

import asyncio

import pytest

from tests.integration.conftest import code_of
from tests.integration.test_items import ANN, FORBIDDEN, WRONG, Office

VENDORS, TERMS = "/vendors", "/purchase-terms"
TAX_ID = "0105536000313"


class Buyers(Office):
    async def vendor(self, name: str = "Wood Inc.", **more) -> dict:
        response = await self.send("POST", VENDORS, {"name": name, **more})
        assert response.status_code == 201, response.text
        return response.json()

    async def bought(self, name: str = "Table top", unit: str = "pcs") -> dict:
        return await self.add(name, unit, source="purchased")

    async def term(self, item: dict, vendor: dict, price: str = "5", **more) -> dict:
        body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": price, **more}
        response = await self.send("POST", TERMS, body)
        assert response.status_code == 201, response.text
        return response.json()

    async def terms(self, item: dict, person=None) -> list[dict]:
        return await self.get(f"/items/{item['id']}/purchase-terms", person)


@pytest.fixture
async def office(api) -> Buyers:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    return Buyers(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


# ---- vendors


async def test_ac_ven_01_only_a_name(office):
    vendor = await office.vendor()
    assert (vendor["code"], vendor["country"], vendor["currency"]) == ("V00001", "TH", "THB")
    assert (vendor["contacts"], vendor["tax_id"], vendor["deleted"]) == ([], None, False)
    [entry] = await office.log("kind=vendor")
    assert (entry["action"], entry["record_name"]) == ("create", "V00001 Wood Inc.")


async def test_ac_ven_02_the_number_is_taken(office):
    vendor = await office.vendor()
    refused = await office.send("POST", VENDORS, {"name": "Other", "code": "V00001"})
    assert code_of(refused) == (409, "number_taken") and refused.json()["fields"] == ["code"]
    second = await office.vendor("Other")
    refused = await office.change(second, {"code": vendor["code"]}, path=VENDORS)
    assert code_of(refused) == (409, "number_taken")


async def test_ac_ven_03_check_digit(office):
    refused = await office.send("POST", VENDORS, {"name": "A", "tax_id": "0105536000316"})
    assert code_of(refused) == (422, "tax_id_check_digit")
    assert refused.json()["fields"] == ["tax_id"]
    vendor = await office.vendor(tax_id="0-1055-36000-31-3", branch_code="00000")
    assert (vendor["tax_id"], vendor["branch_code"]) == (TAX_ID, "00000")
    refused = await office.change(vendor, {"branch_code": "12"}, path=VENDORS)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["branch_code"]


async def test_ac_ven_04_other_countries(office):
    chinese = {"country": "CN", "tax_id": "91310000MA1FL0AB1X", "currency": "CNY"}
    vendor = await office.vendor(**chinese)
    assert vendor["tax_id"] == "91310000MA1FL0AB1X"
    refused = await office.change(vendor, {"branch_code": "00000"}, path=VENDORS)
    assert code_of(refused) == (422, "not_applicable")
    # back in Thailand the number is checked, even if it was not sent
    refused = await office.change(vendor, {"country": "TH"}, path=VENDORS)
    assert code_of(refused) == (422, "tax_id_check_digit")
    thai = await office.vendor(branch_code="00001")
    moved = (await office.change(thai, {"country": "CN"}, path=VENDORS)).json()
    assert moved["branch_code"] is None


async def test_ac_ven_05_contacts(office):
    people = [{"name": "Anan"}, {"name": "Mali", "phone": "02 123 4567", "email": "M@Wood.TH"}]
    vendor = await office.vendor(contacts=people)
    mali = vendor["contacts"][1]
    assert mali == {
        "name": "Mali",
        "job_title": None,
        "phone": "02 123 4567",
        "email": "m@wood.th",
    }
    wanted = {"contacts": [mali, {"name": "Somchai", "job_title": "Sales", "email": ""}]}
    changed = (await office.change(vendor, wanted, path=VENDORS)).json()
    assert [c["name"] for c in changed["contacts"]] == ["Mali", "Somchai"]
    assert changed["version"] > vendor["version"]
    [entry, _] = await office.log("kind=vendor")
    assert entry["changes"] == {
        "contacts": [
            "Anan; Mali, 02 123 4567, m@wood.th",
            "Mali, 02 123 4567, m@wood.th; Somchai, Sales",
        ]
    }
    old = await office.change(vendor, {"contacts": []}, path=VENDORS)
    assert code_of(old) == (409, "version_conflict")
    same = await office.change(changed, {"contacts": changed["contacts"]}, path=VENDORS)
    assert same.json() == changed
    assert len(await office.log("kind=vendor")) == 2


async def test_wrong_values_name_their_field(office):
    for field, value in {
        "currency": "XXX",
        "country": "Thailand",
        "lead_time_days": -1,
        "payment_days": 400,
        "payment_from": "later",
        "email": "nobody",
        "name": " ",
        "contacts": [{"name": str(n)} for n in range(51)],
    }.items():
        refused = await office.send("POST", VENDORS, {"name": "A", field: value})
        assert code_of(refused) == WRONG and refused.json()["fields"] == [field]


async def test_ac_ven_06_search_in_thai(office):
    await office.vendor(other_name="บริษัท ไม้ จำกัด", tax_id=TAX_ID)
    await office.vendor("Chemicals Inc.", phone="053 111")
    for q, found in {"ไม้": ["Wood Inc."], TAX_ID: ["Wood Inc."], "053": ["Chemicals Inc."]}.items():
        page = await office.get(f"/vendors?q={q}")
        assert [v["name"] for v in page["items"]] == found
    by_name = await office.get("/vendors?sort=name")
    assert [v["name"] for v in by_name["items"]] == ["Chemicals Inc.", "Wood Inc."]


async def test_ac_ven_07_a_vendor_with_terms_stays(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor)
    refused = await office.delete(vendor, path=VENDORS)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "A00001 Table top"}
    assert (await office.delete(term, path=TERMS)).status_code == 204
    assert (await office.delete(vendor, path=VENDORS)).status_code == 204


async def test_ac_itm_26_an_item_with_terms_stays(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor)
    await office.term(item, vendor, "4")
    refused = await office.delete(item)
    assert code_of(refused) == (409, "in_use")
    assert refused.json()["details"] == {"users": "Wood Inc."}
    for one in await office.terms(item):
        await office.delete(one, path=TERMS)
    assert term and (await office.delete(item)).status_code == 204


async def test_ac_ven_08_delete_and_restore(office):
    vendor = await office.vendor(contacts=[{"name": "Mali"}])
    assert (await office.delete(vendor, path=VENDORS)).status_code == 204
    assert (await office.get("/vendors"))["items"] == []
    [gone] = (await office.get("/vendors?deleted=true"))["items"]
    assert gone["deleted"]
    present = await office.get(f"/vendors/{vendor['id']}")
    refused = await office.change(present, {"name": "X"}, path=VENDORS)
    assert code_of(refused) == (409, "record_deleted")
    path, version = f"/vendors/{vendor['id']}/restore", f'"{present["version"]}"'
    restored = await office.send("POST", path, If_Match=version)
    assert restored.status_code == 200 and not restored.json()["deleted"]
    assert restored.json()["contacts"][0]["name"] == "Mali"
    actions = [entry["action"] for entry in await office.log("kind=vendor")]
    assert actions == ["restore", "delete", "create"]


async def test_ac_ven_09_the_currency_stays_with_the_prices(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor)
    refused = await office.change(vendor, {"currency": "USD", "name": "New"}, path=VENDORS)
    assert code_of(refused) == (409, "currency_in_use")
    assert refused.json()["fields"] == ["currency"]
    assert (await office.get(f"/vendors/{vendor['id']}")) == vendor
    await office.delete(term, path=TERMS)
    changed = await office.change(vendor, {"currency": "USD"}, path=VENDORS)
    assert changed.json()["currency"] == "USD"


# ---- purchase terms


async def test_ac_ven_10_terms_on_both_pages(office):
    vendor, item = await office.vendor(lead_time_days=3), await office.bought()
    term = await office.term(item, vendor, "5.00")
    assert (term["price"], term["currency"], term["price_per_unit"]) == ("5", "THB", "5")
    assert (term["lead_time_days"], term["vendor_lead_time_days"]) == (None, 3)
    assert (term["priority"], term["min_quantity"], term["is_best"]) == (10, "0", True)
    assert await office.terms(item) == [term]
    assert (await office.get(f"/vendors/{vendor['id']}/purchase-terms"))["items"] == [term]
    [entry] = await office.log("kind=purchase_term")
    assert entry["record_name"] == "A00001 Table top – Wood Inc."


async def test_ac_ven_11_an_item_that_is_made(office):
    vendor, table = await office.vendor(), await office.add("Table")
    body = {"item_id": table["id"], "vendor_id": vendor["id"], "price": "5"}
    refused = await office.send("POST", TERMS, body)
    assert code_of(refused) == (422, "not_applicable")
    # bought before, made now: the terms are kept, but nobody buys any more
    item = await office.bought()
    await office.term(item, vendor)
    assert (await office.change(item, {"source": "made"})).status_code == 200
    [term] = await office.terms(item)
    assert not term["is_best"]
    [seen] = (await office.get(f"/vendors/{vendor['id']}/purchase-terms"))["items"]
    assert not seen["is_best"]


async def test_ac_ven_12_deleted_or_unknown(office):
    vendor, item, other = await office.vendor(), await office.bought(), await office.vendor("B")
    await office.delete(vendor, path=VENDORS)
    body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": "5"}
    refused = await office.send("POST", TERMS, body)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["vendor_id"]
    refused = await office.send("POST", TERMS, body | {"vendor_id": item["id"]})
    assert refused.json()["fields"] == ["vendor_id"]
    await office.delete(item)
    refused = await office.send("POST", TERMS, body | {"vendor_id": other["id"]})
    assert refused.json()["fields"] == ["item_id"]
    assert code_of(await office.send("GET", f"/items/{vendor['id']}/purchase-terms"))[0] == 404


async def test_ac_ven_13_boxes(office):
    vendor, item = await office.vendor(), await office.bought()
    box = {"vendor_unit": "box", "conversion": "40", "whole_units_only": True, "min_quantity": "2"}
    term = await office.term(item, vendor, "400.00", **box)
    assert {name: term[name] for name in box} == box
    assert (term["price"], term["price_per_unit"], term["unit_name"]) == ("400", "10", "pcs")
    # without the box there is nothing left to convert
    term = (await office.change(term, {"vendor_unit": None}, path=TERMS)).json()
    assert (term["conversion"], term["whole_units_only"]) == ("1", False)
    refused = await office.change(term, {"vendor_unit": "box"}, path=TERMS)
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["conversion"]


async def test_ac_ven_14_nothing_to_convert(office):
    vendor, item = await office.vendor(), await office.bought()
    body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": "5"}
    for field, value in {"conversion": "40", "whole_units_only": True}.items():
        refused = await office.send("POST", TERMS, body | {field: value})
        assert code_of(refused) == (422, "not_applicable")
        assert refused.json()["fields"] == [field]
    refused = await office.send("POST", TERMS, body | {"vendor_unit": "box"})
    assert code_of(refused) == WRONG and refused.json()["fields"] == ["conversion"]


async def test_ac_ven_15_16_the_best_term(office):
    a, b, item = await office.vendor("A"), await office.vendor("B"), await office.bought()
    await office.term(item, a, "12")
    box = await office.term(item, b, "400", vendor_unit="box", conversion="40")
    assert [(t["vendor_name"], t["is_best"]) for t in await office.terms(item)] == [
        ("B", True),
        ("A", False),
    ]
    await office.change(box, {"priority": 9}, path=TERMS)
    assert [t["vendor_name"] for t in await office.terms(item) if t["is_best"]] == ["A"]
    [seen] = (await office.get(f"/vendors/{b['id']}/purchase-terms"))["items"]
    assert not seen["is_best"]


async def test_one_item_has_at_most_50_terms(office):
    a, b, item = await office.vendor("A"), await office.vendor("B"), await office.bought()
    for n in range(49):
        await office.term(item, a, str(n))
    bodies = [{"item_id": item["id"], "vendor_id": v["id"], "price": "5"} for v in (a, b)]
    both = await asyncio.gather(*(office.send("POST", TERMS, body) for body in bodies))
    assert sorted(answer.status_code for answer in both) == [201, 409]
    assert "too_many" in [code_of(answer)[1] for answer in both if answer.status_code == 409]


async def test_the_same_submission_twice(office):
    vendor, item = await office.vendor(), await office.bought()
    body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": "5"}
    key = {"Idempotency_Key": "11111111-1111-4111-8111-111111111111"}
    first, second = [await office.send("POST", TERMS, body, **key) for _ in range(2)]
    assert first.json() == second.json() and len(await office.terms(item)) == 1


async def test_ac_itm_24_the_unit_stays_with_the_prices(office):
    vendor, item = await office.vendor(), await office.bought("Varnish", "kg")
    term = await office.term(item, vendor)
    pieces = {"unit_id": office.units["pcs"]}
    refused = await office.change(item, pieces)
    assert code_of(refused) == (409, "unit_in_use") and refused.json()["fields"] == ["unit_id"]
    assert (await office.change(item, {"name": "Lacquer"})).status_code == 200
    await office.delete(term, path=TERMS)
    item = await office.get(f"/items/{item['id']}")
    assert (await office.change(item, pieces)).status_code == 200


async def test_deleting_the_vendor_while_somebody_adds_a_term(office):
    vendor, item = await office.vendor(), await office.bought()
    body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": "5"}
    added, deleted = await asyncio.gather(
        office.send("POST", TERMS, body), office.delete(vendor, path=VENDORS)
    )
    assert (added.status_code, deleted.status_code) in ((201, 409), (422, 204))


# ---- rights


async def test_ac_ven_17_no_costs(office):
    vendor, item = await office.vendor(lead_time_days=3), await office.bought()
    term = await office.term(item, vendor, "5", vendor_part_no="W-1")
    keeper = await office.member("warehouse")
    [seen] = await office.terms(item, keeper)
    assert "price" not in seen and "price_per_unit" not in seen
    assert (seen["vendor_part_no"], seen["vendor_lead_time_days"]) == ("W-1", 3)
    page = await office.get(f"/vendors/{vendor['id']}/purchase-terms", keeper)
    assert "price" not in page["items"][0]
    refused = await office.change(term, {"priority": 1}, keeper, path=TERMS)
    assert code_of(refused) == FORBIDDEN


async def test_the_order_does_not_tell_the_prices(office):
    item = await office.bought()
    for name, price in (("A", "9"), ("B", "5"), ("C", "7")):
        await office.term(item, await office.vendor(name), price)
    assert [t["vendor_name"] for t in await office.terms(item)] == ["B", "C", "A"]
    keeper = await office.member("warehouse")
    seen = await office.terms(item, keeper)
    assert [(t["vendor_name"], t["is_best"]) for t in seen] == [
        ("A", False),
        ("B", True),
        ("C", False),
    ]


async def test_changing_terms_without_seeing_prices(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor)
    permissions = ["items:read", "vendors:read", "vendors:update"]
    role = await office.send("POST", "/roles", {"name": "Clerk", "permissions": permissions})
    clerk = await office.member(role.json()["id"])
    assert code_of(await office.change(term, {"price": "6"}, clerk, path=TERMS)) == FORBIDDEN
    body = {"item_id": item["id"], "vendor_id": vendor["id"], "price": "5"}
    assert code_of(await office.send("POST", TERMS, body, clerk)) == FORBIDDEN
    # what the price is for is a part of the price
    box = {"vendor_unit": "box", "conversion": "40"}
    assert code_of(await office.change(term, box, clerk, path=TERMS)) == FORBIDDEN
    changed = await office.change(term, {"vendor_part_no": "W-2"}, clerk, path=TERMS)
    assert changed.status_code == 200 and "price" not in changed.json()
    assert (await office.terms(item))[0]["price"] == "5"


async def test_ac_ven_18_the_log_has_no_costs(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor, "5.00")
    await office.change(term, {"price": "5.20", "priority": 11}, path=TERMS)
    [entry, first] = await office.log("kind=purchase_term")
    assert entry["changes"] == {"price": None, "priority": [10, 11]}
    assert first["changes"]["price"] is None


async def test_ac_ven_19_sales_sees_no_vendors(office):
    item, sales = await office.bought(), await office.member("sales")
    for path in (VENDORS, f"/items/{item['id']}/purchase-terms"):
        assert code_of(await office.send("GET", path, person=sales)) == FORBIDDEN


async def test_another_company_sees_nothing(office):
    vendor, item = await office.vendor(), await office.bought()
    term = await office.term(item, vendor)
    other, bob = await office.api.company("B", "bob@example.com")
    for method, path in (
        ("GET", f"/vendors/{vendor['id']}"),
        ("GET", f"/items/{item['id']}/purchase-terms"),
        ("DELETE", f"/purchase-terms/{term['id']}"),
    ):
        answer = await bob.inside(other, method, path, If_Match='"1"')
        assert answer.status_code == 404
