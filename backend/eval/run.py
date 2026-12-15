"""So dự đoán của một case với nhãn. Chạy trong venv của case đó, không cần bật service.

    python -m eval.run --case 1 [--labels <thư mục>]

Mỗi phiếu là một file JSON trong cases/<case>/data/labels/ (đường dẫn ảnh tính từ file JSON):
    {"images": ["../images/001.jpg"], "answers": {"P1.01": "A", "P1.02": null}}
"""

import argparse
import json
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from core.config import CASES
from core.schemas.schema import Processor
from core.scoring import answers_equal
from core.worker import load_processor, load_template


@dataclass
class Report:
    sheets: int = 0
    failed: int = 0
    questions: int = 0  # số câu có nhãn
    closed: int = 0  # máy tự chốt (auto + blank), kể cả câu không có trong nhãn
    closed_wrong: int = 0
    missing: int = 0  # có nhãn nhưng case không trả về
    extra: int = 0  # case trả về nhưng không có nhãn
    seconds: float = 0.0


def evaluate(process: Processor, template: dict | None, label_files: list[Path]) -> Report:
    report = Report()
    for label_file in label_files:
        label = json.loads(label_file.read_text(encoding="utf-8"))
        truth = label["answers"]
        images = [str((label_file.parent / p).resolve()) for p in label["images"]]
        report.sheets += 1
        report.questions += len(truth)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / label_file.stem
            out_dir.mkdir()
            start = time.perf_counter()
            try:
                result = process(images, template, str(out_dir))
                error = result.error
            except Exception as exc:
                error = repr(exc)
            report.seconds += time.perf_counter() - start
        if error is not None:
            print(f"  LỖI {label_file.name}: {error}")
            report.failed += 1
            report.missing += len(truth)
            continue
        predicted = {a.question_id: a for a in result.answers}
        report.missing += len(truth.keys() - predicted.keys())
        report.extra += len(predicted.keys() - truth.keys())
        for qid, answer in predicted.items():
            if answer.status == "review":
                continue
            report.closed += 1
            if qid not in truth or not answers_equal(answer.answer, truth[qid]):
                report.closed_wrong += 1
    return report


def percent(part: int, whole: int) -> str:
    return f"{part / whole:.2%} ({part}/{whole})" if whole else "không có dữ liệu"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=int, choices=CASES, required=True)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()

    case_dir = CASES[args.case].dir
    labels = args.labels or case_dir / "data" / "labels"
    files = sorted(labels.glob("*.json"))
    if not files:
        print(f"Chưa có nhãn nào trong {labels}. Xem định dạng ở đầu eval/run.py.")
        return 1

    report = evaluate(load_processor(case_dir), load_template(case_dir), files)
    print(f"Case {args.case}: {report.sheets} phiếu ({report.failed} lỗi), {report.questions} câu")
    print(f"Tự chốt (auto + blank): {percent(report.closed, report.questions + report.extra)}")
    print(f"Tự chốt mà sai:         {percent(report.closed_wrong, report.closed)}")
    print(f"Thời gian mỗi phiếu:    {report.seconds / report.sheets * 1000:.0f} ms")
    if report.missing or report.extra:
        print(f"Thiếu {report.missing} câu so với nhãn, thừa {report.extra} câu ngoài nhãn")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
