"""Importing items, vendors, purchase terms, customers and BOMs (FR-COM-15, 23 to 27)."""

import io
from base64 import b64encode
from datetime import timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.modules.imports import files
from app.modules.imports import service as imports
from app.modules.recipes import schemas
from tests.integration.conftest import code_of
from tests.integration.test_items import ANN, FORBIDDEN, Office

WORDS = {
    **{"number": "Number", "result": "Result", "reason": "Reason"},
    "statuses": {"created": "Created", "refused": "Refused", "unchanged": "Unchanged"},
    "messages": {"error.not_a_number": "Not a number", "error.not_there": "No “{value}”"},
}


class Loader(Office):
    async def upload(self, kind: str, content: str | bytes, person=None, name="a.csv") -> dict:
        content = content.encode() if isinstance(content, str) else content
        body = {"kind": kind, "file_name": name, "content": b64encode(content).decode()}
        response = await self.send("POST", "/imports", body, person)
        assert response.status_code == 201, response.text
        return response.json()

    async def do(self, job: dict, action: str, body=None) -> dict:
        response = await self.send("POST", f"/imports/{job['id']}/{action}", body)
        assert response.status_code == 200, response.text
        return response.json()

    async def finished(self, job: dict) -> dict:
        while job["phase"] in ("checking", "running"):
            job = await self.do(job, "step")
        return job

    async def check(self, kind: str, content: str | bytes, **more) -> dict:
        job = await self.upload(kind, content)
        return await self.finished(await self.do(job, "check", {"mapping": job["mapping"], **more}))

    async def run(self, job: dict) -> dict:
        assert job["phase"] == "checked"
        return await self.finished(await self.do(job, "run"))

    async def load(self, kind: str, content: str | bytes, **more) -> dict:
        return await self.run(await self.check(kind, content, **more))

    async def rows(self, job: dict, query: str = "") -> list[dict]:
        return (await self.get(f"/imports/{job['id']}/rows?page_size=200&{query}"))["items"]

    async def reasons(self, job: dict) -> list[tuple]:
        return [
            (row["line"], one["column"], one["message_key"].removeprefix("error."))
            for row in await self.rows(job)
            for one in row["problems"]
        ]

    async def codes(self, path: str) -> dict[str, str]:
        """By name: the number."""
        return {one["name"]: one["code"] for one in (await self.get(path))["items"]}


@pytest.fixture
async def office(api) -> Loader:
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    return Loader(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])


FIVE = """Name,Group,Unit,Selling price
Table,General,pcs,70
Chair,GEN,pcs,30.5
Bench,General,pcs,abc
Stool,General,pcs,"1,234.50"
Shelf,General,pcs,
"""


# ---- the way of a file


async def test_ac_com_41_columns_are_found_by_their_titles(office):
    job = await office.upload("items", FIVE)
    assert job["mapping"] == ["name", "group", "unit", "selling_price"]
    assert (job["phase"], job["file_name"], len(job["first_rows"])) == ("new", "a.csv", 5)
    job = await office.upload("items", "Part No.,Part description,description,x\nA,b,c,d\n")
    assert job["mapping"] == ["code", "name", None, None]
    info = await office.get("/imports/kinds/items")
    assert info["columns"][1] == {"key": "name", "title": "Name", "required": True}


async def test_ac_com_43_a_file_that_cannot_be_read(office):
    body = {"kind": "items", "file_name": "a.xlsx", "content": b64encode(b"\x89PNG").decode()}
    refused = await office.send("POST", "/imports", body)
    assert code_of(refused) == (422, "file_unreadable")
    refused = await office.send("POST", "/imports", {**body, "content": "?"})
    assert code_of(refused) == (422, "file_unreadable")
    refused = await office.send("POST", "/imports", {**body, "kind": "x"})
    assert refused.status_code == 404


async def test_ac_com_08_ac_com_44_one_line_is_wrong(office):
    job = await office.check("items", FIVE)
    assert (job["phase"], job["counts"]) == ("checked", {"created": 4, "refused": 1})
    assert await office.reasons(job) == [(4, "selling_price", "not_a_number")]
    # nothing was written, not even a number was taken
    assert await office.codes("/items") == {}
    assert all(row["record_code"] is None for row in await office.rows(job))
    done = await office.run(job)
    assert (done["phase"], done["counts"]) == ("done", {"created": 4, "refused": 1})
    assert await office.codes("/items") == {
        **{"Table": "A00001", "Chair": "A00002", "Stool": "A00003", "Shelf": "A00004"}
    }
    prices = {i["name"]: i["selling_price"] for i in (await office.get("/items"))["items"]}
    assert prices == {"Table": "70", "Chair": "30.5", "Stool": "1234.5", "Shelf": None}
    entries = await office.log("kind=item")
    assert len(entries) == 4 and {entry["actor_name"] for entry in entries} == {"Ann"}
    refused = await office.send("POST", f"/imports/{job['id']}/run")
    assert code_of(refused) == (409, "wrong_status")


