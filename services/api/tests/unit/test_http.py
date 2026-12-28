"""Health checks, error responses and request IDs, without a database."""

import json
import logging
import uuid
from datetime import timedelta

import pytest

from app.config import ConfigError, Settings, load_api_settings, load_settings, load_worker_settings
from app.core.errors import AppError
from app.core.logging_setup import JsonFormatter, configure_logging
from app.core.tenancy import company_scope
from tests.conftest import request

DB_VARIABLES = {
    "DB_HOST": "db.invalid",
    "DB_NAME": "mrp",
    "DB_USER": "mrp_app",
    "DB_PASSWORD": "known-test-value",
    "DB_AUTH_PASSWORD": "known-test-value",
    "APP_HOST": "mrp.example",
}


@pytest.fixture
def db_variables(monkeypatch):
    for name, value in DB_VARIABLES.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


async def test_ac_plat_02_database_does_not_answer(settings: Settings, silent_server: int):
    settings = settings.model_copy(update={"db_host": "127.0.0.1", "db_port": silent_server})
    ready, live = await request(settings, "/api/v1/health/ready", "/api/v1/health/live")
    assert ready.elapsed < timedelta(seconds=5)
    assert (ready.status_code, live.status_code) == (503, 200)
    assert ready.json() == {
        "status": "unavailable",
        "version": "test-sha",
        "database": "error",
        "draining": False,
    }
    for secret in ("127.0.0.1", str(silent_server), "tester", "test-password-value", "Error"):
        assert secret not in ready.text + live.text


async def test_ac_plat_03_unknown_path(settings: Settings):
    [response] = await request(settings, "/api/v1/nothing")
    assert response.status_code == 404
    assert response.json() == {
        "code": "not_found",
        "message_key": "error.not_found",
        "request_id": response.headers["x-request-id"],
        "fields": None,
        "details": None,
    }


async def test_ac_plat_04_missing_parameter(settings: Settings):
    async def needs(q: str) -> str:
        return q

    [response] = await request(settings, "/t/needs", routes={"/t/needs": needs})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["fields"] == ["q"]


async def test_ac_plat_05_unexpected_error(settings: Settings, caplog):
    async def boom() -> None:
        raise RuntimeError("internal detail xyz")

    with caplog.at_level(logging.INFO):
        [response] = await request(settings, "/t/boom", routes={"/t/boom": boom})
    assert response.status_code == 500
    request_id = response.headers["x-request-id"]
    assert request_id
    assert response.json() == {
        "code": "internal_error",
        "message_key": "error.internal",
        "request_id": request_id,
        "fields": None,
        "details": None,
    }
    [record] = [r for r in caplog.records if r.name == "app.errors"]
    entry = json.loads(JsonFormatter().format(record))
    assert entry["request_id"] == request_id
    assert "internal detail xyz" in entry["exception"]


def test_ac_plat_06_missing_configuration(db_variables):
    db_variables.delenv("DB_PASSWORD")
    db_variables.setenv("DB_USER", "")  # empty counts as missing
    with pytest.raises(ConfigError) as error:
        load_settings()
    assert str(error.value) == "missing configuration: DB_USER, DB_PASSWORD"


def test_ac_plat_06_invalid_value_is_not_echoed(db_variables):
    db_variables.setenv("DB_PORT", "not-a-port")
    with pytest.raises(ConfigError) as error:
        load_settings()
    assert str(error.value) == "invalid configuration: DB_PORT"


def test_only_the_worker_needs_the_dispatcher_account(db_variables):
    db_variables.delenv("DB_DISPATCHER_PASSWORD", raising=False)
    load_settings()
    with pytest.raises(ConfigError) as error:
        load_worker_settings()
    assert str(error.value) == "missing configuration: DB_DISPATCHER_PASSWORD"


async def test_ac_plat_07_password_never_appears(db_variables, capfd, caplog):
    with caplog.at_level(logging.DEBUG):
        [response] = await request(load_api_settings(), "/api/v1/health/ready")
    out, err = capfd.readouterr()
    logged = "".join(JsonFormatter().format(r) for r in caplog.records)
    assert logged
    assert "known-test-value" not in response.text + str(response.headers) + out + err + logged


async def test_draining_instance_is_not_ready(settings: Settings, monkeypatch):
    """FR-PLAT-08: the proxy must stop choosing an instance that is about to stop."""
    from app.core import health
    from app.main import create_app

    async def database_ok(engine) -> bool:
        return True

    monkeypatch.setattr(health, "check_database", database_ok)
    app = create_app(settings)
    [response] = await _get(app)
    assert response.status_code == 200
    app.state.draining = True
    [response] = await _get(app)
    assert response.status_code == 503
    assert response.json()["draining"] is True


async def _get(app):
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return [await client.get("/api/v1/health/ready")]


def test_ac_plat_52_log_names_the_company_by_id(caplog):
    configure_logging()
    company_id = uuid.uuid4()  # the name, 测试公司, is not even known to the logging code
    with caplog.at_level(logging.INFO), company_scope(company_id):
        logging.getLogger("app.demo").info("saved")
    logging.getLogger("app.demo").warning("afterwards")
    inside, outside = (JsonFormatter().format(r) for r in caplog.records)
    assert json.loads(inside)["tenant_id"] == str(company_id)
    assert "测试公司" not in inside
    assert json.loads(outside)["tenant_id"] == ""


def test_ac_com_29_an_unlisted_reason_cannot_be_used():
    with pytest.raises(ValueError, match=r"error\.new_reason is not in MESSAGE_KEYS"):
        AppError(409, "new_reason", "error.new_reason")
