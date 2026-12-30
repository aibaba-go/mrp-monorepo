"""The nightly check (FR-INV-18, 23). That it finds nothing after any use of the program is part of
the fixtures of the other tests (AC-INV-11); here is what it finds when something is wrong."""

import logging
import uuid
from datetime import timedelta

import pytest

from app import cli
from app.core.clock import utcnow
from app.core.jobs import service
from app.core.tenancy import current_tenant
from app.workers import stock_check
from app.workers.loop import Worker, WorkerOptions
from app.workers.registry import build_registry
from tests.conftest import process_env
from tests.integration.conftest import UNKNOWN_ID, code_of
from tests.integration.test_inventory import PLACES
from tests.integration.test_items import ANN, BOB, FORBIDDEN
from tests.integration.test_purchase_orders import Buyer, soon

CHECK = "/stock-check"


@pytest.fixture
async def shop(api) -> Buyer:
    """A company in which a bit of everything has happened. Not the fixture `buyer`: that one
    checks the stock in the end."""
    company, ann = await api.company("A", ANN)
    units = (await ann.inside(company, "GET", "/units")).json()
    [group] = (await ann.inside(company, "GET", "/item-groups")).json()
    [main] = (await ann.inside(company, "GET", PLACES)).json()
    one = Buyer(api, company, ann, {u["name"]: u["id"] for u in units}, group["id"])
    one.main = main["id"]
    top = await one.part()
    await one.part("Leg")
    lot = await one.lot(top)  # L00001: 100 at 5.00
    assert (await one.off(lot, "10")).status_code == 201
    await one.book(await one.confirmed(one.want(top, "30")))
    await one.confirmed(one.want(top, "1"))
    await one.ordered(one.buy(top, "40"))  # L00002
    return one


async def test_ac_inv_50_no_differences(shop):
    before = await shop.log("")
    empty = {"checked_at": None, "found": 0, "differences": []}
    assert await shop.get(CHECK) == empty
    assert await shop.api.stock_differences() == []
    seen = await shop.get(CHECK)
    assert (seen["found"], seen["differences"]) == (0, []) and seen["checked_at"]
    assert await shop.log("") == before


@pytest.mark.parametrize(
    ("damage", "found"),
    [
        ("lot SET quantity = 95 WHERE code = 'L00001'", ["lot_quantity L00001 90 85"]),
        ("lot SET remaining_value = 1 WHERE code = 'L00001'", ["lot_value L00001 450 1"]),
        (
            "lot SET quantity_consumed = 20 WHERE code = 'L00001'",
            ["lot_consumed L00001 10 20", "lot_quantity L00001 90 80"],
        ),
        (
            "booking SET quantity = 91",
            ["lot_booked L00001 90 91", "order_booked CO00001 – Table top 30 91"],
        ),
        (
            "booking SET item_id = (SELECT id FROM mrp.item WHERE name = 'Leg')",
            ["lot_item L00001 None None", "order_item CO00001 None None"],
        ),
        (
            "customer_order SET goods_ready = false WHERE code = 'CO00001'",
            ["order_status CO00001 None None"],
        ),
        (
            "customer_order SET goods_booked = true WHERE code = 'CO00002'",
            ["order_status CO00002 None None"],
        ),
        (
            "customer_order SET status = 'canceled' WHERE code = 'CO00001'",
            ["order_released CO00001 None None"],
        ),
        (
            "lot SET expected_quantity = 39 WHERE code = 'L00002'",
            ["purchase_goods PO00001 – Table top 40 39"],
        ),
        (
            f"booking SET order_id = '{UNKNOWN_ID}'",
            [f"order_item {UNKNOWN_ID} None None"],
        ),
        (
            "purchase_order_line SET received_at = now()",
            [
                "purchase_received PO00001 – Table top None None",
                "purchase_status PO00001 None None",
                "purchase_lot L00002 0 40",
            ],
        ),
        (
            "purchase_order SET expected_on = '2099-01-05'",
            [f"purchase_day PO00001 – Table top 2099-01-05 {soon(7)}"],
        ),
        (
            "purchase_order SET status = 'canceled'",
            ["purchase_goods PO00001 – Table top 0 40"],
        ),
        ("purchase_order SET status = 'received'", ["purchase_status PO00001 None None"]),
        (
            "purchase_order_line SET lot_id = NULL",
            ["purchase_goods PO00001 – Table top 40 None", "purchase_lot L00002 0 40"],
        ),
    ],
)
async def test_ac_inv_51_what_is_wrong(shop, damage, found, caplog):
    other, _ = await shop.api.company("B", BOB)
    await shop.api.sql(f"UPDATE mrp.{damage}")
    assert await shop.api.stock_differences(shop.company) == found
    [entry] = [one for one in caplog.records if one.name == "app.stock_check"]
    assert entry.levelno == logging.ERROR
    assert found[0].split()[0] in entry.getMessage() and "00001" not in entry.getMessage()
    assert await shop.api.stock_differences(other) == []


