"""Đọc/ghi ảnh an toàn với đường dẫn có dấu tiếng Việt (cv2.imread/imwrite hỏng trên Windows)."""

from pathlib import Path

import cv2
import numpy as np


def read_image(path: str) -> np.ndarray | None:
    data = np.fromfile(path, np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def write_png(path: Path, image: np.ndarray) -> None:
    cv2.imencode(".png", image)[1].tofile(path)
