"""Phase 1 edge cases (PLAN Phase 1 step 2): synthetic strings plus real-page fixtures run through the pipeline. No API."""
import json
import re
from pathlib import Path

import pytest
import yaml

from catalog_extractor import layout, pipeline
from catalog_extractor.parsers.courses import CourseParser, contact_hours, credits
from catalog_extractor.parsers.groups import GroupBuilder
from catalog_extractor.parsers.requirements import RequirementParser, total_credits

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data/raw/Auburn Catalog 2022-2023.pdf"
PROFILE = yaml.safe_load(open(ROOT / "config/profiles/default.yaml"))
FIXTURE_PAGES = sorted({111, 124, 125, 592, 593, 596, 597, 772, 773, 994, 1356, 1406, 1602, 1751, 1752, 1754, 2022, 2068, 2089, 2103,
                        *range(29, 46), 115, 116, 117, 187, 197, 236, 244, 247, 276, 331, 332, 333, 334, 335, 456, 546, 601, 640, 676,
                        775, 776, 1096, 1097, 1098, 1188, 1281, 1284, 1365, 1469, 1470, 1471, 1472, 1478, 1574, 1788, 1791, 1800,
                        1808, 1854, 1892, 1951, 1996, 2047, 2080, 2121})   # G2a regression pages added
needs_pdf = pytest.mark.skipif(not PDF.exists(), reason="catalog PDF not present (data/ is not shipped)")


@pytest.fixture(scope="module")
def run():
    # the whole catalog (about 30 s): page subsets cut programs off from their heading pages and mislead the tests
    if not PDF.exists():
        pytest.skip("catalog PDF not present (data/ is not shipped)")
    out, meta, pages, secs, courses, ledger, units, items = pipeline.run(PDF, "Auburn University", "2022-2023", write=False)
    items = [i.__dict__ for i in items]
    return {"meta": meta, "pages": pages, "courses": {c["fields"]["course_code_raw"]: c for c in courses}, "items": items, "ledger": ledger,
            "units": {u.title: u.__dict__ for u in units}, "unit_list": [u.__dict__ for u in units], "secs": secs, "course_list": courses,
            "prog_ledger": meta["program_ledger"]}


# ---- synthetic ------------------------------------------------------------------------------------------
def test_code_formats():
    rx = re.compile(rf"^{PROFILE['course_code']['pattern']}$")
    for code in ["ACCT 2301", "ACC-101", "ACCT2301", "CS 101L", "MATH 1010H", "ACCT/FIN 301", "AERO 4AA0", "GRAD 8XX0"]:
        assert rx.match(code), code


def test_credits_forms():
    v = PROFILE["credits"]["variable_words"]
    assert credits("3", v) == {"credits_min": "3", "credits_max": "3"}
    assert credits("1-3", v) == {"credits_min": "1", "credits_max": "3"}
    assert credits("1–3", v) == {"credits_min": "1", "credits_max": "3"}          # en dash
    assert credits("0", v)["credits_max"] == "0"
    assert credits("1.5", v)["credits_min"] == "1.5"                                # decimals as printed, no trailing zero
    assert credits(".67-13.34", v) == {"credits_min": "0.67", "credits_max": "13.34"}  # UNIV 4900, regression
    assert credits("Variable", v)["credits_min"] == ""
    assert re.search(PROFILE["credits"]["paren"], "(.67-13.34)")


def test_contact_hours_only_when_unique():  # G1R2-08
    lex = PROFILE["format_code"]
    h = contact_hours("LEC. 1. LAB. 3.", lex)
    assert (h["lecture_contact_hours"], h["lab_contact_hours"]) == ("1", "3")
    assert contact_hours("LEC. 1-3.", lex)["lecture_contact_hours"] == ""          # RDEV 7120 p.2068: range -> blank
    assert contact_hours("DSL/LEC. 5.", lex)["lecture_contact_hours"] == ""        # NURS 3840 p.2022: shared -> blank
    assert all(v == "" for v in contact_hours("AAB.", lex).values())
    assert contact_hours("SEM. 0.", lex)["seminar_contact_hours"] == "0"
    assert contact_hours("LEC. 2, LST. 10.", lex)["lecture_contact_hours"] == "2"  # comma form


def test_total_credits_rule():  # G1-03
    assert total_credits("Total Hours: 125") == ("125", "125")
    assert total_credits("requires a minimum of 33 semester hours") == ("33", "")  # Child Life MS p.1453
    assert total_credits("Total Hours 120-121") == ("120", "121")


# ---- real pages -----------------------------------------------------------------------------------------
@needs_pdf
def test_course_open_to_specific_majors_is_an_enrollment_notice(run):
    fields = run["courses"]["PHYS 1150"]["fields"]
    assert fields["restrictions_raw"] == "Open to non-science majors."
    assert "Open to non-science majors" not in fields["course_description_raw"]
    assert fields["description_word_count"] == "20"
    first, second = fields["course_description_spans"]
    assert first["source_block_id"] == second["source_block_id"]
    assert first["source_end"] < second["source_start"]
    assert fields["course_description_raw"][first["start"]:first["end"]].rstrip() == "Science Core."
    assert fields["course_description_raw"][second["start"]:second["end"]].startswith("Earth, the solar system")


@needs_pdf
def test_course_major_and_program_approval_notices_keep_instructional_description(run):
    hosp = run["courses"]["HOSP 3800"]["fields"]
    assert hosp["restrictions_raw"] == ("Hospitality Major only or\nDepartmental Approval. "
                                        "Must be minimum of\nJunior standing.")
    assert hosp["course_description_raw"] == "Strategic and operational issues surrounding introduction of technology in hospitality."
    assert hosp["prerequisites_raw"] == "Pr. HRMT 1010 or HOSP 1010."

    planning = run["courses"]["CPLN 6460"]["fields"]
    assert planning["restrictions_raw"] == "Program approval for non-majors\nand ABM students."
    assert planning["course_description_raw"].startswith("Basic concepts of geographic information systems")
    assert planning["course_credit_relationships_raw"] == "May count with CPLN 5460 or CPLN 6460."


@needs_pdf
def test_dept_list_and_courses_section_give_one_row(run):
    c = run["courses"]["AERO 2200"]["fields"]
    assert c["course_source_block_ids"] == ["p1751:b003"]                       # canonical = Courses of Instruction
    assert c["course_offering_unit_source_block_ids"] == ["p0593:b004"]           # department listing
    assert [(u["pdf_page"], u["department"]) for u in c["course_offering_unit_source"]] == [(540, None), (593, "Aerospace Engineering")]  # every listing
    assert c["course_offering_unit_source"][0]["section_bookmark_pdf_page"] == 537 and c["course_offering_unit_source"][0]["section_bookmark_top"]
    assert c["course_offering_department_names"] == ["Aerospace Engineering"]
    assert sum(1 for k in run["courses"] if k == "AERO 2200") == 1


@needs_pdf
def test_phys_16000_kept_verbatim_and_flagged(run):
    c = run["courses"]["AERO 2200"]
    assert c["fields"]["prerequisites_raw"] == "Pr. (ENGR 1110 or ENGR 1113) and (PHYS 1600 or PHYS\n1607)."
    assert "PHYS 16000" in c["fields"]["restrictions_raw"]                        # printed text, not a footnote glue
    assert "long_restriction_may_hold_description" in c["flags"]                  # routed to L4 for the boundary


@needs_pdf
def test_entry_fields_and_repeated_lines(run):
    f = run["courses"]["AERO 3970"]["fields"]
    assert (f["course_format_raw"], f["grading_basis_raw"], f["restrictions_raw"]) == ("AAB.", "SU.", "Departmental approval.")
    assert f["maximum_repeat_credits"] == "6"
    assert run["courses"]["UNIV 4900"]["fields"]["credits_max"] == "13.34"


@needs_pdf
def test_span_reconstruction_is_exact(run):
    by_id = {b.id: b for p in run["pages"] for b in p.blocks}
    n = 0
    for c in run["courses"].values():
        f = c["fields"]
        if f.get("course_description_raw"):
            got = "".join(by_id[s["source_block_id"]].text[s["source_start"]:s["source_end"]] for s in f["course_description_spans"])
            assert got == f["course_description_raw"], f["course_code_raw"]
            n += 1
    assert n > 50


@needs_pdf
def test_grid_across_pages_with_zero_credit_items(run):
    g = [i for i in run["items"] if i["program"] == "Curriculum in Aerospace Engineering"]
    grid = [i for i in g if i["kind"] == "grid_item"]
    assert len(grid) == 43
    comp = next(i for i in grid if i["code"] == "COMP 1200")
    assert comp["text"].endswith("and Scientists") and comp["hours"] == "2"      # wrapped line, hours in another block
    assert {i["code"]: i["hours"] for i in grid if i["code"] in ("AERO 4AA0", "UNIV 4AA0")} == {"AERO 4AA0": "0", "UNIV 4AA0": "0"}
    first = min(grid, key=lambda i: i["order"])
    assert (first["year_label"], first["term_label"], first["code"]) == ("Freshman", "Fall", "CHEM 1030")
    assert [i["hours"] for i in g if i["kind"] == "term_total"][:2] == ["16", "16"]
    assert any(i["kind"] == "total" and i["hours"] == "125" for i in g)
    assert next(i for i in grid if i["text"] == "Core History")["footnotes"] == ["1"]


@needs_pdf
def test_music_minor_twin_groups_stay_distinct(run):  # G1R-01, p.994
    rules = [i for i in run["items"] if i["pages"] == [994] and i["text"].startswith("Select from Group A or Group B")]
    assert [r["hours"] for r in rules] == ["2", "2-3"]
    assert len({(r["table"], r["order"]) for r in rules}) == 2


@needs_pdf
def test_reference_only_and_corrected_provenance(run):  # G1R-06, G1R-07
    c = run["courses"]["CIVL 6830"]
    assert c["fields"]["source_block_status"] == "reference_only" and c["fields"]["course_source_block_ids"] == []
    assert c["occurrences"][0]["block"] == "p1602:b005"
    comm = [i for i in run["items"] if "COMM 1000" in i["codes"] and i["pages"] == [773]]
    assert comm and comm[0]["blocks"] == ["p0773:b016"]                           # template cited b018 ('Junior')


