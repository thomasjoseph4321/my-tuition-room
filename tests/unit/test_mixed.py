import pytest

from tuition import lesson, mixed


@pytest.fixture(autouse=True)
def store(monkeypatch):
    data = {}
    monkeypatch.setattr(mixed.db, "get_setting", lambda k, d=None: data.get(k, d))
    monkeypatch.setattr(mixed.db, "set_setting", data.__setitem__)
    mixed._recent.clear()
    return data


def test_translation_must_keep_the_maths():
    en = "Solve 3x + 7 = 22 to find x."
    assert mixed.acceptable(en, "x കണ്ടുപിടിക്കാൻ 3x + 7 = 22 solve ചെയ്യൂ.")
    assert not mixed.acceptable(en, "x കണ്ടുപിടിക്കാൻ 3x + 7 = 23 solve ചെയ്യൂ.")
    assert not mixed.acceptable(en, "x കണ്ടുപിടിക്കാൻ 3x - 7 = 22 solve ചെയ്യൂ.")
    assert not mixed.acceptable(en, en)
    assert not mixed.acceptable("What is -8 + 5?", "8 + 5 എത്രയാണ്?")
    assert mixed.acceptable("What is 7.24 x 100?", "7.24 × 100 എത്രയാണ്?")


def test_translation_is_cached_and_falls_back():
    calls = []

    def call(name, user):
        calls.append(user)
        return "12-ന്റെയും 18-ന്റെയും HCF എത്രയാണ്?"

    q = "What is the HCF of 12 and 18?"
    assert mixed.translate(q, call) == mixed.translate(q, call)
    assert len(calls) == 1
    assert mixed.render(f"Here is a hint. {q}", call, [q]).startswith("ഇതാ ഒരു hint. 12")
    assert len(calls) == 1
    assert mixed.translate("What is 5 + 6?", lambda *_: "എത്രയാണ്?") == "What is 5 + 6?"
    assert mixed.render("Well done! 5 is correct.", call) == "മിടുക്ക്! 5 ശരിയാണ്."
    assert "ശരിയായ answer 7 ആണ്." in mixed.render("Good try. The answer is: 7. Let us move on.", call)


@pytest.mark.parametrize("said,cmd", [
    ("എനിക്ക് മനസ്സിലായില്ല", "explain"), ("enikku manassilayilla", "explain"), ("എനിക്ക് അറിയില്ല", "dontknow"),
    ("ഒന്നുകൂടി പറയാമോ?", "repeat"), ("ഒരു hint തരാമോ", "hint"), ("answer parayu", "reveal"), ("അടുത്തതിലേക്ക് പോകാം", "next"),
])
def test_common_requests(said, cmd):
    assert lesson.command(mixed.to_english(said, lambda *_: pytest.fail("no model needed"))) == cmd


def test_replies_keep_their_numbers():
    assert mixed.to_english("x 6 ആണ്", lambda *_: "5") == "x = 6"
    assert mixed.to_english("അഞ്ച്", lambda *_: "9") == "5"
    assert mixed.to_english("അത് 6 എന്ന് തോന്നുന്നു", lambda *_: "I think it is 5") == "6"
    assert mixed.to_english("എട്ട് ആകുമോ?", lambda *_: "Will it be 8?") == "8"
    assert mixed.to_english("ഒരു ചെറിയ സൂചന കിട്ടുമോ", lambda *_: "Can I get a hint?") == "Give me a hint"
    assert mixed.to_english("both sides are equal", lambda *_: pytest.fail()) == "both sides are equal"


def test_switch_requests():
    assert mixed.switch_request("please explain in malayalam") == mixed.CODE
    assert mixed.switch_request("മലയാളത്തിൽ പറയാമോ") == mixed.CODE
    assert mixed.switch_request("speak english") == "en"
    assert mixed.switch_request("I don't understand english") is None
    assert mixed.switch_request("The people of Kerala speak and write") is None
    assert mixed.switch_request("malayalam and tamil") is None
