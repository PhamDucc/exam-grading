"""End-to-end qua API với service thật của từng case (cần make setup trước)."""

import csv
import io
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
from core.config import BACKEND_DIR, CASES, HOST, venv_python
from fastapi.testclient import TestClient

PNG = cv2.imencode(".png", np.full((300, 200, 3), 255, np.uint8))[1].tobytes()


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
    files = [("files", ("phiếu.png", PNG))]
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
