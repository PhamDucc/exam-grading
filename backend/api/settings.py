import os
from dataclasses import dataclass, field
from pathlib import Path

from core.config import BACKEND_DIR, CASES


@dataclass(frozen=True)
class Settings:
    storage: Path = field(
        default_factory=lambda: Path(os.getenv("EXAM_STORAGE", BACKEND_DIR / "storage")).resolve()
    )
    case_urls: dict[int, str] = field(
        default_factory=lambda: {n: case.url for n, case in CASES.items()}
    )
    process_timeout: float = float(os.getenv("PROCESS_TIMEOUT", "120"))
    max_upload_bytes: int = 20 * 1024 * 1024

    @property
    def db_path(self) -> Path:
        return self.storage / "app.db"

    def upload_dir(self, sheet_id: str) -> Path:
        return self.storage / "uploads" / sheet_id

    def crop_dir(self, sheet_id: str) -> Path:
        """out_dir của process(). Tên thư mục chính là sheet_id."""
        return self.storage / "crops" / sheet_id
