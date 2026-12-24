"""Chấm mức tô từng ô bằng đặc trưng OpenCV (chưa có CNN, chưa xử lý vết tẩy).

Đặc trưng: tỉ lệ điểm ảnh tối trong đĩa nhỏ ở giữa ô (tránh viền ô và chữ A-D in sát bên).
Ngưỡng là hằng số ở đầu file, chỉnh bằng `make eval N=1`.
"""

import re

import cv2
import numpy as np

T_BLANK = 0.12  # mọi ô dưới mức này thì coi là bỏ trống
T_FILL = 0.55  # ô cao nhất từ mức này mới được tự chốt
T_SECOND = 0.25  # ô thứ hai từ mức này là nghi tô đôi, đưa người duyệt
DARK = 0.35  # điểm ảnh tối hơn giấy bao nhiêu (tỉ lệ) thì tính là tô
MAX_PRINTED = 0.45  # chữ in trong ô chiếm tối đa chừng này
MAX_PRINTED_TRUE_FALSE = 0.2  # ô Đúng/Sai thường để trống: chặn thấp, cột tô nhiều không thành nền


def paper_map(gray: np.ndarray, radius: float = 20) -> np.ndarray:
    """Độ sáng giấy tại từng điểm, để bù bóng đổ / chênh sáng khi chụp.

    Giãn nở ảnh bằng cửa sổ lớn hơn một ô tròn thì nét mực biến mất, chỉ còn nền giấy.
    """
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(radius * 3) | 1,) * 2)
    background = cv2.GaussianBlur(cv2.dilate(gray, k), (0, 0), radius)
    return np.maximum(background.astype(np.float32), 1.0)


def fill_scores(
    gray: np.ndarray, centers: tuple[tuple[float, float], ...], radius: float, paper: np.ndarray
) -> list[float]:
    """Mức tô 0..1 của từng ô trong một câu."""
    scores = []
    r = int(round(radius))
    ys, xs = np.mgrid[-r : r + 1, -r : r + 1]
    mask = xs**2 + ys**2 <= radius**2
    for cx, cy in centers:
        x, y = int(round(cx)), int(round(cy))
        patch = gray[y - r : y + r + 1, x - r : x + r + 1]
        if patch.shape != mask.shape:
            scores.append(0.0)
            continue
        local = paper[y - r : y + r + 1, x - r : x + r + 1][mask]
        darkness = np.clip((local - patch[mask].astype(np.float32)) / local, 0, 1)
        scores.append(float((darkness > DARK).mean()))
    return scores


def remove_printed(table: np.ndarray, max_base: float = MAX_PRINTED) -> np.ndarray:
    """Trừ phần mực in sẵn trong ô (chữ A-D, chữ số 0-9 in giữa ô). table: (số hàng, số ô).

    Mức nền của mỗi cột chữ lấy từ các ô nhạt trong cột. Chặn trên theo trung vị cả phiếu và
    theo max_base để trường hợp thí sinh tô gần hết một cột không làm nền bị đẩy lên.
    """
    limit = min(float(np.percentile(table, 50)) + 0.1, max_base)
    base = np.minimum(np.percentile(table, 20, axis=0), limit)
    return np.clip((table - base) / (1 - base), 0, 1)


def decide(scores: list[float], letters: str = "ABCDE") -> tuple[str | None, float, str]:
    """(đáp án, độ tin cậy, status) từ mức tô các ô của một câu.

    letters: chữ ứng với từng ô, "ABCDE" cho câu ABCD, "DS" cho câu Đúng/Sai.
    """
    order = np.argsort(scores)[::-1]
    top, second = scores[order[0]], scores[order[1]]
    letter = letters[order[0]]
    if top < T_BLANK:
        return None, round(1 - top, 3), "blank"
    confidence = round(float(np.clip(top - second, 0, 1)), 3)
    if top >= T_FILL and second < T_SECOND:
        return letter, confidence, "auto"
    return letter, confidence, "review"


def read_digits(table: np.ndarray) -> str | None:
    """Số tô trên các cột chữ số. table: (số cột, 10) mức tô đã trừ phần in sẵn.

    Cột trống ở đầu hoặc cuối bị bỏ (phiếu ít chữ số hơn số cột). Trả None khi không chắc:
    không tô gì, có cột tô đôi hoặc tô mờ, hoặc có cột trống nằm giữa. Khi đó người dùng nhập
    tay trên web, thà vậy còn hơn đoán sai số báo danh.
    """
    digits = []
    for scores in table:
        order = np.argsort(scores)[::-1]
        top, second = scores[order[0]], scores[order[1]]
        if top < T_BLANK:
            digits.append("")
        elif top >= T_FILL and second < T_SECOND:
            digits.append(str(order[0]))
        else:
            return None
    while digits and digits[0] == "":
        digits.pop(0)
    while digits and digits[-1] == "":
        digits.pop()
    if not digits or "" in digits:
        return None
    return "".join(digits)