async def test_ac_inv_51_what_is_wrong_in_production(shop):
    table, wood = await shop.add("Table"), await shop.part("Wood")
    body = {"item_id": table["id"], "quantity": "10", "due_on": soon(7)}
    order = (await shop.send("POST", "/manufacturing-orders", body)).json()
    parts = {"parts": [{"item_id": wood["id"], "quantity": "10"}]}
    assert (await shop.change(order, parts, path="/manufacturing-orders")).status_code == 200
    lot = order["lot_code"]
    for damage, back, found in (
        (
            "manufacturing_order SET quantity = 9",
            "quantity = 10",
            ["production_goods MO00001 9 10"],
        ),
        (
            "manufacturing_order SET due_on = due_on + 1",
            "due_on = due_on - 1",
            ["production_status MO00001 None None"],
        ),
        (
            "manufacturing_part SET quantity = 8",
            "quantity = 10",
            ["production_parts MO00001 – Wood 8 10"],
        ),
        (
            "manufacturing_order SET status = 'canceled'",
            "status = 'new'",
            [
                "production_status MO00001 None None",
                "production_parts MO00001 – Wood 10 10",
                f"production_lot {lot} 0 10",
            ],
        ),
    ):
        await shop.api.sql(f"UPDATE mrp.{damage}")
        assert await shop.api.stock_differences(shop.company) == found, damage
        await shop.api.sql(f"UPDATE mrp.{damage.split()[0]} SET {back}")
    await shop.api.sql(
        "UPDATE mrp.booking SET line_id = uuidv7() WHERE order_kind <> 'customer_order'"
    )
    found = await shop.api.stock_differences(shop.company)
    assert found == ["production_item MO00001 None None"]


async def test_a_canceled_order_whose_goods_have_come(shop):
    [order] = (await shop.get("/purchase-orders"))["items"]
    await shop.receive(await shop.bought_order(order), "40")
    assert await shop.api.stock_differences(shop.company) == []
    await shop.api.sql("UPDATE mrp.purchase_order SET status = 'canceled'")
    assert await shop.api.stock_differences(shop.company) == [
        "purchase_goods PO00001 – Table top 0 40",
        "purchase_status PO00001 None None",
    ]


