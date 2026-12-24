"""Phiếu lạ (không khớp template nào): tự dò lưới ô tròn rồi đoán câu hỏi.

1. Tìm mọi ô tròn, ước lượng độ nghiêng.
2. Ghép ô cùng hàng thành nhóm, ghép các hàng cùng cột thành khối.
3. Đoán loại khối: 4-5 ô là A-D(E); 4 hàng 2 ô (hoặc 4 ô có kẻ dọc ở giữa) là Đúng/Sai;
   10 hàng 4 ô có hàng dấu phẩy phía trên là điền số; khối nằm cạnh lưới rộng là số báo danh
   hoặc mã đề, bỏ qua.
4. Đánh số theo dải từ trên xuống, trong một dải thì hết cột này sang cột khác.

Không đọc được số câu in trên phiếu nên mọi câu đoán ra đều phải duyệt.
"""

import cv2
import numpy as np

from .identify import find_circles
from .layout import Question

WIDTH = 2000
MIN_ROWS = 5


def _circles(gray: np.ndarray) -> tuple[np.ndarray, float] | None:
    """(tâm các ô, bán kính ô). Bán kính lấy từ đường viền, tâm lấy từ Hough vì Hough
    không bỏ sót ô tô nhạt hay bị gạch chéo; vài vòng thừa sẽ bị loại ở bước ghép hàng."""
    contours = find_circles(gray, 5)
    if len(contours) < 4 * MIN_ROWS:
        return None
    radii = contours[:, 2]
    best = max(radii[::2], key=lambda r: r * (np.abs(radii / r - 1) < 0.1).sum())
    r = float(np.median(radii[np.abs(radii / best - 1) < 0.1]))
    found = cv2.HoughCircles(
        cv2.GaussianBlur(cv2.createCLAHE(3.0, (8, 8)).apply(gray), (7, 7), 2.0),
        cv2.HOUGH_GRADIENT,
        1,
        1.5 * r,
        param1=70,
        param2=max(int(0.85 * r), 8),
        minRadius=int(0.8 * r),
        maxRadius=int(1.2 * r),
    )
    if found is None:
        return None
    points = found[0][:, :2]
    exact = contours[np.abs(contours[:, 2] / r - 1) < 0.2][:, :2]
    if len(exact):  # đường viền chính xác hơn thì dùng đường viền
        d = np.linalg.norm(points[:, None] - exact[None], axis=2)
        nearest = d.argmin(1)
        points = np.where((d.min(1) < 0.5 * r)[:, None], exact[nearest], points)
    return points, r


def _skew(points: np.ndarray, r: float) -> float:
    angles = []
    for p in points:
        d = points - p
        near = d[(d[:, 0] > 1.5 * r) & (d[:, 0] < 6 * r) & (np.abs(d[:, 1]) < 0.3 * d[:, 0])]
        if len(near):
            x, y = near[near[:, 0].argmin()]
            angles.append(np.arctan2(y, x))
    return float(np.median(angles)) if angles else 0.0


def _rows(points: np.ndarray, r: float) -> list[list[int]]:
    """Nhóm ô liền nhau trên một hàng, cắt ở chỗ khoảng cách nhảy vọt (sang cột khác)."""
    chains: list[list[int]] = []
    for i in np.argsort(points[:, 0]):
        fits = [
            c
            for c in chains
            if 1.5 * r < points[i, 0] - points[c[-1], 0] < 7 * r
            and abs(points[i, 1] - points[c[-1], 1]) < 0.7 * r
        ]
        if fits:
            min(fits, key=lambda c: points[i, 0] - points[c[-1], 0]).append(int(i))
        else:
            chains.append([int(i)])
    result = []
    for chain in chains:
        gaps = np.diff(points[chain, 0])
        start = 0
        for k, gap in enumerate(gaps):
            if gap > 1.4 * np.percentile(gaps, 25):
                result.append(chain[start : k + 1])
                start = k + 1
        result.append(chain[start:])
    return result


