import math

from tuition import bookpages, diagrams

G = "Geometric Twins"


def test_sas_uses_the_teachers_numbers():
    d = diagrams.choose(G, "Side-Angle-Side (SAS) Congruence Condition",
                        "This is the Side-Angle-Side rule. For example, if two triangles have sides of 4 cm and 3 cm with an included angle of 60 degrees, they are congruent.",
                        "What is the name of the rule where two sides and the included angle determine triangle congruence?")
    assert d["op"] == "diagram" and d["rule"] == "SAS"
    assert d["sides"] == {"0": "4 cm", "2": "3 cm"} and d["angles"] == {"0": "60°"}
    x, y = d["points"][2]
    assert math.isclose(math.degrees(math.atan2(y, x)), 60, abs_tol=0.01)


def test_rule_follows_what_was_said():
    d = diagrams.choose(G, "Angle-Side-Angle (ASA) Congruence Condition", "In the RHS rule the hypotenuse and one side are equal.")
    assert d["rule"] == "RHS"


def test_impossible_triangle_falls_back():
    d = diagrams.choose(G, "SSS Congruence", "SSS. For example sides 1 cm, 2 cm and 9 cm.")
    assert d["rule"] == "SSS" and not any(d["sides"].values())


def test_diagrams_avoid_the_pending_question():
    d = diagrams.choose("Operations with Integers", "Addition of Integers", "We add integers.", "What is -5 + 3?")
    assert (d["start"], d["step"]) != (-5, 3)
    d = diagrams.choose("Finding Common Ground", "Highest Common Factor (HCF)", "The HCF is the largest common factor.", "What is the HCF of 12 and 18?")
    assert d["nums"] != [12, 18] and d["result"] == math.gcd(*d["nums"])
    d = diagrams.choose("Finding the Unknown", "Solving an Equation", "We solve equations.", "Solve 3x + 7 = 22.")
    assert d["left"] == "3x + 7" and d["result"] == ""


def test_transposition():
    d = diagrams.choose("Finding the Unknown", "Transposition Method", "For example, in 3x - 6 = 9, transposing -6 gives 3x = 15.", "What happens to the sign?")
    assert (d["left"], d["right"], d["step"], d["result"]) == ("3x - 6", "9", "3x = 9 + 6", "x = 5")


def test_decimals_and_stats():
    d = diagrams.choose("Another Peek Beyond the Point", "Multiplication of Decimals", "For example, 0.5 × 0.4 = 0.2.")
    assert d["c"] == "0.20" and d["whole"] == "5 × 4 = 20"
    d = diagrams.choose("Connecting the Dots", "Measures of Central Value", "The median of 7, 2, 9, 4 and 5 is 5.")
    assert d["mode"] == "median" and d["value"] == 5


def test_unknown_topic_has_no_diagram():
    assert diagrams.choose("Patterns", "Rangoli", "Look at the colours.") is None


def test_best_page(monkeypatch):
    monkeypatch.setattr(bookpages, "page_list", lambda cid: [10, 11, 12])
    assert bookpages.best_page("c", 11, 11, set()) == 11
    assert bookpages.best_page("c", 20, 20, set()) == 12
    assert bookpages.best_page("c", None, None, set()) == 10
