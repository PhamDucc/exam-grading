"""End-to-end qua API với service thật của từng case (cần make setup trước)."""

import csv
import io
import json
import os
import socket
import subprocess
import time

import cv2
import httpx
import numpy as np
import pytest
from api.main import create_app
from api.settings import Settings
from cases.case1_omr.preprocess.layout import (
    TEMPLATE_DIR,
    expand_fields,
    expand_questions,
)
from core.config import BACKEND_DIR, CASES, HOST, venv_python
from fastapi.testclient import TestClient

PNG = cv2.imencode(".png", np.full((300, 200, 3), 255, np.uint8))[1].tobytes()


def _case1_png() -> bytes:
    """Tạo phiếu Bộ GD 2025 đã tô SBD, mã đề, 72 câu và tô đôi P2.01.b."""
    template = json.loads((TEMPLATE_DIR / "bgd2025.json").read_text(encoding="utf-8"))
    ref = cv2.imdecode(np.fromfile(TEMPLATE_DIR / "bgd2025.png", np.uint8), cv2.IMREAD_COLOR)
    img = cv2.resize(ref, tuple(template["page_size"]), interpolation=cv2.INTER_CUBIC)

    def mark(center: tuple[float, float]) -> None:
        cv2.circle(img, (int(center[0]), int(center[1])), 12, (30, 30, 30), -1, cv2.LINE_AA)

    questions = expand_questions(template)
    for i, q in enumerate(questions):
        pick = (i * 5 + i // 7) % 4 if q.type == "abcd" else (i // 2 + i) % 2
        mark(q.centers[pick])
    # Tô cả Đúng lẫn Sai ở P2.01.b để chắc chắn Case 1 có 1 câu vào /api/reviews
    for center in questions[41].centers:
        mark(center)

    digits = {"student_id": "01234567", "exam_code": "0135"}
    for field in expand_fields(template):
        for column, digit in zip(field.columns, digits[field.name], strict=True):
            mark(column[int(digit)])

    return cv2.imencode(".png", img)[1].tobytes()


def _case2_png() -> bytes:
    """Tạo đề thi giả lập cho Case 2: Câu 1 khoanh B (auto), Câu 2 thiếu C/D (review)."""
    img = np.full((1152, 900, 3), 255, np.uint8)
    font, scale, thick = cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2
    lines = [
        ("Cau 1", 140),
        ("A. 10", 210),
        ("B. 20", 270),
        ("C. 30", 330),
        ("D. 40", 390),
        ("Cau 2", 500),
        ("A. 10", 570),
        ("B. 20", 630),
    ]
    for text, y in lines:
        cv2.putText(img, text, (150, y), font, scale, (0, 0, 0), thick, cv2.LINE_AA)

    (tw, th), _ = cv2.getTextSize("B", font, scale, thick)
    center = (150 + tw // 2 + 2, 270 - th // 2)
    cv2.ellipse(img, center, (16, 13), 0, 0, 360, (220, 30, 10), 2, cv2.LINE_AA)
    return cv2.imencode(".png", img)[1].tobytes()


CASE1_PNG = _case1_png()
CASE2_PNG = _case2_png()


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":  # python trong venv trên Windows là launcher, phải dừng cả tiến trình con
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()
    process.wait(timeout=10)


@pytest.fixture
def workers():
    running, urls = {}, {}
    try:
        for n, case in CASES.items():
            port = free_port()
            urls[n] = f"http://{HOST}:{port}"
            command = [venv_python(case.dir), "-m", "core.worker"]
            command += ["--case-dir", case.dir, "--port", str(port)]
            running[n] = subprocess.Popen(command, cwd=BACKEND_DIR)
        for n, url in urls.items():
            wait_until(lambda n=n, url=url: healthy(running[n], url), f"service Case {n}")
        yield running, urls
    finally:
        for process in running.values():
            stop(process)


def healthy(process: subprocess.Popen, url: str) -> bool:
    assert process.poll() is None, "service dừng khi khởi động"
    try:
        return httpx.get(f"{url}/health", trust_env=False).status_code == 200
    except httpx.TransportError:
        return False


def wait_until(check, what: str, seconds: float = 60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := check():
            return value
        time.sleep(0.1)
    raise AssertionError(f"chờ quá lâu: {what}")


def upload(client: TestClient, case: int) -> dict:
    image = {1: CASE1_PNG, 2: CASE2_PNG}.get(case, PNG)
    files = [("files", ("phiếu.png", image))]
    sheet = client.post("/api/sheets", data={"case": case}, files=files).json()

    def finished():
        detail = client.get(f"/api/sheets/{sheet['id']}").json()
        return detail if detail["status"] in ("done", "error") else None

    return wait_until(finished, f"phiếu Case {case}")


def test_full_flow_and_one_case_down(workers, tmp_path):
    running, urls = workers
    with TestClient(create_app(Settings(storage=tmp_path, case_urls=urls))) as client:
        sheets = {n: upload(client, n) for n in CASES}
        for n, sheet in sheets.items():
            assert (sheet["status"], sheet["case"]) == ("done", n), sheet["error"]
            key = {
                a["question_id"]: {"answer": a["final_answer"], "points": 1}
                for a in sheet["answers"]
                if a["final_answer"]
            }
            assert client.put(f"/api/answer-keys/{sheet['exam_code']}", json=key).is_success

        assert {r["status"] for r in client.get("/api/results").json()} == {"provisional"}

        reviews = client.get("/api/reviews").json()
        assert {r["case"] for r in reviews} == set(CASES)
        for r in reviews:
            base = f"/api/sheets/{r['sheet_id']}"
            crop = client.get(f"{base}/crops/{r['question_id']}")
            assert crop.headers["content-type"] == "image/png"
            body = {"answer": r["machine_answer"]}
            assert client.patch(f"{base}/answers/{r['question_id']}", json=body).is_success
        assert client.get("/api/reviews").json() == []

        text = client.get("/api/results.csv").content.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        assert len(rows) == 3
        assert all(r["status"] == "final" and r["score"] == r["max_score"] for r in rows)

        stop(running[2])
        down = upload(client, 2)
        assert down["status"] == "error"
        assert "Case 2 chưa chạy" in down["error"]
        assert upload(client, 1)["status"] == "done"
        assert upload(client, 3)["status"] == "done"