@needs_pdf
def test_current_course_reference_respects_retired_numbering_policy():
    pages = [124, 125, 196, 260, 1779, 1844, 1845, 1917, 1934]
    _, _, _, _, courses, ledger, _, _ = pipeline.run(PDF, "Auburn University", "2022-2023", pages_subset=pages, write=False)
    by_code = {c["fields"]["course_code_raw"]: c for c in courses}
    current = by_code["BIOL 3101"]
    assert current["fields"]["source_block_status"] == "reference_only"
    assert current["fields"]["course_source_block_ids"] == current["fields"]["course_pdf_pages"] == []
    assert current["reference"]["owner_course"] == "HORT 7040"
    assert current["occurrences"][0]["block"] == "p1934:b010"
    assert next(r for r in ledger if r["candidate"] == "BIOL 3101")["disposition"] == "reference_only"
    for retired in ("GRAD 7016", "COUN 7406"):
        assert retired not in by_code
        assert any(r["candidate"] == retired and r["disposition"] == "excluded" for r in ledger)


def test_current_relationships_filter_history_masks_and_unresolved_aliases():
    from types import SimpleNamespace

    def make_entry(code, prerequisites="", counting=""):
        subject, number = code.split()
        b = SimpleNamespace(page=1, id="p0001:b001", text=f"{prerequisites} {counting}")
        return SimpleNamespace(code=code, subject=subject, number=number, blocks=[b], in_courses=True,
                               fields={"prerequisites_raw": prerequisites, "course_credit_relationships_raw": counting})
    entries = [
        make_entry("ENGR 1200", counting="May count either ENGR 1200 or ENGR 2201."),
        make_entry("ENGR 2300", prerequisites="Pr. ENGR 1200 or ENGR 1207."),
        make_entry("ENGR 3400", prerequisites="Pr. ENGR 6XXX."),
        make_entry("ENGR 4500", prerequisites="Pr. ENGR 1200 (formerly ENGR 1400)."),
        make_entry("ENGR 4600", prerequisites="Pr. OLD 2400."),
        make_entry("MATH 2200"),
        make_entry("ENGR 4700", prerequisites="Pr. MATH 2200 or ENGR 2200."),
        make_entry("ENGR 4800", prerequisites="Pr. ENGR 12O0."),
    ]
    observed = {entry.code for entry in entries}
    reference, rejected = pipeline.entry_relationship_references(entries, CourseParser(PROFILE),
                                                       SimpleNamespace(rules=[], honors_words=[]), observed, "sample", "2022-2023")
    single, = reference
    assert single["fields"]["course_code_raw"] == "ENGR 2201"
    assert single["reference"]["relationship"] == "credit equivalency"
    assert {row["candidate"] for row in rejected} == {"ENGR 6XXX", "OLD 2400", "ENGR 12O0"}
    assert all(row["disposition"] == "excluded" and row["block"] == "p0001:b001" for row in rejected)


@needs_pdf
def test_identity_from_metadata_not_headers():
    pages = layout.load(PDF, pages=[1, 2, 3])
    school, year = pipeline.detect_identity(PDF, pages)
    assert school == "Auburn University"


@needs_pdf
def test_ledger_accounts_for_every_head(run):
    assert {r["disposition"] for r in run["ledger"]} <= {"extracted", "duplicate", "excluded", "reference_only"}


# ---- G2a regressions (one per confirmed failure) -----------------------------------------------------------
@needs_pdf
def test_g2a_course_fields(run):
    c = {k: v["fields"] for k, v in run["courses"].items()}
    assert c["PLPA 6330"]["cross_listing_codes"] == ["ENTM 6330", "HORT 6330"]               # G2a-11, p.2047
    assert c["CHEM 1128"]["honors_flag"] == "1"                                               # G2a-13, title says HONORS
    assert c["BIOP 3391"]["course_format_raw"] == "LEC. .5. LAB. 2."                          # G2a-14, leading decimal
    assert c["MECH 5320"]["lecture_contact_hours"] == ""                                      # G2a-14, LEC printed twice
    assert c["DRDD 7950"]["grading_basis_raw"] == "SU."                                       # G2a-12, '1 CR;' follows
    assert c["INSY 8990"]["repeatable_flag"] == "1"                                           # G2a-12, final restriction
    assert c["SOWO 4920"]["prerequisites_raw"] == "Pr. SOWO 4080."                            # G2a-12, '480-hour' sentence
    assert c["FLNG 1020"]["offering_frequency_raw"] == "" and c["FLNG 1020"]["course_description_raw"]  # 'taught in the Department'
    assert "\n" in c["CTCT 4000"]["course_title_raw"]                                         # G2a-20, printed line break kept
    assert c["FISH 1110"]["course_offering_department_names"] == ["School of Fisheries, Aquaculture and Aquatic Sciences"]  # G2a-09
    assert c["BSEN 5230"]["course_offering_college_names"] == ["College of Agriculture", "Samuel Ginn College of Engineering"]  # G2a-10


@needs_pdf
def test_g2a_programs_present_and_typed(run):
    units = run["units"]
    assert "Agricultural Communications Major" in units and "Nuclear Power Generation Systems" in units           # G2a CR P1-b
    assert any("Bachelor of Computer Science (On-line)" == t for t in units)                                        # G2a-04, p.640
    assert units["Air Force Aerospace Studies"]["record_type"] == "minor"                                           # G2a CR P2-d
    msa = next(u for t, u in units.items() if t.startswith("Movement Skill Analysis"))
    assert msa["blocks"] and msa["record_type"] == "certificate"                                                    # G2a CR P1-a
    for u in units.values():                                                                                        # G2a-08
        if u["blocks"]:
            assert int(u["blocks"][-1][1:5]) == u["end_page"] and int(u["blocks"][0][1:5]) == u["start_page"]


@needs_pdf
def test_g2a_requirement_tables_and_grids(run):
    it = run["items"]
    ag = {c for i in it if i["program"] == "Agriscience Education — MEd/MS, EdS" for c in i["codes"]}
    assert {"CTCT 6050", "CTCT 6060", "CTRD 6000", "RSED 6000", "CTCT 7920"} <= ag                                # G2a-05
    cu = sorted((i for i in it if i["program"] == "Hospitality Management — Culinary Science Option" and i["kind"] == "grid_item"), key=lambda i: i["order"])
    yrs = [i["year_number"] for i in cu]
    assert yrs == sorted(yrs) and len({i["term_number"] for i in cu}) == len({(i["year_label"], i["term_label"]) for i in cu})  # G2a-06
    nu = {(i["year_label"], i["year_number"]) for i in it if i["program"] == "Curriculum in Nursing - Traditional" and i["kind"] == "grid_item"}
    assert ("Junior", 3) in nu and ("Senior", 4) in nu                                                             # G2a-06
    assert not any(i["group"].startswith("Total Hours") for i in it)                                                # totals are never headings
    assert any("or 1000 Sociology" in i["text"] for i in it if i["pages"] == [1096])                               # G2a-07, number kept
    assert any({"MATH 1120", "MATH 1130", "MATH 1150"} <= set(i["codes"]) for i in it if i["pages"] == [331])      # G2a-07
    assert all(len(i["text"]) < 60 for i in it if "BSCI 2400" in i["codes"])                                        # G2a CR P2-c, no prose
    assert any(i["kind"] == "alternative" and "CTRD 6000" in i["codes"] for i in it if i["pages"] == [1478])       # G2a CR P1-c
    core = [i for i in it if i["kind"].startswith("core_")]
    assert any(i["codes"] == ["UNIV 2710", "HONR 2717"] for i in core)                                              # G2a CR P1-d
    assert any({"BIOL 1000", "BIOL 1001"} <= set(i["codes"]) for i in core)                                         # lab bundle
    assert all(i["group"].startswith("Fine Arts") for i in core if "ARCH 2600" in i["codes"] and i["table"] < 8)  # G2a CR P1-e


@needs_pdf
def test_g2a_ledger_and_ranges(run):
    led = run["ledger"]
    assert any(r["candidate"] == "CADC 5610" and r["disposition"] == "excluded" for r in led)                     # G2a-17, p.1365
    ro = [k for k, c in run["courses"].items() if c["fields"]["source_block_status"] == "reference_only"]
    assert all(any(r["candidate"] == k for r in led) for k in ro)                                                    # every reference has a row
    assert "MILS 3000" not in run["courses"] and "MILS 4999" not in run["courses"]                                 # G2a CR P2-a, p.1284


def test_g2a_continuation_is_spatial():  # G2a-15: body text in another column never continues an entry
    from catalog_extractor.layout import Block, Line, Span
    cp = CourseParser(PROFILE)
    cp.page_height = {1: 792}
    sp = lambda t, bold=False: Span(t, 9, 16 if bold else 0, "Helvetica", (0, 0, 0, 0))
    head = Block("p0001:b001", 1, 1, (36, 640, 300, 660), "XYZ 1000 TITLE (3) LEC. 3. Introduction to the\n",
                 [Line([sp("XYZ 1000 TITLE (3)", True), sp(" LEC. 3. Introduction to the")], (36, 640, 300, 650))])
    far = Block("p0001:b002", 1, 2, (330, 100, 560, 120), "unrelated column text.\n", [Line([sp("unrelated column text.")], (330, 100, 560, 110))])
    below = Block("p0001:b003", 1, 3, (36, 662, 300, 672), "subject continued.\n", [Line([sp("subject continued.")], (36, 662, 300, 672))])
    es = cp.entries([layout.Page(1, "1", 612, 792, [head, far, below])])
    assert [b.id for b in es[0].blocks] == ["p0001:b001"]                     # 'far' breaks the chain; nothing is merged
    assert "possibly_truncated" in es[0].flags                                 # and the cut is flagged, not silent
    # G2aR-08: an entry that ends at the bottom of its column continues at the top of the next column
    low = Block("p0001:b004", 1, 4, (36, 720, 300, 740), "XYZ 2000 TITLE (3) LEC. 3. Study of the\n",
                [Line([sp("XYZ 2000 TITLE (3)", True), sp(" LEC. 3. Study of the")], (36, 720, 300, 740))])
    top = Block("p0001:b005", 1, 5, (330, 70, 560, 90), "subject in depth.\n", [Line([sp("subject in depth.")], (330, 70, 560, 90))])
    es2 = cp.entries([layout.Page(1, "1", 612, 792, [low, top])])
    assert [b.id for b in es2[0].blocks] == ["p0001:b004", "p0001:b005"] and "possibly_truncated" not in es2[0].flags


