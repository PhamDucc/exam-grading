"""Tính điểm. Hàm thuần: không đọc DB, không biết phiếu thuộc case nào."""

import re
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from core.schemas.schema import ANSWER_PATTERN


class KeyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    points: float = Field(ge=0, allow_inf_nan=False)


ExamKey = dict[str, KeyItem]


@dataclass(frozen=True)
class FinalAnswer:
    """Đáp án sau khi gộp máy và người. needs_review=True nghĩa là chưa ai duyệt."""

    answer: str | None
    needs_review: bool


@dataclass(frozen=True)
class Score:
    score: float
    max_score: float
    correct: int
    total: int
    pending_review: int

    @property
    def provisional(self) -> bool:
        return self.pending_review > 0


def validate_key(key: ExamKey) -> None:
    """Báo ValueError nếu mã câu sai hoặc đáp án không hợp với loại câu."""
    for qid, item in key.items():
        if re.fullmatch(r"P\d\.\d{2}\.[a-d]", qid):
            patterns = [ANSWER_PATTERN["true_false"]]
        elif re.fullmatch(r"P\d\.\d{2}", qid):
            patterns = [ANSWER_PATTERN["abcd"], ANSWER_PATTERN["short"]]
        else:
            raise ValueError(f"question_id sai: {qid}")
        if not any(re.fullmatch(p, item.answer) for p in patterns):
            raise ValueError(f"đáp án sai định dạng ở {qid}: {item.answer}")


def answers_equal(a: str | None, b: str | None) -> bool:
    """So đáp án. Trả lời ngắn so theo giá trị số: "1,50" bằng "1,5"."""
    if a is None or b is None:
        return a is b
    number = ANSWER_PATTERN["short"]
    if re.fullmatch(number, a) and re.fullmatch(number, b):
        return Decimal(a.replace(",", ".")) == Decimal(b.replace(",", "."))
    return a == b


def score_sheet(answers: dict[str, FinalAnswer], key: ExamKey) -> Score:
    """Câu có trong đáp án mà phiếu không có thì tính sai. Câu ngoài đáp án không có điểm.

    Phiếu còn bất kỳ câu nào chưa duyệt thì điểm là tạm tính.
    """
    earned = total = Decimal(0)
    correct = 0
    pending = sum(a.needs_review for a in answers.values())
    for qid, item in key.items():
        points = Decimal(str(item.points))
        total += points
        final = answers.get(qid)
        if final is None:
            continue
        if answers_equal(final.answer, item.answer):
            correct += 1
            earned += points
    return Score(float(earned), float(total), correct, len(key), pending)
