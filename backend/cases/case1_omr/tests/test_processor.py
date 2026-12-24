"""Test riêng của Case 1. Test schema chung nằm ở tests/contract.

Phiếu thử được vẽ lại từ template, không commit ảnh thật.
"""

import json

import cv2
import numpy as np
import pytest

from cases.case1_omr.preprocess.layout import (
    TEMPLATE_DIR,
    expand_questions,
    load_default_template,
)
from cases.case1_omr.processor import process
from cases.case1_omr.tools import from_image, make_sheet

TEMPLATE = load_default_template()
LETTERS = "ABCD"


def draw_sheet(marks: dict[str, str | list[str]], fill: int = 35) -> np.ndarray:
    """Vẽ phiếu theo template. marks: question_id -> chữ (hoặc nhiều chữ nếu tô đôi)."""
    w, h = TEMPLATE["page_size"]
    img = np.full((h, w, 3), 255, np.uint8)
    for name in ("tl", "tr", "bl"):
        cx, cy = TEMPLATE["markers"][name]
        cv2.rectangle(
            img, (int(cx - 24), int(cy - 24)), (int(cx + 23), int(cy + 23)), (0, 0, 0), -1
        )
    r = TEMPLATE["bubble_radius"]
    for q in expand_questions(TEMPLATE):
        chosen = marks.get(q.question_id, [])
        for letter, (cx, cy) in zip(LETTERS, q.centers, strict=True):
            center = (int(round(cx)), int(round(cy)))
            cv2.circle(img, center, r, (0, 0, 0), 2, cv2.LINE_AA)
            if letter in chosen:
                cv2.circle(img, center, r - 7, (fill,) * 3, -1, cv2.LINE_AA)
            cv2.putText(img, letter, (center[0] - 8, center[1] + r + 22), 0, 0.6, (0, 0, 0), 1)
    return img


def run(tmp_path, img: np.ndarray):
    path = tmp_path / "phiếu.png"
    cv2.imencode(".png", img)[1].tofile(path)
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()
    return process([str(path)], None, str(out_dir)), out_dir


def test_broken_image_returns_error(tmp_path):
    image = tmp_path / "hỏng.jpg"
    image.write_bytes(b"not an image")
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()

    result = process([str(image)], None, str(out_dir))

    assert result.error
    assert result.answers == []


def test_no_markers_returns_error(tmp_path):
    result, _ = run(tmp_path, np.full((2339, 1654, 3), 255, np.uint8))
    assert result.error
    assert result.answers == []


def test_reads_all_answers_and_blank(tmp_path):
    truth = {q.question_id: LETTERS[i % 4] for i, q in enumerate(expand_questions(TEMPLATE))}
    del truth["P1.05"]
    result, out_dir = run(tmp_path, draw_sheet(truth))

    assert result.error is None
    assert len(result.answers) == 35
    by_id = {a.question_id: a for a in result.answers}
    assert by_id["P1.05"].status == "blank" and by_id["P1.05"].answer is None
    for qid, letter in truth.items():
        assert by_id[qid].answer == letter and by_id[qid].status == "auto"
    assert all((out_dir / a.crop_path).exists() for a in result.answers)


def test_rotated_shifted_noisy_sheet(tmp_path):
    truth = {q.question_id: LETTERS[(i * 3) % 4] for i, q in enumerate(expand_questions(TEMPLATE))}
    img = draw_sheet(truth)
    h, w = img.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), 2.5, 0.96)
    matrix[:, 2] += (18, -25)
    img = cv2.warpAffine(img, matrix, (w, h), borderValue=(255, 255, 255))
    noise = np.random.default_rng(0).normal(0, 8, img.shape)
    img = np.clip(img + noise, 0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (3, 3), 0)

    result, _ = run(tmp_path, img)

    assert result.error is None
    wrong = [a.question_id for a in result.answers if a.answer != truth[a.question_id]]
    assert wrong == []