def test_g2a_alternate_head_form_and_lone_heading():  # G2a-16
    import re as _re
    cp = CourseParser(PROFILE)
    assert cp.head_suffix.match("CS 101 Introduction to Computing. 3 Credits.")
    from catalog_extractor import structure
    from catalog_extractor.layout import Block, Line, Span
    big = Span("Computer Science", 16, 16, "Helvetica-Bold", (0, 0, 0, 0))
    body = [Line([Span("body text", 9, 0, "Helvetica", (0, 0, 0, 0))], (0, 0, 0, 0))] * 5
    pg = layout.Page(1, "1", 612, 792, [Block("p0001:b000", 1, 0, (0, 0, 1, 1), "Computer Science\n", [Line([big], (0, 0, 0, 0))]),
                                        Block("p0001:b001", 1, 1, (0, 0, 1, 1), "body\n", body)])
    assert [s.title for s in structure.from_fonts([pg])] == ["Computer Science"]


def test_g2ar_several_heads_in_one_block():  # G2aR-09: each head becomes its own entry; spans index the original block
    from catalog_extractor.layout import Block, Line, Span
    cp = CourseParser(PROFILE)
    text = "CS 101 INTRO (3) LEC. 3. Basics of computing.\nCS 102 NEXT (3) LEC. 3. More computing.\n"
    blk = Block("p0001:b001", 1, 1, (36, 100, 560, 140), text, [Line([Span("CS 101 INTRO (3)", 9, 16, "Helvetica-Bold", (36, 100, 0, 0))], (36, 100, 560, 110))])
    es = [cp.parse(e) for e in cp.entries([layout.Page(1, "1", 612, 792, [blk])])]
    assert [e.code for e in es] == ["CS 101", "CS 102"]
    s = es[1].fields["course_description_spans"][0]
    assert text[s["source_start"]:s["source_end"]] == es[1].fields["course_description_raw"] == "More computing."
    m = cp.head.match("CS 999 Different Format. 3 Credits.")                  # G2aR-07: the second form is matched per block
    assert m and m["credits"] == "3"


def test_number_first_entries_take_the_subject_from_the_heading():
    """A heading 'Name (CODE)' then '2000. Title (3).' is one course. A degree abbreviation is not a subject.
    A short list number ('1.', '12.') and a number with no heading are not courses. A title-only head continues on the next
    block. Limit (review 12-11): under an active subject, a 3+ character numbered line with credits ('2023. Changes (3).') reads as a course."""
    from catalog_extractor.layout import Block, Line, Span
    cp = CourseParser(PROFILE)

    def blk(page, i, text, y, x=36):
        return Block(f"p{page:04d}:b{i:03d}", page, i, (x, y, x + 360, y + 12), text + "\n",
                     [Line([Span(text, 9, 0, "Helvetica", (0, 0, 0, 0))], (x, y, x + 360, y + 12))])

    page1 = layout.Page(1, "1", 612, 792, [
        blk(1, 1, "2000. Orphan Title (3).", 40),
        blk(1, 2, "Academic notes stay prose.", 70),
        blk(1, 3, "1. Complete one item (3).", 90),
        blk(1, 4, "12. A short rule (3).", 110),
        blk(1, 5, "Biology (BS)", 150),
        blk(1, 6, "2000. Methods (3).", 170),
        blk(1, 7, "Accounting (ACCT)", 220),
        blk(1, 8, "2000. Essentials of Accounting (3).", 240),
        blk(1, 9, "Introduces the accounting cycle.", 254),
        blk(1, 10, "2010. Principles (1-3). Two terms of practice.", 280),
    ])
    page2 = layout.Page(2, "2", 612, 792, [
        blk(2, 1, "Biology (BIOL)", 40),
        blk(2, 2, "1000. Introduction to Biology (4).", 720),
    ])
    page3 = layout.Page(3, "3", 612, 792, [
        blk(3, 1, "Cell structure and function.", 60),
        Block("p0003:b002", 3, 2, (36, 100, 396, 140),
              "Banking and Finance (FINA)\n3000. Corporate Finance (3). Capital structure.\n",
              [Line([Span("Banking and Finance (FINA)", 9, 0, "Helvetica", (0, 0, 0, 0))], (36, 100, 396, 112))]),
        blk(3, 3, "3010. Investments (3).", 160),
        Block("p0003:b004", 3, 4, (36, 200, 396, 260),
              "Theatre (THEA)\n1000. Acting I (3). Voice and movement.\n\n1010. Acting II (3). Scene work.\n",
              [Line([Span("Theatre (THEA)", 9, 0, "Helvetica", (0, 0, 0, 0))], (36, 200, 396, 212))]),
    ])
    es = [cp.parse(e) for e in cp.entries([page1, page2, page3])]
    by = {e.code: e for e in es}
    assert list(by) == ["ACCT 2000", "ACCT 2010", "BIOL 1000", "FINA 3000", "FINA 3010", "THEA 1000", "THEA 1010"]
    assert by["ACCT 2000"].fields["course_title_raw"] == "Essentials of Accounting"
    assert by["ACCT 2000"].fields["credits_min"] == "3"
    assert by["ACCT 2000"].fields["course_description_raw"] == "Introduces the accounting cycle."
    assert [b.id for b in by["ACCT 2000"].blocks] == ["p0001:b008", "p0001:b009"]
    assert by["ACCT 2010"].fields["credits_min"] == "1" and by["ACCT 2010"].fields["credits_max"] == "3"
    assert "Two terms of practice." in by["ACCT 2010"].fields["course_description_raw"]
    assert by["BIOL 1000"].fields["course_description_raw"] == "Cell structure and function."
    assert [b.id for b in by["BIOL 1000"].blocks] == ["p0002:b002", "p0003:b001"]
    assert by["FINA 3000"].fields["course_title_raw"] == "Corporate Finance"
    assert by["FINA 3000"].fields["course_description_raw"] == "Capital structure."
    assert by["FINA 3010"].subject == "FINA"
    assert by["THEA 1000"].fields["course_description_raw"] == "Voice and movement."
    assert by["THEA 1010"].fields["course_title_raw"] == "Acting II"
    assert "Voice" not in by["THEA 1010"].fields["course_description_raw"]
    heads = cp.find_heads([page1, page2, page3])
    assert {b.id for _, b in heads} == {"p0001:b008", "p0001:b010", "p0002:b002", "p0003:b002", "p0003:b003", "p0003:b004"}
    still = cp.entries([layout.Page(1, "1", 612, 792, [
        Block("p0001:b001", 1, 1, (36, 100, 400, 112), "CS 101 INTRO (3) LEC. 3. Basics.\n",
              [Line([Span("CS 101 INTRO (3)", 9, 16, "Helvetica-Bold", (0, 0, 0, 0))], (36, 100, 400, 112))])])])
    assert [e.code for e in still] == ["CS 101"]


@needs_pdf
def test_g2ar_course_regressions(run):
    c = {k: v["fields"] for k, v in run["courses"].items()}
    assert c["PSYC 7270"]["cross_listing_codes"] == []                         # G2aR-05: a credit exclusion is not a cross-listing
    assert c["PHIL 4970"]["repeatable_flag"] == "1" and c["PHIL 4970"]["maximum_repeat_credits"] == "9"   # G2aR-04, mid-description
    assert c["PSYC 7990"]["repeatable_flag"] == "1" and c["PSYC 7990"]["prerequisites_raw"] == ""          # 'Pr.,' with no code
    assert c["COUN 7110"]["course_format_raw"].startswith("DR1/LEC.")          # G2aR-06: digits in a format code
    assert c["SLHS 8920"]["internship_contact_hours"] == "" and c["SLHS 8920"]["course_format_raw"] == "INT."  # 'up to 20 hours'


@needs_pdf
def test_g2ar_fixtures_policy_allocation_terms(run):  # G2aR-10: the promised fixtures
    pol = run["meta"]["policies"]
    p111 = [x for x in pol if x["page"] == 111 and "bachelor" in x["award_levels"]]
    p1406 = [x for x in pol if x["page"] == 1406 and "master" in x["award_levels"]]
    assert p111 and p1406                                                              # residency (bachelor) vs master's rules
    assert not any("master" in x["award_levels"] for x in p111) and not any("bachelor" in x["award_levels"] for x in p1406)
    it = run["items"]
    agec = [i for i in it if 1356 in i["pages"] and "AGEC 6010" in i["codes"]]
    assert agec and agec[0]["hours"] == "3"                                            # allocation printed for this group is kept
    assert ["AGEC 5010", "replaced"] in agec[0]["mentions"] and "AGEC 5010" not in agec[0]["codes"]   # 'Replaces' is not a member
    bcs = [i for i in it if i["program"] == "Bachelor of Computer Science (On-line)" and i["kind"] == "grid_item"]
    assert {i["term_label"] for i in bcs} >= {f"Term {n}" for n in range(1, 11)}        # numbered-term plan, p.640
    assert any(i["code"] == "CPSC 1210" and i["term_number"] == 1 and i["hours"] == "3" for i in bcs)
    su = sorted((i for i in it if i["program"] == "Curriculum in Nursing - Traditional" and i["group"].startswith("Summer Admission")
                 and i["kind"] == "grid_item"), key=lambda i: i["order"])
    seniors = [i["term_number"] for i in su if i["year_label"] == "Senior"]
    juniors = [i["term_number"] for i in su if i["year_label"] == "Junior"]
    assert seniors and juniors and min(seniors) > max(juniors)                         # G2aR-02: no restart after subtotals


