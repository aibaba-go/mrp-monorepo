from pathlib import Path

import pytest

from tools.check_boundaries import check

APP = Path(__file__).resolve().parents[2] / "app"


def tree(root: Path, files: dict[str, str]) -> Path:
    for name, source in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return root


def test_this_repository_has_no_violation():
    assert check(APP) == []


@pytest.mark.parametrize(
    "source",
    [
        "from app.modules.items import service",
        "import app.modules.items.service",
        "def f():\n    from app.modules.items.service import x",
        "from ..modules.items import service",
    ],
)
def test_ac_plat_08_core_may_not_use_a_module(tmp_path, source):
    tree(tmp_path, {"core/a.py": source, "modules/items/service.py": "x = 1"})
    [violation] = check(tmp_path)
    assert "app.core.a:" in violation
    assert "app.modules.items.service" in violation


def test_ac_plat_08_earlier_module_may_not_use_a_later_one(tmp_path):
    files = {
        "modules/items/service.py": "from app.modules.crm import service",
        "modules/crm/service.py": "",
        "modules/purchasing/service.py": "from app.modules.manufacturing import service",
        "modules/manufacturing/service.py": "",
    }
    violations = check(tree(tmp_path, files))
    assert len(violations) == 2
    assert all("not an earlier module" in v for v in violations)


@pytest.mark.parametrize(
    "source",
    [
        "from app.modules.items import repository",
        "from app.modules.items.repository import find",
        "from app.modules.items.models import Item",
        "from app.modules import items",
    ],
)
def test_ac_plat_09_internal_file_of_another_module(tmp_path, source):
    files = {
        "modules/crm/service.py": source,
        "modules/items/__init__.py": "",
        "modules/items/service.py": "",
        "modules/items/repository.py": "",
        "modules/items/models.py": "",
    }
    [violation] = check(tree(tmp_path, files))
    assert violation.startswith("app.modules.crm.service:1 imports app.modules.items")
    assert "internal" in violation


def test_allowed_imports_pass(tmp_path):
    files = {
        "core/db.py": "from app.config import Settings",
        "modules/items/service.py": "from . import repository\nfrom app.domain import costing",
        "modules/items/repository.py": "from app.core import db",
        "modules/crm/service.py": "from app.modules.items import service",
        "workers/loop.py": "from app.modules.crm import service",
        "main.py": "from app.modules.crm.router import router",
        "domain/costing.py": "from decimal import Decimal",
        "config.py": "",
    }
    assert check(tree(tmp_path, files)) == []


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("domain/costing.py", "from app.core import clock"),
        ("modules/crm/router.py", "from app.integrations import storage"),
        ("workers/loop.py", "from app.modules.crm.router import router"),
        ("modules/unknown/service.py", ""),
        ("helpers/a.py", "from app.config import Settings"),
    ],
)
def test_other_violations(tmp_path, path, source):
    base = {
        "core/clock.py": "",
        "integrations/storage.py": "",
        "modules/crm/router.py": "",
        "config.py": "",
    }
    assert len(check(tree(tmp_path, {**base, path: source}))) == 1
