"""FR-PLAT-11: the integration tests drop and create tables, so they refuse shared or remote
databases before any connection. REQUIRE_INTEGRATION never bypasses this."""

import pytest

from tests.conftest import read_test_settings
from tests.db_target_guard import UnsafeTestDatabaseError, check_test_db_target


@pytest.mark.parametrize(
    "name",
    ["mrp", "mrp_dev", "postgres", "mrp_test", "mrp_test_", "MRP_TEST_X", "mrp_test_x;", ""],
)
def test_ac_plat_31_other_database_names_rejected(name):
    with pytest.raises(UnsafeTestDatabaseError, match="TEST_DB_NAME"):
        check_test_db_target("127.0.0.1", name)


@pytest.mark.parametrize("host", ["203.0.113.9", "db.example.com", "10.0.0.5", "0.0.0.0", ""])
def test_ac_plat_31_remote_hosts_rejected(host):
    with pytest.raises(UnsafeTestDatabaseError, match="loopback"):
        check_test_db_target(host, "mrp_test_x")


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "LOCALHOST", "::1", "[::1]"])
def test_ac_plat_31_local_test_database_allowed(host):
    check_test_db_target(host, "mrp_test_x")


@pytest.mark.parametrize("require", ["1", None])
def test_ac_plat_31_remote_target_fails_and_never_skips(monkeypatch, require):
    monkeypatch.setenv("TEST_DB_HOST", "203.0.113.9")
    monkeypatch.setenv("TEST_DB_PORT", "5432")
    monkeypatch.setenv("TEST_DB_NAME", "mrp_test_x")
    monkeypatch.setenv("TEST_DB_USER", "tester")
    monkeypatch.setenv("TEST_DB_PASSWORD", "guard-test-password")
    if require:
        monkeypatch.setenv("REQUIRE_INTEGRATION", require)
    else:
        monkeypatch.delenv("REQUIRE_INTEGRATION", raising=False)
    with pytest.raises(pytest.fail.Exception) as e:
        read_test_settings()
    assert "loopback" in str(e.value)
    assert "guard-test-password" not in str(e.value)