def _track(
    flat: np.ndarray, used: np.ndarray, seed: list[int], r: float, direction: int
) -> list[np.ndarray]:
    """Từ một hàng mẫu, lần theo cột lên hoặc xuống: hàng kế tiếp dự đoán bằng bước vừa rồi,
    bắt ô gần nhất; thiếu ô thì nội suy, thiếu cả hàng thì nhảy qua (tối đa 1 hàng)."""
    width = len(seed)
    need = width if width <= 2 else width - 1 if width <= 5 else width - 2
    rows = [flat[seed]]
    step = None
    skipped = 0
    while True:
        last = rows[-1]
        if step is None:  # tìm hàng kế bên dưới/trên để biết bước
            near = [
                flat[
                    (~used)
                    & (np.abs(flat[:, 0] - x) < 0.6 * r)
                    & (direction * (flat[:, 1] - y) > 1.5 * r)
                    & (direction * (flat[:, 1] - y) < 4.2 * r)
                ]
                for x, y in last
            ]
            ys = [
                n[np.argmin(direction * n[:, 1])][1] - y
                for n, (_, y) in zip(near, last, strict=True)
                if len(n)
            ]
            if len(ys) < need:
                break
            guess = last + (0.0, float(np.median(ys)))
        else:
            recent = np.diff(np.array(rows[-5:]), axis=0)
            smooth = recent.mean(axis=0) if len(recent) else step
            guess = last + smooth * (skipped + 1)
        found, taken = guess.copy(), []
        matched = 0
        for k, (x, y) in enumerate(guess):
            d = np.where(used, np.inf, np.linalg.norm(flat - (x, y), axis=1))
            j = int(d.argmin())
            if d[j] < 0.7 * r and j not in taken:
                found[k] = flat[j]
                taken.append(j)
                matched += 1
        if matched < need:
            skipped += 1
            if skipped > 1:
                break
            if step is None:
                break
            continue
        offset = (0.0, 0.0)
        if matched < width:  # ô thiếu dời theo độ lệch trung vị của các ô bắt được
            hit = np.linalg.norm(found - guess, axis=1) > 0
            offset = np.median((found - guess)[hit], axis=0)
        for k in range(width):
            if np.all(found[k] == guess[k]):
                found[k] = guess[k] + offset
        step = (found - last) / (skipped + 1)
        for j in taken:
            used[j] = True
        if skipped:  # hàng bị nhảy qua: nội suy
            for t in range(1, skipped + 1):
                rows.append(last + (found - last) * t / (skipped + 1))
        rows.append(found)
        skipped = 0
    return rows[1:]


def _blocks(points: np.ndarray, chains: list[list[int]], r: float) -> list[np.ndarray]:
    """Khối ô: bắt đầu từ các hàng nguyên vẹn rồi lần theo cột, cột nào gần như luôn trống
    (vòng thừa) thì bỏ. Trả về (số hàng, số ô, 2), đã sắp từ trên xuống."""
    used = np.zeros(len(points), bool)
    blocks = []
    widths = [len(c) for c in chains if 3 <= len(c) <= 5]
    common = max(set(widths), key=widths.count) if widths else 4
    # hàng đúng số ô phổ biến (4 hoặc 5) làm mẫu trước; hàng thừa ô là vòng thừa nên để sau
    seeds = sorted((c for c in chains if len(c) >= 2), key=lambda c: (len(c) != common, -len(c)))
    for chain in seeds:
        if used[chain].any():
            continue
        seed = sorted(chain, key=lambda i: points[i, 0])
        mark = used.copy()
        mark[seed] = True
        below = _track(points, mark, seed, r, 1)
        above = _track(points, mark, seed, r, -1)
        rows = above[::-1] + [points[seed]] + below
        minimum = 2 if len(seed) == 2 else 3
        if len(rows) < minimum:
            continue
        used |= mark
        blocks.append(np.array(rows))
    return _join(sorted(blocks, key=lambda b: (b[0, 0, 1], b[0, 0, 0])), r)


