import pytest
from core.scoring import FinalAnswer, KeyItem, answers_equal, score_sheet, validate_key


def key(**items):
    return {q.replace("_", "."): KeyItem(answer=a, points=p) for q, (a, p) in items.items()}


def test_score_and_provisional():
    exam = key(P1_01=("A", 0.1), P1_02=("B", 0.2), P1_03=("C", 0.25))
    answers = {
        "P1.01": FinalAnswer("A", False),
        "P1.02": FinalAnswer("B", True),
        # P1.03 không có trong phiếu: tính sai
        "P1.09": FinalAnswer("D", True),  # ngoài đáp án: không có điểm, vẫn phải duyệt
    }
    score = score_sheet(answers, exam)
    assert (score.score, score.max_score) == (0.3, 0.55)
    assert (score.correct, score.total, score.pending_review) == (2, 3, 2)
    assert score.provisional


@pytest.mark.parametrize(
    ("a", "b", "equal"),
    [
        ("A", "A", True),
        ("A", "B", False),
        ("1,50", "1,5", True),
        ("-1,5", "1,5", False),
        (None, "A", False),
        (None, None, True),
    ],
)
def test_answers_equal(a, b, equal):
    assert answers_equal(a, b) is equal


def test_validate_key():
    validate_key(key(P1_01=("A", 1), P2_01_a=("D", 1), P3_01=("-1,5", 1)))
    for bad in [key(P1_1=("A", 1)), key(P1_01=("E", 1)), key(P2_01_a=("A", 1))]:
        with pytest.raises(ValueError):
            validate_key(bad)
