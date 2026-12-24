"""Nắn ảnh phiếu về toạ độ chuẩn của template. Một luồng cho mọi loại phiếu:

1. Đề xuất phép nắn thô, theo thứ tự tin cậy:
   a. ô vuông đen ở góc (khớp được 4, 3 hoặc 2 ô trong số template khai báo)
   b. so khớp với ảnh phiếu trắng mẫu (nếu template có "reference")
   c. mép tờ giấy trên nền tối
   d. cả khung ảnh chính là tờ phiếu (ảnh scan, ảnh chụp màn hình)
2. Tinh: khớp vòng tròn mẫu vào từng ô tròn rồi ước lượng homography bằng RANSAC.
3. Kiểm tra: đủ ô tròn, không hàng/cột nào trống, đúng chiều. Không đạt thì thử đề xuất tiếp theo,
   hết đề xuất thì trả None (thà báo lỗi còn hơn chấm sai âm thầm).
"""

import time
from collections.abc import Iterator
from itertools import permutations

import cv2
import numpy as np

from .imageio import read_image
from .layout import TEMPLATE_DIR, Question

MIN_AREA = 1e-4  # diện tích ô vuông / diện tích ảnh
MAX_AREA = 5e-3
MIN_FILL = 0.85  # diện tích contour / diện tích hình chữ nhật xoay bao nó
MAX_SQUARES = 20
MAX_ROUNDNESS = 0.78
MAX_SIZE_RATIO = 2.5
MARKER_SEARCH = 0.07  # bán kính tìm ô vuông còn lại, tỉ lệ đường chéo trang

REFINE_WINDOWS = (0.45, 0.45, 0.45, 0.3, 0.15)  # nửa cạnh cửa sổ tìm, tỉ lệ bước lưới
MIN_MATCH_SCORE = 0.35
MIN_POINTS = 12
MIN_INLIERS_EARLY = 0.4
RANSAC_RADIUS = 0.15  # ngưỡng RANSAC, tỉ lệ bán kính ô

VERIFY_SCORE = 0.5
VERIFY_OFFSET = 0.3  # ô thật lệch tâm dự kiến tối đa (tỉ lệ bán kính)
MIN_COVERAGE = 0.92  # tỉ lệ ô tròn tìm thấy đúng chỗ
MIN_CURVED_COVERAGE = 0.85
MIN_LINE_COVERAGE = 0.5  # mỗi hàng, mỗi cột của từng khối
MIN_REFERENCE_CORR = 0.35

QUARTER_TURNS = (0, 1, 3, 2)  # thử ảnh đứng trước, lộn ngược sau cùng


