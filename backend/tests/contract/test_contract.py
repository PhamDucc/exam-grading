"""Hợp đồng mà mọi case phải giữ. Chạy trong venv của từng case:

python -m pytest tests/contract --case 1
"""

import ast
from pathlib import Path

import cv2
import numpy as np
import pytest
from core.config import CASES
from core.schemas.schema import SheetResult
from core.worker import create_app, load_processor, load_template
from fastapi.testclient import TestClient


@pytest.fixture
def image(tmp_path) -> str:
    path = tmp_path / "ảnh phiếu.png"  # đường dẫn có dấu và khoảng trắng
    cv2.imencode(".png", np.full((800, 600, 3), 255, np.uint8))[1].tofile(path)
    return str(path)


@pytest.fixture
def out_dir(tmp_path) -> Path:
    path = tmp_path / "crops" / "sheet123"
    path.mkdir(parents=True)
    return path


def check(result: SheetResult, case, out_dir: Path) -> None:
    SheetResult.model_validate(result.model_dump())
    assert result.case == case.number
    assert result.sheet_id == out_dir.name, "sheet_id phải là tên thư mục out_dir"
    for answer in result.answers:
        if answer.crop_path is None:
            assert answer.status != "review", f"{answer.question_id}: câu review cần ảnh crop"
            continue
        assert not Path(answer.crop_path).is_absolute(), "crop_path phải tính từ out_dir"
        crop = (out_dir / answer.crop_path).resolve()
        assert crop.is_relative_to(out_dir.resolve())
        assert crop.suffix in {".png", ".jpg"}
        assert cv2.imdecode(np.fromfile(crop, np.uint8), cv2.IMREAD_COLOR) is not None


def test_process(case, image, out_dir):
    result = load_processor(case.dir)([image], load_template(case.dir), str(out_dir))
    check(result, case, out_dir)


def test_process_through_worker(case, image, out_dir):
    client = TestClient(create_app(case.dir))
    assert client.get("/health").json() == {"status": "ok", "case": case.dir_name}
    response = client.post("/process", json={"images": [image], "out_dir": str(out_dir)})
    assert response.status_code == 200
    check(SheetResult.model_validate(response.json()), case, out_dir)


def imported_modules(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def test_case_is_isolated(case):
    """Case chỉ được dùng code của chính nó và core.schemas."""
    others = [f"cases.{c.dir_name}" for c in CASES.values() if c != case]
    forbidden = [*others, "api", "eval", "core.scoring", "core.worker"]
    for path in case.dir.rglob("*.py"):
        if ".venv" in path.parts:
            continue
        for name in imported_modules(path):
            bad = [f for f in forbidden if name == f or name.startswith(f + ".")]
            assert not bad, f"{path.relative_to(case.dir)} import {name}"
