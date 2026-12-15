"""Test riêng của Case 1. Test schema chung nằm ở tests/contract."""

from cases.case1_omr.processor import process


def test_broken_image_returns_error(tmp_path):
    image = tmp_path / "hỏng.jpg"
    image.write_bytes(b"not an image")
    out_dir = tmp_path / "sheet1"
    out_dir.mkdir()

    result = process([str(image)], None, str(out_dir))

    assert result.error
    assert result.answers == []