def find_squares(gray: np.ndarray) -> list[tuple[float, float, float]]:
    """Các khối đen đặc, gần vuông: (cx, cy, diện tích).

    Dùng RETR_LIST vì nền tối sát mép giấy có thể tạo thành khung bao quanh phiếu.
    """
    h, w = gray.shape
    k = max(int(min(h, w) * 0.05) | 1, 15)
    background = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    dark = (gray.astype(np.float32) < 0.4 * np.maximum(background, 1)) & (gray < 110)
    contours = cv2.findContours(dark.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    found = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if not max(MIN_AREA * h * w, 30) <= area <= MAX_AREA * h * w:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(contour)
        if min(rw, rh) == 0 or not 0.75 <= rw / rh <= 1.33 or area / (rw * rh) < MIN_FILL:
            continue
        # ô tròn tô kín gần lấp đầy hình tròn bao nó, ô vuông chỉ khoảng 0.64
        if area / (np.pi * cv2.minEnclosingCircle(contour)[1] ** 2) > MAX_ROUNDNESS:
            continue
        found.append((cx, cy, area))
    return sorted(found, key=lambda s: -s[2])[:MAX_SQUARES]


def _similarity(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Phép đồng dạng 3x3 đưa 2 điểm src về 2 điểm dst."""
    s = complex(*(src[1] - src[0]))
    d = complex(*(dst[1] - dst[0]))
    a = d / s
    t = complex(*dst[0]) - a * complex(*src[0])
    return np.array([[a.real, -a.imag, t.real], [a.imag, a.real, t.imag], [0, 0, 1]])


def _project(points: np.ndarray, h: np.ndarray) -> np.ndarray:
    return cv2.perspectiveTransform(np.float64(points).reshape(-1, 1, 2), h).reshape(-1, 2)


def _from_squares(gray: np.ndarray, template: dict) -> Iterator[np.ndarray]:
    markers = template.get("markers") or {}
    if len(markers) < 2:
        return
    squares = find_squares(gray)
    wanted = np.float64(list(markers.values()))
    width, height = template["page_size"]
    reach = MARKER_SEARCH * np.hypot(width, height)

    found: dict[tuple, tuple] = {}
    for i, j in permutations(range(len(squares)), 2):
        pair = (squares[i], squares[j])
        if max(pair[0][2], pair[1][2]) / min(pair[0][2], pair[1][2]) > MAX_SIZE_RATIO:
            continue
        src = np.float64([p[:2] for p in pair])
        if np.linalg.norm(src[1] - src[0]) < 0.2 * min(gray.shape):
            continue
        for a, b in permutations(range(len(wanted)), 2):
            h = _similarity(src, wanted[[a, b]])
            scale = np.hypot(h[0, 0], h[1, 0])  # px template / px ảnh
            page_in_image = width * height / scale**2 / gray.size
            if not 0.1 <= page_in_image <= 1.8:
                continue
            projected = _project([s[:2] for s in squares], h)
            matched = {}
            for m, target in enumerate(wanted):
                dist = np.linalg.norm(projected - target, axis=1)
                if dist.min() <= reach:
                    matched[m] = (int(dist.argmin()), float(dist.min()))
            key = tuple((m, s) for m, (s, _) in sorted(matched.items()))
            if len(key) < 2 or len({s for _, s in key}) < len(key) or key in found:
                continue
            turn = abs(np.arctan2(h[1, 0], h[0, 0]))
            residual = sum(d for _, d in matched.values()) / len(matched)
            found[key] = (-len(key), round(float(turn) / (np.pi / 4)), residual, h)

    for key, (*_, h) in sorted(found.items(), key=lambda kv: kv[1][:3])[:8]:
        src = np.float32([squares[s][:2] for _, s in key])
        dst = np.float32([wanted[m] for m, _ in key])
        if len(key) >= 4:
            yield cv2.getPerspectiveTransform(src[:4], dst[:4])
        elif len(key) == 3:
            yield np.vstack([cv2.getAffineTransform(src, dst), [0, 0, 1]])
        else:
            yield h


def _load_reference(template: dict) -> np.ndarray | None:
    if not template.get("reference"):
        return None
    image = read_image(str(TEMPLATE_DIR / template["reference"]))
    if image is None:
        return None
    return cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), tuple(template["page_size"]))


def reference_inliers(gray: np.ndarray, template: dict) -> int:
    """Số điểm đặc trưng khớp với ảnh mẫu của template: đo nhanh xem phiếu có giống mẫu không."""
    reference = _load_reference(template)
    if reference is None:
        return 0
    orb = cv2.ORB_create(2500)
    k1, d1 = orb.detectAndCompute(gray, None)
    k2, d2 = orb.detectAndCompute(reference, None)
    if d1 is None or d2 is None or len(d1) < 8 or len(d2) < 8:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1, d2, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < 12:
        return 0
    src = np.float32([k1[m.queryIdx].pt for m in good])
    dst = np.float32([k2[m.trainIdx].pt for m in good])
    mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)[1]
    return int(mask.sum()) if mask is not None else 0


def _from_reference(gray: np.ndarray, reference: np.ndarray | None) -> Iterator[np.ndarray]:
    if reference is None:
        return
    orb = cv2.ORB_create(5000)
    k1, d1 = orb.detectAndCompute(gray, None)
    k2, d2 = orb.detectAndCompute(reference, None)
    if d1 is None or d2 is None or len(d1) < 8 or len(d2) < 8:
        return
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1, d2, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.8 * p[1].distance]
    if len(good) < 12:
        return
    src = np.float32([k1[m.queryIdx].pt for m in good])
    dst = np.float32([k2[m.trainIdx].pt for m in good])
    h = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)[0]
    if h is not None:
        yield h


def _quad_to_page(quad: np.ndarray, size: tuple[int, int]) -> Iterator[np.ndarray]:
    """quad theo thứ tự TL, TR, BR, BL trong ảnh. Thử các hướng xoay hợp với tỉ lệ cạnh."""
    w, h = size
    page = np.float32([(0, 0), (w, 0), (w, h), (0, h)])
    across = np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])
    down = np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])
    for turn in QUARTER_TURNS:
        ratio = (down / across) if turn % 2 else (across / down)
        if 0.75 <= ratio / (w / h) <= 1.33:
            yield cv2.getPerspectiveTransform(np.roll(quad, -turn, axis=0), page)


def _from_paper_edge(gray: np.ndarray, size: tuple[int, int]) -> Iterator[np.ndarray]:
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    contours = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    if not contours:
        return
    hull = cv2.convexHull(max(contours, key=cv2.contourArea))
    if cv2.contourArea(hull) < 0.2 * gray.size:
        return
    quad = cv2.approxPolyDP(hull, 0.02 * cv2.arcLength(hull, True), True).reshape(-1, 2)
    if len(quad) != 4:
        return
    center = quad.mean(axis=0)
    quad = quad[np.argsort(np.arctan2(*(quad - center).T[::-1]))]  # theo chiều kim đồng hồ
    quad = np.roll(quad, -int(quad.sum(axis=1).argmin()), axis=0)
    yield from _quad_to_page(np.float32(quad), size)


def _candidates(
    gray: np.ndarray, template: dict, reference: np.ndarray | None
) -> Iterator[np.ndarray]:
    size = tuple(template["page_size"])
    yield from _from_squares(gray, template)
    yield from _from_reference(gray, reference)
    yield from _from_paper_edge(gray, size)
    h, w = gray.shape
    yield from _quad_to_page(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), size)


def _ink(gray: np.ndarray, radius: float) -> np.ndarray:
    """Mức mực 0..1 sau khi bù chênh sáng."""
    k = int(radius * 3) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    background = cv2.GaussianBlur(cv2.dilate(gray, kernel), (0, 0), radius)
    return np.clip(1 - gray.astype(np.float32) / np.maximum(background, 1), 0, 1)


def _match_rings(
    warped: np.ndarray, centers: np.ndarray, radius: float, win: int
) -> tuple[np.ndarray, np.ndarray]:
    """Vòng tròn thật gần nhất quanh mỗi tâm: (vị trí đo được, điểm khớp 0..1)."""
    band = max(int(round(radius * 0.25)), 3)
    half = int(radius) + band
    ring = np.zeros((2 * half + 1,) * 2, np.float32)
    cv2.circle(ring, (half, half), int(round(radius)), 1.0, max(int(radius * 0.15), 2), cv2.LINE_AA)
    mask = np.zeros_like(ring)  # bỏ phần giữa nên ô tô kín vẫn khớp
    cv2.circle(mask, (half, half), int(radius) + band, 1.0, -1)
    cv2.circle(mask, (half, half), max(int(radius) - band, 1), 0.0, -1)

    pad = half + win + 2
    roi = cv2.copyMakeBorder(_ink(warped, radius), pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    response = cv2.matchTemplate(roi, ring, cv2.TM_CCORR_NORMED, mask=mask)
    # vùng trắng tinh chia cho 0 ra inf/nan
    response = np.nan_to_num(response, nan=0.0, posinf=0.0, neginf=0.0)

    measured, scores = np.array(centers, np.float32), np.zeros(len(centers))
    for i, (cx, cy) in enumerate(centers):
        ax, ay = int(round(cx)) + pad - half - win, int(round(cy)) + pad - half - win
        window = response[max(ay, 0) : ay + 2 * win + 1, max(ax, 0) : ax + 2 * win + 1]
        if window.size == 0:
            continue
        iy, ix = np.unravel_index(np.argmax(window), window.shape)
        measured[i] = (max(ax, 0) + ix + half - pad, max(ay, 0) + iy + half - pad)
        scores[i] = window[iy, ix]
    return measured, scores


def _refine(
    gray: np.ndarray, h: np.ndarray, centers: np.ndarray, radius: float, pitch: float, size: tuple
) -> np.ndarray | None:
    for step, factor in enumerate(REFINE_WINDOWS):
        warped = cv2.warpPerspective(gray, h, size, borderValue=255)
        measured, scores = _match_rings(warped, centers, radius, max(int(pitch * factor), 2))
        good = scores >= MIN_MATCH_SCORE
        if good.sum() < MIN_POINTS:
            return None
        g, inliers = cv2.findHomography(
            measured[good], centers[good], cv2.RANSAC, max(radius * RANSAC_RADIUS, 1.5)
        )
        if g is None or inliers.sum() < MIN_POINTS:
            return None
        if step == 2 and inliers.sum() < MIN_INLIERS_EARLY * len(centers):
            return None  # rõ là sai mẫu hoặc sai phép nắn, bỏ sớm cho nhanh
        h = g @ h
    return h


def _upright(warped: np.ndarray, questions: list[Question], radius: float) -> bool:
    """Số câu in bên trái hàng nên mực bên trái phải nhiều hơn bên phải; ngược lại là lộn đầu."""
    ink = _ink(warped, radius)

    def strip(x0: float, x1: float, y: float) -> float:
        area = ink[int(y - radius * 0.6) : int(y + radius * 0.6), max(int(x0), 0) : int(x1)]
        return float((area > 0.3).mean()) if area.size else 0.0

    left = right = 0.0
    for q in questions:
        (first, y), (last, _) = q.centers[0], q.centers[-1]
        left += strip(first - 3.2 * radius, first - 1.4 * radius, y)
        right += strip(last + 1.4 * radius, last + 3.2 * radius, y)
    return left >= right


def _matches_reference(
    warped: np.ndarray, reference: np.ndarray, centers: np.ndarray, radius: float
) -> bool:
    """So phần in sẵn ngoài các ô tròn với ảnh mẫu."""
    a, b = (cv2.GaussianBlur(_ink(x, radius), (0, 0), radius * 0.3) for x in (warped, reference))
    keep = np.ones(a.shape, np.uint8)
    for cx, cy in centers:
        cv2.circle(keep, (int(cx), int(cy)), int(radius * 1.5), 0, -1)
    a, b = a[keep > 0], b[keep > 0]
    if a.std() == 0 or b.std() == 0:
        return False
    return float(np.corrcoef(a, b)[0, 1]) >= MIN_REFERENCE_CORR


def _verify(
    warped: np.ndarray,
    questions: list[Question],
    centers: np.ndarray,
    radius: float,
    reference: np.ndarray | None,
) -> bool:
    measured, scores = _match_rings(warped, centers, radius, max(int(radius * 0.5), 2))
    offset = np.linalg.norm(measured - centers, axis=1)
    hit = (scores >= VERIFY_SCORE) & (offset <= max(radius * VERIFY_OFFSET, 2.5))
    if hit.mean() < MIN_COVERAGE:
        return False
    # lệch nguyên một hàng/cột thì vẫn khớp phần lớn ô, nhưng sẽ có hàng/cột trống trơn
    lines: dict[tuple, list[bool]] = {}
    hits = iter(hit)
    for number, q in enumerate(questions):
        for option in range(len(q.centers)):
            ok = next(hits)
            column = q.keys[option][0] if q.keys else option
            lines.setdefault(("row", number), []).append(ok)
            lines.setdefault(("col", q.page, q.block, column), []).append(ok)
    if any(np.mean(v) < MIN_LINE_COVERAGE for v in lines.values()):
        return False
    if reference is not None:
        return _matches_reference(warped, reference, centers, radius)
    return _upright(warped, questions, radius)


def snap_centers(
    gray: np.ndarray, centers: tuple[tuple[float, float], ...], radius: float
) -> tuple[tuple[float, float], ...]:
    """Dời tâm về đúng vòng tròn thật: giấy cong thì một phép nắn phẳng không đủ.

    Mỗi tâm dời theo trung vị độ lệch của các ô gần nó, không dời riêng lẻ, để một ô khớp
    nhầm (bị tô lem, gạch chéo) không nhảy sang chỗ khác.
    """
    wanted = np.float32(centers)
    measured, scores = _match_rings(gray, wanted, radius, max(int(radius * 0.6), 2))
    moves = measured - wanted
    good = (scores >= VERIFY_SCORE) & (np.linalg.norm(moves, axis=1) <= radius * 0.6)
    result = []
    for center in wanted:
        nearest = np.argsort(np.linalg.norm(wanted - center, axis=1))[:5]
        near = nearest[good[nearest]]
        move = np.median(moves[near], axis=0) if len(near) >= 2 else (0.0, 0.0)
        result.append((float(center[0] + move[0]), float(center[1] + move[1])))
    return tuple(result)


def warp_to_template(
    image: np.ndarray,
    template: dict,
    questions: list[Question],
    thorough: bool = True,
    deadline: float = float("inf"),
    extra: list[tuple[float, float]] | None = None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """(ảnh xám, ảnh màu) đã nắn về cỡ page_size, hoặc None nếu không nắn được chắc chắn.

    extra: tâm các ô tròn khác (vd. ô số báo danh) góp thêm điểm neo cho phép nắn. Chúng nằm
    xa vùng câu hỏi nên giúp phép nắn không bị lệch ở phần trên phiếu.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    size = tuple(template["page_size"])
    radius = template["bubble_radius"]
    centers = np.float32([c for q in questions for c in q.centers] + list(extra or []))
    # bước lưới = khoảng cách nhỏ nhất giữa hai ô
    gaps = np.linalg.norm(centers[:, None] - centers[None], axis=2)
    pitch = float(gaps[gaps > 0].min())
    reference = _load_reference(template)

    # mẫu dựng từ ảnh chụp giấy cong: toạ độ theo đúng ảnh mẫu, nắn phẳng thêm chỉ làm lệch
    if template.get("align") == "reference":
        for h in _from_reference(gray, reference):
            warped = cv2.warpPerspective(gray, h, size, borderValue=255)
            measured, scores = _match_rings(warped, centers, radius, max(int(radius * 0.5), 2))
            hit = (scores >= MIN_MATCH_SCORE) & (
                np.linalg.norm(measured - centers, axis=1) <= radius * 0.5
            )
            if hit.mean() >= MIN_CURVED_COVERAGE and _matches_reference(
                warped, reference, centers, radius
            ):
                return warped, cv2.warpPerspective(image, h, size, borderValue=(255,) * 3)
        # ảnh méo nhiều hơn ảnh mẫu thì rơi xuống đường nắn theo ô vuông, mép giấy bên dưới

    tried: list[np.ndarray] = []
    # Vòng 1: đề xuất nguyên bản. Vòng 2: thử dịch nguyên một ô, khi phép nắn thô lệch quá nửa ô.
    shifts = [(0, 0)], [(0, 1), (0, -1), (1, 0), (-1, 0)]
    for round_shifts in shifts[: 2 if thorough else 1]:
        candidates = tried if tried else _candidates(gray, template, reference)
        for h0 in candidates:
            if time.monotonic() > deadline:
                return None
            if round_shifts is shifts[0]:
                tried.append(h0)
            for dx, dy in round_shifts:
                move = np.array([[1, 0, dx * pitch], [0, 1, dy * pitch], [0, 0, 1]], float)
                h = _refine(gray, move @ h0, centers, radius, pitch, size)
                if h is None:
                    continue
                warped = cv2.warpPerspective(gray, h, size, borderValue=255)
                if _verify(warped, questions, centers, radius, reference):
                    color = cv2.warpPerspective(image, h, size, borderValue=(255,) * 3)
                    return warped, color
    return None