async def result(office: Loader, job: dict) -> list[list[str]]:
    response = await office.send("POST", f"/imports/{job['id']}/result", WORDS)
    assert response.status_code == 200, response.text
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    return [[cell or "" for cell in row] for row in sheet.iter_rows(values_only=True)]


async def test_ac_com_09_the_result_corrected_and_imported_again(office):
    job = await office.load("items", FIVE)
    rows = await result(office, job)
    assert rows[0] == ["Number", "Name", "Group", "Unit", "Selling price", "Result", "Reason"]
    assert rows[1] == ["A00001", "Table", "General", "pcs", "70", "Created", ""]
    assert rows[3][5:] == ["Refused", "Selling price: Not a number"] and rows[3][0] == ""
    rows[3][4] = "12"
    again = await office.load("items", files.write(rows[0], rows[1:]))
    assert again["counts"] == {"created": 1, "unchanged": 4}
    assert (await office.codes("/items"))["Bench"] == "A00005"
    rows = await result(office, again)
    assert rows[0].count("Number") == 1 and rows[3][0] == "A00005"


async def test_ac_com_45_something_has_changed_since_the_check(office):
    job = await office.check("items", "Name,Group,Unit,Barcode\nA,GEN,pcs,X1\nB,GEN,pcs,X2\n")
    assert job["counts"] == {"created": 2}
    await office.add("Other", barcode="X1")
    done = await office.run(job)
    assert done["counts"] == {"created": 1, "refused": 1}
    assert await office.reasons(done) == [(2, "barcode", "barcode_taken")]


@pytest.mark.parametrize("kind", ["items", "vendors", "customers"])
async def test_ac_com_45_a_number_that_somebody_has_used_since(office, kind):
    if kind == "items":
        job = await office.check(kind, "Number,Name,Group,Unit\nX1,Mine,GEN,pcs\n")
        await office.add("Theirs", code="X1")
    else:
        job = await office.check(kind, "Number,Name\nX1,Mine\n")
        body = {"code": "X1", "name": "Theirs", "country": "TH", "currency": "THB"}
        made = await office.send("POST", f"/{kind}", body)
        assert made.status_code == 201, made.text
    assert job["counts"] == {"created": 1}
    done = await office.run(job)
    assert done["counts"] == {"refused": 1}
    assert await office.reasons(done) == [(2, "code", "number_taken")]
    assert await office.codes(f"/{kind}") == {"Theirs": "X1"}


async def test_numbers_of_the_file_are_not_given_to_others(office):
    table = (
        "Number,Name,Group,Unit,Selling price\n,A,GEN,pcs,\nA00001,B,GEN,pcs,\nA00002,C,GEN,pcs,x\n"
    )
    job = await office.check("items", table)
    assert job["counts"] == {"created": 2, "refused": 1}
    await office.run(job)
    # also not that of a line which will be corrected and come again
    assert await office.codes("/items") == {"A": "A00003", "B": "A00001"}


async def test_ac_com_46_continued_after_days(office):
    job = await office.do(await office.check("items", FIVE), "run")
    await office.do(job, "step")
    async with office.api.admin.begin() as conn:
        await conn.execute(text("UPDATE mrp.import_job SET position = 0, phase = 'running'"))
        await conn.execute(
            text("UPDATE mrp.done_once SET created_at = created_at - interval '3 days'")
        )
    await office.finished(await office.get(f"/imports/{job['id']}"))
    assert len(await office.codes("/items")) == 4
    assert len((await office.get("/items"))["items"]) == 4


