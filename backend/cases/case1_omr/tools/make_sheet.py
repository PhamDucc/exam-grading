"""Tạo phiếu trắng để in (A4 200dpi) và template đi kèm, cho số câu bất kỳ tới 200.

Chạy trong thư mục backend:  python -m cases.case1_omr.tools.make_sheet 120
"""

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np

CASE_DIR = Path(__file__).parent.parent
PAGE = (1654, 2339)
MARKERS = {"tl": [102, 102], "tr": [1552, 102], "bl": [102, 2237], "br": [1552, 2237]}
ROWS, TOP, DY, RADIUS, DX = 40, 400, 45, 16, 46
FONT = cv2.FONT_HERSHEY_SIMPLEX


def build(count: int, choices: int = 4) -> tuple[np.ndarray, dict]:
    if not 1 <= count <= 200 or choices not in (4, 5):
        raise ValueError("số câu 1-200, số lựa chọn 4 hoặc 5")
    columns = math.ceil(count / ROWS)
    rows = math.ceil(count / columns)
    width = 310
    left = (PAGE[0] - columns * width) // 2
    image = np.full((PAGE[1], PAGE[0], 3), 255, np.uint8)
    for x, y in MARKERS.values():
        cv2.rectangle(image, (x - 24, y - 24), (x + 23, y + 23), (0, 0, 0), -1)

    def text(value: str, x: int, y: int, size: float = 0.7, thick: int = 2) -> None:
        cv2.putText(image, value, (x, y), FONT, size, (0, 0, 0), thick, cv2.LINE_AA)

    text(f"PHIEU TRA LOI TRAC NGHIEM - {count} CAU", 420, 160, 1.2, 3)
    for label, x0, x1 in (("Ho va ten", 180, 880), ("Lop", 920, 1180), ("Ma de", 1220, 1470)):
        text(label, x0, 225)
        cv2.rectangle(image, (x0, 240), (x1, 310), (0, 0, 0), 2)

    blocks = []
    for column in range(columns):
        first = column * rows + 1
        size = min(rows, count - first + 1)
        xs = [left + column * width + 95 + i * DX for i in range(choices)]
        for i, x in enumerate(xs):
            text("ABCDE"[i], x - 8, TOP - 30)
        for row in range(size):
            y = TOP + row * DY
            number = str(first + row)
            text(number, xs[0] - 34 - 15 * len(number), y + 8)
            for x in xs:
                cv2.circle(image, (x, y), RADIUS, (0, 0, 0), 2, cv2.LINE_AA)
        blocks.append({"first": first, "count": size, "x": xs, "y0": TOP, "dy": DY})

    template = {
        "name": f"Phiếu {count} câu, {choices} lựa chọn, 4 ô vuông góc",
        "page_size": list(PAGE),
        "markers": MARKERS,
        "bubble_radius": RADIUS,
        "fill_inner_ratio": 0.65,
        "pages": [{"page": 1, "blocks": blocks}],
    }
    return image, template


def build_true_false(count: int, items: int = 1) -> tuple[np.ndarray, dict]:
    """Phiếu Đúng/Sai. items=1: mỗi câu một hàng. items=4: mỗi câu có các ý a, b, c, d."""
    if items not in (1, 4) or not 1 <= count <= (99 if items == 1 else 36):
        raise ValueError("items là 1 (tối đa 99 câu) hoặc 4 (tối đa 36 câu)")
    per_column = ROWS if items == 1 else 9  # số câu mỗi cột
    columns = math.ceil(count / per_column)
    rows = math.ceil(count / columns)
    width = 330
    left = (PAGE[0] - columns * width) // 2
    image = np.full((PAGE[1], PAGE[0], 3), 255, np.uint8)
    for x, y in MARKERS.values():
        cv2.rectangle(image, (x - 24, y - 24), (x + 23, y + 23), (0, 0, 0), -1)

    def text(value: str, x: int, y: int, size: float = 0.7, thick: int = 2) -> None:
        cv2.putText(image, value, (x, y), FONT, size, (0, 0, 0), thick, cv2.LINE_AA)

    text(f"PHIEU TRA LOI DUNG / SAI - {count} CAU", 420, 160, 1.2, 3)
    for label, x0, x1 in (("Ho va ten", 180, 880), ("Lop", 920, 1180), ("Ma de", 1220, 1470)):
        text(label, x0, 225)
        cv2.rectangle(image, (x0, 240), (x1, 310), (0, 0, 0), 2)

    dy, gap = (DY, 0) if items == 1 else (42, 22)  # gap: khoảng hở giữa hai câu
    blocks = []
    for column in range(columns):
        first = column * rows + 1
        size = min(rows, count - first + 1)
        xs = [left + column * width + 130 + i * 70 for i in range(2)]
        for x, label in zip(xs, ("Dung", "Sai"), strict=True):
            text(label, x - 24, TOP - 30, 0.6)
        ys = []
        for i in range(size * items):
            y = TOP + i * dy + (i // items) * gap
            ys.append(y)
            number = str(first + i // items) + ("abcd"[i % items] if items > 1 else "")
            text(number, xs[0] - 30 - 15 * len(number), y + 8)
            for x in xs:
                cv2.circle(image, (x, y), RADIUS, (0, 0, 0), 2, cv2.LINE_AA)
        blocks.append(
            {
                "type": "true_false",
                "part": 1,
                "items": items,
                "first": first,
                "count": size,
                "x": xs,
                "ys": ys,
            }
        )

    template = {
        "name": f"Phiếu Đúng/Sai {count} câu, {items} ý mỗi câu",
        "page_size": list(PAGE),
        "markers": MARKERS,
        "bubble_radius": RADIUS,
        "fill_inner_ratio": 0.65,
        "pages": [{"page": 1, "blocks": blocks}],
    }
    return image, template


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int, help="số câu")
    parser.add_argument("--choices", type=int, default=4, choices=(4, 5))
    parser.add_argument("--dung-sai", type=int, choices=(1, 4), help="phiếu Đúng/Sai, số ý mỗi câu")
    args = parser.parse_args()
    if args.dung_sai:
        image, template = build_true_false(args.count, args.dung_sai)
        name = f"ds{args.dung_sai}_{args.count}"
    else:
        image, template = build(args.count, args.choices)
        name = f"mau_{args.count}" + ("_abcde" if args.choices == 5 else "")
    (CASE_DIR / "sheets").mkdir(exist_ok=True)
    cv2.imencode(".png", image)[1].tofile(CASE_DIR / "sheets" / f"{name}.png")
    text = json.dumps(template, ensure_ascii=False)
    (CASE_DIR / "templates" / f"{name}.json").write_text(text + "\n", encoding="utf-8")
    print(f"Đã tạo sheets/{name}.png (in ra) và templates/{name}.json")


if __name__ == "__main__":
    main()
