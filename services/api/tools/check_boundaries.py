"""Module boundary check (FR-PLAT-04, STD-005 §3): `python tools/check_boundaries.py [root]`.

Who may import what inside `app`:

- config: nothing;  domain: domain only;  core: config, domain, core
- integrations: config, domain, core, integrations
- modules/<m>: the above and its own files; of another module only `service`, and only when
  that module comes earlier in MODULE_ORDER. A router does not use integrations directly.
- workers: everything except the routers;  main, cli, models, export_openapi: everything
"""

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

# Each stage may use the modules of earlier stages, not of its own (DES-001 §3.2).
MODULE_ORDER: list[set[str]] = [
    {"identity"},
    {"platform", "history"},
    {"settings"},
    {"items"},
    {"recipes"},
    {"inventory"},
    {"purchasing", "manufacturing"},
    {"costing"},
    {"mrp"},
    {"crm"},
    {"imports"},
    {"shipping"},
    {"feedback"},
    {"external"},
    {"quality", "reports"},
]
STAGE = {name: i for i, names in enumerate(MODULE_ORDER) for name in names}

ALLOWED: dict[str, set[str]] = {
    "config": set(),
    "domain": {"domain"},
    "core": {"config", "domain", "core"},
    "integrations": {"config", "domain", "core", "integrations"},
    "modules": {"config", "domain", "core", "integrations", "modules"},
    "workers": {"config", "domain", "core", "integrations", "modules", "workers"},
}
TOP = {"main", "cli", "models", "export_openapi", "__init__"}


def module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__" and len(parts) > 1:
        parts.pop()
    return ".".join(parts)


def imports_of(path: Path, name: str, known: set[str]) -> Iterator[tuple[int, str]]:
    """(line, imported module) for every import, including those inside functions."""
    package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = package[: len(package) - node.level + 1]
                base = ".".join([*parent, *([base] if base else [])])
            for alias in node.names:
                full = f"{base}.{alias.name}"
                # `from app.modules.items import repository` names a file, not an attribute
                yield node.lineno, full if full in known else base


def problem(importer: str, target: str) -> str | None:
    """Why `importer` may not import `target`; both are dotted names below `app`."""
    source, wanted = importer.split("."), target.split(".")
    if source[0] in TOP or not target:
        return None
    if source[0] not in ALLOWED:
        return "is imported from a folder that STD-005 does not define"
    if wanted[0] not in ALLOWED[source[0]]:
        return "is not allowed at this layer"
    if source[0] == "modules" and source[-1] == "router" and wanted[0] == "integrations":
        return "is for services only; a router calls its service"
    if source[0] == "workers" and wanted[-1] == "router":
        return "is a router"
    if wanted[0] != "modules" or source[0] != "modules" or len(wanted) < 2 or len(source) < 2:
        return None
    if source[1] == wanted[1]:
        return None
    if STAGE[wanted[1]] >= STAGE[source[1]]:
        return "is not an earlier module; use an event"
    if wanted[2:] != ["service"]:
        return "is internal; only its `service` may be used"
    return None


def check(root: Path) -> list[str]:
    """Violations in `root` (the `app` directory), one line each."""
    files = {module_name(p, root): p for p in sorted(root.rglob("*.py"))}
    known = {f"app.{name}" for name in files}
    found: list[str] = []
    for name, path in files.items():
        parts = name.split(".")
        if parts[0] == "modules" and len(parts) > 1 and parts[1] not in STAGE:
            found.append(f"app.{name}: module `{parts[1]}` is missing from MODULE_ORDER")
            continue
        for line, target in imports_of(path, f"app.{name}", known):
            if target != "app" and not target.startswith("app."):
                continue
            wanted = target.removeprefix("app").removeprefix(".")
            if wanted.startswith("modules.") and wanted.split(".")[1] not in STAGE:
                found.append(f"app.{name}:{line} imports {target}, an unknown module")
            elif reason := problem(name, wanted):
                found.append(f"app.{name}:{line} imports {target}, which {reason}")
    return found


def main() -> int:
    default = Path(__file__).resolve().parent.parent / "app"
    violations = check(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
    for violation in violations:
        print(violation)
    print(f"module boundaries: {len(violations)} violation(s)")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
