"""API với service case giả, không cần venv của case nào."""

import json
import time
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest
from api import openapi
from api.main import create_app
from api.settings import Settings
from fastapi.testclient import TestClient

PNG = cv2.imencode(".png", np.zeros((10, 10, 3), np.uint8))[1].tobytes()


def result_for(request: httpx.Request, **changes) -> dict:
    out_dir = Path(json.loads(request.content)["out_dir"])
    (out_dir / "q.png").write_bytes(PNG)
    answer = {
        "question_id": "P1.01",
        "type": "abcd",
        "answer": "A",
        "confidence": 0.5,
        "status": "review",
        "source": "cnn",
        "page": 1,
        "crop_path": "q.png",
    }
    return {
        "schema_version": "1.0",
        "sheet_id": out_dir.name,
        "case": 1,
        "student_id": None,
        "exam_code": None,
        "error": None,
        "answers": [answer | changes],
    }


@pytest.fixture
def api(tmp_path):
    """Trả về (client, đặt handler giả lập service của case)."""
    state = {"handler": lambda req: httpx.Response(200, json=result_for(req))}
    with TestClient(create_app(Settings(storage=tmp_path / "storage"))) as client:
        jobs = client.app.state.jobs
        jobs.http.close()
        jobs.http = httpx.Client(transport=httpx.MockTransport(lambda r: state["handler"](r)))
        yield client, lambda handler: state.update(handler=handler)


def upload(client, name="a.png"):
    response = client.post("/api/sheets", data={"case": 1}, files=[("files", (name, PNG))])
    assert response.status_code == 202
    for _ in range(200):
        sheet = client.get(f"/api/sheets/{response.json()['id']}").json()
        if sheet["status"] in ("done", "error"):
            return sheet
        time.sleep(0.02)
    raise AssertionError("xử lý quá lâu")


def test_upload_rejects_bad_input(api):
    client, _ = api
    bad = client.post("/api/sheets", data={"case": 1}, files=[("files", ("a.png", b"text"))])
    assert bad.status_code == 400
    bad = client.post("/api/sheets", data={"case": 4}, files=[("files", ("a.png", PNG))])
    assert bad.status_code == 422
    assert client.get("/api/sheets").json() == []


def test_human_answer_does_not_overwrite_machine(api):
    client, _ = api
    sheet = upload(client)
    url = f"/api/sheets/{sheet['id']}/answers/P1.01"

    assert client.patch(url, json={"answer": "E"}).status_code == 422
    assert client.patch(url, json={"answer": "B"}).status_code == 200
    answer = client.patch(url, json={"answer": None}).json()  # sửa lần hai: bỏ trống

    assert answer["machine_answer"] == "A"
    assert answer["machine_status"] == "review"
    assert answer["human_reviewed"] is True
    assert answer["final_answer"] is None
    assert client.get("/api/reviews").json() == []


def test_exam_code_fix_and_key_change_update_score(api):
    client, _ = api
    sheet = upload(client, "=cmd.png")

    def result():
        return client.get("/api/results").json()[0]

    assert result()["status"] == "no_exam_code"

    url = f"/api/sheets/{sheet['id']}"
    assert client.patch(url, json={"exam_code": "có dấu"}).status_code == 422
    patched = client.patch(url, json={"exam_code": "101"}).json()
    assert (patched["exam_code"], patched["machine_exam_code"]) == ("101", None)
    assert result()["status"] == "no_key"

    key = {"P1.01": {"answer": "A", "points": 0.5}}
    assert client.put("/api/answer-keys/101", json=key).json() == {"101": key}
    assert client.get("/api/answer-keys/101").json() == {"101": key}
    assert (result()["status"], result()["score"]) == ("provisional", 0.5)

    client.patch(f"{url}/answers/P1.01", json={"answer": "B"})
    assert (result()["status"], result()["score"]) == ("final", 0.0)
    assert "'=cmd.png" in client.get("/api/results.csv").content.decode("utf-8-sig")


def test_bad_answer_key_is_rejected(api):
    client, _ = api
    for key in [
        {},
        {"P1.1": {"answer": "A", "points": 1}},
        {"P1.01": {"answer": "Z", "points": 1}},
    ]:
        assert client.put("/api/answer-keys/101", json=key).status_code == 422
    assert client.get("/api/answer-keys/101").status_code == 404


def test_response_never_exposes_file_paths(api, tmp_path):
    client, _ = api
    sheet = upload(client)
    for url in ["/api/sheets", f"/api/sheets/{sheet['id']}", "/api/reviews", "/api/results"]:
        text = client.get(url).text
        assert "crop_path" not in text
        assert tmp_path.name not in text
    assert client.get(f"/api/sheets/{sheet['id']}/crops/P1.01").content == PNG
    assert client.get(f"/api/sheets/{sheet['id']}/crops/P1.02").status_code == 404


def broken(request):
    raise httpx.ConnectError("refused")


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (broken, "chưa chạy"),
        (lambda r: httpx.Response(500), "lỗi khi xử lý"),
        (lambda r: httpx.Response(200, json={"a": 1}), "sai schema"),
        (lambda r: httpx.Response(200, json=result_for(r) | {"sheet_id": "x"}), "sai sheet_id"),
        (lambda r: httpx.Response(200, json=result_for(r, crop_path="../../app.db")), "ngoài out"),
    ],
)
def test_case_failure_becomes_sheet_error(api, handler, message):
    client, set_handler = api
    set_handler(handler)
    sheet = upload(client)
    assert sheet["status"] == "error"
    assert message in sheet["error"]
    assert sheet["answers"] == []


def test_unfinished_sheet_resumes_after_restart(tmp_path):
    settings = Settings(storage=tmp_path, case_urls={1: "http://127.0.0.1:9"})
    app = create_app(settings)
    with TestClient(app):
        app.state.db.add_sheet("abc", 1, "a.png", ["page_1.png"])
        assert app.state.db.unfinished() == [("abc", 1)]
        app.state.db.start_processing("abc")
        assert app.state.db.unfinished() == [("abc", 1)]


def test_openapi_file_is_fresh():
    assert openapi.OUTPUT.read_text(encoding="utf-8") == openapi.render(), "chạy: make gen-api"
