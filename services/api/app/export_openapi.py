"""Write the API contract: `python -m app.export_openapi <path>`.

Uses placeholder settings and never connects to a database, so the output does not depend
on the environment (FR-PLAT-05).
"""

import argparse
import json
from pathlib import Path

from pydantic import SecretStr

from app.config import ApiSettings
from app.core.errors import MESSAGE_KEYS
from app.core.permissions import RESOURCES
from app.main import create_app


def export(path: Path) -> None:
    placeholder = ApiSettings(
        db_host="placeholder",
        db_name="placeholder",
        db_user="placeholder",
        db_password=SecretStr("placeholder"),
        db_auth_password=SecretStr("placeholder"),
        app_host="placeholder",
        app_version="contract",
    )
    spec = create_app(placeholder).openapi()
    # For packages/api-client/src/generated/constants.ts
    spec["x-message-keys"] = sorted(MESSAGE_KEYS)
    spec["x-permissions"] = RESOURCES
    path.write_text(
        json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    export(parser.parse_args().path)