@needs_pdf
def test_g2ar2_round3(run):  # G2a re-check 2: Auburn data items and code-review P1/P2
    c = {k: v for k, v in run["courses"].items()}
    f = lambda k: c[k]["fields"]
    it = run["items"]
    assert any({"BIOL 3000", "BIOL 3001"} <= set(i["codes"]) for i in it if 232 in i["pages"])          # '(OR BIOL 3000 & BIOL 3001)'
    assert any({"COUN 7910", "COUN 8910"} <= set(i["codes"]) for i in it if 529 in i["pages"])          # 'COUN 7910 or COUN 8910'
    assert any("AGEC 5010" in i["codes"] for i in it if 1356 in i["pages"] and i["text"].lstrip().startswith("*"))  # marker prefix
    assert any("CHEM 7750" in i["codes"] for i in it if 1452 in i["pages"])                              # '3 Credits in CHEM 7750'
    assert "ARCH 3000" not in c and not any("INSY 6000" in i["codes"] for i in it)                       # '3000+', '6000-8999'
    assert "unfamiliar_prefix_review" in c["GEEL 1000"]["flags"]                                         # reviewed, not dropped
    assert all(len(i["text"]) < 80 for i in it if "ARCH 1420" in i["codes"] and 334 in i["pages"])     # note not appended
    assert any(i["kind"] == "note" and 334 in i["pages"] and not i["codes"] for i in it)                 # the note keeps references only
    assert f("HIST 8010")["course_description_raw"] and "three additional courses" in f("ARTS 4980")["prerequisites_raw"]
    assert "Fall, Spring." in f("SCMN 6720")["offering_frequency_raw"] and f("HOSP 7990")["repeatability_raw"].count("epeated") >= 2
    assert "May count" in f("COUN 7110")["course_credit_relationships_raw"]
    for entry in c.values():
        fields = entry["fields"]
        if "possibly_truncated" not in entry["flags"] or fields["description_complete"] == "0":
            continue
        description = fields["course_description_raw"]
        assert description.endswith((".", "?", "!"))
        suffix = fields["course_entry_raw"].partition(description)[2].strip()
        metadata = [fields[name] for name in (
            "restrictions_raw", "repeatability_raw", "course_credit_relationships_raw", "offering_frequency_raw") if fields[name]]
        assert suffix and any(suffix.startswith(value) or value.endswith(suffix) for value in metadata)
    assert "Graduate School" not in f("RSOC 7700").get("course_offering_college_names", [])           # reference, not an offering
    assert "\n" in f("FISH 2020")["course_format_raw"]                                                    # printed line break kept
    assert [o["start_page"] for o in run["units"]["Counseling Psychology — MA, PhD"]["occurrences"]] == [1643]  # physical repeat is a boundary (a verbatim occurrence since V3G2a-03)


@needs_pdf
def test_g2a_targeted(run):  # G2a targeted check regressions
    it, c, u = run["items"], run["courses"], run["units"]
    f = lambda k: c[k]["fields"]
    assert sum(1 for i in it if i["program"] == "Counseling - Minor" and i["codes"]) >= 8               # G2aT-01 rows kept
    assert {"CTCT 6050", "CTCT 7920"} <= {x for i in it if 1472 in i["pages"] for x in i["codes"]}
    assert not {"Application for Admission", "McNair Scholars", "Student Classifications"} & set(u)     # G2aT-02 no list copies
    p223 = {m[0]: m[1] for i in it if 223 in i["pages"] for m in i["mentions"]}
    assert p223.get("CSES 1000") == "prerequisite" and p223.get("CSES 2040") == "prerequisite"           # CR-P1-b roles per code
    assert not any("AVMG 3140" in i["codes"] for i in it if 912 in i["pages"] and "requisite" in i["text"])  # G2aT-03 footnote
    assert f("BSCI 5960")["offering_frequency_raw"]                                                      # 'offered only at ...'
    r = f("CADS 3970")["repeatability_raw"]
    assert r.index("aximum") > r.index("epeated")                                                        # G2aT-04 source order
    assert f("BCHE 7200")["description_observed"] == "0" and f("HIST 8010")["course_description_raw"].startswith("Selected topics")  # G2aT-05
    assert any(i["program"] == "Finance — MS" and "BUSI 7110" in i["codes"] for i in it)                 # rows moved to their true program


@needs_pdf
def test_g2a_last_targeted(run):  # G2a last targeted check: majors fixed without another gate (owner rule)
    c, it = run["courses"], run["items"]
    f = lambda k: c[k]["fields"]
    for k in ("ANSC 5700", "ARCH 4960", "CTCT 5240", "HIED 8480"):                 # G2aT2-01: run-on sentences split, descriptions kept
        assert f(k)["course_description_raw"], k
    assert f("CTCT 5240")["course_credit_relationships_raw"].lower().startswith("may count")
    assert f("CHEM 4997")["course_description_raw"] == "" and f("DRDD 8950")["course_description_raw"] == ""   # ';' fragments are not descriptions
    assert f("FISH 5725")["offering_frequency_raw"] == "Summer." and f("DRDD 7380")["offering_frequency_raw"] == ""  # G2aT2-02
    assert "Through" not in f("RSED 5130")["restrictions_raw"] and len(f("RSED 5130")["restrictions_raw"]) < 80     # G2aT2-03 no text between
    assert f("AERO 4730")["prerequisites_raw"] == "Pr. AERO 3120." and f("AERO 4730")["restrictions_raw"] == "And permission of the department."   # SYNC-01
    fn = {i["footnotes"][0]: i for i in it if i["kind"] == "footnote" and i["pages"] == [1252]}
    assert {"3", "4", "5"} <= set(fn) and "BCHE 5190" in [m[0] for m in fn["3"]["mentions"]]                       # G2aT2-04 footnotes kept
    assert not any(i["group"].startswith("Total Hours") for i in it)                                                # 'Total Hours Required: 120'


def test_v3g2a_headings_and_boundaries(run):  # V3G2a-01 (orphans), -02 (heading collisions), -12 (ownership invariant)
    import json
    import re
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
    from invariants import ownership
    u = run["units"]
    first = lambda t: u[t]["blocks"][0]
    # p.1452: the parent keeps its overview, the child its own heading and requirements; p.1449 the same with one heading printed twice
    assert first("Chemistry and Biochemistry — MS, PhD") == "p1452:b003" and first("Chemistry — MS") == "p1452:b011"
    assert first("Business (Management) — PhD") == "p1449:b001" and first("Business (Management Concentration) — PhD") == "p1449:b009"
    # p.1574: the 16 pt heading, not the 9 pt table caption; the previous program keeps its continuation row
    assert first("Movement Skill Analysis — Grad Cert") == "p1574:b003" and "p1574:b001" in u["Kinesiology — PhD"]["blocks"]
    assert "p1608:b001" in u["Pharmacology — MS"]["blocks"]   # continuation rows of p.1607 (DRDD 7340)
    assert "p1452:b001" in u["Chemical Engineering — PhD"]["blocks"]
    assert not [r for r in run["prog_ledger"] if r["disposition"] == "unresolved"]   # program ledger (was wrongly the course ledger)
    secs = {s.id: {"pos": list(s.pos), "end_pos": list(s.end_pos)} for s in run["secs"] if getattr(s, "pos", None) and getattr(s, "end_pos", None)}
    blocks = [{"id": b.id, "kind": b.kind, "page": b.page, "text": b.text} for p in run["pages"] for b in p.blocks]
    course_blocks = set(re.findall(r"p\d{4}:b\d{3}", json.dumps(run["course_list"])))
    overlaps, orphans = ownership(secs, run["unit_list"], blocks, course_blocks)
    assert not overlaps and not orphans, (len(overlaps), orphans[:5])


@needs_pdf
def test_pdf_list_links_resolve_distinct_program_headings_on_the_same_page():
    pages = [29, 30, 31, 32, 33, 34, 35, 40, 41, 43, 215, 216, 217, 640, 641, 642, 643, 1194, 1195, 1196]
    _, meta, _, _, _, _, _, _ = pipeline.run(PDF, "Auburn University", "2022-2023", pages_subset=pages, write=False)
    linked = {row["block"]: (row["unit"], row["reason"]) for row in meta["program_ledger"]
              if row["source"] == "list" and row["disposition"] == "matched"}
    expected = {
        "p0029:b028": "Crop and Soil Sciences — Science Option",
        "p0031:b018": "Curriculum in Computer Science",
        "p0033:b010": "Curriculum in Biochemistry",
        "p0035:b008": "Curriculum in Biochemistry",
        "p0035:b033": "Curriculum in Computer Science",
        "p0035:b036": "Crop and Soil Sciences — Science Option",
        "p0041:b012": "Computer Science Minor",
        "p0043:b038": "Computer Science Minor",
    }
    assert {block: linked[block] for block in expected} == {
        block: (title, "PDF link matches the kept program bookmark") for block, title in expected.items()}

def test_v3g2a_program_ids_and_reprints(run):  # V3G2a-03: items keyed by record id; verbatim reprints collapse; doubles gone
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
    from invariants import hours
    ids = {u["section_id"] for u in run["unit_list"]}
    assert all(i["program_id"] in ids for i in run["items"] if not i["kind"].startswith("core_"))
    cp = [u for u in run["unit_list"] if u["title"] == "Counseling Psychology — MA, PhD"]
    assert len(cp) == 1 and [o["start_page"] for o in cp[0]["occurrences"]] == [1643]
    assert any(r["disposition"] == "reprint_of" and r["candidate"] == "Curriculum in Food Science" for r in run["prog_ledger"])
    assert sum(r["disposition"] == "reprint_of" for r in run["prog_ledger"]) == 13
    # same title, different text: kept separate and flagged (parent overview vs child, or a copy with an added option)
    assert len([u for u in run["unit_list"] if u["title"] == "Rural Sociology — MS"]) == 2
    allow = json.load(open(Path(__file__).resolve().parents[1] / "qa" / "invariants_allowlist.json"))["source_errors"]
    _, bad = hours(run["items"], allow)
    # no doubled sums remain; what is left is V3G2a-05 (MMCB 'N or M' hours, pp.1177-1178), G2aT2-09 (p.781), V3G2a-04 text
    assert {p for _, _, _, pages in bad["term"] for p in pages[:1]} <= {1177, 1178}
    assert {p for _, _, _, pages in bad["table"] for p in pages[:1]} <= {781, 941, 1464, 1544}


def test_v3g2a_hours_totals_bold_rows(run):  # V3G2a-05: 'N or M' hours, named totals, standalone bold rows; plan labels
    it = lambda p, t: [i for i in run["items"] if i["pages"][0] == p and " ".join(i["text"].split()).startswith(t)]
    assert {i["hours"] for i in it(1177, "MATH 1620 Calculus II or 2510 Statistics for Biological")} == {"4 or 3"}
    assert "2 or 3" in [i["hours"] for i in it(1178, "MMCB Elective")] and it(1178, "BCHE 5190 Biochemistry II")[0]["text"].strip() == "BCHE 5190 Biochemistry II"
    nurs = it(1595, "NURS 7920 Primary Care Practicum")[0]["text"]
    assert "Total" not in nurs and "(360 Clinical Hours" in nurs                     # parenthetical kept, totals not absorbed
    assert {i["hours"] for i in it(1595, "Total Nurse") if i["kind"] == "total"} == {"35", "43"}
    assert " ".join(it(325, "ARCH 3700 Seminar in History and Theory")[0]["text"].split()) == "ARCH 3700 Seminar in History and Theory"
    assert it(325, "Urban & Rural Studio -- Optional")                               # its own row
    assert {i["group"] for i in it(1275, "VMED 9270 Introduction to Cytology")} == {"P2"}   # phase label heads the next plan


