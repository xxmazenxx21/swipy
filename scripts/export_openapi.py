"""Write the API's OpenAPI schema to docs/openapi.json.

uv run python -m scripts.export_openapi
"""

import json
from pathlib import Path

from app.main import app

OPENAPI_PATH = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"


def render_openapi() -> str:
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OPENAPI_PATH.write_text(render_openapi(), encoding="utf-8")
    print(f"Wrote {OPENAPI_PATH}")