def _join(blocks: list[np.ndarray], r: float) -> list[np.ndarray]:
    """Nối hai khối cùng cột bị cắt đôi giữa chừng (lần theo cột bị đứt ở chỗ giấy nhăn)."""
    merged = True
    while merged:
        merged = False
        for a in blocks:
            for b in blocks:
                if a is b or a.shape[1] != b.shape[1] or b[0, 0, 1] <= a[-1, 0, 1]:
                    continue
                pitch = np.median(np.diff(a[:, 0, 1])) if len(a) > 1 else 2.2 * r
                gap = (b[0, :, 1] - a[-1, :, 1]).mean()
                aligned = np.abs(b[0, :, 0] - a[-1, :, 0]).max() <= 0.9 * r
                if not aligned or not 0.7 * pitch < gap < 2.6 * pitch:
                    continue
                fill = int(round(gap / pitch)) - 1
                extra = [a[-1] + (b[0] - a[-1]) * t / (fill + 1) for t in range(1, fill + 1)]
                blocks = [x for x in blocks if x is not a and x is not b]
                blocks.append(np.concatenate([a, np.array(extra).reshape(-1, a.shape[1], 2), b]))
                merged = True
                break
            if merged:
                break
    return sorted(blocks, key=lambda b: (b[0, 0, 1], b[0, 0, 0]))


def _complete_digits(block: np.ndarray, commas: np.ndarray) -> np.ndarray:
    """Lưới 0-9 thiếu hàng ở đầu hoặc cuối thì bổ sung: hàng 0 cách hàng dấu phẩy đúng một bước."""
    pitch = float(np.median(np.diff(block[:, 0, 1])))
    first = max(int(round((block[0, 0, 1] - commas[:, 1].mean()) / pitch)) - 1, 0)
    if first + len(block) > 10:
        return block
    step = (block[-1] - block[0]) / (len(block) - 1)
    head = [block[0] - step * k for k in range(first, 0, -1)]
    tail = [block[-1] + step * k for k in range(1, 10 - first - len(block) + 1)]
    return np.array(head + list(block) + tail)


def _comma_row(near: np.ndarray, block: np.ndarray, r: float) -> np.ndarray | None:
    """Hai vòng dấu phẩy nằm đúng trên cột 2 và 3 của lưới, cùng một hàng; không có thì None."""
    for y in sorted(near[:, 1], reverse=True):
        row = near[np.abs(near[:, 1] - y) < 0.7 * r]
        found = []
        for k in (1, 2):
            close = row[np.abs(row[:, 0] - block[0, k, 0]) < 0.6 * r]
            if not len(close):
                break
            found.append(close[0])
        if len(found) == 2:
            return np.array(found)
    return None


def _ruled(gray: np.ndarray, block: np.ndarray, angle: float) -> bool:
    """Có đường kẻ dọc giữa ô thứ 2 và thứ 3 không (hai câu Đúng/Sai đứng cạnh nhau)."""
    top, bottom = block[0], block[-1]
    c, s = np.cos(angle), np.sin(angle)
    back = np.array([[c, -s], [s, c]])
    hits = []
    for t in np.linspace(0, 1, 40):
        a = back @ (top[1] + (bottom[1] - top[1]) * t)
        b = back @ (top[2] + (bottom[2] - top[2]) * t)
        xs = np.linspace(a, b, 60)[15:45].astype(int)
        xs = xs[(xs[:, 0] >= 0) & (xs[:, 0] < gray.shape[1]) & (xs[:, 1] < gray.shape[0])]
        line = gray[xs[:, 1], xs[:, 0]].astype(float)
        hits.append(line.size > 0 and line.min() < np.median(line) - 30)
    return float(np.mean(hits)) > 0.8


def _bands(blocks: list[tuple]) -> list[tuple]:
    """Sắp khối theo dải ngang từ trên xuống, trong dải từ trái sang phải."""
    bands: list[list[tuple]] = []
    bottom = -np.inf
    for item in sorted(blocks, key=lambda b: b[0][0, 0, 1]):
        if item[0][0, 0, 1] > bottom:
            bands.append([])
        bands[-1].append(item)
        bottom = max(bottom, item[0][-1, 0, 1])
    return [item for band in bands for item in sorted(band, key=lambda b: b[0][0, 0, 0])]