async def test_a_check_that_was_begun_again_ignores_the_old_one(office, monkeypatch):
    job = await office.upload("items", FIVE)
    path = f"/imports/{job['id']}"
    await office.do(job, "check", {"mapping": job["mapping"]})
    save, others = getattr(imports, "_save_groups"), ["name", "group", "unit", None]  # noqa: B009

    async def slowly(*args):
        monkeypatch.setattr(imports, "_save_groups", save)
        done = await save(*args)
        again = await office.send("POST", f"{path}/check", {"mapping": others})
        assert again.status_code == 200
        return done

    monkeypatch.setattr(imports, "_save_groups", slowly)
    job = await office.do(job, "step")
    assert (job["phase"], job["position"], job["counts"]) == ("checking", 0, {"open": 5})
    assert (await office.finished(job))["counts"] == {"created": 5}


async def test_ac_com_46_interrupted_and_continued(office, monkeypatch):
    monkeypatch.setattr(imports, "_GROUPS_AT_ONCE", 2)
    job = await office.check("items", FIVE.replace("abc", "1"))
    job = await office.do(await office.do(job, "run"), "step")
    assert (job["phase"], job["position"], job["groups"]) == ("running", 2, 5)
    assert len(await office.codes("/items")) == 2
    # as if the answer had been lost before the position was kept
    async with office.api.admin.begin() as conn:
        await conn.execute(text("UPDATE mrp.import_job SET position = 0"))
    job = await office.get(f"/imports/{job['id']}")
    done = await office.finished(job)
    assert done["counts"] == {"created": 5}
    assert len((await office.get("/items"))["items"]) == 5


async def test_ac_com_47_empty_cells_and_minus(office):
    item = await office.add("Table", selling_price="70", reorder_point="5", notes="x")
    job = await office.load("items", "Number,Selling price,Reorder point\nA00001,,-\n")
    assert job["counts"] == {"changed": 1}
    changed = await office.get(f"/items/{item['id']}")
    assert (changed["selling_price"], changed["reorder_point"]) == ("70", None)
    assert (changed["name"], changed["notes"]) == ("Table", "x")
    job = await office.check("items", "Number,Name\nA00001,-\n")
    assert await office.reasons(job) == [(2, "name", "cell_required")]


async def test_ac_com_48_groups_and_units_that_are_missing(office):
    table = "Name,Group,Unit\nA,Wood,box\nB,wood,box\n"
    job = await office.check("items", table)
    assert await office.reasons(job) == [(2, "group", "not_there"), (3, "group", "not_there")]
    job = await office.check("items", table, create_missing=True)
    assert job["counts"] == {"created": 2}
    assert len(await office.get("/item-groups")) == 1  # only a rehearsal
    assert (await office.run(job))["counts"] == {"created": 2}
    groups = [group["name"] for group in await office.get("/item-groups")]
    units = [unit["name"] for unit in await office.get("/units")]
    assert groups.count("Wood") == 1 and units.count("box") == 1


async def test_words_for_choices(office):
    table = (
        "Name,Group,Unit,Source,Stocked,For sale,State\n"
        "A,GEN,pcs,Purchased,yes,no,Draft\nB,GEN,pcs,ผลิต,ใช่,ไม่ใช่,active\nC,GEN,pcs,grown,,,\n"
    )
    job = await office.load("items", table)
    assert await office.reasons(job) == [(4, "source", "unknown_choice")]
    found = {i["name"]: i for i in (await office.get("/items"))["items"]}
    assert (found["A"]["source"], found["A"]["state"]) == ("purchased", "draft")
    assert found["B"]["is_stocked"] and not found["B"]["is_sellable"]


async def test_the_same_number_twice_or_of_something_deleted(office):
    gone = await office.add("Gone", code="G1")
    await office.delete(gone)
    table = "Number,Name,Group,Unit\nX1,A,GEN,pcs\nX1,B,GEN,pcs\nG1,C,GEN,pcs\n"
    job = await office.check("items", table)
    assert await office.reasons(job) == [(3, "code", "line_twice"), (4, "code", "record_deleted")]


async def test_a_name_that_is_there_already_is_a_warning(office):
    await office.add("Table")
    job = await office.check("items", "Name,Group,Unit\ntable,GEN,pcs\n")
    assert (job["counts"], job["warnings"]) == ({"created": 1}, 1)
    [row] = await office.rows(job, "status=warning")
    [problem] = row["problems"]
    assert problem["warning"] and problem["details"] == {"record": "A00001 Table"}


