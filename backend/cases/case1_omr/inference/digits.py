"""Đọc ô số tô tròn (số báo danh, mã đề): mỗi cột một chữ số 0-9.

Template khai báo "fields": {tên: {"x": [các cột], "ys": [10 hàng 0-9], "radius": r}}.
Schema chung không có trạng thái "review" cho hai trường này, nên chỉ cần một cột không chắc
(trống, tô mờ, tô đôi) là trả None để người dùng tự nhập trên web.
"""

import numpy as np

from ..preprocess.align import _match_rings
from .features import decide, fill_features, paper_map, remove_printed


def read_field(gray: np.ndarray, field: dict, fill_ratio: float) -> str | None:
    radius = field["radius"]
    centers = np.float32([(x, y) for x in field["x"] for y in field["ys"]])
    # ô số nằm xa vùng câu trả lời dùng để nắn nên có thể lệch vài điểm ảnh: đo lại rồi dịch
    measured, _ = _match_rings(gray, centers, radius, max(int(radius * 0.6), 2))
    centers = centers + np.median(measured - centers, axis=0)
    paper = paper_map(gray, radius)
    columns = centers.reshape(len(field["x"]), len(field["ys"]), 2)
    cells = np.array([fill_features(gray, c, radius * fill_ratio, paper) for c in columns])
    for feature in (0, 1):  # trừ chữ số in sẵn trong ô
        cells[:, :, feature] = remove_printed(cells[:, :, feature])

    digits = ""
    for column in cells:
        digit, _, status = decide(*(list(column[:, k]) for k in range(3)), "0123456789")
        if status != "auto":
            return None
        digits += digit
    return digits
