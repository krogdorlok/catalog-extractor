from catalog_extractor.catalog_facts import facts
from catalog_extractor.pipeline import load_profile


def test_institution_overview_scope_and_identity_use_printed_boundaries():
    home = "Example University's bulletin provides a listing of academic\nprograms, degree requirements and policies."
    course_scope = "This section lists and describes all undergraduate and graduate courses taught by Example University."
    history = "EXAMPLE UNIVERSITY, founded in 1900, serves several regions."
    later = "Its research and service include work throughout the state."
    values = {
        "p0001:b001": "Catalog Home",
        "p0001:b002": home,
        "p0002:b001": "General Information",
        "p0002:b002": history,
        "p0002:b003": later,
        "p0002:b004": "• Administration (p. 2)",
        "p0002:b005": "The trustees oversee the university.",
        "p0002:b006": "Example University Main Campus",
        "p0002:b007": "Example University homepage, https://www.example.edu/.",
        "p0002:b008": "Another University homepage, https://www.another.edu/.",
        "p0003:b001": "Courses of Instruction",
        "p0003:b002": course_scope + " Courses are arranged by subject.",
    }
    blocks = {b: {"page": int(b[1:5]), "kind": "text", "text": text} for b, text in values.items()}
    sections = [
        {"title": title, "pos": [start, 1], "end_pos": [end, 1]}
        for title, start, end in (("Catalog Home", 1, 2), ("General Information", 2, 3), ("Courses of Instruction", 3, 4))
    ]
    cfg = load_profile()["catalog_facts"]
    got, _ = facts({"school": "Example University"}, blocks, sections, cfg)
    assert got["catalog_scope_raw"] == (home + "\n" + course_scope, ["p0001:b002", "p0003:b002"])
    assert got["university_description_raw"] == (history + "\n" + later, ["p0002:b002", "p0002:b003"])
    assert got["institution_website_url"] == ("https://www.example.edu/", ["p0002:b007"])
    assert got["institution_campus_name"] == ("Example University Main Campus", ["p0002:b006"])

    blocks["p0002:b004"]["text"] = "Administration"
    blocks["p0002:b008"]["text"] = "Example University official website: https://other.example.edu/."
    got, _ = facts({"school": "Example University"}, blocks, sections, cfg)
    assert "university_description_raw" not in got
    assert "institution_website_url" not in got