async def test_columns_must_be_assigned(office):
    job = await office.upload("items", FIVE)
    path = f"/imports/{job['id']}/check"
    for mapping, code in (
        (["name", None, None, None], "columns_missing"),
        (["name", "name", "group", "unit"], "validation_error"),
        (["name", "x", "group", "unit"], "validation_error"),
        (["name", "group", "unit"], "validation_error"),
    ):
        refused = await office.send("POST", path, {"mapping": mapping})
        assert code_of(refused) == (422, code)
    # with their numbers the records are known
    fine = await office.send("POST", path, {"mapping": ["code", None, None, "selling_price"]})
    assert fine.status_code == 200


async def test_a_template(office):
    for kind in ("items", "vendors", "purchase-terms", "customers", "boms"):
        response = await office.send("GET", f"/imports/kinds/{kind}/template")
        [header] = load_workbook(io.BytesIO(response.content)).worksheets[0].iter_rows()
        columns = (await office.get(f"/imports/kinds/{kind}"))["columns"]
        assert [cell.value for cell in header] == [column["title"] for column in columns]
        # every column of the template is recognised again
        table = ",".join(f'"{column["title"]}"' for column in columns)
        job = await office.upload(kind, f"{table}\nx\n")
        assert job["mapping"] == [column["key"] for column in columns], kind


# ---- other kinds


async def test_vendors(office):
    table = (
        "Name,Country,Tax ID,Branch,Email,Lead time,Pay within,Contact name,Address\n"
        "Wood Inc.,Thailand,0105536000313,00000,a@wood.th,3,30,Mali,Road 1\n"
        "Bad Ltd.,TH,0105536000316,,x,3.5,,,\n"
        "Lion,Singapore,X9,,,,,,\n"
    )
    job = await office.load("vendors", table)
    assert await office.reasons(job) == [
        (3, "email", "validation"),
        (3, "lead_time_days", "not_a_number"),
    ]
    found = {vendor["name"]: vendor for vendor in (await office.get("/vendors"))["items"]}
    assert found.keys() == {"Lion", "Wood Inc."}
    wood = await office.get(f"/vendors/{found['Wood Inc.']['id']}")
    assert (wood["country"], wood["payment_days"], wood["address_line1"]) == ("TH", 30, "Road 1")
    assert [contact["name"] for contact in wood["contacts"]] == ["Mali"]
    code = wood["code"]
    job = await office.load("vendors", f"Number,Contact name,Phone\n{code},Anan,02 1\n")
    assert job["counts"] == {"changed": 1}
    wood = await office.get(f"/vendors/{wood['id']}")
    assert [contact["name"] for contact in wood["contacts"]] == ["Mali"] and wood["phone"] == "02 1"


async def test_ac_com_51_purchase_terms(office):
    await office.load("items", "Name,Group,Unit,Source\nTop,GEN,pcs,purchased\n")
    await office.load("vendors", "Name\nWood Inc.\n")
    table = "Item,Vendor,Purchase price,Unit of the vendor,Units in one\nTop,Wood Inc.,10,box,40\n"
    assert (await office.load("purchase-terms", table))["counts"] == {"created": 1}
    job = await office.load("purchase-terms", "Item,Vendor,Purchase price\nA00001,wood inc.,12\n")
    assert job["counts"] == {"changed": 1}
    item = (await office.get("/items"))["items"][0]
    [term] = await office.get(f"/items/{item['id']}/purchase-terms")
    assert (term["price"], term["conversion"]) == ("12", "40")
    job = await office.check(
        "purchase-terms", "Item,Vendor,Purchase price\nTop,Nobody,1\n,Wood Inc.,1\nTop,Wood Inc.,\n"
    )
    assert await office.reasons(job) == [(2, "vendor", "not_there"), (3, "item", "cell_required")]


async def test_prices_for_different_quantities(office):
    await office.load("items", "Name,Group,Unit,Source\nTop,GEN,pcs,purchased\n")
    await office.load("vendors", "Name\nWood Inc.\n")
    head = "Item,Vendor,Purchase price,Minimum quantity\n"
    table = f"{head}Top,Wood Inc.,8,100\nTop,Wood Inc.,10,\nA00001,wood inc.,9,100.0\n"
    job = await office.load("purchase-terms", table)
    assert await office.reasons(job) == [(4, "item", "line_twice")]
    assert job["counts"] == {"created": 2, "refused": 1}
    job = await office.load("purchase-terms", f"{head}Top,Wood Inc.,7,100\nTop,Wood Inc.,10,0\n")
    assert job["counts"] == {"changed": 1, "unchanged": 1}
    item = (await office.get("/items"))["items"][0]
    terms = await office.get(f"/items/{item['id']}/purchase-terms")
    assert {(one["min_quantity"], one["price"]) for one in terms} == {("0", "10"), ("100", "7")}
    # without saying for which quantity
    job = await office.check("purchase-terms", "Item,Vendor,Purchase price\nTop,Wood Inc.,1\n")
    assert await office.reasons(job) == [(2, "min_quantity", "several")]


