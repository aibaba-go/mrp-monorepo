"""FastAPI entry point: assembles the app; no business logic here (STD-005)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from fastapi import FastAPI

from app.config import ApiSettings, load_api_settings
from app.core import health, importing
from app.core.access import Access, Authenticator, Principal
from app.core.db import create_engine, create_sessionmaker, verify_account
from app.core.errors import register_error_handlers
from app.core.logging_setup import configure_logging
from app.core.request_context import RequestIdMiddleware
from app.integrations.email import mailer_from
from app.modules.costing import service as costing
from app.modules.costing.router import router as costing_router
from app.modules.crm import service as crm
from app.modules.crm.importing import CUSTOMERS
from app.modules.crm.order_router import router as orders_router
from app.modules.crm.quotation_router import router as quotations_router
from app.modules.crm.router import router as crm_router
from app.modules.feedback import service as feedback
from app.modules.feedback.router import orders_router as order_ends_router
from app.modules.feedback.router import router as feedback_router
from app.modules.history.router import router as history_router
from app.modules.identity import accounts
from app.modules.identity.router import router as identity_router
from app.modules.imports.router import router as imports_router
from app.modules.inventory import service as inventory
from app.modules.inventory.importing import STOCK
from app.modules.inventory.router import router as inventory_router
from app.modules.items import service as items
from app.modules.items.importing import ITEMS
from app.modules.items.router import router as items_router
from app.modules.manufacturing import service as manufacturing
from app.modules.manufacturing.router import router as manufacturing_router
from app.modules.platform import service as platform
from app.modules.platform.router import router as platform_router
from app.modules.platform.visit_router import router as visit_router
from app.modules.purchasing import service as purchasing
from app.modules.purchasing.importing import TERMS, VENDORS
from app.modules.purchasing.order_router import router as purchase_orders_router
from app.modules.purchasing.requirements_router import router as requirements_router
from app.modules.purchasing.router import router as purchasing_router
from app.modules.recipes import service as recipes
from app.modules.recipes.importing import BOMS
from app.modules.recipes.router import router as recipes_router
from app.modules.settings.router import company_router, rates_router
from app.modules.settings.router import router as settings_router
from app.modules.shipping import service as shipping
from app.modules.shipping.router import router as shipping_router
from app.workers.registry import build_registry


async def _find_principal(auth: Any, token: str) -> Principal | None:
    """The office has one cookie: of a customer, or of an operator who visits a company."""
    return await accounts.find_principal(auth, token) or await platform.find_visitor(auth, token)


async def _find_access(auth: Any, principal: Principal, tenant_id: uuid.UUID) -> Access | None:
    if principal.visited_company is not None:
        return platform.access_of_visitor(principal, tenant_id)
    return await accounts.find_access(auth, principal.user_id, tenant_id)


async def _set_up_company(db: Any, tenant_id: uuid.UUID) -> None:
    await items.set_up_company(db, tenant_id)
    await inventory.set_up_company(db, tenant_id)


async def _end_session(auth: Any, token: str) -> None:
    await platform.end_visit(auth, token)
    await accounts.sign_out(auth, token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_engine(app.state.settings)
    app.state.sessionmaker = create_sessionmaker(app.state.engine)
    auth_engine = create_engine(app.state.settings.for_auth())
    auth = app.state.auth_sessionmaker = create_sessionmaker(auth_engine)
    app.state.authenticator = Authenticator(
        user=partial(_find_principal, auth),
        access=partial(_find_access, auth),
        operator=partial(platform.find_operator, auth),
        end=partial(_end_session, auth),
    )
    health.install_drain_signal(app)
    try:
        await asyncio.gather(verify_account(app.state.engine), verify_account(auth_engine))
        yield
    finally:
        await app.state.engine.dispose()
        await auth_engine.dispose()


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    settings = settings or load_api_settings()
    configure_logging()
    build_registry()  # tells `EVENTS` who subscribes
    app = FastAPI(
        title="MRP API",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,  # the contract is docs/30-design/openapi.json
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.draining = False
    app.state.mailer = mailer_from(settings)
    app.state.set_up_company = _set_up_company
    items.ask_before_deleting("recipes", recipes.users_of_item)
    items.ask_before_deleting("purchasing", purchasing.users_of_item, purchasing.users_of_unit)
    inventory.name_documents("purchase_order", purchasing.order_names)
    items.ask_before_deleting("inventory", inventory.lots_of_item)
    items.ask_before_not_stocking(inventory.goods_of_item)
    inventory.bookings.work_for("customer_order", crm.follow_goods, crm.names_of_orders)
    items.tell_about_stocking(crm.follow_item)
    items.ask_before_stocking_or_not(purchasing.open_orders_for, manufacturing.open_for_item)
    inventory.bookings.work_for(
        manufacturing.KIND, manufacturing.follow_goods, manufacturing.names_of
    )
    inventory.name_documents(manufacturing.KIND, manufacturing.names_of)
    items.ask_before_deleting(
        "manufacturing", manufacturing.users_of_item, manufacturing.users_of_unit
    )
    inventory.estimate_with(costing.usual_cost)
    for kind in (ITEMS, VENDORS, TERMS, CUSTOMERS, BOMS, STOCK):
        importing.register(kind)
    items.ask_before_deleting("crm", crm.users_of_item, crm.users_of_unit)
    crm.ask_before_undoing(shipping.open_of_order, shipping.open_with_lines)
    items.ask_before_deleting("shipping", shipping.users_of_item, shipping.users_of_unit)
    inventory.name_documents(shipping.KIND, shipping.names_of)
    shipping.ask_before_undoing(feedback.about_shipment)
    register_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(health.router)
    app.include_router(identity_router)
    app.include_router(platform_router)
    app.include_router(visit_router)
    app.include_router(history_router)
    app.include_router(settings_router)
    app.include_router(rates_router)
    app.include_router(company_router)
    app.include_router(items_router)
    app.include_router(recipes_router)
    app.include_router(purchasing_router)
    app.include_router(purchase_orders_router)
    app.include_router(requirements_router)
    app.include_router(manufacturing_router)
    app.include_router(costing_router)
    app.include_router(inventory_router)
    app.include_router(crm_router)
    app.include_router(imports_router)
    app.include_router(quotations_router)
    app.include_router(orders_router)
    app.include_router(shipping_router)
    app.include_router(feedback_router)
    app.include_router(order_ends_router)
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn app.main:app` builds the app lazily, so importing create_app in tests
    # never requires production configuration.
    if name == "app":
        return create_app()
    raise AttributeError(name)
