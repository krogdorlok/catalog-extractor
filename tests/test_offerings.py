"""Offerings bundle (D14, G1R-02 acceptance cases): LING 215 / Linguistics 215 share CourseID 107809 and are one
course; Immunology 383 under two ids is one row, flagged; listed beats bracketed."""
from catalog_extractor import pipeline
from catalog_extractor.parsers import offerings
from catalog_extractor.parsers.offerings import Line

CFG = pipeline.load_profile("default")["offerings"]


def lines(page, texts):
    return [Line(page, f"p{page:04d}:b{i:03d}", 0, len(t), t, str(page)) for i, t in enumerate(texts)]


LISTED = lines(2, ["Linguistics....2160", "Subject: Linguistics....2160", "Immunology....2500", "Subject: Immunology....2500"]) + lines(2182, [
    "Subject: Linguistics",
    "Linguistics  215", "Phonological Theory II (107809)", "Kevin Ryan", "2023 Spring (4 Credits)", "Schedule:", "M 1245 PM - 0245 PM",
    "Instructor Permissions:", "None", "Enrollment Cap:", "n/a",
    "This course addresses topics of current interest in phonological theory.",
    "Recommended Prep:", "Linguistics 105, equivalent, or permission of the instructor",
    "Additional Course Attributes:", "Attribute", "Value(s)", "FAS: Course Level", "Primarily for Graduate Students",
    "FAS Divisional Distribution", "Arts and Humanities",
    "Subject: Immunology",
    "Immunology  383", "Signal Transduction, Host-Microbial Interactions and Immunology (161316)", "Scott Snapper",
    "2023 Spring (4 Credits)", "Schedule:", "TBD", "Instructor Permissions:", "None", "Enrollment Cap:", "n/a",
    "Additional Course Attributes:", "Attribute", "Value(s)", "FAS: Course Level", "Graduate Course",
    "Immunology  383", "Signal Transduction, Host-Microbial Interactions and Immunology (120012)", "Scott Snapper",
    "2022 Fall (4 Credits)", "Schedule:", "TBD", "Instructor Permissions:", "Instructor", "Enrollment Cap:", "n/a",
    "Requirements:", "Prerequisite: IMMUN 301"])
SUPP = lines(314, ["Linguistics", "LING  215 Phonological Theory II", "CourseID: 107809", "Faculty:", "Next Term Offered:",
                   "This course addresses topics of current interest in phonological theory.",
                   "LING  226R Advanced Hittite", "CourseID: 124027", "Faculty:", "Next Term Offered:", "Readings in Hittite texts."])


def test_offerings_bundle_merges_by_published_id_and_flags_conflicts():
    listed = offerings.parse_listed(LISTED, CFG, "coi")
    assert [(e.code, e.course_id, e.department) for e in listed] == [("Linguistics 215", "107809", "Linguistics"),
                                                                     ("Immunology 383", "161316", "Immunology"), ("Immunology 383", "120012", "Immunology")]
    assert offerings._text(listed[0].description) == "This course addresses topics of current interest in phonological theory."
    supp = offerings.parse_supplementary(SUPP, CFG, "bracketed", {"Linguistics"})
    assert [(e.code, e.course_id, e.department, e.title) for e in supp] == [("LING 215", "107809", "Linguistics", "Phonological Theory II"),
                                                                           ("LING 226R", "124027", "Linguistics", "Advanced Hittite")]
    courses, report, alias = offerings.merge(listed, supp, CFG, "harvard-university", "2022-2023")
    assert alias == {"LING": "Linguistics"}
    by = {c["fields"]["course_code_raw"]: c for c in courses}
    assert sorted(by) == ["Immunology 383", "LING 226R", "Linguistics 215"]
    assert by["LING 226R"]["fields"]["course_id"] == "harvard-university:Linguistics226R"   # keyed by the alias, printed as is
    ling = by["Linguistics 215"]
    assert ling["fields"]["course_status"] == "listed" and ling["published_ids"] == ["107809"] and "listed_and_supplementary" in ling["flags"]
    assert [e["printed_code"] for e in ling["evidence_extra"] if e["selected"] == 0] == ["LING 215"]
    assert ling["fields"]["course_level_raw"] == "Primarily for Graduate Students" and ling["fields"]["course_level_standardized"] == "graduate"
    assert ling["fields"]["credits_min"] == "4" and ling["fields"]["offering_frequency_raw"] == "2023 Spring"
    imm = by["Immunology 383"]
    assert imm["published_ids"] == ["120012", "161316"] and "one_code_several_published_ids" in imm["flags"]
    assert imm["fields"]["review_status"] == "review_course_reference"
    assert imm["fields"]["offering_frequency_raw"] == "2023 Spring\n2022 Fall"
    cited = {(e["column"], e["source_block_id"]) for e in imm["evidence_extra"] if e["selected"] == 1}   # merged values cite each entry's line
    assert {c for c, b in cited} >= {"course_code_raw", "course_title_raw"}   # every row names its own document (QA in a bundle)
    assert [e["source_document_id"] for e in by["LING 226R"]["evidence_extra"] if e["column"] == "course_title_raw"] == ["bracketed"]
    term_blocks = {b for c, b in cited if c == "offering_frequency_raw"}
    assert term_blocks == {ln.block for e in listed[1:] for t, c, ln in e.terms}
    assert {c for c, b in cited} >= {"offering_frequency_raw", "credits_min", "credits_max", "course_level_raw", "attributes_raw" if imm["fields"]["attributes_raw"] else "course_level_raw"}
    assert imm["fields"]["restrictions_raw"] == "Instructor Permissions:\nInstructor" and ("restrictions_raw", listed[2].label_lines["Instructor Permissions:"].block) in cited
    assert by["LING 226R"]["fields"]["course_status"] == "bracketed_not_offered"
    assert by["LING 226R"]["fields"]["course_description_raw"] == "Readings in Hittite texts."
    assert report["one code, several published ids"] == 1 and report["listed and supplementary (listed wins)"] == 1


