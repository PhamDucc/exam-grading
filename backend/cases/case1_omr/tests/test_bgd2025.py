"""Phiếu Bộ GD 2025 (CV 1239): câu ABCD, câu Đúng/Sai, số báo danh, mã đề.

Phiếu thử là ảnh phiếu trắng trong templates/ được tô thêm, không commit ảnh thật.
"""

import json

import cv2
import numpy as np
import pytest

from cases.case1_omr.preprocess.layout import (
    TEMPLATE_DIR,
    expand_fields,
    expand_questions,
)
from cases.case1_omr.processor import process

TEMPLATE = json.loads((TEMPLATE_DIR / "bgd2025.json").read_text(encoding="utf-8"))
QUESTIONS = expand_questions(TEMPLATE)
STUDENT, EXAM = "01234567", "0135"
TILTED = [(180, 200), (1950, 260), (1880, 1950), (150, 1900)]


def blank_sheet() -> np.ndarray:
    ref = cv2.imdecode(np.fromfile(TEMPLATE_DIR / "bgd2025.png", np.uint8), cv2.IMREAD_COLOR)
    return cv2.resize(ref, tuple(TEMPLATE["page_size"]), interpolation=cv2.INTER_CUBIC)


def mark(img: np.ndarray, center: tuple[float, float]) -> None:
    cv2.circle(img, (int(center[0]), int(center[1])), 12, (30, 30, 30), -1, cv2.LINE_AA)


