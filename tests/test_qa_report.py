import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
from qa_report import check, covered, dictionary, lines_composed, reordered   # noqa: E402


def test_verbatim_check_refuses_altered_text_and_partial_words():   # Codex review of 41ab54a
    assert not covered("students must graduate", ["students must not graduate"])
    assert not covered("grad", ["undergraduate"])
    assert covered("Admission into the BFA. Design is selective", ["Admission into the BFA. Other text.", "Design is selective here"])
    assert not covered("Design is selective. Admission into the BFA", ["Admission into the BFA.", "Design is selective"])   # order
    assert not covered("ECON 2020 Principles of Microeconomics", ["ECON 2020 Principles of Microeconomics5 3"])
    assert covered("ECON 2020 Principles of Microeconomics", ["ECON 2020 Principles of Microeconomics5 3"], markers=True)
    assert covered("Technical Elective 1", ["Technical Elective 11 3"], markers=True)
    assert not covered("Technical Elective 1", ["Technical Elective 1A 3"], markers=True)
    assert reordered("BIOL 1000 Intro & BIOL 1001", ["BIOL 1000 & BIOL 1001", "Intro and Lab"])
    assert not reordered("BIOL 1000 Intro", ["BIOL 1000 Introduction"])


def test_formats_follow_the_dictionary_types():
    assert check("3.0", "observed decimal; one decimal place (`3.0`)") is None
    assert check("not-a-credit", "observed decimal; one decimal place (`3.0`)")
    assert check("1.5", "observed integer; digits; allowed: decimal as printed (`3`, `1.5`), no trailing zeros") is None
    assert check("1.50", "observed integer; digits; allowed: decimal as printed (`3`, `1.5`), no trailing zeros")
    assert check("13.34", "integer; digits")
    repeat_type = dictionary()["03"]["maximum_repeat_credits"][1]
    assert check("13.34", repeat_type) is None
    assert check("13.340", repeat_type)
    assert check("thirteen", repeat_type)


def test_lines_composed_needs_each_line_whole_and_in_order():
    hays = ["2023 Spring (4 Credits) Schedule: TBD", "2022 Fall (4 Credits) Schedule: TBD"]
    assert not covered("2023 Spring\n2022 Fall", hays) and lines_composed("2023 Spring\n2022 Fall", hays)
    assert not lines_composed("2022 Fall\n2023 Spring", hays)   # order of the cited text
    assert not lines_composed("2023 Fall\n2022 Spring", hays)   # every line whole, not word by word
    assert not lines_composed("2023 Spring", hays)               # one line is the plain verbatim check
