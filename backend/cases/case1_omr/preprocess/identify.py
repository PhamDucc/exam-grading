"""Tự nhận phiếu thuộc mẫu nào trong templates/.

Đếm ô tròn trên ảnh để thử mẫu có số ô gần nhất trước. Một mẫu chỉ được nhận khi nắn khớp
(align.py) VÀ trên phiếu không còn ô tròn nào mẫu đó không giải thích được, để phiếu 100 câu
không bị chấm nhầm bằng mẫu 40 câu.
"""

import json
import time

import cv2
import numpy as np

from .align import find_squares, reference_inliers, warp_to_template
from .layout import TEMPLATE_DIR, Question, expand_questions, field_centers

MIN_CIRCULARITY = 0.8
MAX_EXTRA = 0.04  # tỉ lệ ô tròn lạ tối đa so với số ô của mẫu
MIN_EXTRA = 6
UNKNOWN_CIRCULARITY = 0.88
TIME_BUDGET = 25  # giây; backend cắt ở 120 giây nên phải tự dừng trước
MIN_SIMILAR = 60  # số điểm đặc trưng khớp ảnh mẫu để coi là "giống hẳn"


def find_circles(
    gray: np.ndarray, offset: int = 15, circularity: float = MIN_CIRCULARITY
) -> np.ndarray:
    """Các hình tròn (rỗng hoặc tô kín): mảng (x, y, bán kính), đã bỏ trùng viền trong/ngoài."""
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, offset
    )
    found: list[tuple[float, float, float]] = []
    taken = np.zeros(gray.shape, np.uint8)
    contours = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if not 40 <= area <= 12000:
            continue
        if 4 * np.pi * area / cv2.arcLength(contour, True) ** 2 < circularity:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if not 0.75 <= w / h <= 1.33:
            continue
        cx, cy, r = x + w / 2, y + h / 2, (w + h) / 4
        if taken[int(cy), int(cx)]:
            continue
        cv2.circle(taken, (int(cx), int(cy)), int(r), 1, -1)
        found.append((cx, cy, r))
    return np.array(found, float).reshape(-1, 3)


def _count_bubbles(image: np.ndarray) -> int:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if gray.shape[1] < 1500:  # ảnh nhỏ thì vòng tròn mảnh quá, phóng lên mới đếm đủ
        scale = 1500 / gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    circles = find_circles(gray)
    if not len(circles):
        return 0
    radius = np.median(circles[:, 2])
    return int((np.abs(circles[:, 2] / radius - 1) < 0.25).sum())


def _has_unknown_bubbles(
    gray: np.ndarray, template: dict, questions: list[Question], extra: list[tuple[float, float]]
) -> bool:
    radius = template["bubble_radius"]
    centers = np.array([c for q in questions for c in q.centers] + extra)
    extra = 0
    # ô vuông đen nhỏ in trên phiếu (nhất là khi ảnh mờ) có độ tròn 0.8-0.86, ô tròn thật cao hơn
    for x, y, r in find_circles(gray, circularity=UNKNOWN_CIRCULARITY):
        if not 0.8 <= r / radius <= 1.3:
            continue
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in template.get("ignore", [])):
            continue
        extra += np.linalg.norm(centers - (x, y), axis=1).min() > radius
    return extra > max(MIN_EXTRA, MAX_EXTRA * len(centers))


def all_templates() -> list[dict]:
    """Mọi mẫu trong templates/, bỏ các file trùng nội dung."""
    unique = {}
    for path in sorted(TEMPLATE_DIR.glob("*.json")):
        template = json.loads(path.read_text(encoding="utf-8"))
        unique[json.dumps(template, sort_keys=True)] = template
    return list(unique.values())


def warp_pages(
    images: list[np.ndarray],
    template: dict,
    questions: list[Question],
    thorough: bool,
    deadline: float,
) -> dict[int, tuple[np.ndarray, np.ndarray]] | None:
    warped = {}
    for page in sorted({q.page for q in questions}):
        on_page = [q for q in questions if q.page == page]
        extra = field_centers(template, page)
        result = warp_to_template(images[page - 1], template, on_page, thorough, deadline, extra)
        if result is None or _has_unknown_bubbles(result[0], template, on_page, extra):
            return None
        warped[page] = result
    return warped


def identify(
    images: list[np.ndarray], templates: list[dict]
) -> tuple[dict, list[Question], dict] | None:
    """(mẫu, danh sách câu, ảnh đã nắn) của mẫu đầu tiên khớp, hoặc None."""
    counts = [_count_bubbles(image) for image in images]
    # ảnh có ô vuông đen thì thử mẫu có ô vuông trước, và ngược lại
    gray0 = cv2.cvtColor(images[0], cv2.COLOR_BGR2GRAY)
    squares = len(find_squares(gray0)) >= 2
    ranked = []
    for index, template in enumerate(templates):
        questions = expand_questions(template)
        pages = max(q.page for q in questions)
        if pages > len(images):
            continue
        expected = sum(len(q.centers) for q in questions)
        expected += sum(len(field_centers(template, page)) for page in range(1, pages + 1))
        seen = sum(counts[:pages])
        # phiếu nhiều ô hơn hẳn mẫu thì khỏi thử (chừa chỗ cho ô số báo danh, ô ví dụ).
        # Không chặn chiều ngược lại vì ảnh nhỏ, mờ thường đếm thiếu.
        if len(templates) > 1 and seen > 1.6 * expected + 110:
            continue
        other_kind = bool(template.get("markers")) != squares
        # ảnh giống hẳn ảnh mẫu của template nào thì thử template đó trước
        similar = reference_inliers(gray0, template) >= MIN_SIMILAR if len(images) == 1 else 0
        ranked.append(((not similar, other_kind, abs(seen - expected)), index, template, questions))
    deadline = time.monotonic() + TIME_BUDGET
    ranked.sort(key=lambda item: item[:2])
    # lượt nhanh qua mọi mẫu trước, không được mới thử kỹ vài mẫu sát nhất
    for thorough, tries in ((False, ranked), (True, ranked[:3])):
        for *_, template, questions in tries:
            warped = warp_pages(images, template, questions, thorough, deadline)
            if warped is not None:
                return template, questions, warped
    return None