def guess_layout(images: list[np.ndarray]) -> tuple[dict, list[Question], dict, set[str]] | None:
    """(template tạm, câu hỏi, ảnh, mã mọi câu) hoặc None."""
    abcd: list[tuple] = []  # (trang, tâm các ô)
    pairs: list[tuple] = []  # (trang, 4 hàng x 2 ô)
    numbers: list[tuple] = []  # (trang, tâm, khoá)
    warped, radii = {}, []
    for page, image in enumerate(images, 1):
        scale = max(WIDTH / image.shape[1], 1.0)
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found = _circles(gray)
        if found is None:
            return None
        points, r = found
        angle = _skew(points, r)
        c, s = np.cos(angle), np.sin(angle)
        turn = np.array([[c, s], [-s, c]])
        flat = points @ turn.T  # toạ độ đã xoay thẳng
        rows = _rows(flat, r)
        blocks = _blocks(flat, rows, r)
        wide = [b for b in blocks if b.shape[1] >= 6 and len(b) >= 5]
        items: list[tuple] = []
        for block in blocks:
            count, width = block.shape[:2]
            near_wide = any(
                abs(w[0, 0, 1] - block[0, 0, 1]) < 3 * r
                and min(abs(w[0, -1, 0] - block[0, 0, 0]), abs(block[0, -1, 0] - w[0, 0, 0]))
                < 12 * r
                for w in wide
            )
            if width == 2 and count % 4 == 0:
                items.append((block, "pair"))
            elif width == 4 and count == 4 and _ruled(gray, block, angle):
                items += [(block[:, :2], "pair"), (block[:, 2:], "pair")]
            elif width in (4, 5) and count >= 3 and not near_wide:
                items.append((block, "abcd"))
        back = turn  # hàng p @ turn đưa toạ độ thẳng về toạ độ ảnh
        # vòng không thuộc khối nào: dấu trừ và dấu phẩy phía trên lưới điền số
        placed = np.concatenate([b.reshape(-1, 2) for b in blocks]) if blocks else np.empty((0, 2))
        loose = (
            flat[np.linalg.norm(flat[:, None] - placed[None], axis=2).min(1) > 0.6 * r]
            if len(placed)
            else flat
        )
        for block, kind in _bands(items):
            top = block[0, 0, 1]
            near = loose[
                (loose[:, 0] > block[0, 0, 0] - 0.7 * r)
                & (loose[:, 0] < block[0, -1, 0] + 0.7 * r)
                & (loose[:, 1] < top - 0.5 * r)
                & (loose[:, 1] > top - 9 * r)
            ]
            commas = _comma_row(near, block, r) if kind == "abcd" and block.shape[1] == 4 else None
            if commas is not None and 8 <= len(block) <= 10:
                comma_y = commas[:, 1].mean()
                block = _complete_digits(block, commas)
                above = near[near[:, 1] < comma_y - 0.7 * r]
                above = above[np.abs(above[:, 0] - block[0, 0, 0]) < 0.7 * r]
                cells = [(p, 1 + k, ",") for k, p in enumerate(commas)]
                if len(above):
                    cells.append((above[np.argmax(above[:, 1])], 0, "-"))
                cells += [(block[d, k], k, str(d)) for d in range(10) for k in range(4)]
                centers = tuple(tuple(float(v) for v in p @ back) for p, *_ in cells)
                numbers.append((page, centers, tuple((k, ch) for _, k, ch in cells)))
            else:
                target = pairs if kind == "pair" else abcd
                step = 4 if kind == "pair" else 1
                for start in range(0, len(block) - step + 1, step):
                    group = [
                        tuple(tuple(float(v) for v in p @ back) for p in row)
                        for row in block[start : start + step]
                    ]
                    target.append((page, group))
        radii.append(r)
        warped[page] = (gray, image)

    mixed = bool(pairs or numbers)
    questions: list[Question] = []
    for n, (page, group) in enumerate(abcd, 1):
        part = 1 if mixed else 1 + n // 100
        questions.append(Question(f"P{part}.{n % 100:02d}", page, group[0]))
    for n, (page, group) in enumerate(pairs, 1):
        for letter, row in zip("abcd", group, strict=True):
            questions.append(
                Question(f"P2.{n:02d}.{letter}", page, row, "true_false", letters="DS")
            )
    for n, (page, centers, keys) in enumerate(numbers, 1):
        questions.append(Question(f"P3.{n:02d}", page, centers, "short", keys=keys))
    if len(questions) < MIN_ROWS or len(abcd) > 999:
        return None
    template = {
        "bubble_radius": float(np.median(radii)),
        "fill_inner_ratio": 0.8,
        "reading": "photo",
        "align": "reference",  # tâm dò trên chính ảnh này, không cần dời nữa
    }
    return template, questions, warped, {q.question_id for q in questions}
