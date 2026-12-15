"""Case 1: phiếu tô tròn (OMR), có vết tẩy chì.

STUB: trả dữ liệu giả đúng schema. Thay phần thân process(), giữ nguyên chữ ký hàm.
"""

from pathlib import Path

import cv2
import numpy as np
from core.schemas.schema import Answer, SheetResult

# question_id, type, answer, confidence, status, source
FAKE = [
    ("P1.01", "abcd", "A", 0.99, "auto", "opencv"),
    ("P1.02", "abcd", "C", 0.98, "auto", "opencv"),
    ("P1.03", "abcd", "B", 0.97, "auto", "opencv"),
    ("P1.04", "abcd", "D", 0.55, "review", "cnn"),
    ("P1.05", "abcd", None, 0.96, "blank", "opencv"),
    ("P1.06", "abcd", "A", 0.94, "auto", "cnn"),
    ("P1.07", "abcd", None, 0.30, "review", "cnn"),
    ("P1.08", "abcd", "B", 0.99, "auto", "opencv"),
]


def read_image(path: str) -> np.ndarray | None:
    """cv2.imread không đọc được đường dẫn có dấu tiếng Việt trên Windows nên phải đi vòng."""
    data = np.fromfile(path, np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def write_crop(out_dir: str, question_id: str) -> str:
    """Ghi ảnh crop giả, trả về crop_path tính từ out_dir."""
    crop = np.full((120, 480, 3), 255, np.uint8)
    cv2.rectangle(crop, (4, 4), (475, 115), (170, 170, 170), 2)
    cv2.putText(crop, f"FAKE {question_id}", (24, 74), 0, 1.3, (60, 60, 60), 2, cv2.LINE_AA)
    name = f"{question_id}.png"
    cv2.imencode(".png", crop)[1].tofile(Path(out_dir) / name)
    return name


def process(images: list[str], template: dict | None, out_dir: str) -> SheetResult:
    sheet_id = Path(out_dir).name
    if any(read_image(path) is None for path in images):
        return SheetResult(
            schema_version="1.0",
            sheet_id=sheet_id,
            case=1,
            student_id=None,
            exam_code=None,
            error="Không đọc được ảnh",
            answers=[],
        )
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=1,
        student_id="100001",
        exam_code="101",
        error=None,
        answers=[
            Answer(
                question_id=qid,
                type=kind,
                answer=answer,
                confidence=confidence,
                status=status,
                source=source,
                page=1,
                crop_path=write_crop(out_dir, qid),
            )
            for qid, kind, answer, confidence, status, source in FAKE
        ],
    )
