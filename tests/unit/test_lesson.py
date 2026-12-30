from fractions import Fraction

from tuition import lesson


def test_commands():
    assert lesson.command("So please continue.") == "next"
    assert lesson.command("Please continue the chapter.") == "next"
    assert lesson.command("Again.") == "repeat"
    assert lesson.command("I don't understand what you are saying.") == "explain"
    assert lesson.command("I have a doubt, why is it equal?") == "doubt"
    assert lesson.command("Where is the scenario?") == "doubt"
    assert lesson.command("I don't know") == "dontknow"
    assert lesson.command("If both figures are identical it means it's congruent.") is None
    assert lesson.command("the next number is 5") is None
    assert lesson.command("is it 5?") is None


def test_maths_checks():
    assert lesson.solve_linear("3x + 7 = x + 15") == ("x", Fraction(4))
    assert lesson.check_maths("Solve the equation 2x + 3 = 11.", "x = 5") == ("x = 4", False)
    assert lesson.check_maths("What is 12 - 20?", "-8") == ("-8", True)
    assert lesson.false_arithmetic("So 3 + 4 = 8.")
    assert not lesson.false_arithmetic("4x + 6 = 4*3 + 6 = 12 + 6 = 18")
    assert lesson.number_in("x is 4") == 4


def test_vague_questions_rejected():
    assert lesson.question_problem("Which equation correctly represents the given scenario?", "3b - 4 = 35")
    assert lesson.question_problem("What is an equation?", "A statement of equality with a variable") is None


def test_cleaning():
    body = "An equation is a statement of equality involving one or more variables and both sides have the same value when solved.\n" * 2
    out = lesson.teaching_text("After completing this chapter, you will be able to :\ndefine an equation.\nsolve equations.\n" + body + "Think and Answer\nWhich is true? b - 4 = 35")
    assert "able to" not in out and "b - 4" not in out and "statement" in out
    assert "≅" in lesson.fix_symbols("triangle ABC = triangle DEF", True)


def test_parallel_questions():
    q, a = lesson.vary("What is the product of 4 and -9?")
    assert lesson.check_maths(q, a)[1]
    assert lesson.repeats_example("For example, -8 + 5 = -3.", "What is -8 + 5 equal to?", "-3")
    assert lesson.question_problem("What is the range of the given marks?", "9")
    assert lesson.check_maths(lesson.stats_question("The mean is the average."), "7")[1]


def test_more_checks():
    from tuition import classroom
    assert lesson.check_maths("What is the HCF of 84, 90, and 126 using the common division method?", "6") == ("6", True)
    assert lesson.check_maths("What is the median of 5, 7, 11, 9, 6, 5, 8 after arranging in ascending order?", "7") == ("7", True)
    assert lesson.check_maths("What is the prime factorisation of 15?", "15 = 5 x 3") == ("3 × 5", True)
    assert lesson.false_arithmetic("The HCF of 24 and 36 is 6.")
    assert lesson.false_arithmetic("Solve x + 6 = 13 by subtracting 6 from both sides, giving x = 8.")
    assert not lesson.false_arithmetic("For example, x = 3 is the solution of 4x + 6 = 18. Solve x+6=13 by subtracting 6 from both sides, giving x=7.")
    assert not lesson.false_arithmetic("For example, 15 = 3 x 5 and 7.24 x 100 = 724.")
    assert lesson.question_problem("In which subject did the student improve the most according to Example 15?", "Science")
    assert lesson.unknown_label("Draw a line through C.", "What is the final step?", "Join CR and extend it.")
    assert lesson.tidy_explanation("The mean is the sum divided by the count. Example: The marks are 1, 2, 3. Find the range.") == "The mean is the sum divided by the count."
    d = {"spoken": "Linear equations can be used to solve real-life problems.", "question": "What is Ankur's age if his father is 64 years old and his age is 7 years less than one-third of his father's age?", "answer": "15 years", "hint": ""}
    assert classroom._review("", d, "en", topic="Applications of Linear Equations") == ""
    assert d.get("verified") and lesson.check_maths(d["question"], d["answer"])[1]
    for topic in ["Prime Factorisation", "Highest Common Factor (HCF)", "Relationship Between HCF and LCM of Two Numbers",
                  "Division of Decimals", "Multiplication of a Decimal by a Decimal", "Subtraction of Integers", "Solving an Equation"]:
        q, a = lesson.practice("We learn this today.", topic)
        assert lesson.check_maths(q, a)[1]
        q2, a2 = lesson.vary(q)
        assert lesson.check_maths(q2, a2)[1]


def test_exact_decimals_and_repairs():
    assert not lesson.false_arithmetic("0.0243 x 0.0526 = 0.00127818")
    assert lesson.check_maths("What is 0.0243 × 0.0526?", "0")[0] == "0.00127818"
    assert "÷" in lesson._repair_division("therefore, 18 + 3 = 6 and (- 42) + (- 7) = 6")
    assert lesson._repair_division("2 + 2 = 4") == "2 + 2 = 4"
    assert lesson.correspondence("If triangle ABC ≅ triangle XYZ, what is the length of XY if AB = 5 cm?", "5") == "5 cm"
    assert lesson.correspondence("If triangle ABC ≅ triangle XYZ, what is the length of YZ if AB = 5 cm?", "5") is None
    assert lesson.tidy_explanation("Two triangles are congruent if their sides are equal. If AB = XY, then ABC ≅ XYZ.") == "Two triangles are congruent if their sides are equal."
    assert lesson.thin_explanation("Division of integers follows specific rules based on the signs of the integers. For example, 4 ÷ 2 = 2.")


def test_simple_practice():
    assert lesson.too_hard("What is the result of (-32) ÷ 5?", "-6.4")
    assert not lesson.too_hard("What is 3.25 ÷ 100?", "0.0325")
    assert not lesson.too_hard("Solve 3x - 5 = 1.", "x = 2")
    assert lesson.mentions_hidden_figure("Two triangles are congruent.", "If AQ = BP, are they congruent?")


def test_worded_operations():
    assert lesson.check_maths("What is the quotient of (-26) divided by 2?", "-13") == ("-13", True)
    assert lesson.false_arithmetic("For example, (-42) divided by (-7) equals 5.")
    assert not lesson.false_arithmetic("For example, (-42) divided by (-7) equals 6.")


def test_model_wording():
    from tuition import ollama_client
    assert lesson.check_maths("What is the difference between 75 and 82?", "7") == ("7", True)
    assert lesson.drop_praise("That is a very observant question! In maths we use it.") == "In maths we use it."
    assert lesson.drop_praise("A good rule is to add.") == "A good rule is to add."
    assert ollama_client.build_request("s", "u", {}, 10)["think"] is False


def test_leftover_exercises():
    body = "Median\n" + "The median is the middle value after the observations have been arranged in order.\n" * 6
    assert lesson.skip_leftover_exercises("2. Find the mean of 2, 4, 6.\n3. What is the range?\n" + body).startswith("Median")
    keep = "Solve 2x = 4.\nSolution: x = 2\n" + body
    assert lesson.skip_leftover_exercises(keep) == keep
