"""Đọc template: sinh tâm từng ô tròn theo khối (cột) câu hỏi và theo trường chữ số.

Một page trong template có:
- blocks: khối câu hỏi.
  * ABCD (mặc định): {"first", "count", "x": [tâm A, B, C, D(, E)], "y0", "dy" hoặc "ys"}.
    Mã câu P1.01, P1.02... (từ câu 100: P2.00, P2.01...), hoặc "part" nếu ghi rõ.
  * Đúng/Sai: {"type": "true_false", "number": 1, "x": [tâm Đúng, tâm Sai], "y0", "dy" hoặc "ys",
    "items": 4}. Một khối là MỘT câu, mỗi hàng là một ý: hàng 1 đến 4 ứng với .a đến .d dù trên
    phiếu in là a) b) c) d) hay 1) 2) 3) 4). Mã câu P2.01.a, P2.01.b... ("part" mặc định là 2).
    Cách viết gộp nhiều câu: "first" + "count" thay cho "number", hàng thứ i thuộc câu
    first + i // items.
  * Điền số: {"type": "short", "part": 3, "first": 1, "points": [[x, y, cột, ký tự], ...]}.
    Một khối là MỘT câu; mỗi cột chọn nhiều nhất một ký tự (-, dấu phẩy, 0-9), ghép từ trái sang.
  Mỗi khối có thể thay "x", "y0", "dy"/"ys" bằng "points": tâm TỪNG ô, mỗi hàng là một danh sách
  [[x, y], ...] theo thứ tự ô (dùng cho phiếu chụp bị méo, mỗi ô lệch một chút).
- fields: {"student_id": {...}, "exam_code": {...}}, mỗi trường là các cột chữ số:
  {"x": [tâm từng cột], "y0", "dy"}; hàng 1 đến 10 ứng với chữ số 0 đến 9.
"""

import json
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"
DEFAULT_TEMPLATE = TEMPLATE_DIR / "default.json"

TRUE_FALSE_LETTERS = "DS"  # ô thứ nhất là Đúng, ô thứ hai là Sai (đúng quy ước schema chung)
ITEM_LETTERS = "abcd"
FIELD_NAMES = ("student_id", "exam_code")
DIGITS = 10


@dataclass(frozen=True)
class Question:
    question_id: str
    page: int
    centers: tuple[tuple[float, float], ...]  # tâm các ô theo thứ tự chữ trên ảnh đã nắn
    type: str = "abcd"  # abcd | true_false
    letters: str = "ABCDE"  # chữ ứng với từng ô: abcd là A, B, C, D(, E); true_false là D, S
    block: int = 0  # thứ tự khối trong trang (để kiểm tra lưới theo cột)
    keys: tuple[tuple[int, str], ...] = ()  # câu điền số: (cột, ký tự) của từng ô


@dataclass(frozen=True)
class DigitField:
    name: str  # student_id | exam_code
    page: int
    columns: tuple[tuple[tuple[float, float], ...], ...]  # mỗi cột: tâm 10 ô, chữ số 0 đến 9


def load_default_template() -> dict:
    return json.loads(DEFAULT_TEMPLATE.read_text(encoding="utf-8"))


def _row_y(block: dict, i: int) -> float:
    return block["ys"][i] if "ys" in block else block["y0"] + i * block["dy"]


def _row_centers(block: dict, i: int) -> tuple[tuple[float, float], ...]:
    """Tâm các ô của hàng i: từ "points" (từng ô) hoặc từ "x" + "y0"/"dy"/"ys"."""
    if "points" in block:
        return tuple((float(x), float(y)) for x, y in block["points"][i])
    y = _row_y(block, i)
    return tuple((x, y) for x in block["x"])


def _row_count(block: dict, default: int | None = None) -> int:
    if "count" in block:
        return block["count"]
    if "points" in block:
        return len(block["points"])
    if default is None:
        raise ValueError('khối thiếu "count"')
    return default


def expand_questions(template: dict) -> list[Question]:
    questions = []
    for page in template["pages"]:
        for index, block in enumerate(page["blocks"]):
            kind = block.get("type", "abcd")
            if kind == "true_false":
                questions += _true_false(block, page["page"], index)
                continue
            if kind == "short":
                questions.append(_short(block, page["page"], index))
                continue
            for i in range(_row_count(block)):
                number = block["first"] + i
                if "part" in block:
                    question_id = f"P{block['part']}.{number:02d}"
                else:
                    # schema chỉ cho 2 chữ số: câu 100 là P2.00, câu 120 là P2.20
                    question_id = f"P{1 + number // 100}.{number % 100:02d}"
                questions.append(
                    Question(
                        question_id=question_id,
                        page=page["page"],
                        centers=_row_centers(block, i),
                        block=index,
                    )
                )
    return questions


def _short(block: dict, page: int, index: int) -> Question:
    number = block["first"]
    points = block["points"]
    return Question(
        question_id=f"P{block.get('part', 3)}.{number % 100:02d}",
        page=page,
        centers=tuple((float(x), float(y)) for x, y, *_ in points),
        type="short",
        block=index,
        keys=tuple((int(column), str(char)) for *_, column, char in points),
    )


def _true_false(block: dict, page: int, index: int = 0) -> list[Question]:
    items = block["items"] if "items" in block else _row_count(block, len(ITEM_LETTERS))
    if not 1 <= items <= len(ITEM_LETTERS):
        raise ValueError("khối true_false cần 1 đến 4 ý")
    if "number" in block:
        first, count = block["number"], 1
    else:
        first = block["first"]
        count = block["count"] if "count" in block else _row_count(block) // items
    part = block.get("part", 2)
    questions = [
        Question(
            question_id=f"P{part}.{first + row // items:02d}.{ITEM_LETTERS[row % items]}",
            page=page,
            centers=_row_centers(block, row),
            type="true_false",
            letters=TRUE_FALSE_LETTERS,
            block=index,
        )
        for row in range(count * items)
    ]
    if any(len(q.centers) != 2 for q in questions):
        raise ValueError("khối true_false cần đúng 2 cột (Đúng, Sai)")
    return questions


def expand_fields(template: dict) -> list[DigitField]:
    fields = []
    for page in template.get("pages", []):
        for name, spec in page.get("fields", {}).items():
            if name not in FIELD_NAMES:
                raise ValueError(f"trường không hỗ trợ: {name}")
            fields.append(
                DigitField(
                    name=name,
                    page=page["page"],
                    columns=tuple(
                        tuple((x, spec["y0"] + d * spec["dy"]) for d in range(DIGITS))
                        for x in spec["x"]
                    ),
                )
            )
    return fields


def field_centers(template: dict, page: int) -> list[tuple[float, float]]:
    """Tâm mọi ô chữ số trên một trang: dùng để nắn ảnh chính xác hơn và để không coi là ô lạ."""
    return [c for f in expand_fields(template) if f.page == page for col in f.columns for c in col]
