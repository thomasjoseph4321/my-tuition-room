from tuition.evaluator import equivalent, evaluate_deterministic, parse_number, safe_eval_arithmetic
from fractions import Fraction


def test_equivalent_fractions():
    assert equivalent("1/2", "2/4")
    assert equivalent("0.5", "1/2")
    assert parse_number("minus 3") == Fraction(-3)


def test_safe_arithmetic():
    assert safe_eval_arithmetic("(-3)+5") == Fraction(2)
    assert safe_eval_arithmetic("__import__('os')") is None


def test_integers_misconception_and_partial():
    key = {
        "answer": "2",
        "accepted": ["two"],
        "partial": [{"answer": "-2", "feedback": "one step", "subquestion": "count remaining"}],
        "misconceptions": [{"answer": "-8", "name": "moved_left", "feedback": "You moved left.", "subquestion": "After one step?"}],
        "hints": ["move right"],
    }
    wrong = evaluate_deterministic("Minus eight.", key)
    assert wrong["verdict"] == "incorrect"
    assert wrong["misconception"] == "moved_left"
    partial = evaluate_deterministic("Minus two", key)
    assert partial["verdict"] == "partially_correct"
    good = evaluate_deterministic("Two", key)
    assert good["verdict"] == "correct"