def test_requirement_text_uncovered_ledger_rows():
    """PLAN 3a: zero or under-half L3 coverage of printed codes gets a ledger row; a covered program gets none."""
    from types import SimpleNamespace as NS
    rp = RequirementParser(yaml.safe_load(open(Path(__file__).resolve().parents[1] / "config/profiles/default.yaml")))
    by_id = {"a": NS(kind="text", text="Students take HIST 7700 and HIST 8700."), "b": NS(kind="text", text="ENGL 1100 Composition 3"),
             "c": NS(kind="text", text="AERO 2200 and AERO 2210 and AERO 3200")}
    units = [NS(title="Zero", section_id=1, start_page=5, blocks=["a"]), NS(title="Covered", section_id=2, start_page=6, blocks=["b"]),
             NS(title="Low", section_id=3, start_page=7, blocks=["c"])]
    items = [NS(program_id=2, codes=["ENGL 1100"]), NS(program_id=3, codes=["AERO 2200"])]
    rows = {r["unit"]: r for r in pipeline.requirement_text_uncovered(units, items, by_id, rp)}
    assert set(rows) == {"Zero", "Low"} and rows["Low"]["reason"].startswith("2 of 3")
    assert all(r["disposition"] == "requirement_text_uncovered" for r in rows.values())


# ---- M1 program completeness (V3G2a-09, owner 12-03) -------------------------------------------------------------
def _outline():
    from catalog_extractor.structure import Section
    S = lambda i, lvl, t, a, par, kind="other": Section(i, lvl, t, a, a, par, [], kind)
    return [S(0, 1, "Policies", 10, None), S(1, 2, "Grades", 11, 0), S(2, 2, "Co-op Program", 12, 0),
            S(3, 1, "Undergraduate", 20, None), S(4, 2, "College of Arts", 20, 3), S(5, 3, "Departments", 21, 4),
            S(6, 3, "History", 22, 4), S(7, 4, "History — BA", 23, 6), S(8, 5, "Honors Track Details", 24, 7),
            S(9, 2, "Faculty", 30, 3), S(10, 1, "Graduate School", 40, None), S(11, 2, "Graduate Minors", 41, 10),
            S(12, 3, "Ecology", 41, 11), S(13, 3, "Entomology", 42, 11), S(14, 1, "Undergraduate Minors", 50, None, "link"),
            S(15, 2, "ABM Programs", 50, 14), S(16, 3, "Biology - ABM", 51, 15), S(17, 1, "Courses", 60, None, "courses"),
            S(18, 2, "Art - ARTS", 60, 17, "subject")]


def test_typed_list_leaves_and_hyphen_titles_are_programs():
    from catalog_extractor.parsers.programs import classify, outline_candidates
    found = {p.title: p for p in outline_candidates(_outline(), PROFILE["programs"])}
    assert found["Ecology"].record_type == "minor" and found["Entomology"].record_type == "minor"   # leaves under 'Graduate Minors'
    assert "ABM Programs" not in found and "Graduate Minors" not in found                            # a heading with children, a list heading
    assert found["Biology - ABM"].award == "ABM" and "Art - ARTS" not in found                        # spaced hyphen; subjects never
    assert classify("Financial Planning  - Undergraduate Certificate", PROFILE["programs"])[1] == ""  # predicted unchanged (12-03)
    assert classify("RN - BSN", PROFILE["programs"])[1] == "BSN"


def test_outline_dispositions_rules_adjudication_and_unresolved():
    from catalog_extractor.parsers.programs import EXCLUDED_REASONS, outline_dispositions
    secs = _outline()
    ledger = [{"source": "outline", "candidate": t, "disposition": "extracted", "section_id": i} for i, t in [(7, "History — BA"), (12, "Ecology"), (13, "Entomology"), (16, "Biology - ABM")]]
    lists = ["departments", "graduate minors", "undergraduate minors"]
    adj = {("Co-op Program", 12): {"disposition": "excluded", "reason": "non-credential program: out of 02 scope"}}
    rows = {r["section_id"]: r for r in outline_dispositions(secs, ledger, r"\b(College|School)\b", lists, adj)}
    assert set(rows) | {7, 12, 13, 16} == set(range(19))                                             # every entry exactly once
    want = {0: "information_section", 1: "information_section", 4: "organizational_unit", 5: "list_heading", 6: "organizational_unit",
            8: "program_component", 10: "organizational_unit", 11: "list_heading", 14: "cross_reference", 15: "organizational_unit",
            17: "course_section", 18: "course_section", 3: "organizational_unit"}
    for i, k in want.items():
        assert rows[i]["reason"] == EXCLUDED_REASONS[k], (i, rows[i])
    assert rows[8]["unit"] == "History — BA"
    assert rows[2]["reason"].startswith("non-credential program") and rows[2]["disposition"] == "excluded"   # owner adjudication wins
    assert rows[9]["disposition"] == "unresolved"   # 'Faculty' inside a part that holds programs: listed, never guessed


def test_adjudication_file_rules(tmp_path, monkeypatch):
    from catalog_extractor.structure import Section
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    (tmp_path / "config/adjudications").mkdir(parents=True)
    f = tmp_path / "config/adjudications/x_2022.yaml"
    secs = [Section(0, 1, "EAGLES  Program", 535, 535, None)]
    f.write_text("entries:\n  - {title: 'EAGLES Program', page: 535, disposition: excluded, reason: 'non-credential', signed: 'owner 12-03'}\n"
                 "  - {title: 'Gone', page: 9, disposition: excluded, reason: 'r', signed: 'owner'}\n")
    adj, meta = pipeline.load_adjudications("x", "2022", secs)
    assert ("EAGLES Program", 535) in adj and meta["unmatched"] == ["Gone (p.9)"] and len(meta["sha256"]) == 64
    f.write_text("entries:\n  - {title: 'A', page: 1, disposition: extracted, reason: 'r', signed: 'owner'}\n")
    with pytest.raises(ValueError):   # a missed program is fixed in code, never adjudicated
        pipeline.load_adjudications("x", "2022", secs)


@needs_pdf
def test_m1_every_outline_entry_has_one_row(run):
    from collections import Counter
    n = Counter(r["section_id"] for r in run["prog_ledger"] if r.get("section_id") not in ("", None))
    assert set(n) == {s.id for s in run["secs"]} and set(n.values()) == {1}   # D21: zero unaccounted outline entries
    assert {"Ecology", "Entomology", "Statistics", "Biological Sciences - ABM"} <= set(run["units"])
    assert run["units"]["Ecology"]["record_type"] == "minor" and run["units"]["Ecology"]["level"] == "graduate"


def test_heading_block_skips_bulleted_list_entries():   # M1 12-03: list bullet p1663:b010 before the heading at b026
    from catalog_extractor import structure
    from catalog_extractor.layout import Block
    blk = lambda n, t: Block(f"p0001:b{n:03d}", 1, n, (0, 0, 1, 1), t + "\n", [])
    pg = layout.Page(1, "1", 612, 792, [blk(1, "Graduate Minors"), blk(2, "• Agricultural Economics (GMAE)"),
                                        blk(3, "• Ecology (p. 1664)"), blk(4, "Agricultural Economics (GMAE)")])
    assert structure.heading_block(pg, "Agricultural Economics (GMAE)").number == 4
    only_bullet = layout.Page(1, "1", 612, 792, [blk(1, "Graduate Minors"), blk(2, "• Ecology (p. 1664)")])
    assert structure.heading_block(only_bullet, "Ecology") is None


def test_placeholder_codes_are_mentions_not_courses():   # M1 12-03: 'BIOL 6XXX/7XXX Eco/Evo/Devo elec.' (p.1357)
    from catalog_extractor.parsers.requirements import Item
    it = Item("Biological Sciences - ABM", "grid_item", "BIOL 6XXX/7XXX Eco/Evo/Devo elec.", codes=["BIOL 6XXX", "BIOL 7XXX", "BIOL 6100"])
    out = pipeline.placeholder_codes(it, {"BIOL 6100", "GRAD 8XX0"}, "X")
    assert out.codes == ["BIOL 6100"] and out.mentions == [["BIOL 6XXX", "placeholder"], ["BIOL 7XXX", "placeholder"]]
    assert out.text == it.text                                                              # verbatim text kept
    real = Item("p", "table_item", "GRAD 8XX0 Research", codes=["GRAD 8XX0"])
    assert pipeline.placeholder_codes(real, {"GRAD 8XX0"}, "X").codes == ["GRAD 8XX0"]       # a real entry with X stays a course


@needs_pdf
def test_m1_no_placeholder_courses(run):
    assert not [c for c in run["courses"] if "X" in c.split()[-1] and run["courses"][c]["fields"]["source_block_status"] == "reference_only"]
    assert any(r["candidate"] == "BIOL 6XXX" and r["disposition"] == "excluded" for r in run["ledger"])


def _it(kind, text, hours="", codes=(), table=1, subgroup="", group="Plan", year="", term="", alt_of=None):
    return {"kind": kind, "text": text, "hours": hours, "codes": list(codes), "table": table, "subgroup": subgroup, "group": group,
            "year_label": year, "year_number": {"Junior": 3, "Fifth Year": 5}.get(year), "term_label": term,
            "term_number": {"Fall": 1, "Spring": 2}.get(term), "alt_of": alt_of}