async def test_ac_inv_52_each_company_by_itself(shop, db, queue):
    first = shop.company
    second, _ = await shop.api.company("B", BOB)
    third, _ = await shop.api.company("C", "carl@example.com")
    await shop.api.sql("UPDATE mrp.tenant SET created_at = now() - interval '2 days'")
    await shop.api.company("New", "dora@example.com")  # was not there at two o'clock
    await shop.api.sql("UPDATE mrp.tenant SET status = 'suspended' WHERE name = 'C'")
    registry = build_registry()

    async def broken_for_the_first(context):
        if str(current_tenant()) == first.id:
            raise ConnectionError
        await stock_check.run(context)

    registry.handlers[stock_check.KIND] = broken_for_the_first
    worker = Worker(queue, db, registry, WorkerOptions(retry_base_seconds=600))
    await worker.schedule()
    await worker.schedule()  # another worker does the same
    waits = await shop.api.sql("SELECT max(run_at) - now() < interval '30 minutes' FROM mrp.job")
    assert waits[0][0]
    old = "INSERT INTO mrp.job (tenant_id, kind, status, finished_at) VALUES (:id, :kind, :s, :at)"
    long_ago = utcnow() - timedelta(days=31)
    for kind, status in (("old", "done"), ("old", "failed")):
        await shop.api.sql(old, id=uuid.UUID(second.id), kind=kind, s=status, at=long_ago)
    await shop.api.sql("UPDATE mrp.job SET run_at = now() WHERE kind = 'stock.check'")
    while await worker.run_once():
        pass
    jobs = await shop.api.sql(
        "SELECT tenant_id::text, status FROM mrp.job WHERE kind = 'stock.check' ORDER BY status"
    )
    assert [tuple(one) for one in jobs] == [(second.id, "done"), (first.id, "queued")]
    kept = await shop.api.sql("SELECT status FROM mrp.job WHERE kind = 'old'")
    assert [one[0] for one in kept] == ["failed"]
    checked = await shop.api.sql("SELECT tenant_id::text FROM mrp.stock_check")
    assert [one[0] for one in checked] == [second.id]
    assert third.id not in {one[0] for one in jobs}


async def test_at_two_in_the_morning():
    [schedule] = [s for s in build_registry().schedules if s.kind == stock_check.KIND]
    assert (schedule.at.hour, str(schedule.zone), schedule.every_company) == (
        2,
        "Asia/Bangkok",
        True,
    )
    assert service.DEFAULT_MAX_RETRIES > 0


async def test_ac_inv_53_ac_inv_54_who_sees_it(shop):
    ops = await shop.api.operator()

    async def listed() -> list[bool]:
        rows = (await ops.get("/admin/companies")).json()
        return [one["stock_differs"] for one in rows if one["name"] == "A"]

    assert await listed() == [False]
    await shop.api.sql("UPDATE mrp.lot SET quantity = 95 WHERE code = 'L00001'")
    await shop.api.stock_differences(shop.company)
    seen = await shop.get(CHECK)
    [one] = seen["differences"]
    assert (seen["found"], one["name"], one["expected"], one["found"]) == (1, "L00001", "90", "85")
    assert (one["check"], one["record_kind"]) == ("lot_quantity", "lot")
    assert (await shop.get(f"/lots/{one['record_id']}"))["code"] == "L00001"
    assert await listed() == [True]
    warehouse = await shop.member("warehouse")
    assert code_of(await shop.send("GET", CHECK, person=warehouse)) == FORBIDDEN
    await shop.api.sql("UPDATE mrp.lot SET quantity = 100 WHERE code = 'L00001'")
    await shop.api.stock_differences(shop.company)
    assert (await shop.get(CHECK))["found"] == 0 and await listed() == [False]


async def test_from_the_command_line(shop, migrated, monkeypatch, capsys):
    env = process_env(migrated.app) | {
        "DB_DISPATCHER_USER": migrated.dispatcher.db_user,
        "DB_DISPATCHER_PASSWORD": migrated.dispatcher.db_password.get_secret_value(),
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    company = uuid.UUID(shop.company.id)
    assert await cli._check_stock(company) == 0
    await shop.api.sql("UPDATE mrp.lot SET quantity = 95 WHERE code = 'L00001'")
    assert await cli._check_stock(company) == 1
    said = capsys.readouterr().out
    assert "0 differences" in said and "lot_quantity L00001: expected 90, found 85" in said
    assert await cli._check_stock(uuid.UUID(UNKNOWN_ID)) == 2
