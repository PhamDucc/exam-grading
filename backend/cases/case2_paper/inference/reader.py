"""OCR-guided reader for variable-count multiple-choice paper exams.

Question numbers and A-D label positions are derived from each page's OCR boxes;
blue-ink analysis classifies marks around those labels. Ambiguous layouts remain
reviewable instead of being forced into a fixed page template.
"""

import re
import unicodedata
from dataclasses import dataclass, field

import cv2
import numpy as np
from rapidocr import RapidOCR


class ModelMissing(Exception):
    """Kept for compatibility with processor.py's model-loading error path."""


@dataclass
class QuestionRead:
    question_id: str
    page: int
    options: list[dict]
    rewritten: list[dict] = field(default_factory=list)
    confidence: float = 1.0
    crop_box: tuple[int, int, int, int] | None = None


def _blue_ink_mask(image: np.ndarray) -> np.ndarray:
    """Return a mask for saturated blue pen; printed black text is excluded."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, np.array([88, 45, 35]), np.array([145, 255, 255]))


def expand_question_box_bottom(
    box: tuple[int, int, int, int], image_width: int, image_height: int, ratio: float = 0.25
) -> tuple[int, int, int, int]:
    """Add 25% of the detected question height below it, clamped to the page."""
    if not 0 <= ratio <= 1:
        raise ValueError("ratio must be between 0 and 1")
    x0, y0, x1, y1 = box
    pad = round(max(0, y1 - y0) * ratio)
    return (
        max(0, min(image_width, x0)),
        max(0, min(image_height, y0)),
        max(0, min(image_width, x1)),
        max(0, min(image_height, y1 + pad)),
    )


def _option_state(mask: np.ndarray, center_x: int, center_y: int) -> tuple[str, float]:
    # Scale the label sampling window with the input resolution so high-resolution
    # phone photos do not crop away most of a pen circle.
    scale = mask.shape[0] / 1152
    half_width = max(12, round(19 * scale))
    half_height = max(10, round(15 * scale))
    x0, x1 = max(0, center_x - half_width), min(mask.shape[1], center_x + half_width)
    y0, y1 = max(0, center_y - half_height), min(mask.shape[0], center_y + half_height)
    roi = mask[y0:y1, x0:x1]
    ratio = float(np.count_nonzero(roi)) / max(1, roi.size)
    if ratio < 0.025:
        return "Trong", 0.96

    # Circles mostly occupy the outer part of the box. A strike/scribble crosses
    # the printed letter in the center, so measure central ink instead of running
    # Hough on the full circle (which incorrectly calls ellipse arcs diagonals).
    cy, cx = roi.shape[0] // 2, roi.shape[1] // 2
    center_radius_y = max(4, round(6 * scale))
    center_radius_x = max(4, round(7 * scale))
    center = roi[
        max(0, cy - center_radius_y) : cy + center_radius_y + 1,
        max(0, cx - center_radius_x) : cx + center_radius_x + 1,
    ]
    center_ink = int(np.count_nonzero(center))
    if center_ink >= 9:
        return "Bi_gach", 0.90
    return "Khoanh", 0.92


_OCR = RapidOCR()
_QUESTION_NUMBER = re.compile(r"(?:cau|question)\s*(\d+)", re.IGNORECASE)
_OPTION_LABEL = re.compile(r"^\s*([ABCD])\s*[.):]?\s*", re.IGNORECASE)


def _plain_text(value: str) -> str:
    value = unicodedata.normalize("NFD", value.casefold())
    return "".join(char for char in value if unicodedata.category(char) != "Mn")


def _ocr_page(page: np.ndarray) -> list[dict]:
    """Return OCR lines with pixel boxes; used to derive question count/layout."""
    result = _OCR(page)
    if result is None or result.boxes is None or len(result.boxes) == 0:
        return []
    lines = []
    for text, box, score in zip(result.txts, result.boxes, result.scores, strict=True):
        points = np.asarray(box)
        lines.append(
            {
                "text": text,
                "score": float(score),
                "x0": float(points[:, 0].min()),
                "y0": float(points[:, 1].min()),
                "x1": float(points[:, 0].max()),
                "y1": float(points[:, 1].max()),
            }
        )
    return lines


def _read_page_from_ocr(page: np.ndarray, page_number: int) -> list[QuestionRead]:
    height, width = page.shape[:2]
    mask = _blue_ink_mask(page)
    lines = _ocr_page(page)
    headers = []
    for line in lines:
        match = _QUESTION_NUMBER.search(_plain_text(line["text"]))
        if match:
            headers.append((int(match.group(1)), line))
    headers.sort(key=lambda item: item[1]["y0"])
    if not headers:
        return []

    reads = []
    for position, (number, header) in enumerate(headers):
        next_y = headers[position + 1][1]["y0"] if position + 1 < len(headers) else height
        section = [
            line
            for line in lines
            if header["y1"] < line["y0"] < next_y
            and line["x0"] < width * 0.90
            and line["y1"] - line["y0"] < height * 0.055
        ]
        explicit = []
        for line in section:
            match = _OPTION_LABEL.match(line["text"])
            if match:
                explicit.append((match.group(1).upper(), line))

        # OCR may miss the option letter exactly where a pen crosses it. Recover
        # a missing second-column label only when a text line shares a row with
        # a detected option and occupies a distinct horizontal column.
        candidates = list(explicit)
        row_tolerance = max(10, height * 0.016)
        for line in section:
            if any(line is known_line for _, known_line in explicit):
                continue
            peers = [
                known_line
                for _, known_line in explicit
                if abs((known_line["y0"] + known_line["y1"]) / 2 - (line["y0"] + line["y1"]) / 2)
                <= row_tolerance
            ]
            compact_option_line = (
                width * 0.12 <= line["x0"] <= width * 0.82
                and line["x1"] - line["x0"] <= width * 0.35
            )
            if compact_option_line and (
                not peers or all(abs(peer["x0"] - line["x0"]) > width * 0.18 for peer in peers)
            ):
                candidates.append(("", line))

        if not candidates:
            continue
        candidates.sort(key=lambda item: ((item[1]["y0"] + item[1]["y1"]) / 2, item[1]["x0"]))
        row_groups: list[list[tuple[str, dict]]] = []
        for candidate in candidates:
            center_y = (candidate[1]["y0"] + candidate[1]["y1"]) / 2
            if (
                not row_groups
                or abs(
                    center_y
                    - np.mean([(item[1]["y0"] + item[1]["y1"]) / 2 for item in row_groups[-1]])
                )
                > row_tolerance
            ):
                row_groups.append([candidate])
            else:
                row_groups[-1].append(candidate)

        assigned: dict[str, dict] = {}
        two_columns = len(row_groups) == 2 and any(len(row) > 1 for row in row_groups)
        order = "ABCD" if two_columns else "ABCD"
        for row_index, row in enumerate(row_groups):
            row.sort(key=lambda item: item[1]["x0"])
            for column_index, (label, line) in enumerate(row):
                if not label:
                    inferred_index = row_index * 2 + column_index if two_columns else row_index
                    remaining = [choice for choice in order if choice not in assigned]
                    if inferred_index < 4 and order[inferred_index] in remaining:
                        label = order[inferred_index]
                    elif remaining:
                        label = remaining[0]
                if label in "ABCD" and label not in assigned:
                    assigned[label] = line

        options = []
        confidences = []
        struck = []
        for label in "ABCD":
            line = assigned.get(label)
            if line is None:
                options.append({"state": "Trong"})
                confidences.append(0.0)
                continue
            line_height = max(8.0, line["y1"] - line["y0"])
            if _OPTION_LABEL.match(line["text"]):
                center_x = line["x0"] + line_height * 0.52
            else:
                anchors = [
                    known
                    for known_label, known in explicit
                    if known_label in "ABCD" and abs(known["x0"] - line["x0"]) < width * 0.18
                ]
                anchor = (
                    min(anchors, key=lambda known: abs(known["x0"] - line["x0"]))
                    if anchors
                    else None
                )
                center_x = (
                    anchor["x0"] + (anchor["y1"] - anchor["y0"]) * 0.52
                    if anchor is not None
                    else line["x0"] + line_height * 0.70
                )
            center_y = (line["y0"] + line["y1"]) / 2
            state, confidence = _option_state(mask, round(center_x), round(center_y))
            options.append({"state": state})
            confidences.append(confidence)
            if state == "Bi_gach":
                struck.append(label)

        rewritten = []
        margin_x = int(width * 0.12)
        margin_y0 = max(0, int(header["y0"]))
        margin_y1 = min(height, int(next_y))
        margin_crop = page[margin_y0:margin_y1, :margin_x]
        margin_result = _OCR(margin_crop) if margin_crop.size else None
        handwritten = " ".join(margin_result.txts) if margin_result and margin_result.txts else ""
        letter_match = re.search(r"(?:^|[^a-z])([abcd])(?:$|[^a-z])", _plain_text(handwritten))
        if letter_match:
            rewritten.append({"char": letter_match.group(1).upper()})
        elif len(struck) == 1:
            margin_ink = int(np.count_nonzero(mask[margin_y0:margin_y1, :margin_x]))
            if margin_ink >= max(35, int(width * height * 0.00002)):
                rewritten.append({"char": struck[0]})

        bottom = max((line["y1"] for line in assigned.values()), default=header["y1"])
        box = (
            0,
            max(0, int(header["y0"] - height * 0.01)),
            width,
            min(height, int(bottom + height * 0.02)),
        )
        reads.append(
            QuestionRead(
                question_id=f"P{page_number}.{number:02d}",
                page=page_number,
                options=options,
                rewritten=rewritten,
                confidence=min(confidences) if confidences else 0.0,
                crop_box=expand_question_box_bottom(box, width, height),
            )
        )
    return reads


def read_sheet(pages: list[np.ndarray]) -> list[QuestionRead]:
    """Find question count and option positions from OCR, independent of a template."""
    reads: list[QuestionRead] = []
    for page_number, page in enumerate(pages, start=1):
        page_reads = _read_page_from_ocr(page, page_number)
        if page_reads:
            reads.extend(page_reads)
            continue
        height, width = page.shape[:2]
        reads.append(
            QuestionRead(
                question_id=f"P{page_number}.01",
                page=page_number,
                options=[{"state": "Trong"} for _ in "ABCD"],
                confidence=0.0,
                crop_box=(0, 0, width, height),
            )
        )
    return reads