# ---------------------------------------------------------------------------
# Phiếu chụp thật ("reading": "photo"): chì nhạt, giấy cong, bút đỏ của người chấm.
# Không dùng ngưỡng tuyệt đối mà so độ đậm giữa các ô trong cùng hàng. Ngưỡng đo trên 2 ảnh
# chụp (ô trống chênh nhau tối đa 0.029, ô tô ít nhất 0.041), khoảng cách còn hẹp.
R_BLANK_GAP = 0.033
R_BLANK_TOP = 0.06
R_SURE_GAP = 0.06
R_MULTI_ABS = 0.12
R_MULTI_SPREAD = 0.04


def fill_darkness(
    gray: np.ndarray, centers: tuple[tuple[float, float], ...], radius: float, paper: np.ndarray
) -> list[float]:
    """Độ tối trung bình (0..1) của đĩa giữa mỗi ô, so với nền giấy quanh đó."""
    result = []
    r = int(round(radius))
    ys, xs = np.mgrid[-r : r + 1, -r : r + 1]
    mask = xs**2 + ys**2 <= radius**2
    for cx, cy in centers:
        x, y = int(round(cx)), int(round(cy))
        patch = gray[y - r : y + r + 1, x - r : x + r + 1]
        if patch.shape != mask.shape:
            result.append(0.0)
            continue
        local = paper[y - r : y + r + 1, x - r : x + r + 1][mask]
        darkness = np.clip((local - patch[mask].astype(np.float32)) / local, 0, 1)
        result.append(float(darkness.mean()))
    return result


def relative_darkness(questions: list, dark: list[list[float]]) -> list[list[float]]:
    """Trừ mức nền của từng chữ (A, B, C, D, Đúng, Sai, 0-9) để bỏ phần mực in sẵn."""

    def key(q, option: int) -> tuple:
        return (q.type, q.keys[option][1] if q.keys else option)

    cells: dict[tuple, list[float]] = {}
    for q, row in zip(questions, dark, strict=True):
        for option, value in enumerate(row):
            cells.setdefault(key(q, option), []).append(value)
    base = {k: float(np.percentile(v, 20 if len(v) > 15 else 30)) for k, v in cells.items()}
    return [
        [value - base[key(q, option)] for option, value in enumerate(row)]
        for q, row in zip(questions, dark, strict=True)
    ]


def decide_relative(dark: list[float], letters: str = "ABCDE") -> tuple[str | None, float, str]:
    """(đáp án, độ tin cậy, status): so ô đậm nhất với ô đậm nhì trong hàng."""
    order = np.argsort(dark)[::-1]
    best, second = int(order[0]), int(order[1])
    gap = float(np.clip(dark[best] - dark[second], 0, 1))
    if gap < R_BLANK_GAP:
        # cả hàng nhạt như nhau là trống (vùng giấy tối hơn một chút vẫn trống);
        # hai ô cùng đậm, hoặc đậm hẳn so với nền, là tô nhiều ô nên để người duyệt
        spread = dark[best] - float(np.median(dark))
        if dark[best] < R_MULTI_ABS and spread < R_MULTI_SPREAD:
            return None, round(1 - gap, 3), "blank"
        return letters[best], round(gap, 3), "review"
    # ô thứ nhì cũng đậm hẳn lên thì có thể tô hai đáp án
    sure = gap >= R_SURE_GAP and dark[second] < R_BLANK_TOP
    return letters[best], round(min(gap * 4, 1.0), 3), "auto" if sure else "review"


def read_short(
    keys: tuple[tuple[int, str], ...], dark: list[float]
) -> tuple[str | None, float, str]:
    """Câu điền số: mỗi cột nhiều nhất một ký tự, ghép từ trái sang phải."""
    text, confidence, sure, used = "", 1.0, True, []
    for column in sorted({column for column, _ in keys}):
        cells = [i for i, (c, _) in enumerate(keys) if c == column]
        char, score, status = decide_relative(
            [dark[i] for i in cells], "".join(keys[i][1] for i in cells)
        )
        if status == "blank":
            continue
        used.append(column)
        text += char or ""
        confidence = min(confidence, score)
        sure = sure and status == "auto"
    if not text:
        return None, 1.0, "blank"
    # chuỗi không thành số (vd. hai dấu phẩy) thì để người duyệt xem
    if not re.fullmatch(r"-?\d+(,\d+)?", text):
        return None, 0.0, "review"
    sure = sure and used == list(range(used[0], used[-1] + 1))  # không cách cột
    return text, confidence, "auto" if sure else "review"
