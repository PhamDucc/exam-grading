"""Case 2: khoanh trên đề, gạch sửa, viết lại.

process() chỉ điều phối: đọc ảnh -> reader (nhận dạng) -> rules (chốt đáp án) -> SheetResult.
"""

from pathlib import Path

import cv2
import numpy as np
from core.schemas.schema import Answer, SheetResult

from cases.case2_paper.inference.reader import ModelMissing, read_sheet
from cases.case2_paper.inference.rules import decide, settle


def read_image(path: str) -> np.ndarray | None:
    """cv2.imread không đọc được đường dẫn có dấu tiếng Việt trên Windows nên phải đi vòng."""
    data = np.fromfile(path, np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def write_crop(
    out_dir: str, question_id: str, page: np.ndarray, box: tuple[int, int, int, int] | None
) -> str:
    """Write a real question crop and return its path relative to out_dir."""
    height, width = page.shape[:2]
    x0, y0, x1, y1 = box or (0, 0, width, height)
    x0, x1 = max(0, x0), min(width, x1)
    y0, y1 = max(0, y0), min(height, y1)
    crop = page[y0:y1, x0:x1]
    if crop.size == 0:
        crop = page
    name = f"{question_id}.png"
    cv2.imencode(".png", crop)[1].tofile(Path(out_dir) / name)
    return name


def failed(sheet_id: str, message: str) -> SheetResult:
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=2,
        student_id=None,
        exam_code=None,
        error=message,
        answers=[],
    )


def process(images: list[str], template: dict | None, out_dir: str) -> SheetResult:
    sheet_id = Path(out_dir).name
    pages = [read_image(path) for path in images]
    if any(page is None for page in pages):
        return failed(sheet_id, "Không đọc được ảnh")

    try:
        reads = read_sheet(pages)
    except ModelMissing:
        return failed(sheet_id, "Chưa có model nhận dạng")

    answers = []
    for r in reads:
        answer, status, source = decide(r.options, r.rewritten)
        status = settle(status, r.confidence)
        answers.append(
            Answer(
                question_id=r.question_id,
                type="abcd",
                answer=answer,
                confidence=r.confidence,
                status=status,
                source=source,
                page=r.page,
                crop_path=write_crop(out_dir, r.question_id, pages[r.page - 1], r.crop_box),
            )
        )
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=2,
        student_id=None,
        exam_code="201",
        error=None,
        answers=answers,
    )