def test_l3_groups_tables_headings_selections_alternatives():   # M3 hybrid (owner 12-03)
    from catalog_extractor.parsers.groups import GroupBuilder
    T = "Social Science — MEd"
    items = [_it("rule", "At least 1/3 of the program shall be in teaching field courses.", subgroup="Teaching Field: 12 hours", group=T),
             _it("rule", "Select 12 hours of advisor-approved 6000-7000 level courses", "12", subgroup="Teaching Field: 12 hours", group=T),
             _it("table_item", "RSED 6000 Advanced Survey OR state-approved diversity course", "3", ["RSED 6000"], subgroup="Survey: 3 hours", group=T),
             _it("rule", "Required: 12 hours:", subgroup="Additional Courses: 15 hours", group=T),
             _it("table_item", "EDMD 7210 Integration", "3", ["EDMD 7210"], subgroup="Additional Courses: 15 hours", group=T),
             _it("table_item", "CTSE 7520 Curriculum", "3", ["CTSE 7520"], subgroup="Additional Courses: 15 hours", group=T),
             _it("rule", "Select 3 hours from the following:", "3", subgroup="Additional Courses: 15 hours", group=T),
             _it("table_item", "CTSE 7510 Research", "", ["CTSE 7510"], subgroup="Additional Courses: 15 hours", group=T),
             _it("alternative", "or CTSE 7530 Organization", "", ["CTSE 7530"], subgroup="Additional Courses: 15 hours", group=T, alt_of=7),
             _it("total", "Total Hours 30", "30", subgroup="Additional Courses: 15 hours", group=T)]
    g = GroupBuilder(PROFILE).build(items)
    by = {x["name"] or x["source"] + str(x["rule"]): x for x in g}
    assert by[T]["credits_min"] == 30 and by[T]["rule"] == [9] and by[T]["parent"] is None
    tf = by["Teaching Field: 12 hours"]   # heading + its one Select row: one group
    assert (tf["operator"], tf["credits_min"], tf["rule"], tf["prose"]) == ("choose_credits", 12, [1], [0])
    sv = by["Survey: 3 hours"]           # heading + one in-row OR: one one_of group
    assert (sv["operator"], sv["credits_min"], sv["members"], sv["parent"]) == ("one_of", 3, [2], 0)   # a peer of 'Teaching Field', not inside it
    add = by["Additional Courses: 15 hours"]
    kids = [x for x in g if x["parent"] == g.index(add)]
    assert add["credits_min"] == 15 and [k["operator"] for k in kids] == ["all", "choose_credits"]
    assert kids[0]["members"] == [4, 5] and kids[0]["credits_min"] == 12
    alt = [x for x in g if x["parent"] == g.index(kids[1])]
    assert kids[1]["credits_min"] == 3 and alt[0]["operator"] == "one_of" and alt[0]["members"] == [7, 8]   # base + its alternative


def test_l3_groups_plan_terms_selection_rows_and_row_headings():
    from catalog_extractor.parsers.groups import GroupBuilder
    items = [_it("grid_item", "ENTM 4020 Economic Entomology", "4", ["ENTM 4020"], year="Junior", term="Fall"),
             _it("grid_item", "HORT 3000 Growth", "3", ["HORT 3000"], year="Junior", term="Fall"),
             _it("alternative", "or 3040 General Entomology", "", ["ENTM 3040"], year="Junior", term="Fall", alt_of=0),
             _it("grid_item", "*Group 1 or 2", "3", year="Junior", term="Fall"),
             _it("grid_item", "Select 7 Credits in 6000-8999", "7", year="Fifth Year", term="Fall"),
             _it("term_total", "", "11", year="Fifth Year", term="Fall"),
             _it("total", "Total Hours: 21", "21")]
    g = GroupBuilder(PROFILE).build(items)
    fall = next(x for x in g if x["name"] == "Junior Fall")
    one = next(x for x in g if x["source"] == "alternative")
    assert one["members"] == [0, 2] and one["credits_min"] == 4 and fall["members"] == [1, 3]   # 'Group 1 or 2' stays a member
    fifth = next(x for x in g if x["name"] == "Fifth Year Fall")
    sel = next(x for x in g if x["source"] == "selection")
    assert fifth["credits_min"] == 11 and sel["parent"] == g.index(fifth) and (sel["operator"], sel["credits_min"]) == ("choose_credits", 7)
    rows = [_it("rule", "Select 12 hours of courses", "12", subgroup="Teaching Field: 12 hours", table=2, group="EdS"),
            _it("rule", "Survey of Special Education/Diversity Course: 3 hours", "3", subgroup="Teaching Field: 12 hours", table=2, group="EdS"),
            _it("table_item", "RSED 6000 Advanced Survey OR state-approved course", "", ["RSED 6000"], subgroup="Teaching Field: 12 hours", table=2, group="EdS"),
            _it("table_item", "CTSE 7510 Research", "3", ["CTSE 7510"], subgroup="Other: 3 hours", table=2, group="EdS")]
    g = GroupBuilder(PROFILE).build(rows)
    sv = next(x for x in g if x["name"].startswith("Survey"))   # a heading printed as a row, holding one OR row
    assert (sv["operator"], sv["credits_min"], sv["members"], sv["parent"]) == ("one_of", 3, [2], 0)   # a peer of 'Teaching Field' (12 + 3 > 12)


def test_bare_alternative_numbers_resolve_by_course_title():   # M3: 'or 3100 Plant Biology' under HORT 3000 is BIOL 3100
    from catalog_extractor.parsers.requirements import Item
    course = lambda code, title: {"fields": {"course_code_raw": code, "course_number": code.split()[1], "course_title_raw": title,
                                             "course_source_block_ids": ["b"]}}
    courses = [course("ENTM 3040", "GENERAL ENTOMOLOGY"), course("BIOL 3100", "PLANT BIOLOGY"), course("HORT 3000", "GROWTH"),
               course("ENTM 4020", "ECONOMIC ENTOMOLOGY"), course("ART 5000", "STUDIO"), course("MUS 5000", "STUDIO")]
    base = lambda c: Item("P", "grid_item", f"{c} x", codes=[c], program_id=1)
    alt = lambda t, k: Item("P", "alternative", t, program_id=1, alt_of=k)
    items = [base("ENTM 4020"), alt("or 3040 General Entomology", 0), base("HORT 3000"), alt("or 3100 Plant Biology", 2),
             alt("or 5000 Studio", 2), alt("or 3040 Soil Physics", 0)]
    out = pipeline.bare_alternatives(items, courses, PROFILE["requirements"]["alternative"])
    assert [i.codes for i in out] == [["ENTM 4020"], ["ENTM 3040"], ["HORT 3000"], ["BIOL 3100"], [], []]   # ambiguous or no title match: none


@needs_pdf
def test_m3_l3_groups_on_the_catalog(run):
    gs = pipeline.program_groups([type("U", (), u)() for u in run["unit_list"]], [type("I", (), {"__dict__": i, **i})() for i in run["items"]], PROFILE)
    hort = [g for g in gs if g["program"] == "Horticulture — ABM"]
    one = [g for g in hort if g["source"] == "alternative"]
    assert one and one[0]["credits_min"] == 4 and len(one[0]["members"]) == 2
    sse = [g for g in gs if g["program"].startswith("Social Science Education") and g["name"] == "Teaching Field: 12 hours"]
    assert sse and all(g["operator"] == "choose_credits" and g["credits_min"] == 12 for g in sse)
    survey = [g for g in gs if g["program"].startswith("Social Science Education") and g["name"].startswith("Survey of Special")]
    assert survey and all(len(g["path"]) == 2 and g["operator"] == "one_of" for g in survey)   # under the table, beside 'Teaching Field'
    assert all(g["key"].split(":")[0] == str(g["program_id"]) for g in gs)


@needs_pdf
def test_replacement_chart_and_award_stage_follow_printed_boundaries(run):
    from types import SimpleNamespace

    from catalog_extractor.assemble import _requirements, program_keys

    program = run["units"]["Horticulture — ABM"]
    pid = program["section_id"]
    items = [i for i in run["items"] if i["program_id"] == pid]
    groups = pipeline.program_groups([SimpleNamespace(**program)], [SimpleNamespace(**i) for i in items], PROFILE)
    chart, = [g for g in groups if g["source"] == "replacement_table"]
    assert chart["operator"] is None and chart["credits_min"] is None and len(chart["members"]) == 9
    assert items[int(chart["rule"][0].rsplit(":", 1)[1])]["blocks"] == ["p1374:b012"]

    ms, = [g for g in groups if g["credits_min"] == 21]
    assert ms["name"] == "Accelerated Master of Science in Horticulture"
    assert {(g["name"], g["credits_min"]) for g in groups if g["parent"] == ms["key"]} == {
        ("Fifth Year Fall", 11), ("Fifth Year Spring", 10)}
    heading_index, = [j for j, i in enumerate(items) if i["text"] == ms["name"]]
    assert items[heading_index]["kind"] == "plan_heading" and not items[heading_index]["codes"]
    assert all(f"item:{pid}:{heading_index}" not in g["members"] for g in groups)

    fall, = [i for i in items if i["text"] == "*Group 1 or 2" and i["year_label"] == "Junior" and i["term_label"] == "Fall"]
    spring, = [i for i in items if i["text"] == "*Group 1 or 2" and i["year_label"] == "Junior" and i["term_label"] == "Spring"]
    hort, = [i for i in items if i["codes"] == ["HORT 3000"]]
    assert (fall["hours"], fall["footnotes"], fall["blocks"]) == ("", ["3"], ["p1374:b035"])
    assert spring["hours"] == "3" and not spring["footnotes"]
    assert hort["text"].endswith("Development of Horticultural Plants") and hort["hours"] == "3"

    cols = ["requirement_item_raw", "requirement_operator", "course_id", "requirement_group_year_id",
            "substitution_rule_raw", "group_course_required_flag", "required_for_all_students",
            "double_counting_rule_raw", "double_counting_allowed_flag", "recommended_academic_year",
            "recommended_term_label", "requirement_group_credits_min", "parent_requirement_group_id"]
    courses = {code: run["courses"][code]["fields"] for code in ("HORT 6110", "HORT 6230")}
    blocks = {b.id: b.text for p in run["pages"] if p.number in (1374, 1375) for b in p.blocks}
    rows, _, evidence = _requirements([program], items, groups, program_keys([program], "auburn-university"),
                                      courses, {}, "auburn-university", "2022-2023", cols, "catalog", {}, block_text=blocks)
    replacement, = [r for r in rows if r["course_id"].endswith("HORT6110")]
    optional, = [r for r in rows if r["course_id"].endswith("HORT6230")]
    assert replacement["substitution_rule_raw"] == "(Replaces HORT 5110 Tree Fruit Culture)"
    assert optional["substitution_rule_raw"] == "(Replaces HORT 5230 Nursery Management)"
    for row in (replacement, optional):
        assert not row["requirement_operator"] and not row["group_course_required_flag"]
        assert row["required_for_all_students"] != "1"
    assert any(e["row_key"] == replacement["requirement_group_year_id"] and e["column"] == "substitution_rule_raw"
               and e["source_block_id"] == "p1374:b014" for e in evidence)
    cap, = [r for r in rows if r["double_counting_rule_raw"]]
    assert "up to 9 hours" in cap["double_counting_rule_raw"] and not cap["double_counting_allowed_flag"]
    assert any(e["row_key"] == cap["requirement_group_year_id"] and e["column"] == "double_counting_rule_raw"
               and e["source_block_id"] == "p1374:b010" for e in evidence)
    for term, text, hours in (("Fall", "Select 7 Credits in 6000-8999", "7"),
                              ("Spring", "Select 6 credits in 6000-8999", "6")):
        slot, = [r for r in rows if r["requirement_item_raw"] == text]
        assert slot["requirement_operator"] == "choose_credits" and slot["parent_requirement_group_id"]
        assert (slot["recommended_academic_year"], slot["recommended_term_label"], slot["requirement_group_credits_min"]) == ("5", term, hours)


