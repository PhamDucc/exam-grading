"""Tests for the Case 2 processor and question crop geometry."""

from pathlib import Path

from cases.case2_paper.inference.reader import expand_question_box_bottom
from cases.case2_paper.processor import process


def test_question_box_adds_quarter_height_below_and_clamps_to_page():
    assert expand_question_box_bottom((10, 20, 90, 120), 100, 130) == (10, 20, 90, 130)
    assert expand_question_box_bottom((10, 20, 90, 100), 100, 200) == (10, 20, 90, 120)


def test_broken_image_returns_error(tmp_path):
    image = tmp_path / "broken.jpg"
    image.write_bytes(b"not an image")
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()

    result = process([str(image)], None, str(out_dir))

    assert result.error
    assert result.answers == []


def test_process_reads_the_bundled_real_scan(tmp_path):
    image = Path(__file__).resolve().parents[1] / "data" / "images" / "mock_vatli_104.png"
    out_dir = tmp_path / "sheet2"
    out_dir.mkdir()

    result = process([str(image)], None, str(out_dir))

    by_id = {answer.question_id: answer for answer in result.answers}
    assert (by_id["P1.01"].answer, by_id["P1.01"].status) == ("B", "auto")
    assert (by_id["P1.02"].answer, by_id["P1.02"].status) == ("C", "auto")
    assert (by_id["P1.03"].answer, by_id["P1.03"].source) == ("D", "rule")
    assert all((out_dir / answer.crop_path).is_file() for answer in by_id.values())
