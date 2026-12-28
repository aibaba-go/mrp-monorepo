"""Every endpoint says who may use it, and the database accounts keep to their part."""

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.access import operator_only, someone
from app.core.db import create_engine
from app.core.logging_setup import JsonFormatter
from app.core.permissions import PERMISSIONS
from app.main import create_app

PUBLIC = {
    "getLive",
    "getReady",
    "signIn",
    "signOut",
    "requestPasswordReset",
    "confirmPasswordReset",
    "openInvitation",
    "acceptInvitation",
    "operatorSignIn",
    "operatorSignOut",
    "startVisit",
}


def endpoints_without_access(app: FastAPI) -> list[str]:
    """Endpoints that name neither a permission nor a kind of account, and are not public."""

    def calls(dependant):
        for child in dependant.dependencies:
            yield child.call
            yield from calls(child)

    found = []
    for route in all_routes(app.routes):
        used = list(calls(route.dependant))
        permissions = {p for call in used for p in getattr(call, "permissions", ())}
        assert permissions <= PERMISSIONS, route.path
        guarded = permissions or someone in used or operator_only in used
        if not guarded and route.operation_id not in PUBLIC:
            found.append(f"{sorted(route.methods)[0]} {route.path}")
    return found


def all_routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif included := getattr(route, "original_router", None):
            yield from all_routes(included.routes)


def test_every_endpoint_states_its_access(settings):
    app = create_app(settings)
    assert len(list(all_routes(app.routes))) == len(
        [1 for path in app.openapi()["paths"].values() for _ in path]
    )
    assert endpoints_without_access(app) == []


def test_ac_iam_41_forgotten_access_is_found(settings):
    app = create_app(settings)
    app.add_api_route("/api/v1/forgotten", lambda: None, methods=["GET"])
    assert endpoints_without_access(app) == ["GET /api/v1/forgotten"]


async def test_access_log_names_the_company(api, caplog):
    company, ann = await api.company("A", "ann@example.com")
    caplog.clear()
    with caplog.at_level(logging.INFO):
        await ann.inside(company, "GET", "/members")
        await ann.get("/me")
    records = [
        json.loads(JsonFormatter().format(r)) for r in caplog.records if r.name == "app.access"
    ]
    assert [r["tenant_id"] for r in records] == [company.id, ""]


@pytest.mark.parametrize(
    "table",
    [
        "user_session",
        "password_reset",
        "auth_attempt",
        "operator",
        "operator_session",
        "support_visit",
    ],
)
async def test_business_code_cannot_read_sign_in_data(migrated, table):
    engine = create_engine(migrated.app)
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text(f"SELECT * FROM mrp.{table}"))
    await engine.dispose()


async def test_business_code_sees_only_names_of_own_members(api, migrated):
    company, _ = await api.company("A", "ann@example.com")
    await api.company("B", "bob@example.com")
    engine = create_engine(migrated.app)
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT email FROM mrp.app_user"))).all() == []
        await conn.execute(
            text("SELECT set_config('app.tenant_id', :id, true)"), {"id": company.id}
        )
        found = (await conn.execute(text("SELECT email FROM mrp.app_user"))).scalars().all()
        assert found == ["ann@example.com"]
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("SELECT password_hash FROM mrp.app_user"))
    await engine.dispose()


async def test_sign_in_account_cannot_read_business_data(migrated, demo):
    engine = create_engine(migrated.auth)
    for table in ("demo_item", "job"):
        async with engine.connect() as conn:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await conn.execute(text(f"SELECT * FROM mrp.{table}"))
    await engine.dispose()
