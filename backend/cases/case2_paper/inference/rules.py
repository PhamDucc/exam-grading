"""Rule engine chọn đáp án cuối cho câu abcd khi có khoanh, gạch sửa, viết lại.

Thuần Python, không cần model. Trả về (answer, status, source) đúng schema.
Nguyên tắc: không chắc thì status="review" và answer=None, máy không đoán.
Câu review không bị tính là tự chốt sai.
"""

LABELS = "ABCD"
AUTO_THRESHOLD = 0.8  # tạm thời, chọn lại bằng make eval N=2


def decide(options: list[dict], rewritten: list[dict]) -> tuple[str | None, str, str]:
    """options: 4 ô theo thứ tự A, B, C, D. Mỗi ô có "state": "Trong" | "Khoanh" | "Bi_gach".
    rewritten: chữ cái học sinh viết lại cạnh phương án vừa gạch và đã khoanh vào,
    ví dụ [{"char": "C"}]. Chữ nào chưa được khoanh hoặc bị gạch thì không đưa vào.
    Trả (answer, status, source).
    """
    if len(options) != 4:
        return None, "review", "rule"  # đếm sai số ô thì thứ tự A-D không đáng tin

    khoanh = [
        LABELS[i]
        for i, o in enumerate(options)
        if o.get("state") == "Khoanh" and not o.get("struck", False)
    ]
    viet_lai = [
        r["char"]
        for r in rewritten
        if r.get("char") in LABELS
        and r.get("state", "Khoanh") == "Khoanh"
        and not r.get("struck", False)
        and r.get("outside_margin", True)
    ]

    if len(viet_lai) > 1:
        return None, "review", "rule"  # nhiều lựa chọn, máy không đoán
    if viet_lai:
        return viet_lai[0], "auto", "rule"
    if len(khoanh) > 1:
        return None, "review", "rule"
    if khoanh:
        return khoanh[0], "auto", "cnn"
    if any(o["state"] == "Bi_gach" for o in options):
        return None, "review", "rule"  # gạch hết, không rõ ý
    return None, "blank", "cnn"


def settle(status: str, confidence: float, threshold: float = AUTO_THRESHOLD) -> str:
    """Máy chỉ tự chốt (auto, blank) khi đủ tin cậy, còn lại chuyển người duyệt."""
    if status in ("auto", "blank") and confidence < threshold:
        return "review"
    return status