def truth_answers() -> dict[str, str]:
    """Phần I xoay vòng A-D, phần II xen kẽ Đúng/Sai."""
    truth = {}
    for i, q in enumerate(QUESTIONS):
        pick = (i * 5 + i // 7) % 4 if q.type == "abcd" else (i // 2 + i) % 2
        truth[q.question_id] = q.letters[pick]
    return truth


def draw(truth: dict[str, str], student: str | None = STUDENT, exam: str | None = EXAM):
    img = blank_sheet()
    for q in QUESTIONS:
        if q.question_id in truth:
            mark(img, q.centers[q.letters.index(truth[q.question_id])])
    digits = {"student_id": student, "exam_code": exam}
    for field in expand_fields(TEMPLATE):
        for column, digit in zip(field.columns, digits[field.name] or "", strict=False):
            if digit != "-":  # "-" là cột để trống
                mark(img, column[int(digit)])
    return img


def photo(sheet: np.ndarray, target: list, size=(2100, 2100)) -> np.ndarray:
    h, w = sheet.shape[:2]
    matrix = cv2.getPerspectiveTransform(
        np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32(target)
    )
    out = cv2.warpPerspective(sheet, matrix, size, borderValue=(70, 70, 70))
    shade = np.tile(np.linspace(0.8, 1.0, size[0], dtype=np.float32), (size[1], 1))[..., None]
    return (out * shade).astype(np.uint8)


def run(tmp_path, img: np.ndarray):
    path = tmp_path / "phiếu.png"
    cv2.imencode(".png", img)[1].tofile(path)
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()
    return process([str(path)], None, str(out_dir)), out_dir


def test_template_layout():
    assert len(QUESTIONS) == 40 + 8 * 4
    ids = [q.question_id for q in QUESTIONS]
    assert ids[0] == "P1.01" and ids[39] == "P1.40"
    assert ids[40:44] == ["P2.01.a", "P2.01.b", "P2.01.c", "P2.01.d"] and ids[-1] == "P2.08.d"
    assert {q.type for q in QUESTIONS[40:]} == {"true_false"}
    assert [(f.name, len(f.columns)) for f in expand_fields(TEMPLATE)] == [
        ("student_id", 8),
        ("exam_code", 4),
    ]


def test_true_false_block_is_validated():
    def page(block, **extra):
        return {"pages": [{"page": 1, "blocks": [block], **extra}]}

    base = {"type": "true_false", "number": 3, "x": [10, 50], "y0": 0, "dy": 10}
    two_items = expand_questions(page(base | {"items": 2}))
    assert [q.question_id for q in two_items] == ["P2.03.a", "P2.03.b"]
    with pytest.raises(ValueError):
        expand_questions(page(base | {"items": 5}))
    with pytest.raises(ValueError):
        expand_questions(page(base | {"x": [10, 50, 90]}))
    with pytest.raises(ValueError):
        expand_fields(page(base, fields={"ho_ten": {"x": [1], "y0": 0, "dy": 1}}))


def test_points_blocks_give_same_centers_as_grid_blocks():
    """Khối khai báo từng ô ("points") phải tương đương khối lưới x/y0/dy."""
    template = json.loads(json.dumps(TEMPLATE))
    for block in template["pages"][0]["blocks"]:
        rows = block.get("count") or block["items"]
        y = [block["y0"] + i * block["dy"] for i in range(rows)]
        block["points"] = [[[x, y[i]] for x in block["x"]] for i in range(rows)]
        for key in ("x", "y0", "dy", "count", "items"):
            block.pop(key, None)
    assert [(q.question_id, q.centers) for q in expand_questions(template)] == [
        (q.question_id, q.centers) for q in QUESTIONS
    ]


def test_reads_everything_on_clean_scan(tmp_path):
    truth = truth_answers()
    result, out_dir = run(tmp_path, draw(truth))

    assert result.error is None
    assert result.student_id == STUDENT and result.exam_code == EXAM
    assert len(result.answers) == 72
    assert {a.question_id: a.answer for a in result.answers} == truth
    assert {a.status for a in result.answers} == {"auto"}
    assert {a.type for a in result.answers} == {"abcd", "true_false"}
    assert {a.answer for a in result.answers if a.type == "true_false"} == {"D", "S"}
    assert all((out_dir / a.crop_path).exists() for a in result.answers)


def test_tilted_photo_on_dark_background(tmp_path):
    truth = truth_answers()
    result, _ = run(tmp_path, photo(draw(truth), TILTED))

    assert result.error is None
    assert result.student_id == STUDENT and result.exam_code == EXAM
    assert {a.question_id: a.answer for a in result.answers} == truth


def test_blank_answers(tmp_path):
    truth = truth_answers()
    for qid in ("P1.05", "P2.02.b", "P2.06.d"):
        del truth[qid]
    result, _ = run(tmp_path, draw(truth))

    by_id = {a.question_id: a for a in result.answers}
    for qid in ("P1.05", "P2.02.b", "P2.06.d"):
        assert by_id[qid].status == "blank" and by_id[qid].answer is None
    assert sum(a.status == "blank" for a in result.answers) == 3


def test_true_false_marked_both_goes_to_review(tmp_path):
    img = draw(truth_answers())
    mark(img, QUESTIONS[41].centers[0])  # P2.01.b: tô cả Đúng lẫn Sai
    mark(img, QUESTIONS[41].centers[1])
    result, _ = run(tmp_path, img)

    answer = {a.question_id: a for a in result.answers}["P2.01.b"]
    assert answer.status == "review" and answer.answer in ("D", "S")


def test_short_student_id_with_unused_columns(tmp_path):
    result, _ = run(tmp_path, draw(truth_answers(), student="--123456", exam="-101"))
    assert result.student_id == "123456" and result.exam_code == "101"


@pytest.mark.parametrize(
    ("student", "exam"),
    [
        ("0123-567", EXAM),  # cột trống nằm giữa
        ("--------", "----"),  # không tô gì
        (STUDENT, None),  # không tô mã đề
    ],
)
def test_unreadable_numbers_are_none_but_answers_still_read(tmp_path, student, exam):
    truth = truth_answers()
    result, _ = run(tmp_path, draw(truth, student, exam))

    assert result.error is None
    assert (result.student_id is None) == (student != STUDENT)
    assert (result.exam_code is None) == (exam != EXAM)
    assert {a.question_id: a.answer for a in result.answers} == truth


def test_double_marked_digit_column_is_none(tmp_path):
    img = draw(truth_answers())
    student_field = expand_fields(TEMPLATE)[0]
    mark(img, student_field.columns[3][8])  # cột 4 tô thêm số 8 bên cạnh số 3
    result, _ = run(tmp_path, img)

    assert result.student_id is None and result.exam_code == EXAM