async def test_percentages_and_a_minus_for_nobody(office):
    table = "Name,Discount,Contact name,Contact phone\nA,5%,-,-\nB,7.5 %,,\nC,5%%,,\n"
    job = await office.load("customers", table)
    assert await office.reasons(job) == [(4, "discount", "not_a_number")]
    found = {one["name"]: one["id"] for one in (await office.get("/customers"))["items"]}
    shown = [await office.get(f"/customers/{found[name]}") for name in "AB"]
    assert [one["discount"] for one in shown] == ["5", "7.5"] and shown[0]["contacts"] == []


async def test_customers(office):
    table = (
        "Name,Country,Currency,Discount,Language,Status,Account manager,Address,Province,"
        "Contact name,Contact phone\n"
        "World,Thailand,thb,5,Thai,Regular customer,Ann,Road 1,Phuket,Mali,081\n"
        "Lion,sg,SGD,101,English,x,Nobody,,,,\n"
    )
    job = await office.load("customers", table)
    assert await office.reasons(job) == [(3, "manager", "not_there")]
    [world] = (await office.get("/customers"))["items"]
    world = await office.get(f"/customers/{world['id']}")
    assert (world["status"], world["discount"], world["manager_name"]) == ("regular", "5", "Ann")
    [address] = world["addresses"]
    assert (address["kind"], address["is_default"], address["province"]) == (
        "billing",
        True,
        "Phuket",
    )
    assert world["contacts"][0]["phone"] == "081"
    table = f"Number,Province,Contact name\n{world['code']},Trang,Anan\n"
    assert (await office.load("customers", table))["counts"] == {"unchanged": 1}
    job = await office.check("customers", "Name,Province\nNew,Trang\n")
    assert await office.reasons(job) == [(2, "address_line1", "cell_required")]


PARTS = "Product,Part,Quantity,Unit\nTable,Top,1,\n,,,\nTable,Leg,4,pcs\nBench,Leg,2,\n"


async def test_ac_com_49_boms(office):
    await office.load(
        "items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\nLeg,GEN,pcs\nBench,GEN,pcs\n"
    )
    job = await office.load("boms", PARTS)
    assert (job["groups"], job["counts"]) == (2, {"created": 3})
    boms = {one["item_name"]: one for one in (await office.get("/boms"))["items"]}
    table = await office.get(f"/boms/{boms['Table']['id']}")
    assert [(one["item_name"], one["quantity"]) for one in table["lines"]] == [
        ("Top", "1"),
        ("Leg", "4"),
    ]
    assert (await office.load("boms", PARTS))["counts"] == {"unchanged": 3}
    job = await office.check("boms", PARTS.replace("Leg,4", "Leg,5"))
    assert (job["counts"], job["warnings"]) == ({"changed": 2, "unchanged": 1}, 1)
    [warned] = await office.rows(job, "status=warning")
    assert warned["problems"][0]["details"] == {"record": f"{table['code']} Table"}
    await office.run(job)
    table = await office.get(f"/boms/{table['id']}")
    assert (table["revision"], table["lines"][1]["quantity"]) == (2, "5")
    assert len((await office.get("/boms"))["items"]) == 2


async def test_the_product_by_name_and_by_number_is_one_bom(office):
    await office.load("items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\nLeg,GEN,pcs\n")
    job = await office.load("boms", "Product,Part,Quantity\ntable,Top,1\nA00001,Leg,4\n")
    assert (job["groups"], job["counts"]) == (1, {"created": 2})
    [bom] = (await office.get("/boms"))["items"]
    assert bom["parts"] == 2
    # the same with the number of the BOM in one row only
    table = f"BOM number,Product,Part,Quantity\n{bom['code']},,Top,1\n,Table,Leg,4\n"
    job = await office.load("boms", table)
    assert (job["groups"], job["counts"]) == (1, {"unchanged": 2})


