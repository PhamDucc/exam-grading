"""Tạo template cho mẫu phiếu có sẵn (của trường, sở...) từ ảnh phiếu TRẮNG, scan thẳng.

Chạy trong thư mục backend:
    python -m cases.case1_omr.tools.from_image phieu_trang.png ten_mau --top 0.35
--top: bỏ phần đầu trang (ô số báo danh, mã đề, ví dụ), tính theo tỉ lệ chiều cao.
Câu được đánh số hết cột này sang cột khác, từ trái sang phải.
Xong phải xem templates/ten_mau.check.png: mỗi ô trả lời phải được khoanh đỏ và đúng số câu.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from ..preprocess.identify import find_circles
from ..preprocess.imageio import read_image, write_png

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"


def _cluster(values: np.ndarray, gap: float) -> list[float]:
    groups: list[list[float]] = []
    for value in np.sort(values):
        if groups and value - groups[-1][-1] < gap:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [round(float(np.median(g)), 1) for g in groups if len(g) >= 3]


def build(image: np.ndarray, choices: int, top: float) -> tuple[dict, np.ndarray]:
    scale = max(1.0, 1500 / image.shape[1])
    image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    height, width = image.shape[:2]
    circles = find_circles(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    below = circles[circles[:, 1] > top * height]
    if not len(below):
        raise ValueError("không thấy ô tròn nào")
    radius = float(np.median(below[:, 2]))
    below = below[np.abs(below[:, 2] / radius - 1) < 0.2]
    xs = _cluster(below[:, 0], radius)
    if not xs or len(xs) % choices:
        raise ValueError(f"thấy {len(xs)} cột ô tròn, không chia hết cho {choices}; chỉnh --top")

    blocks, first = [], 1
    for start in range(0, len(xs), choices):
        group = xs[start : start + choices]
        near = below[np.min(np.abs(below[:, :1] - group), axis=1) < radius]
        ys = _cluster(near[:, 1], radius)
        blocks.append({"first": first, "count": len(ys), "x": group, "ys": ys})
        first += len(ys)

    used = [(x, y) for b in blocks for x in b["x"] for y in b["ys"]]
    ignore = []
    if top > 0:
        ignore.append([0, 0, width, int(top * height)])
    template = {
        "name": f"Mẫu {first - 1} câu",
        "page_size": [width, height],
        "markers": {},
        "bubble_radius": round(radius, 1),
        "fill_inner_ratio": 0.65,
        "ignore": ignore,
        "pages": [{"page": 1, "blocks": blocks}],
    }
    check = image.copy()
    for x, y in used:
        cv2.circle(check, (int(x), int(y)), int(radius), (0, 0, 255), 2)
    for block in blocks:
        for i, y in enumerate(block["ys"]):
            at = (int(block["x"][0] - 2 * radius), int(y))
            cv2.putText(check, str(block["first"] + i), at, 0, 0.5, (255, 0, 0), 1)
    return template, check


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("name")
    parser.add_argument("--choices", type=int, default=4, choices=(4, 5))
    parser.add_argument("--top", type=float, default=0.0)
    args = parser.parse_args()
    image = read_image(args.image)
    if image is None:
        raise SystemExit("Không đọc được ảnh")
    template, check = build(image, args.choices, args.top)
    template["reference"] = f"{args.name}.png"
    scaled = cv2.resize(image, tuple(template["page_size"]), interpolation=cv2.INTER_CUBIC)
    write_png(TEMPLATE_DIR / template["reference"], scaled)
    write_png(TEMPLATE_DIR / f"{args.name}.check.png", check)
    text = json.dumps(template, ensure_ascii=False)
    (TEMPLATE_DIR / f"{args.name}.json").write_text(text + "\n", encoding="utf-8")
    print(f"{template['name']}: templates/{args.name}.json, hãy xem {args.name}.check.png")


if __name__ == "__main__":
    main()
