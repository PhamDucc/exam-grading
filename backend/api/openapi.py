"""Ghi OpenAPI ra frontend/openapi.json để sinh kiểu TypeScript.    python -m api.openapi"""

import json

from core.config import BACKEND_DIR

from api.main import create_app

OUTPUT = BACKEND_DIR.parent / "frontend" / "openapi.json"


def render() -> str:
    return json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
