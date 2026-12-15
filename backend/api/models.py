"""Kiểu dữ liệu của REST API. Frontend sinh kiểu TypeScript từ đây (make gen-api)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

QuestionType = Literal["abcd", "true_false", "short"]
MachineStatus = Literal["auto", "review", "blank"]
SheetStatus = Literal["queued", "processing", "done", "error"]


class SheetSummary(BaseModel):
    id: str
    case: int
    filename: str
    status: SheetStatus
    error: str | None
    student_id: str | None
    exam_code: str | None
    total_questions: int
    pending_review: int
    created_at: str


class AnswerOut(BaseModel):
    question_id: str
    type: QuestionType
    page: int
    confidence: float
    source: str
    machine_answer: str | None
    machine_status: MachineStatus
    human_reviewed: bool
    human_answer: str | None
    final_answer: str | None
    needs_review: bool
    has_crop: bool


class SheetDetail(SheetSummary):
    machine_student_id: str | None
    machine_exam_code: str | None
    answers: list[AnswerOut]


class ReviewItem(AnswerOut):
    sheet_id: str
    case: int
    filename: str
    student_id: str | None


class AnswerPatch(BaseModel):
    """answer = null nghĩa là người duyệt xác nhận câu bỏ trống."""

    model_config = ConfigDict(extra="forbid")

    answer: str | None


class SheetPatch(BaseModel):
    """Chỉ trường nào gửi lên mới đổi. Gửi null để quay về giá trị máy đọc."""

    model_config = ConfigDict(extra="forbid")

    student_id: str | None = None
    exam_code: str | None = None


class ResultRow(BaseModel):
    sheet_id: str
    case: int
    filename: str
    student_id: str | None
    exam_code: str | None
    status: Literal["final", "provisional", "no_exam_code", "no_key", "error"]
    score: float | None
    max_score: float | None
    correct: int | None
    total: int | None
    pending_review: int
