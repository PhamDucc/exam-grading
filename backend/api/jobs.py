"""Gọi service của case ở chế độ nền. Mỗi case một hàng đợi riêng nên không chặn nhau."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from core.schemas.schema import SheetResult

from api.db import Database
from api.settings import Settings

log = logging.getLogger("uvicorn.error")

# Sau khi khởi động lại, phiếu dở dang chờ service case lên tối đa chừng này giây
RESUME_WAIT = 30.0


class JobError(Exception):
    """Lỗi có thông báo đọc được cho người dùng."""


def resolve_crop(crop_dir: Path, crop_path: str) -> Path:
    """crop_path tính từ out_dir. Không cho trỏ ra ngoài thư mục crop của phiếu."""
    path = (crop_dir / crop_path).resolve()
    if not path.is_relative_to(crop_dir.resolve()):
        raise JobError(f"crop_path nằm ngoài out_dir: {Path(crop_path).name}")
    return path


class JobRunner:
    def __init__(self, settings: Settings, db: Database):
        self.settings = settings
        self.db = db
        # trust_env=False: proxy của máy không được chen vào cuộc gọi nội bộ
        self.http = httpx.Client(timeout=settings.process_timeout, trust_env=False)
        self.pools = {n: ThreadPoolExecutor(1, f"case{n}") for n in settings.case_urls}

    def resume(self) -> None:
        deadline = time.monotonic() + RESUME_WAIT
        for sheet_id, case in self.db.unfinished():
            self.submit(sheet_id, case, deadline)

    def submit(self, sheet_id: str, case: int, connect_deadline: float = 0.0) -> None:
        self.pools[case].submit(self._run, sheet_id, case, connect_deadline)

    def close(self) -> None:
        # Phiếu còn trong hàng đợi vẫn là 'queued' trong DB, lần khởi động sau chạy tiếp
        for pool in self.pools.values():
            pool.shutdown(wait=False, cancel_futures=True)
        for pool in self.pools.values():
            pool.shutdown(wait=True)
        self.http.close()

    def _run(self, sheet_id: str, case: int, connect_deadline: float) -> None:
        try:
            pages = self.db.start_processing(sheet_id)
            self.db.save_result(self._call_case(sheet_id, case, pages, connect_deadline))
        except JobError as exc:
            self.db.save_error(sheet_id, str(exc))
        except Exception:
            log.exception("Lỗi khi chạy phiếu %s", sheet_id)
            self.db.save_error(sheet_id, "Lỗi nội bộ của backend, xem log")

    def _call_case(
        self, sheet_id: str, case: int, pages: list[str], connect_deadline: float
    ) -> SheetResult:
        crop_dir = self.settings.crop_dir(sheet_id)
        crop_dir.mkdir(parents=True, exist_ok=True)
        upload_dir = self.settings.upload_dir(sheet_id)
        body = {"images": [str(upload_dir / p) for p in pages], "out_dir": str(crop_dir)}

        while True:
            try:
                response = self.http.post(f"{self.settings.case_urls[case]}/process", json=body)
                break
            except httpx.ConnectError as exc:
                if time.monotonic() >= connect_deadline:
                    raise JobError(f"Service Case {case} chưa chạy") from exc
                time.sleep(1)
            except httpx.TimeoutException as exc:
                limit = f"{self.settings.process_timeout:g}"
                raise JobError(f"Case {case} xử lý quá {limit} giây") from exc
            except httpx.TransportError as exc:
                raise JobError(f"Mất kết nối tới Case {case} khi đang xử lý") from exc

        if response.status_code != 200:
            raise JobError(f"Case {case} lỗi khi xử lý, xem log của service Case {case}")
        try:
            result = SheetResult.model_validate_json(response.content)
        except ValueError as exc:
            raise JobError(f"Case {case} trả kết quả sai schema") from exc
        if (result.sheet_id, result.case) != (sheet_id, case):
            raise JobError(f"Case {case} trả sai sheet_id hoặc số case")
        for answer in result.answers:
            if answer.crop_path is not None:
                resolve_crop(crop_dir, answer.crop_path)
        return result