def test_perspective_photo_on_dark_background(tmp_path):
    """Chụp nghiêng (phối cảnh mạnh), phiếu nằm lọt giữa nền tối, có chênh sáng."""
    truth = {
        q.question_id: LETTERS[(i * 5 + i // 7) % 4]
        for i, q in enumerate(expand_questions(TEMPLATE))
    }
    sheet = draw_sheet(truth)
    w, h = TEMPLATE["page_size"]
    corners = np.float32([(0, 0), (w, 0), (w, h), (0, h)])
    target = np.float32([(380, 400), (1560, 330), (1740, 2220), (375, 2260)])
    matrix = cv2.getPerspectiveTransform(corners, target)
    photo = cv2.warpPerspective(sheet, matrix, (2021, 2576), borderValue=(70, 70, 70))
    shade = np.tile(np.linspace(0.8, 1.0, 2021, dtype=np.float32), (2576, 1))[..., None]
    photo = (photo * shade).astype(np.uint8)

    result, _ = run(tmp_path, photo)

    assert result.error is None
    wrong = [a.question_id for a in result.answers if a.answer != truth[a.question_id]]
    assert wrong == []


def test_double_mark_goes_to_review(tmp_path):
    result, _ = run(tmp_path, draw_sheet({"P1.01": ["A", "C"]}))
    first = result.answers[0]
    assert first.status == "review"
    assert first.answer in ("A", "C")


def test_partial_mark_goes_to_review(tmp_path):
    img = draw_sheet({})
    cx, cy = expand_questions(TEMPLATE)[1].centers[1]  # ô B của câu 2, chỉ chấm một chấm nhỏ
    cv2.circle(img, (int(cx), int(cy)), 6, (35, 35, 35), -1, cv2.LINE_AA)

    result, _ = run(tmp_path, img)

    second = result.answers[1]
    assert second.status == "review"
    assert second.answer == "B"


CORNERS = {
    "tl": [102.5, 102.5],
    "tr": [1551.5, 102.5],
    "bl": [102.5, 2236.5],
    "br": [1551.5, 2236.5],
}


def with_corners(names: str) -> dict:
    return TEMPLATE | {"markers": {n: CORNERS[n] for n in names.split()}}


def draw_with_corners(truth: dict, names: str) -> np.ndarray:
    img = draw_sheet(truth)
    cv2.rectangle(img, (0, 0), (200, 200), (255,) * 3, -1)  # xoá 3 ô vuông mặc định
    cv2.rectangle(img, (1450, 0), (1653, 200), (255,) * 3, -1)
    cv2.rectangle(img, (0, 2130), (200, 2338), (255,) * 3, -1)
    for name in names.split():
        x, y = (int(v) for v in CORNERS[name])
        cv2.rectangle(img, (x - 24, y - 24), (x + 23, y + 23), (0, 0, 0), -1)
    for i in range(35):  # số câu bên trái mỗi hàng, như phiếu thật
        q = expand_questions(TEMPLATE)[i]
        x, y = q.centers[0]
        cv2.putText(img, f"{i + 1:02d}", (int(x) - 62, int(y) + 9), 0, 0.8, (0, 0, 0), 2)
    return img


def photo(sheet: np.ndarray, target: list, size=(2021, 2576)) -> np.ndarray:
    """Giả ảnh chụp: phối cảnh, nền tối, chênh sáng."""
    h, w = sheet.shape[:2]
    matrix = cv2.getPerspectiveTransform(
        np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32(target)
    )
    out = cv2.warpPerspective(sheet, matrix, size, borderValue=(70, 70, 70))
    shade = np.tile(np.linspace(0.8, 1.0, size[0], dtype=np.float32), (size[1], 1))[..., None]
    return (out * shade).astype(np.uint8)


def assert_reads(tmp_path, img, template, truth):
    path = tmp_path / "phiếu.png"
    cv2.imencode(".png", img)[1].tofile(path)
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()
    result = process([str(path)], template, str(out_dir))
    assert result.error is None
    wrong = [a.question_id for a in result.answers if a.answer != truth.get(a.question_id)]
    assert wrong == []


def answers_for(template: dict) -> dict[str, str]:
    questions = expand_questions(template)
    return {q.question_id: LETTERS[(i * 5 + i // 7) % 4] for i, q in enumerate(questions)}


TILTED = [(250, 230), (1800, 290), (1730, 2380), (200, 2300)]


@pytest.mark.parametrize("names", ["tl tr bl br", "tl tr bl", "tl tr", "tl bl", ""])
def test_any_number_of_corners(tmp_path, names):
    truth = answers_for(TEMPLATE)
    img = photo(draw_with_corners(truth, names), TILTED)
    assert_reads(tmp_path, img, with_corners(names), truth)


def load(name: str) -> dict:
    return json.loads((TEMPLATE_DIR / f"{name}.json").read_text(encoding="utf-8"))


def filled_form50() -> tuple[np.ndarray, dict, dict]:
    template = load("phieu50")
    img = cv2.imdecode(np.fromfile(TEMPLATE_DIR / "phieu50.png", np.uint8), cv2.IMREAD_COLOR)
    img = cv2.resize(img, tuple(template["page_size"]), interpolation=cv2.INTER_CUBIC)
    truth = answers_for(template)
    for q in expand_questions(template):
        x, y = q.centers[LETTERS.index(truth[q.question_id])]
        cv2.circle(img, (int(x), int(y)), 12, (30, 30, 30), -1, cv2.LINE_AA)
    return img, template, truth


@pytest.mark.parametrize(
    "target",
    [
        [(0, 0), (750, 0), (750, 988), (0, 988)],  # ảnh chụp màn hình
        [(90, 120), (900, 160), (860, 1230), (60, 1180)],  # chụp nghiêng
        [(900, 1230), (60, 1200), (90, 120), (860, 100)],  # lộn đầu
    ],
)
def test_form_without_corners_using_reference(tmp_path, target):
    img, template, truth = filled_form50()
    size = (750, 988) if target[0] == (0, 0) else (980, 1330)
    assert_reads(tmp_path, photo(img, target, size), template, truth)


def test_upside_down_without_corners_or_reference(tmp_path):
    """Số câu bên trái mỗi hàng đủ để biết chiều phiếu."""
    truth = answers_for(TEMPLATE)
    img = cv2.rotate(draw_with_corners(truth, ""), cv2.ROTATE_180)
    assert_reads(tmp_path, img, with_corners(""), truth)


def test_wrong_form_is_refused(tmp_path):
    result, _ = run_with(tmp_path, filled_form50()[0], load("phieu60"))
    assert result.error


def run_with(tmp_path, img, template):
    path = tmp_path / "phiếu.png"
    cv2.imencode(".png", img)[1].tofile(path)
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()
    return process([str(path)], template, str(out_dir)), out_dir


@pytest.mark.parametrize("count", [20, 40, 60, 80, 100, 120, 150])
def test_template_is_detected_automatically(tmp_path, count):
    img, template = make_sheet.build(count)
    truth = answers_for(template)
    for q in expand_questions(template):
        x, y = q.centers[LETTERS.index(truth[q.question_id])]
        cv2.circle(img, (int(x), int(y)), 12, (30, 30, 30), -1, cv2.LINE_AA)
    assert len(truth) == count
    assert_reads(tmp_path, photo(img, TILTED), None, truth)


def test_unknown_form_layout_is_guessed(tmp_path):
    img, template = make_sheet.build(90)
    truth = answers_for(template)
    for q in expand_questions(template):
        x, y = q.centers[LETTERS.index(truth[q.question_id])]
        cv2.circle(img, (int(x), int(y)), 12, (30, 30, 30), -1, cv2.LINE_AA)
    result, _ = run_with(tmp_path, img, None)
    assert result.error is None
    assert {a.question_id: a.answer for a in result.answers} == truth
    assert result.answers[0].status == "review"  # đầu cột: người duyệt đối chiếu số câu


def test_template_from_blank_image():
    blank, expected = make_sheet.build(40)
    template, _ = from_image.build(blank, 4, 0.15)
    got = expand_questions(template)
    assert [q.question_id for q in got] == [q.question_id for q in expand_questions(expected)]


def fill_and_read(tmp_path, img, template, forced):
    """Tô mỗi câu một ô ngẫu nhiên theo quy luật, chụp nghiêng, đọc lại."""
    truth = {}
    for i, q in enumerate(expand_questions(template)):
        letters = "DS" if q.type == "true_false" else LETTERS
        pick = (i * 5 + i // 7) % len(letters)
        truth[q.question_id] = letters[pick]
        x, y = q.centers[pick]
        radius = int(template["bubble_radius"] * 0.8)
        cv2.circle(img, (int(x), int(y)), radius, (30, 30, 30), -1, cv2.LINE_AA)
    w, h = template["page_size"]
    target = [(90, 120), (w + 60, 160), (w + 20, h + 90), (60, h + 50)]
    assert_reads(tmp_path, photo(img, target, (w + 160, h + 200)), forced, truth)
    return truth


@pytest.mark.parametrize("count, items", [(20, 1), (40, 1), (8, 4)])
def test_true_false_sheets(tmp_path, count, items):
    img, template = make_sheet.build_true_false(count, items)
    truth = fill_and_read(tmp_path, img, template, None)
    assert len(truth) == count * items
    assert "P1.01.a" in truth


def test_ministry_form_2025(tmp_path):
    template = load("bgd2025")
    img = cv2.imdecode(np.fromfile(TEMPLATE_DIR / "bgd2025.png", np.uint8), cv2.IMREAD_COLOR)
    img = cv2.resize(img, tuple(template["page_size"]), interpolation=cv2.INTER_CUBIC)
    truth = fill_and_read(tmp_path, img, template, None)
    assert len(truth) == 40 + 8 * 4
    assert truth.keys() >= {"P1.40", "P2.01.a", "P2.08.d"}


def test_true_false_both_marked_goes_to_review(tmp_path):
    img, template = make_sheet.build_true_false(8, 4)
    for x, y in expand_questions(template)[0].centers:
        cv2.circle(img, (int(x), int(y)), 12, (30, 30, 30), -1, cv2.LINE_AA)
    result, _ = run_with(tmp_path, img, template)
    first, second = result.answers[0], result.answers[1]
    assert (first.question_id, first.type, first.status) == ("P1.01.a", "true_false", "review")
    assert second.status == "blank" and second.answer is None