def test_m7_other_catalog_title_forms():  # V3G2a-10: award and level from other catalogs' title forms
    from catalog_extractor.parsers.programs import classify, level_of, pattern
    lex = PROFILE["programs"]
    found = lambda t: any(re.search(pattern(p, lex), t, re.I) for p in lex["outline_patterns"])
    for title, award, level in [("Biology, B.S.", "B.S.", "undergraduate"), ("History, Ph.D.", "Ph.D.", "graduate"),
                                ("Biology (BS)", "BS", "undergraduate"), ("Bachelor of Science in Biology", "Bachelor of Science", "undergraduate"),
                                ("Major in History", "", ""), ("Biology — BS", "BS", "undergraduate"), ("Horticulture — ABM", "ABM", "combined")]:
        assert found(title), title
        assert classify(title, lex)[1] == award, title
        assert level_of([title], lex, award) == level, title
    for code in ("Interdisciplinary University Studies (IDSC)", "Agricultural Economics (GMAE)"):   # a code is not an award
        assert not found(code) and classify(code, lex)[1] == ""
    for fam in ("Biological Sciences — Graduate Certificate, MS, PhD", "Master of Accountancy — MAcc, Graduate Certificate"):
        assert classify(fam, lex)[1] == ""   # a family title names several awards: none is taken
    assert level_of(["Programs", "Counseling — Minor"], lex, "Minor") == ""   # 'Minor' is not a master's award
    assert level_of(["Undergraduate Minors", "X — ABM"], lex, "ABM") == "combined"   # the pathway wins over a level word
    assert level_of(["Graduate Programs in Biology", "Ecology"], lex) == "graduate"   # a level word anywhere in the path
    assert level_of(["Undergraduate", "Counseling Psychology — MA, PhD"], lex, "MA, PhD") == "graduate"   # the award wins (p.529)
    assert level_of(["Undergraduate", "Biology — BS"], lex, "BS") == "undergraduate"
    assert level_of(["Undergraduate", "X — BS, MS"], lex, "BS, MS") == "undergraduate"   # mixed awards: the heading decides


def test_m7_core_title_fallback():  # V3G2a-11
    from types import SimpleNamespace as S
    pats = PROFILE["core_section_titles"]
    gen = S(title="General Education", kind="other")
    assert pipeline.core_sections([gen, S(title="University Core Curriculum", kind="other")], pats)[0].title == "University Core Curriculum"
    assert pipeline.core_sections([gen, S(title="General Education", kind="link")], pats) == [gen]
    assert pipeline.core_sections([S(title="Admissions", kind="other")], pats) == []


@needs_pdf
def test_m7_run_routes(run):  # V3G2a-10/-11: run.json names a catalog with no program title form or no core section
    assert run["meta"]["program_route_to_l4"] == "" and run["meta"]["core_section"].startswith("Core Curriculum")
    assert run["units"]["Horticulture — ABM"]["level"] == "combined"


@needs_pdf
def test_curriculum_heading_unit_and_unlocated_section_floor(run):   # parity C3 12-06: PharmD missing, Pre-Vet senior year cut
    units = run["units"]
    ph = units["Doctor of Pharmacy Curriculum"]   # printed heading inside 'James Harrison College of Pharmacy', a leaf entry
    assert ph["blocks"][0] == "p1100:b008" and ph["end_page"] == 1101 and ph["award"] == "Doctor of Pharmacy"
    assert not any(b.startswith("p1102:") for b in ph["blocks"])   # stops before the 'Graduate Programs' list
    pv = units["Organismal Biology — Pre-Veterinary Medicine Option"]   # 'Certificates' (p.1260, heading not printed) follows 'Minors'
    assert "p1260:b010" in pv["blocks"] and "p1260:b012" not in pv["blocks"]   # 'Total Hours: 122' kept; 'Majors' is the next entry


def test_curriculum_units_rules():
    from types import SimpleNamespace as NS
    from catalog_extractor.parsers.programs import curriculum_units
    from catalog_extractor.structure import Section
    blk = lambda n, t: NS(page=5, number=n, kind="text", text=t)
    page = NS(number=5, blocks=[blk(0, "College of Pharmacy\n"), blk(1, "Doctor of Pharmacy Curriculum\n"), blk(2, "First Year\n"),
                                blk(3, "Fall\nHours\nSpring\nHours\n"), blk(4, "PYPD 9000 Orientation\n1\n"), blk(5, "Graduate Programs\n"),
                                blk(6, "Core Curriculum\n"), blk(7, "Students take the core.\n")])
    sec = lambda i, t, par=None: Section(i, 2, t, 5, 5, par, ["Undergraduate"], "other")
    s = sec(1, "College of Pharmacy")
    s.pos, s.end_pos = (5, 0), (10 ** 9, 0)
    lex = PROFILE["programs"]
    got = curriculum_units({5: page}, [s], lex, set())
    assert [(p.title, p.award, p.start_block, p.stop_at) for p in got] == [("Doctor of Pharmacy Curriculum", "Doctor of Pharmacy", 1, (5, 5))]
    assert curriculum_units({5: page}, [s], lex, {1}) == []   # an entry already holding a program
    child = sec(2, "Pharmacy Practice", 1)
    child.pos, child.end_pos = (5, 6), (10 ** 9, 0)
    assert curriculum_units({5: page}, [s, child], lex, set()) == []   # not a leaf; 'Core Curriculum' has no term grid after it


def test_program_department_is_an_ancestor():   # 12-06: 31 programs printed directly under a college had their own title as department
    from types import SimpleNamespace as NS
    sec = lambda path, title: NS(path=path, title=title)
    assert pipeline.unit_of(sec(["Undergraduate", "College of Nursing"], "RN - BSN"), PROFILE, own=False) == ("College of Nursing", "")
    assert pipeline.unit_of(sec(["Undergraduate", "College of Liberal Arts", "History"], "History — BA"), PROFILE, own=False) == ("College of Liberal Arts", "History")
    assert pipeline.unit_of(sec(["College of Liberal Arts"], "History - HIST"), PROFILE) == ("College of Liberal Arts", "History - HIST")   # course sections unchanged


def test_inline_bare_alternatives_resolved_by_title():   # owner adjudication 12-06 (p.1036, p.1079); review of 75b447c
    import dataclasses
    from catalog_extractor.pipeline import bare_alternatives, code_template, load_profile
    cfg = load_profile("default")
    req = cfg["requirements"]
    course = lambda code, title: {"fields": {"course_number": code.split()[1], "course_code_raw": code, "course_title_raw": title,
                                             "course_source_block_ids": ["b"]}}
    courses = [course("SOCY 3700", "METHODS OF SOCIAL RESEARCH"), course("ANTH 3700", "ENVIRONMENTAL ANTHROPOLOGY"),
               course("ENTM 3040", "GENERAL ENTOMOLOGY"), course("CSES 3120", "PRINCIPLES OF WEED SCIENCE")]
    @dataclasses.dataclass
    class It:
        kind: str; text: str; codes: list; code: str; alt_of: object; program_id: int
    out = bare_alternatives([It("grid_item", "ANTH 2000 Ethnographic Methods or 3700 Methods of Social Research", ["ANTH 2000"], "ANTH 2000", None, 1),
                             It("grid_item", "PLPA 3000 General Plant Pathology, 3040 General Entomology, or 3120 Principles of Weed Science", ["PLPA 3000"], "PLPA 3000", None, 1),
                             It("grid_item", "PLPA 3000 General Plant Pathology, 3040 General Entomology", ["PLPA 3000"], "PLPA 3000", None, 1),
                             It("grid_item", "ANTH 2000 Ethnographic Methods or 3700 Field Work", ["ANTH 2000"], "ANTH 2000", None, 1)],
                            courses, req["alternative"], code_template(req["inline_alternative"], cfg), code_template(req["inline_alternative_list"], cfg))
    assert out[0].codes == ["ANTH 2000", "SOCY 3700"]            # the title names the subject
    assert out[1].codes == ["PLPA 3000", "ENTM 3040", "CSES 3120"]
    assert out[2].codes == ["PLPA 3000"]                           # no 'or': a comma list alone is not read
    assert out[3].codes == ["ANTH 2000"]                           # no title match, no code


def test_requirements_heading_shares_its_block_with_the_hour_line():
    from catalog_extractor.layout import Block
    from catalog_extractor.structure import Section
    from catalog_extractor.parsers.programs import curriculum_units
    lex = PROFILE["programs"]
    dots = "." * 12
    text = f"Requirements for the Biology Major Semester Hours Refer to the core {dots} 41\n"
    heading = Block("p0001:b001", 1, 1, (0, 0, 1, 1), text, [])
    page = type("P", (), {})()
    page.number, page.blocks = 1, [heading]
    sec = Section(8, 3, "Requirements for the Biology Major", 1, 1, 7, ["College of Sciences"], kind="subject")
    sec.pos, sec.end_pos = (1, 1), (1, 99)
    units = curriculum_units({1: page}, [sec], lex, set())
    assert [u.title for u in units] == ["Requirements for the Biology Major"]
    spec = Block("p0002:b001", 2, 1, (0, 0, 1, 1), "Accounting Specialization Requirements\n", [])
    row = Block("p0002:b002", 2, 2, (0, 0, 1, 1), f"ACCT 3000 Excel {dots} 3\n", [])
    grid = Block("p0002:b003", 2, 2, (0, 0, 1, 1), "Fall Hours\n", [])
    page2 = type("P", (), {})()
    page2.number, page2.blocks = 2, [spec, row]
    sec2 = Section(9, 2, "Accounting Specialization", 2, 2, None, ["School of Business"], kind="other")
    sec2.pos, sec2.end_pos = (2, 1), (2, 99)
    units = curriculum_units({2: page2}, [sec2], lex, set())
    assert [u.title for u in units] == ["Accounting Specialization Requirements"]
    page2.blocks = [spec, grid]
    assert curriculum_units({2: page2}, [sec2], lex, set()) == []