def test_description_spans_keep_block_offsets():
    ls = [Line(5, "p0005:b001", 10, 20, "First line"), Line(5, "p0005:b001", 21, 32, "second line"), Line(6, "p0006:b000", 0, 4, "end.")]
    assert offerings._spans(ls) == [
        {"start": 0, "end": 22, "source_start": 10, "source_end": 32, "pdf_page": 5, "printed_page_label": "", "source_block_id": "p0005:b001"},
        {"start": 23, "end": 27, "source_start": 0, "source_end": 4, "pdf_page": 6, "printed_page_label": "", "source_block_id": "p0006:b000"}]
    # regression (review of d437bd4): trailing spaces before a line break; every span slices the block to the text
    block = "Intro. \nWe will look at the \nway debates work.\n"
    ls = [Line(7, "p0007:b002", block.index(t), block.index(t) + len(t), t) for t in ("We will look at the", "way debates work.")]
    text = "\n".join(x.text for x in ls)
    spans = offerings._spans(ls)
    assert len(spans) == 2 and all(text[x["start"]:x["end"]] == block[x["source_start"]:x["source_end"]] for x in spans)


def test_entry_heads_with_one_space_and_letter_numbers():
    """Regression: heads printed with one space ('Anthropology 1060') or a number without digits ('English     CACF',
    'BEMBA     BA') were missed, so the previous entry swallowed the next courses (Anthropology 99B ran on for 70k chars)."""
    listed = offerings.parse_listed(lines(10, [
        "Anthropology   99B", "Thesis Tutorial in Anthropology - Senior Year (205185)", "2023 Spring (4 Credits)",
        "Instructor Permissions:", "Instructor", "Enrollment Cap:", "30", "Part two of a two-part series.",
        "Anthropology 1060", "Introduction to Archaeological Science (111192)", "2023 Spring (4 Credits)",
        "English     CACF", "Get Real: The Art of Community-Based Film (216411)",
        "Scandinavian   90R.A Section: 002", "Danish (126647)",
        "Applied Computation  399-TIME", "Academic Related Work for SEAS Graduate Students (210893)",
        "Uyghur     A", "Elementary Uyghur (124106)", "Additional Course Attributes:", "Attribute", "Value(s)",
        "No FAINFO", "300 or 3000 level class, do not generate FAINFO",
        "Immunology  383", "Signal Transduction, Host-Microbial Interactions and Immunology (161316)",
        "TR 0130 PM - 0245 PM"]), CFG, "coi")
    assert [e.code for e in listed] == ["Anthropology 99B", "Anthropology 1060", "English CACF", "Scandinavian 90R.A",
                                        "Applied Computation 399-TIME", "Uyghur A", "Immunology 383"]
    assert listed[5].attributes == [("No FAINFO", "300 or 3000 level class, do not generate FAINFO")]   # an attribute, not a head
    assert offerings._text(listed[0].description) == "Part two of a two-part series."
    supp = offerings.parse_supplementary(lines(20, [
        "BEMBA     BA Intermediate Bemba", "CourseID: 205992", "Faculty:",
        "HIST  204+ Legal History Workshop: Legal Pluralism", "CourseID: 215928",
        "ANTHRO 1038 Game of Stones: The Archaeology of Europe from", "Handaxes to Stonehenge", "CourseID: 215108"]), CFG, "b")
    assert [(e.code, e.title) for e in supp] == [
        ("BEMBA BA", "Intermediate Bemba"), ("HIST 204+", "Legal History Workshop: Legal Pluralism"),
        ("ANTHRO 1038", "Game of Stones: The Archaeology of Europe from Handaxes to Stonehenge")]


