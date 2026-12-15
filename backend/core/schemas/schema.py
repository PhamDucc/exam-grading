"""Hợp đồng chung cho Case 1, 2, 3 (schema_version 1.0). Sửa file này cần cả nhóm đồng ý.

question_id: P<phần>.<câu 2 chữ số>, Đúng/Sai thêm .a-.d
             Đề chỉ ghi "Câu 5" (không chia phần) -> P1.05
answer:      abcd = A/B/C/D | true_false = D/S (D = Đúng) | short = "-1,5"
status:      auto = máy tự chốt | review = cần người duyệt | blank = bỏ trống
"""

import re
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

ANSWER_PATTERN = {
    "abcd": r"[ABCD]",
    "true_false": r"[DS]",
    "short": r"-?\d+(,\d+)?",
}


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    type: Literal["abcd", "true_false", "short"]
    answer: str | None
    confidence: float = Field(ge=0, le=1)
    status: Literal["auto", "review", "blank"]
    source: Literal["opencv", "cnn", "ocr", "rule"]
    page: int = Field(ge=1)
    crop_path: str | None

    @model_validator(mode="after")
    def check(self):
        suffix = r"\.[a-d]" if self.type == "true_false" else ""
        if not re.fullmatch(r"P\d\.\d{2}" + suffix, self.question_id):
            raise ValueError(f"question_id sai: {self.question_id}")
        if self.answer is not None and not re.fullmatch(ANSWER_PATTERN[self.type], self.answer):
            raise ValueError(f"answer sai định dạng {self.type}: {self.answer}")
        if self.status == "auto" and self.answer is None:
            raise ValueError("status=auto thì phải có answer")
        if self.status == "blank" and self.answer is not None:
            raise ValueError("status=blank thì answer phải là null")
        return self


class SheetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"]
    sheet_id: str
    case: Literal[1, 2, 3]
    student_id: str | None
    exam_code: str | None
    error: str | None
    answers: list[Answer]

    @model_validator(mode="after")
    def check(self):
        ids = [a.question_id for a in self.answers]
        if len(ids) != len(set(ids)):
            raise ValueError("question_id bị trùng")
        if self.error is not None and self.answers:
            raise ValueError("có error thì answers phải rỗng")
        return self


class Processor(Protocol):
    """Mỗi case viết đúng một hàm theo mẫu này. Ảnh crop ghi vào out_dir."""

    def __call__(self, images: list[str], template: dict | None, out_dir: str) -> SheetResult: ...