def test_major_heading_followed_by_a_dot_leader_starts_a_program():
    from catalog_extractor.layout import Block
    from catalog_extractor.structure import Section
    from catalog_extractor.parsers.programs import curriculum_units
    lex = PROFILE["programs"]
    dots = "." * 12
    heading = Block("p0001:b001", 1, 1, (0, 0, 1, 1), "Biology Major\n", [])
    row = Block("p0001:b002", 1, 2, (0, 0, 1, 1), f"BIOL 1000 Introduction {dots} 4\n", [])
    prose = Block("p0001:b003", 1, 3, (0, 0, 1, 1), "Advisors help students choose.\n", [])
    page = type("P", (), {})()
    page.number, page.blocks = 1, [heading, row, prose]
    sec = Section(7, 2, "Biology Major", 1, 1, None, ["College of Sciences"], kind="subject")
    sec.pos, sec.end_pos = (1, 1), (1, 99)
    units = curriculum_units({1: page}, [sec], lex, set())
    assert [u.title for u in units] == ["Biology Major"]
    page.blocks = [heading, prose]
    assert curriculum_units({1: page}, [sec], lex, set()) == []


def test_dot_leader_rows_are_requirement_items():
    """'INFO 3200 Title ........ 3' is one requirement. A sentence without a dot leader is not."""
    from catalog_extractor.layout import Block
    parser = RequirementParser(PROFILE)
    dots = "." * 16
    text = f"INFO 3200 C++I {dots} 3 INFO 3560 Databases {dots} 3\nSee the advisor for electives.\n"
    block = Block("p0080:b005", 80, 5, (36, 100, 540, 140), text, [])
    items = parser.dot_leader_rows("Information Systems", [block.id], {block.id: block})
    assert [(it.code, it.hours, it.codes) for it in items] == [
        ("INFO 3200", "3", ["INFO 3200"]),
        ("INFO 3560", "3", ["INFO 3560"]),
    ]
    assert all("electives" not in it.text for it in items)
    rows = f"INFO 3100 Intro to IS 3\nINFO 3200 C++I {dots} 3\nINFO 4900 Internship {dots} 1-6\n"   # review 12-11
    items = parser.dot_leader_rows("Information Systems", [block.id], {block.id: Block(block.id, 80, 5, block.bbox, rows, [])})
    assert [(it.code, it.hours, it.codes) for it in items] == [("INFO 3200", "3", ["INFO 3200"]), ("INFO 4900", "1-6", ["INFO 4900"])]


def test_code_first_head_sharing_a_block_with_a_subject_heading():   # review 12-11: was an entry with no fields (KeyError)
    from catalog_extractor.layout import Block, Line, Span
    cp = CourseParser(PROFILE)
    for text, code, desc in (("Accounting (ACCT)\nACCT 2000 ESSENTIALS OF ACCOUNTING (3) LEC. 3. Basics of accounts.\n", "ACCT 2000", "Basics of accounts."),
                             ("Banking and Finance (FINA)\n3000. Corporate Finance (3). Capital structure.\n", "FINA 3000", "Capital structure.")):
        blk = Block("p0001:b001", 1, 1, (36, 100, 396, 140), text, [Line([Span(text.split("\n")[0], 9, 0, "Helvetica", (0, 0, 0, 0))], (36, 100, 396, 112))])
        (e,) = [cp.parse(e) for e in cp.entries([layout.Page(1, "1", 612, 792, [blk])])]
        span = e.fields["course_description_spans"][0]
        assert e.code == code and e.fields["course_pdf_pages"] and e.fields["course_description_raw"] == desc
        assert text[span["source_start"]:span["source_end"]] == desc                  # evidence indexes the printed block


def test_vertical_curriculum_year_requires_printed_courses_and_program_total():
    from catalog_extractor import pipeline

    parser = RequirementParser(pipeline.load_profile())
    text = [
        "PHAR 7000 Professional Practice 30 total hours",
        "(Practice is scheduled in Fall,",
        "Spring and Summer.)",
        "PHAR 7100 Professional Seminar 3",
        "TOTAL PROGRAM HOURS = 120",
    ]
    rows = [[(7, f"p0007:b{i:03}", 38, i, s, False, False)] for i, s in enumerate(text)]
    end, items = parser.vertical_year("Pharmacy", rows, 0, "Fourth Year", "Curriculum", 1, 12)
    assert end == len(rows)
    assert [(it.kind, it.hours, it.year_number, it.order) for it in items] == [
        ("grid_item", "30", 4, 13), ("grid_item", "3", 4, 14), ("total", "120", None, 0)
    ]
    assert items[0].text == "PHAR 7000 Professional Practice"
    assert parser.vertical_year("Pharmacy", rows[:-1], 0, "Fourth Year", "Curriculum", 1, 12) == (0, [])
    rows[1] = [(7, "p0007:b001", 38, 1, "Suggested placements", False, True)]
    assert parser.vertical_year("Pharmacy", rows, 0, "Fourth Year", "Curriculum", 1, 12) == (0, [])


def test_closed_description_is_complete_when_a_trailing_restriction_is_clipped():
    from catalog_extractor.layout import Block, Line, Page, Span

    parser = CourseParser(PROFILE)
    box = (36, 100, 560, 135)

    def fields(entry):
        head = Span("CS 101 COMPUTING (3)", 9, 16, "Helvetica-Bold", box)
        block = Block("p0001:b001", 1, 1, box, entry, [Line([head], box)])
        occurrence, = parser.entries([Page(1, "1", 612, 792, [block])])
        assert "possibly_truncated" in occurrence.flags
        return parser.parse(occurrence).fields

    complete = fields("CS 101 COMPUTING (3) LEC. 3. Covers methods used in computing. Departmental approval")
    assert complete["course_description_raw"] == "Covers methods used in computing."
    assert complete["description_complete"] == "1"
    clipped = fields("CS 101 COMPUTING (3) LEC. 3. Covers methods used in computing and")
    assert clipped["description_complete"] == "0"


def test_vertical_curriculum_numbers_after_prior_grid_alternatives(monkeypatch):
    from catalog_extractor.parsers import requirements

    parser = RequirementParser(PROFILE)

    def parsed_year(program, *_):
        prior = [requirements.Item(program, k, code, year_label="First Year", year_number=1, term_number=1, table=1)
                 for k, code in (("grid_item", "PHAR 1000"), ("alternative", "or PHAR 1100"), ("grid_item", "PHAR 1200"))]
        return 2, prior

    def span(text, row, x=38):
        return 7, f"p0007:b{row:03}", x, row, text, False, False

    rows = [[span("First Year", 0)], [span("Fall", 1), span("Hours", 1, 200)], [span("Second Year", 2)],
            [span("PHAR 7100 Professional Seminar 3", 3)], [span("PHAR 7200 Clinical Practice 6", 4)],
            [span("TOTAL PROGRAM HOURS = 120", 5)]]
    monkeypatch.setattr(requirements, "unit_spans", lambda *_: [s for row in rows for s in row])
    monkeypatch.setattr(requirements, "rows", lambda _: rows)
    monkeypatch.setattr(parser, "grid", parsed_year)
    items = parser.parse("Pharmacy", [], {})
    assert [it.order for it in items if it.kind in ("grid_item", "alternative")] == [1, 2, 3, 4, 5]


@needs_pdf
def test_g3_course_boundaries_preserve_instruction_and_separate_administration(run):
    courses = {k: c["fields"] for k, c in run["courses"].items()}
    assert courses["HIST 4950"]["course_description_raw"] == "Writing an original paper based on research in primary source materials."
    assert courses["AGEC 7960"]["description_word_count"] == "10"
    assert courses["FORY 7910"]["offering_frequency_raw"] == "Fall, Spring, and Summer."
    assert courses["HORP 7520"]["restrictions_raw"].startswith("Enrollment in")
    assert courses["HORP 7520"]["course_description_raw"].startswith("Introduction")
    assert courses["JRNL 4470"]["restrictions_raw"].startswith("Declared major")
    assert courses["VBMS 7760"]["restrictions_raw"].startswith("Enrolled in")
    assert courses["VMED 9310"]["restrictions_raw"].startswith("Current standing")


@needs_pdf
def test_g3_non_thesis_option_continues_the_printed_credit_table(run):
    items = [it for it in run["items"] if it["program"] == "Mechanical Engineering — MS"]
    select = next(it for it in items if it["text"] == "Select 21 Credits in MECH 6000-8999")
    thesis = next(it for it in items if it["codes"] == ["MECH 7990"])
    assert "Non Thesis Option" in select["group"]
    assert select["table"] != thesis["table"] and select["hours"] == "21"


def test_repeat_credit_value_preserves_significant_digits():
    from catalog_extractor.parsers.courses import repeat_credit_value

    assert repeat_credit_value("13.34") == "13.34"
    assert repeat_credit_value(".67500001") == "0.67500001"
    assert repeat_credit_value("6.00") == "6"


@needs_pdf
def test_g3_parenthetical_online_thesis_option_has_a_source_only_course_reference(run):
    course = run["courses"]["AERO 7996"]
    assert course["fields"]["source_block_status"] == "reference_only"
    assert course["fields"].get("course_description_raw", "") == ""
    assert course["occurrences"][0]["block"] == "p1425:b027"


@needs_pdf
def test_linked_certificate_uses_printed_heading_and_contiguous_credit_lists(run):
    title = "Certificate — Geographic Information Systems (GIS)"
    program = run["units"][title]
    assert (program["level"], program["record_type"], program["award"]) == ("undergraduate", "certificate", "Certificate")
    assert program["section_id"] > max(section.id for section in run["secs"])
    assert program["blocks"] == [f"p1260:b{n:03d}" for n in range(14, 29)]
    assert run["units"]["Organismal Biology — Pre-Veterinary Medicine Option"]["blocks"][-1] == "p1260:b011"
    links = [row for row in run["prog_ledger"] if row["unit"] == title and row["source"] == "list"]
    assert {row["block"] for row in links if row["disposition"] == "matched"} == {"p1117:b009", "p1204:b017"}
    items = [item for item in run["items"] if item["program_id"] == program["section_id"]]
    assert [(item["hours"], item["blocks"]) for item in items if item["kind"] == "total"] == [("17-18", ["p1260:b016"])]
    credits = {item["code"]: item["hours"] for item in items if item["code"]}
    assert credits == {"GEOG 5830": "4", "GEOG 5820": "4", "GEOG 5880": "3", "GEOG 3810": "4",
                       "BSEN 5220": "3", "FORY 5480": "2", "CPLN 5460": "3", "GEOG 5850": "3",
                       "GEOG 5700": "3", "GEOL 5100": "3"}
    groups = GroupBuilder(PROFILE).build(items)
    assert [(g["operator"], g["credits_min"], g["credits_max"], len(g["members"])) for g in groups] == [
        ("all", 15, 15, 4), ("choose_credits", 2, None, 6)]
