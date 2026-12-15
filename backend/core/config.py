"""Cấu hình cổng và thư mục của từng service. Chỉ dùng thư viện chuẩn (scripts/dev.py cũng đọc)."""

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8010"))
FRONTEND_PORT = int(os.getenv("FRONTEND_PORT", "5173"))


@dataclass(frozen=True)
class CaseConfig:
    number: int
    dir_name: str
    port: int

    @property
    def dir(self) -> Path:
        return BACKEND_DIR / "cases" / self.dir_name

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"


CASES = {
    n: CaseConfig(n, dir_name, int(os.getenv(f"CASE{n}_PORT", str(8000 + n))))
    for n, dir_name in [(1, "case1_omr"), (2, "case2_paper"), (3, "case3_table")]
}


def venv_python(owner_dir: Path) -> Path:
    """Python trong virtualenv của backend hoặc của một case."""
    sub = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return owner_dir / ".venv" / sub
