"""Bọc hàm process của một case thành service HTTP.

    python -m core.worker --case-dir cases/case1_omr --port 8001

processor.py chỉ được nạp một lần lúc khởi động, nên model giữ ở mức module nằm luôn trong RAM.
"""

import argparse
import importlib
import json
import logging
import sys
from pathlib import Path
from threading import Lock

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from core.config import BACKEND_DIR, HOST
from core.schemas.schema import Processor, SheetResult

log = logging.getLogger("uvicorn.error")


class ProcessRequest(BaseModel):
    images: list[str]
    out_dir: str


def load_processor(case_dir: Path) -> Processor:
    """Import <case_dir>/processor.py dưới dạng module của package, để case import nội bộ được."""
    case_dir = case_dir.resolve()
    root = BACKEND_DIR if case_dir.is_relative_to(BACKEND_DIR) else case_dir.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    module = ".".join([*case_dir.relative_to(root).parts, "processor"])
    return importlib.import_module(module).process


def load_template(case_dir: Path) -> dict | None:
    path = case_dir / "templates" / "default.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def create_app(case_dir: Path) -> FastAPI:
    process = load_processor(case_dir)
    template = load_template(case_dir)
    lock = Lock()  # người viết case không phải lo chuyện thread-safe
    app = FastAPI(title=f"worker {case_dir.name}")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "case": case_dir.name}

    @app.post("/process")
    def run(req: ProcessRequest) -> SheetResult:
        try:
            with lock:
                result = process(req.images, template, req.out_dir)
            return SheetResult.model_validate(result.model_dump())
        except Exception as exc:
            log.exception("process() lỗi, out_dir=%s", req.out_dir)
            raise HTTPException(500, type(exc).__name__) from exc

    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(create_app(args.case_dir), host=HOST, port=args.port)


if __name__ == "__main__":
    main()
