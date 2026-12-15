"""Case 3: phiếu kẻ bảng (ABCD, Đúng/Sai, trả lời ngắn).

STUB: trả dữ liệu giả đúng schema. Thay phần thân process(), giữ nguyên chữ ký hàm.
"""

from pathlib import Path

import cv2
import numpy as np
from core.schemas.schema import Answer, SheetResult

# question_id, type, answer, confidence, status, source
FAKE = [
    ("P1.01", "abcd", "A", 0.98, "auto", "cnn"),
    ("P1.02", "abcd", "D", 0.58, "review", "cnn"),
    ("P1.03", "abcd", None, 0.97, "blank", "opencv"),
    ("P2.01.a", "true_false", "D", 0.97, "auto", "cnn"),
    ("P2.01.b", "true_false", "S", 0.96, "auto", "cnn"),
    ("P2.01.c", "true_false", "S", 0.51, "review", "cnn"),
    ("P2.01.d", "true_false", None, 0.95, "blank", "opencv"),
    ("P3.01", "short", "-1,5", 0.92, "auto", "ocr"),
    ("P3.02", "short", "12", 0.44, "review", "ocr"),
    ("P3.03", "short", None, 0.96, "blank", "opencv"),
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
            case=3,
            student_id=None,
            exam_code=None,
            error="Không đọc được ảnh",
            answers=[],
        )
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=3,
        student_id="300001",
        exam_code="301",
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
