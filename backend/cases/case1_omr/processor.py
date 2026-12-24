"""Case 1: phiếu tô tròn (OMR).

Luồng: tự nhận mẫu phiếu (preprocess/identify.py) ->
nắn ảnh theo template (ô vuông góc / ảnh mẫu / mép giấy / cả ảnh, xem preprocess/align.py)
-> chấm mức tô từng ô bằng OpenCV: câu ABCD, câu Đúng/Sai, số báo danh, mã đề.
Chưa làm: CNN cho ca mập mờ, xử lý vết tẩy chì, đọc họ tên.
"""

from pathlib import Path

import numpy as np
from core.schemas.schema import Answer, SheetResult

from .inference.features import (
    MAX_PRINTED,
    MAX_PRINTED_TRUE_FALSE,
    decide,
    decide_relative,
    fill_darkness,
    fill_scores,
    paper_map,
    read_digits,
    read_short,
    relative_darkness,
    remove_printed,
)
from .preprocess.align import snap_centers
from .preprocess.guess import guess_layout
from .preprocess.identify import all_templates, identify
from .preprocess.imageio import read_image, write_png
from .preprocess.layout import Question, expand_fields, load_default_template

# lề ảnh crop, tính theo bán kính ô
CROP_PAD_LEFT = {"abcd": 6.5, "true_false": 4.0, "short": 2.0}  # abcd lấy cả số câu ở bên trái
CROP_PAD_RIGHT = 2.0
CROP_ABOVE = 1.6  # lấy cả chữ A-D in phía trên hàng
CROP_BELOW = 1.2
PRINTED_LIMIT = {"abcd": MAX_PRINTED, "true_false": MAX_PRINTED_TRUE_FALSE}


def _error(sheet_id: str, message: str) -> SheetResult:
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=1,
        student_id=None,
        exam_code=None,
        error=message,
        answers=[],
    )


def _question_scores(questions: list[Question], warped: dict, papers: dict, template: dict):
    """Mức tô từng ô của từng câu, đã trừ phần in sẵn. Mỗi loại câu có bảng nền riêng."""
    size = template["bubble_radius"]
    radius = size * template["fill_inner_ratio"]
    raw = [fill_scores(warped[q.page][0], q.centers, radius, papers[q.page]) for q in questions]
    scores: list[list[float]] = [[] for _ in questions]
    for kind in dict.fromkeys(q.type for q in questions):
        rows = [i for i, q in enumerate(questions) if q.type == kind]
        width = max(len(raw[i]) for i in rows)
        table = np.array([raw[i] + [0.0] * (width - len(raw[i])) for i in rows])
        table = remove_printed(table, PRINTED_LIMIT[kind])
        for row, i in zip(table, rows, strict=True):
            scores[i] = list(row[: len(questions[i].centers)])
    return scores


def _read_fields(template: dict, warped: dict, papers: dict) -> dict[str, str | None]:
    """Số báo danh, mã đề: mỗi cột chữ số tô một ô; không chắc thì None."""
    fields = expand_fields(template)
    if not fields:
        return {}
    radius = template["bubble_radius"] * template["fill_inner_ratio"]
    rows = [
        fill_scores(warped[f.page][0], column, radius, papers[f.page])
        for f in fields
        for column in f.columns
    ]
    # nền in sẵn (chữ số trong ô) lấy chung từ mọi cột của mọi trường
    table = remove_printed(np.array(rows))
    result, start = {}, 0
    for f in fields:
        result[f.name] = read_digits(table[start : start + len(f.columns)])
        start += len(f.columns)
    return result