async def test_what_was_to_be_created_never_replaces_anything(office):
    await office.load("items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\nLeg,GEN,pcs\n")
    job = await office.check("boms", "Product,Part,Quantity\nTable,Top,1\n")
    items = {i["name"]: i["id"] for i in (await office.get("/items"))["items"]}
    body = {"item_id": items["Table"], "lines": [{"item_id": items["Leg"], "quantity": "4"}]}
    theirs = (await office.send("POST", "/boms", body)).json()
    assert (await office.run(job))["counts"] == {"created": 1}
    assert await office.get(f"/boms/{theirs['id']}") == theirs


async def test_ac_com_50_a_bom_with_a_part_that_is_not_there(office):
    await office.load("items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\nBench,GEN,pcs\n")
    table = (
        "Product,Part,Quantity,Unit\nTable,Top,1,\nTable,Leg,4,\nTable,Top,x,\nTable,Top,1,kg\n"
        "Bench,Top,1,\n"
    )
    job = await office.load("boms", table)
    assert await office.reasons(job) == [
        (3, "part", "not_there"),
        (4, "quantity", "not_a_number"),
        (5, "unit", "unknown_unit"),
    ]
    assert job["counts"] == {"refused": 4, "created": 1}
    assert [bom["item_name"] for bom in (await office.get("/boms"))["items"]] == ["Bench"]


async def test_as_many_parts_as_on_the_page(office, monkeypatch):
    monkeypatch.setattr(schemas, "MOST_LINES", 1)
    await office.load("items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\n")
    await office.load("boms", "Product,Part,Quantity\nTable,Top,1\n")
    job = await office.check("boms", "Product,Part,Quantity\nTable,Top,1\nTable,Top,2\n")
    assert await office.reasons(job) == [(2, "part", "too_many")]


async def test_boms_by_number(office):
    await office.load("items", "Name,Group,Unit\nTable,GEN,pcs\nTop,GEN,pcs\nBench,GEN,pcs\n")
    table = (
        "BOM number,Product,Part,Quantity,BOM name\nB1,Table,Top,1,Oak\nB1,,Top,2,\n"
        "B2,Table,Top,3,\nB3,Table,Top,1,\nB3,Bench,Top,1,\n"
    )
    job = await office.load("boms", table)
    assert await office.reasons(job) == [(6, "product", "contradiction")]
    boms = {one["code"]: one for one in (await office.get("/boms"))["items"]}
    assert boms.keys() == {"B1", "B2"} and boms["B1"]["name"] == "Oak"
    job = await office.check("boms", "BOM number,Product,Part,Quantity\nB1,Bench,Top,1\n")
    assert await office.reasons(job) == [(2, "product", "other_product")]


# ---- rights


async def test_ac_com_53_rights(office):
    viewer = await office.member("viewer")
    body = {"kind": "items", "file_name": "a.csv", "content": b64encode(FIVE.encode()).decode()}
    assert code_of(await office.send("POST", "/imports", body, viewer)) == FORBIDDEN
    seller = await office.member("sales")
    assert code_of(await office.send("POST", "/imports", body, seller)) == FORBIDDEN
    await office.upload("customers", "Name\nWorld\n", seller)
    # planning may change items, but not their prices
    planner = await office.member("planning")
    job = await office.upload("items", FIVE, planner)
    path = f"/imports/{job['id']}"
    await office.send("POST", f"{path}/check", {"mapping": job["mapping"]}, planner)
    job = (await office.send("POST", f"{path}/step", None, planner)).json()
    assert job["counts"] == {"refused": 4, "created": 1}


async def test_ac_com_54_only_ones_own(office):
    job = await office.upload("items", FIVE)
    bob = await office.member("manager")
    other, eve = await office.api.company("B", "eve@example.com")
    for path in ("", "/rows"):
        assert (
            await office.send("GET", f"/imports/{job['id']}{path}", person=bob)
        ).status_code == 404
        answer = await eve.inside(other, "GET", f"/imports/{job['id']}{path}")
        assert answer.status_code == 404
    assert (await office.send("POST", f"/imports/{job['id']}/step", None, bob)).status_code == 404


async def test_tables_are_forgotten_after_a_month(office):
    old = await office.upload("items", FIVE)
    async with office.api.admin.begin() as conn:
        await conn.execute(
            text("UPDATE mrp.import_job SET created_at = created_at - CAST(:age AS interval)"),
            {"age": timedelta(days=31)},
        )
    await office.upload("items", FIVE)
    assert (await office.send("GET", f"/imports/{old['id']}")).status_code == 404
    async with office.api.admin.begin() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM mrp.import_row"))).scalar_one() == 5
