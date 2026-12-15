"""SQLite. Kết quả máy (machine_*) và đáp án người sửa (human_*) nằm ở hai bảng riêng."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from core.schemas.schema import SheetResult
from core.scoring import ExamKey, KeyItem

from api.models import AnswerOut, ReviewItem, SheetDetail, SheetSummary

SCHEMA = """
CREATE TABLE IF NOT EXISTS sheets (
    id TEXT PRIMARY KEY,
    case_number INTEGER NOT NULL,
    filename TEXT NOT NULL,
    pages TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    machine_student_id TEXT,
    machine_exam_code TEXT,
    human_student_id TEXT,
    human_exam_code TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS machine_answers (
    sheet_id TEXT NOT NULL REFERENCES sheets(id),
    question_id TEXT NOT NULL,
    type TEXT NOT NULL,
    answer TEXT,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    source TEXT NOT NULL,
    page INTEGER NOT NULL,
    crop_path TEXT,
    PRIMARY KEY (sheet_id, question_id)
);
CREATE TABLE IF NOT EXISTS human_answers (
    sheet_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    answer TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (sheet_id, question_id),
    FOREIGN KEY (sheet_id, question_id) REFERENCES machine_answers(sheet_id, question_id)
);
CREATE TABLE IF NOT EXISTS answer_keys (
    exam_code TEXT NOT NULL,
    question_id TEXT NOT NULL,
    answer TEXT NOT NULL,
    points REAL NOT NULL,
    PRIMARY KEY (exam_code, question_id)
);
"""

SHEET_QUERY = """
SELECT s.*,
       COALESCE(s.human_student_id, s.machine_student_id) AS student_id,
       COALESCE(s.human_exam_code, s.machine_exam_code) AS exam_code,
       (SELECT COUNT(*) FROM machine_answers m WHERE m.sheet_id = s.id) AS total_questions,
       (SELECT COUNT(*) FROM machine_answers m
        LEFT JOIN human_answers h USING (sheet_id, question_id)
        WHERE m.sheet_id = s.id AND m.status = 'review' AND h.sheet_id IS NULL) AS pending_review
FROM sheets s
"""

ANSWER_QUERY = """
SELECT m.*, h.sheet_id IS NOT NULL AS human_reviewed, h.answer AS human_answer
FROM machine_answers m LEFT JOIN human_answers h USING (sheet_id, question_id)
"""


def _summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "case": row["case_number"],
        "filename": row["filename"],
        "status": row["status"],
        "error": row["error"],
        "student_id": row["student_id"],
        "exam_code": row["exam_code"],
        "total_questions": row["total_questions"],
        "pending_review": row["pending_review"],
        "created_at": row["created_at"],
    }


def _answer(row: sqlite3.Row) -> dict:
    reviewed = bool(row["human_reviewed"])
    return {
        "question_id": row["question_id"],
        "type": row["type"],
        "page": row["page"],
        "confidence": row["confidence"],
        "source": row["source"],
        "machine_answer": row["answer"],
        "machine_status": row["status"],
        "human_reviewed": reviewed,
        "human_answer": row["human_answer"],
        "final_answer": row["human_answer"] if reviewed else row["answer"],
        "needs_review": row["status"] == "review" and not reviewed,
        "has_crop": row["crop_path"] is not None,
    }


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._connect() as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Mỗi thao tác một kết nối, một transaction."""
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    # --- phiếu ---

    def add_sheet(self, sheet_id: str, case: int, filename: str, pages: list[str]) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO sheets (id, case_number, filename, pages, status, created_at)"
                " VALUES (?, ?, ?, ?, 'queued', ?)",
                (sheet_id, case, filename, json.dumps(pages), datetime.now(UTC).isoformat()),
            )

    def list_sheets(self) -> list[SheetSummary]:
        with self._connect() as con:
            rows = con.execute(SHEET_QUERY + "ORDER BY s.created_at DESC, s.id").fetchall()
        return [SheetSummary(**_summary(r)) for r in rows]

    def get_sheet(self, sheet_id: str) -> SheetDetail | None:
        with self._connect() as con:
            row = con.execute(SHEET_QUERY + "WHERE s.id = ?", (sheet_id,)).fetchone()
            if row is None:
                return None
            answers = con.execute(
                ANSWER_QUERY + "WHERE m.sheet_id = ? ORDER BY m.question_id", (sheet_id,)
            ).fetchall()
        return SheetDetail(
            **_summary(row),
            machine_student_id=row["machine_student_id"],
            machine_exam_code=row["machine_exam_code"],
            answers=[AnswerOut(**_answer(a)) for a in answers],
        )

    def update_sheet(self, sheet_id: str, fields: dict[str, str | None]) -> None:
        with self._connect() as con:
            for name in ("student_id", "exam_code"):
                if name in fields:
                    con.execute(
                        f"UPDATE sheets SET human_{name} = ? WHERE id = ?", (fields[name], sheet_id)
                    )

    # --- chạy nền ---

    def unfinished(self) -> list[tuple[str, int]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, case_number FROM sheets WHERE status IN ('queued', 'processing')"
                " ORDER BY created_at"
            ).fetchall()
        return [(r["id"], r["case_number"]) for r in rows]

    def start_processing(self, sheet_id: str) -> list[str]:
        """Đánh dấu đang chạy, trả về tên file ảnh của các trang."""
        with self._connect() as con:
            con.execute("UPDATE sheets SET status = 'processing' WHERE id = ?", (sheet_id,))
            row = con.execute("SELECT pages FROM sheets WHERE id = ?", (sheet_id,)).fetchone()
        return json.loads(row["pages"])

    def save_result(self, result: SheetResult) -> None:
        with self._connect() as con:
            con.execute(
                "UPDATE sheets SET status = ?, error = ?, machine_student_id = ?,"
                " machine_exam_code = ? WHERE id = ?",
                (
                    "error" if result.error is not None else "done",
                    result.error,
                    result.student_id,
                    result.exam_code,
                    result.sheet_id,
                ),
            )
            con.executemany(
                "INSERT INTO machine_answers (sheet_id, question_id, type, answer, confidence,"
                " status, source, page, crop_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        result.sheet_id,
                        a.question_id,
                        a.type,
                        a.answer,
                        a.confidence,
                        a.status,
                        a.source,
                        a.page,
                        a.crop_path,
                    )
                    for a in result.answers
                ],
            )

    def save_error(self, sheet_id: str, message: str) -> None:
        with self._connect() as con:
            con.execute(
                "UPDATE sheets SET status = 'error', error = ? WHERE id = ?", (message, sheet_id)
            )

    # --- duyệt ---

    def list_reviews(self) -> list[ReviewItem]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT a.*, s.case_number, s.filename,"
                " COALESCE(s.human_student_id, s.machine_student_id) AS student_id"
                f" FROM ({ANSWER_QUERY}) a JOIN sheets s ON s.id = a.sheet_id"
                " WHERE a.status = 'review' AND NOT a.human_reviewed"
                " ORDER BY s.created_at, s.id, a.question_id"
            ).fetchall()
        return [
            ReviewItem(
                **_answer(r),
                sheet_id=r["sheet_id"],
                case=r["case_number"],
                filename=r["filename"],
                student_id=r["student_id"],
            )
            for r in rows
        ]

    def save_human_answer(self, sheet_id: str, question_id: str, answer: str | None) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO human_answers VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE"
                " SET answer = excluded.answer, updated_at = excluded.updated_at",
                (sheet_id, question_id, answer, datetime.now(UTC).isoformat()),
            )

    def crop_path(self, sheet_id: str, question_id: str) -> str | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT crop_path FROM machine_answers WHERE sheet_id = ? AND question_id = ?",
                (sheet_id, question_id),
            ).fetchone()
        return row["crop_path"] if row else None

    # --- đáp án ---

    def put_key(self, exam_code: str, key: ExamKey) -> None:
        with self._connect() as con:
            con.execute("DELETE FROM answer_keys WHERE exam_code = ?", (exam_code,))
            con.executemany(
                "INSERT INTO answer_keys VALUES (?, ?, ?, ?)",
                [(exam_code, qid, item.answer, item.points) for qid, item in key.items()],
            )

    def get_key(self, exam_code: str) -> ExamKey | None:
        with self._connect() as con:
            rows = con.execute(
                "SELECT question_id, answer, points FROM answer_keys WHERE exam_code = ?"
                " ORDER BY question_id",
                (exam_code,),
            ).fetchall()
        if not rows:
            return None
        return {r["question_id"]: KeyItem(answer=r["answer"], points=r["points"]) for r in rows}