def test_review_of_d437bd4_conflicts_headings_and_missing_reason():
    # listed entries of one code that differ: no precedence settles it (D14), the field stays blank, every occurrence cited
    listed = offerings.parse_listed(lines(777, [
        "Computer Science  229BR", "Topics in Data Science (207862)", "2022 Fall (4 Credits)",
        "Instructor Permissions:", "None", "Enrollment Cap:", "n/a", "Fall topic description.",
        "Computer Science  229BR", "Advanced Topics in Data Science (207862)", "2023 Spring (4 Credits)",
        "Instructor Permissions:", "None", "Enrollment Cap:", "n/a", "Spring topic description.",
        "Computer Science  50", "Introduction to Computer Science (100001)", "2022 Fall (4 Credits)",
        "Instructor Permissions:", "None", "Enrollment Cap:", "n/a"]), CFG, "coi")
    courses, report, _ = offerings.merge(listed, [], CFG, "harvard-university", "2022-2023")
    cs = {c["fields"]["course_code_raw"]: c for c in courses}
    f = cs["Computer Science 229BR"]["fields"]
    assert f["course_description_raw"] == "" and f["course_title_raw"] == "" and f["review_status"] == "review_course_reference"
    assert f["missing_reason"] == "conflicting_occurrences" and f["description_observed"] == "1" and f["description_complete"] == "0"
    alt = [(e["column"], e["selected"]) for e in cs["Computer Science 229BR"]["evidence_extra"]]
    assert alt.count(("course_description_raw", 0)) == 2 and alt.count(("course_title_raw", 0)) == 2
    assert ("course_title_raw", 1) not in alt and report["listed entries differ (description or title left blank)"] == 1
    g = cs["Computer Science 50"]["fields"]   # printed without a description: the template's vocabulary
    assert g["missing_reason"] == "instructional_description_absent_in_course_block" and g["description_complete"] == "0"
    # a supplementary heading the offerings list does not know, opening a page: a heading, not description text
    supp = offerings.parse_supplementary(lines(96, ["WELSH  227 Welsh Poetry", "CourseID: 111111", "Faculty:", "Readings of poems."])
                                         + lines(97, ["Summer School", "CHEM     S-20 Organic Chemistry", "CourseID: 218566", "Faculty:"]),
                                         CFG, "b", {"Celtic Languages and Literatures"})
    assert offerings._text(supp[0].description) == "Readings of poems." and supp[1].department == "Summer School"
    # review of f9848d3: a page-opening label line is no heading; the same text wrapped differently is no conflict
    supp = offerings.parse_supplementary(lines(98, ["WELSH  228 Welsh Prose", "CourseID: 111112", "Faculty:", "Readings."])
                                         + lines(99, ["Prerequisite: MATH 1A", "CHEM     S-21 Organic Chemistry II", "CourseID: 218567"]),
                                         CFG, "b", set())
    assert supp[1].department == supp[0].department and offerings._text(supp[0].description) == "Readings.\nPrerequisite: MATH 1A"
    wrap = offerings.parse_listed(lines(5, [
        "Mathematics  1A", "Algebra (100002)", "2022 Fall (4 Credits)", "Instructor Permissions:", "None", "Enrollment Cap:", "n/a",
        "An introduction to algebra and geometry.",
        "Mathematics  1A", "Algebra (100002)", "2023 Spring (4 Credits)", "Instructor Permissions:", "None", "Enrollment Cap:", "n/a",
        "An introduction to algebra", "and geometry."]), CFG, "coi")
    m = offerings.merge(wrap, [], CFG, "x", "2022-2023")[0][0]["fields"]
    assert m["course_description_raw"] == "An introduction to algebra and geometry." and m["review_status"] == "metadata_boundaries_automated"
