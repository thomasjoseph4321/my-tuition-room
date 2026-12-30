import pytest

from tuition import intent, lesson


@pytest.mark.parametrize("text", [
    "I'm not understood.", "I am not understood. Can you please explain to me? Take once again.",
    "please explain to me very well , i am not undertand", "i am not understand", "not understood", "I not understand",
    "I didn't understood this", "i dont undrstand", "unable to understand", "I am unable to understand", "I couldn't understand",
    "please explain", "explain", "Can you explain this to me?", "explain me", "explain it in simple words", "pls explian again",
    "teach me again", "Can you teach this once more", "I didn't get it", "not getting", "I am not getting anything",
    "it's not clear", "This is too difficult", "it is very hard for me", "give me another example", "I'm confused",
    "what are you saying", "this doesn't make sense", "manassilayilla", "samajh nahi aaya", "മനസ്സിലായില്ല", "समझ नहीं आया",
    "I need more explanation", "Can you explain the SAS rule again?", "in simple words please", "tell me more",
])
def test_explain(text):
    assert lesson.command(text) == "explain"


@pytest.mark.parametrize("text", [
    "please reapt", "repeat once again", "Can you say that one more time?", "once again", "one more time please",
    "Tell me again", "I didn't hear that", "What did you say?", "take once again", "say it again", "repeat the question please",
])
def test_repeat(text):
    assert lesson.command(text) == "repeat"


@pytest.mark.parametrize("text", [
    "5", "x = 5", "statement of equality", "I understood", "Both should be same.", "the same size and shape.",
    "we repeat the process until no common factor is left", "multiplication is repeated addition",
    "the digits repeat again and again", "we cannot get a negative answer", "it explains the data",
    "replace x with 5", "the mean is used to represent data", "we divide again by 2", "an expression",
    "To see if they both are identical or give their identical both the only both are same which means they are compatible.",
    "we get 10", "it is not possible to get a negative HCF", "bar graphs help to explain data", "simplify the fraction",
])
def test_answers_stay_answers(text):
    assert lesson.command(text) is None


def test_specific_doubt_stays_doubt():
    assert lesson.command("Can you explain why the sign changes?") == "doubt"


def test_dont_know():
    assert lesson.command("I really don't know the answer") == "dontknow"
    assert lesson.command("I am not sure") == "dontknow"


def test_strip_echo():
    taught = "An algebraic expression is a combination of variables and constants using basic operations. A statement of equality is a mathematical statement involving an equals sign."
    q = "What is the name for a mathematical statement that involves an equals sign?"
    assert intent.strip_echo(f"{taught} {q}\n\nplease explain to me very well", [taught, q]) == "please explain to me very well"
    assert intent.strip_echo("a statement of equality", [taught, q]) == "a statement of equality"


@pytest.mark.parametrize("q", ["What is the solution of the equation 3x = 15?", "Solve x + 6 = 13.", "Solve x - 4 = 7.", "Solve 3x + 7 = 22.",
                               "Solve 5x - 7 = 18.", "What is the HCF of 12 and 18?", "What is the LCM of 4 and 6?", "Find the mean of 4, 8, 6 and 10.",
                               "Find the median of 9, 3, 7, 12 and 5.", "Find the range of 14, 6, 20, 9 and 11.", "Find the mode of 4, 7, 7, 9 and 3.",
                               "What is -18 ÷ 3?", "What is 0.4 × 0.3?", "What is 6.35 ÷ 100?", "What is 3 - 8?", "What is the prime factorisation of 28?"])
def test_worked_examples(q):
    from tuition import worked
    ans = lesson.check_maths(q, "0")[0]
    for i in range(4):
        ex = worked.example(q, i)
        assert ex and not lesson.false_arithmetic(ex) and not worked.wrong_solution(ex)
        assert not lesson.repeats_example(ex, q, ans)


def test_wrong_solution():
    from tuition import worked
    assert worked.wrong_solution("Take 2x = 8. Divide by 2. So x = 5.")
    assert not worked.wrong_solution("Take 2x = 8. Divide by 2. So x = 4.")
