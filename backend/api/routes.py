import csv
import io
import re
import uuid
from pathlib import Path
from typing import Annotated

import cv2
import numpy as np
from core.schemas.schema import ANSWER_PATTERN
from core.scoring import ExamKey, FinalAnswer, score_sheet, validate_key
from fastapi import APIRouter, Body, Form, HTTPException, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse

from api.db import Database
from api.jobs import resolve_crop
from api.models import (
    AnswerOut,
    AnswerPatch,
    ResultRow,
    ReviewItem,
    SheetDetail,
    SheetPatch,
    SheetSummary,
)

router = APIRouter(prefix="/api")

EXAM_CODE = r"^[A-Za-z0-9_-]{1,20}$"
ExamCode = Annotated[str, PathParam(pattern=EXAM_CODE)]


def get_db(request: Request) -> Database:
    return request.app.state.db


def require_sheet(request: Request, sheet_id: str) -> SheetDetail:
    sheet = get_db(request).get_sheet(sheet_id)
    if sheet is None:
        raise HTTPException(404, "Không có phiếu này")
    return sheet


def is_image(data: bytes) -> bool:
    if not data:
        return False
    try:
        return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) is not None
    except cv2.error:
        return False


# --- phiếu ---


@router.post("/sheets", status_code=202)
def upload_sheet(
    request: Request,
    files: Annotated[list[UploadFile], Form(description="Các trang của MỘT phiếu, đúng thứ tự")],
    case: Annotated[int, Form(ge=1, le=3)],
) -> SheetSummary:
    settings = request.app.state.settings
    pages: list[tuple[str, bytes]] = []
    for number, file in enumerate(files, 1):
        data = file.file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, f"{file.filename}: ảnh quá lớn")
        if not is_image(data):
            raise HTTPException(400, f"{file.filename}: không đọc được ảnh")
        suffix = Path(file.filename or "").suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
            suffix = ".img"
        pages.append((f"page_{number}{suffix}", data))

    sheet_id = uuid.uuid4().hex[:12]
    folder = settings.upload_dir(sheet_id)
    folder.mkdir(parents=True)
    for name, data in pages:
        (folder / name).write_bytes(data)
    filename = ", ".join(f.filename or "?" for f in files)
    get_db(request).add_sheet(sheet_id, case, filename, [name for name, _ in pages])
    request.app.state.jobs.submit(sheet_id, case)
    return require_sheet(request, sheet_id)


@router.get("/sheets")
def list_sheets(request: Request) -> list[SheetSummary]:
    return get_db(request).list_sheets()


@router.get("/sheets/{sheet_id}")
def get_sheet(request: Request, sheet_id: str) -> SheetDetail:
    return require_sheet(request, sheet_id)


@router.patch("/sheets/{sheet_id}")
def patch_sheet(request: Request, sheet_id: str, patch: SheetPatch) -> SheetDetail:
    """Người sửa số báo danh hoặc mã đề khi máy đọc sai hay không đọc được."""
    require_sheet(request, sheet_id)
    fields = {}
    for name, value in patch.model_dump(exclude_unset=True).items():
        value = (value or "").strip() or None
        if name == "exam_code" and value is not None and not re.fullmatch(EXAM_CODE, value):
            raise HTTPException(422, "Mã đề chỉ gồm chữ không dấu, số, - và _, tối đa 20 ký tự")
        fields[name] = value
    get_db(request).update_sheet(sheet_id, fields)
    return require_sheet(request, sheet_id)


# --- duyệt ---


@router.get("/reviews")
def list_reviews(request: Request) -> list[ReviewItem]:
    return get_db(request).list_reviews()


def find_answer(sheet: SheetDetail, question_id: str) -> AnswerOut:
    for answer in sheet.answers:
        if answer.question_id == question_id:
            return answer
    raise HTTPException(404, "Phiếu không có câu này")


@router.patch("/sheets/{sheet_id}/answers/{question_id}")
def patch_answer(
    request: Request, sheet_id: str, question_id: str, patch: AnswerPatch
) -> AnswerOut:
    answer = find_answer(require_sheet(request, sheet_id), question_id)
    if patch.answer is not None and not re.fullmatch(ANSWER_PATTERN[answer.type], patch.answer):
        raise HTTPException(422, f"Đáp án sai định dạng {answer.type}: {patch.answer}")
    get_db(request).save_human_answer(sheet_id, question_id, patch.answer)
    return find_answer(require_sheet(request, sheet_id), question_id)


@router.get(
    "/sheets/{sheet_id}/crops/{question_id}",
    response_class=FileResponse,
    responses={200: {"content": {"image/*": {}}}},
)
def get_crop(request: Request, sheet_id: str, question_id: str) -> FileResponse:
    crop_path = get_db(request).crop_path(sheet_id, question_id)
    if crop_path is None:
        raise HTTPException(404, "Câu này không có ảnh crop")
    path = resolve_crop(request.app.state.settings.crop_dir(sheet_id), crop_path)
    if not path.is_file():
        raise HTTPException(404, "Không tìm thấy ảnh crop")
    return FileResponse(path)


# --- đáp án ---


@router.put("/answer-keys/{exam_code}")
def put_answer_key(
    request: Request, exam_code: ExamCode, key: Annotated[ExamKey, Body(min_length=1)]
) -> dict[str, ExamKey]:
    """Thay toàn bộ đáp án của mã đề này."""
    try:
        validate_key(key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    get_db(request).put_key(exam_code, key)
    return {exam_code: key}


@router.get("/answer-keys/{exam_code}")
def get_answer_key(request: Request, exam_code: ExamCode) -> dict[str, ExamKey]:
    key = get_db(request).get_key(exam_code)
    if key is None:
        raise HTTPException(404, "Chưa có đáp án cho mã đề này")
    return {exam_code: key}


# --- điểm ---


def compute_results(db: Database) -> list[ResultRow]:
    """Điểm luôn tính lại từ DB, nên sửa đáp án hay duyệt thêm là điểm đổi theo."""
    rows = []
    for summary in db.list_sheets():
        if summary.status not in ("done", "error"):
            continue
        row = ResultRow(
            sheet_id=summary.id,
            case=summary.case,
            filename=summary.filename,
            student_id=summary.student_id,
            exam_code=summary.exam_code,
            status="error",
            score=None,
            max_score=None,
            correct=None,
            total=None,
            pending_review=summary.pending_review,
        )
        rows.append(row)
        if summary.status == "error":
            continue
        if summary.exam_code is None:
            row.status = "no_exam_code"
            continue
        key = db.get_key(summary.exam_code)
        if key is None:
            row.status = "no_key"
            continue
        sheet = db.get_sheet(summary.id)
        score = score_sheet(
            {a.question_id: FinalAnswer(a.final_answer, a.needs_review) for a in sheet.answers}, key
        )
        row.status = "provisional" if score.provisional else "final"
        row.score, row.max_score = score.score, score.max_score
        row.correct, row.total = score.correct, score.total
    return rows


@router.get("/results")
def get_results(request: Request) -> list[ResultRow]:
    return compute_results(get_db(request))


def csv_cell(value: object) -> object:
    """Chặn Excel hiểu tên file hay số báo danh là công thức."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.get("/results.csv", response_class=Response, responses={200: {"content": {"text/csv": {}}}})
def get_results_csv(request: Request) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(ResultRow.model_fields)
    for row in compute_results(get_db(request)):
        writer.writerow([csv_cell(v) for v in row.model_dump().values()])
    return Response(
        buffer.getvalue().encode("utf-8-sig"),  # BOM để Excel đọc đúng tiếng Việt
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="results.csv"'},
    )