def _photo_decisions(questions: list[Question], warped: dict, template: dict) -> list[tuple]:
    """Phiếu chụp thật: đo trên kênh đỏ (bút đỏ biến mất), chấm theo độ đậm tương đối."""
    size = template["bubble_radius"]
    radius = size * template["fill_inner_ratio"]
    sheets = {page: color[:, :, 2] for page, (_, color) in warped.items()}
    papers = {page: paper_map(sheet, size) for page, sheet in sheets.items()}
    fixed = template.get("snap") is False  # tâm đã dựng sát ảnh mẫu, khỏi dời
    snapped: dict[int, tuple] = {}
    for page, sheet in sheets.items():  # một lượt cho cả trang, dò từng câu một thì rất chậm
        every = tuple(c for q in questions if q.page == page for c in q.centers)
        snapped[page] = every if fixed else snap_centers(sheet, every, size)
    taken = dict.fromkeys(sheets, 0)
    dark = []
    for q in questions:
        start = taken[q.page]
        centers = snapped[q.page][start : start + len(q.centers)]
        taken[q.page] = start + len(q.centers)
        dark.append(fill_darkness(sheets[q.page], centers, radius, papers[q.page]))
    dark = relative_darkness(questions, dark)
    result = []
    for q, row in zip(questions, dark, strict=True):
        if q.type == "short":
            result.append(read_short(q.keys, row))
        else:
            result.append(decide_relative(row, q.letters))
    return result


def _crop(color: np.ndarray, q: Question, size: float) -> np.ndarray:
    xs = [c[0] for c in q.centers]
    top = min(c[1] for c in q.centers)
    bottom = max(c[1] for c in q.centers)  # câu điền số cao nhiều hàng
    x0 = int(min(xs) - CROP_PAD_LEFT[q.type] * size)
    x1 = int(max(xs) + CROP_PAD_RIGHT * size)
    y0, y1 = int(top - CROP_ABOVE * size), int(bottom + CROP_BELOW * size)
    return color[max(y0, 0) : y1, max(x0, 0) : x1]


def process(images: list[str], template: dict | None, out_dir: str) -> SheetResult:
    sheet_id = Path(out_dir).name
    loaded = [read_image(path) for path in images]
    if not loaded or any(image is None for image in loaded):
        return _error(sheet_id, "Không đọc được ảnh")

    # service luôn truyền default.json, khi đó tự chọn trong mọi mẫu; mẫu khác là chỉ định cứng
    auto = template is None or template == load_default_template()
    found = identify(loaded, all_templates() if auto else [template])
    check = False  # True: phiếu lạ, bố cục tự đoán
    if found is None and auto:
        guessed = guess_layout(loaded)
        if guessed is not None:
            found, check = guessed[:3], True
    if found is not None:
        found = (*found, check)
    if found is None:
        return _error(
            sheet_id,
            "Không nhận ra phiếu: hãy chụp thẳng chiều, thấy trọn tờ phiếu, "
            "và mẫu phiếu phải có trong templates",
        )
    template, questions, warped, check = found

    size = template["bubble_radius"]
    papers = {page: paper_map(gray, size) for page, (gray, _) in warped.items()}
    if template.get("reading") == "photo":
        decisions = _photo_decisions(questions, warped, template)
    else:
        scores = _question_scores(questions, warped, papers, template)
        decisions = [decide(row, q.letters) for q, row in zip(questions, scores, strict=True)]

    answers = []
    for q, (answer, confidence, status) in zip(questions, decisions, strict=True):
        if answer == "E":  # schema chung chỉ nhận A-D, để người duyệt xử lý
            answer, status = None, "review"
        # phiếu lạ (bố cục tự đoán): đoán sai bố cục thì đáp án nào cũng có thể sai
        if check:
            status = "review"

        crop_name = f"{q.question_id}.png"
        write_png(Path(out_dir) / crop_name, _crop(warped[q.page][1], q, size))

        answers.append(
            Answer(
                question_id=q.question_id,
                type=q.type,
                answer=answer,
                confidence=confidence,
                status=status,
                source="opencv",
                page=q.page,
                crop_path=crop_name,
            )
        )

    fields = _read_fields(template, warped, papers)
    return SheetResult(
        schema_version="1.0",
        sheet_id=sheet_id,
        case=1,
        student_id=fields.get("student_id"),
        exam_code=fields.get("exam_code"),
        error=None,
        answers=answers,
    )
