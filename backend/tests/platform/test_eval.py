import json

from core.schemas.schema import Answer, SheetResult
from eval.run import evaluate


def answer(qid, value, status):
    return Answer(
        question_id=qid,
        type="abcd",
        answer=value,
        confidence=1,
        status=status,
        source="rule",
        page=1,
        crop_path=None,
    )


def test_evaluate_counts(tmp_path):
    def process(images, template, out_dir):
        if "lỗi" in images[0]:
            raise RuntimeError("hỏng")
        return SheetResult(
            schema_version="1.0",
            sheet_id="x",
            case=1,
            student_id=None,
            exam_code=None,
            error=None,
            answers=[
                answer("P1.01", "A", "auto"),  # đúng
                answer("P1.02", "B", "auto"),  # sai
                answer("P1.03", None, "blank"),  # đúng
                answer("P1.04", "A", "review"),  # không tính là tự chốt
                answer("P1.09", "A", "auto"),  # câu không có thật: tính là chốt sai
            ],
        )

    truth = {"P1.01": "A", "P1.02": "C", "P1.03": None, "P1.04": "D", "P1.05": "A"}
    (tmp_path / "1.json").write_text(json.dumps({"images": ["a.jpg"], "answers": truth}))
    (tmp_path / "2.json").write_text(json.dumps({"images": ["lỗi.jpg"], "answers": truth}))

    report = evaluate(process, None, sorted(tmp_path.glob("*.json")))

    assert (report.sheets, report.failed, report.questions) == (2, 1, 10)
    assert (report.closed, report.closed_wrong) == (4, 2)
    assert (report.missing, report.extra) == (6, 1)
