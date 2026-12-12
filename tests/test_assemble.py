"""Assembly writes the template columns from parser and L4 values, and checks its own joins."""
import json
from pathlib import Path

from catalog_extractor.assemble import build, cell, group_id, one_decimal, problems, program_keys

ROOT = Path(__file__).resolve().parents[1]


def test_cells_stay_blank_and_compact():
    assert cell(None) == "" and cell("") == "" and cell([]) == "[]"
    assert cell(["a", "b"]) == '["a","b"]'
    assert cell(3.0) == "3" and cell(1.5) == "1.5"
    assert one_decimal("3") == "3.0" and one_decimal(1.5) == "1.5"
    assert one_decimal("1-3") == "" and one_decimal("") == "" and one_decimal(None) == ""


def test_description_heading_and_credit_unit_require_printed_scope():
    import re

    from catalog_extractor.assemble import _program_description_heading, _stated_program_credit_unit, _words
    from catalog_extractor.pipeline import load_profile

    parent = "Food Systems — MS, PhD"
    program = {"section_id": 2, "path": [parent], "blocks": ["p0001:b003", "p0001:b004"],
               "level": "graduate", "award": "PhD"}
    titles = {1: (parent, "p0001:b001", "degree", parent, "MS, PhD")}
    owners = {"p0001:b002": 1, "p0001:b004": 2}
    fields = {"degree_description_raw": "The program supports advanced research."}
    sources = {"degree_description_raw": ["p0001:b002"]}
    _program_description_heading(program, fields, sources, owners, titles)
    assert fields["description_source_heading_raw"] == parent and fields["description_scope"] == "shared"
    assert sources["description_source_heading_raw"] == ["p0001:b001"]
    unrelated = {"degree_description_raw": fields["degree_description_raw"]}
    _program_description_heading({**program, "path": []}, unrelated, sources.copy(), owners, titles)
    assert "description_scope" not in unrelated
    own = {**program, "section_id": 1}
    shared = {"degree_description_raw": "Graduate study leads to the MS and PhD degrees."}
    _program_description_heading(own, shared, {"degree_description_raw": ["p0001:b002"]}, owners, titles, _words())
    assert shared["description_scope"] == "shared"

    cfg = load_profile("default")["programs"]
    pattern = re.compile(cfg["stated_program_credit_unit"])
    text = {"p0001:b004": "The PhD degree requires a minimum of 60 semester credit hours beyond the bachelor’s degree."}
    assert _stated_program_credit_unit(program, text, pattern) == ("semester credit hours", ["p0001:b004"])
    assert _stated_program_credit_unit({**program, "award": "MS, PhD"}, text, pattern) == ("", [])
    assert _stated_program_credit_unit(program, {"p0001:b004": "Admission requires 60 semester credit hours."}, pattern) == ("", [])


def test_shared_description_heading_requires_the_exact_containing_outline_section():
    from catalog_extractor.assemble import _section_description_heading

    p = {"path": ["College", "Earth Sciences"]}
    headings = {"College": [("p0001:b001", "p0005:b001", "College")],
                "Earth Sciences": [("p0002:b001", "p0003:b001", "Earth Sciences"),
                                   ("p0004:b001", "p0005:b001", "Earth Sciences")]}
    fields = {"degree_description_raw": "The department describes its programs here."}
    source = {"degree_description_raw": ["p0002:b012"]}
    _section_description_heading(p, fields, source, headings)
    assert fields["description_scope"] == "shared"
    assert fields["description_source_heading_raw"] == "Earth Sciences"
    assert source["description_source_heading_raw"] == ["p0002:b001"]
    unrelated = {}
    _section_description_heading(p, unrelated, {"degree_description_raw": ["p0007:b001"]}, headings)
    assert not unrelated


def test_printed_program_heading_accepts_precise_first_block_aliases():
    from catalog_extractor.assemble import _program_heading, _words

    title = "Data Modeling — Graduate Certificate"
    p = {"title": title, "blocks": ["p0001:b001", "p0001:b002"]}
    actual = "Data Modeling for Operations — Graduate Certificate"
    blocks = {"p0001:b001": actual, "p0001:b002": "The certificate offers training in modeling."}
    assert _program_heading(p, blocks, _words()) == (actual, "p0001:b001")
    assert _program_heading(p, {**blocks, "p0001:b001": "Data Modeling for Operations — MS"}, _words()) == ("", "")
    assert _program_heading(p, {**blocks, "p0001:b001": "Unrelated Program — Graduate Certificate"}, _words()) == ("", "")


def test_mixed_certificate_and_degree_keep_their_own_fields_and_evidence():
    from catalog_extractor.assemble import _mixed_award_sections, _words, award_plan, split_02

    w = _words()
    title = "Food Systems — Graduate Certificate, MS"
    book = {"p0001:b001": title, "p0001:b002": "Food Systems — MS",
            "p0001:b003": "The Master of Science prepares students for research.",
            "p0001:b004": "The program will consist of 30 credit hours.",
            "p0001:b005": "Food Systems — Graduate Certificate", "p0001:b006": "Total Hours 18"}
    p = {"section_id": 1, "title": title, "record_type": "certificate", "level": "graduate", "blocks": list(book)}
    old, new, year = "school:graduate:food-systems-graduate-certificate-ms:certificate", "school:graduate:food-systems:ms", "year"
    row = {"degree_title_raw": title, "school_id": "school", "degree_level": "graduate", "degree_id": old,
           "degree_year_id": f"{old}:{year}", "program_family_id": old, "parent_degree_id": "", "award_abbreviation": "",
           "degree_source_block_ids": json.dumps(list(book)), "degree_description_raw": book["p0001:b003"],
           "program_requirements_raw": f'{book["p0001:b004"]}\n{book["p0001:b006"]}'}
    ev = [{"table": "02", "row_key": row["degree_year_id"], "column": col, "source_block_id": b}
          for col, b in (("degree_description_raw", "p0001:b003"), ("program_requirements_raw", "p0001:b004"),
                         ("program_requirements_raw", "p0001:b006"))]
    plan, _ = award_plan([row], [p], {1: old}, book, w)
    assert len(plan[old]) == 2 and {n for _, n in plan[old]} == {old, new}
    items = {1: [{"kind": "total", "hours": "18", "blocks": ["p0001:b006"]}]}
    rows, evidence = split_02([row], ev, plan, {old: p}, year, w, book, "document", items)
    ms, cert = rows
    assert ms["program_record_type"] == "degree" and ms["degree_description_raw"] == book["p0001:b003"]
    assert ms["description_source_heading_raw"] == book["p0001:b002"] and ms["total_required_credits_min"] == "30"
    assert cert["program_record_type"] == "certificate" and cert["degree_description_raw"] == ""
    assert cert["degree_level_detail"] == "certificate" and ms["degree_level_detail"] == "masters"
    assert cert["total_required_credits_min"] == "18"
    assert {(e["row_key"], e["source_block_id"]) for e in evidence if e["column"] == "degree_description_raw"} == {(f"{new}:{year}", "p0001:b003")}
    assert not _mixed_award_sections(p, {**book, "p0001:b005": "Certificate program"}, w)


def test_paired_elective_choices_replace_only_the_exact_flattened_note():
    from catalog_extractor.assemble import _paired_elective_groups, _words

    note = {"kind": "footnote", "text": "Select one Agriculture Elective from Group I and one from Group II below: "
            "(Group I- Animal Sciences) ANSC 1000, or POUL 1000 (Group II- Plant Sciences) CSES 1000 or HORT 2010",
            "table": 1, "footnotes": ["2"], "blocks": ["p0209:b001"], "pages": [209]}
    slot = {"kind": "grid_item", "text": "Agricultural Elective", "table": 1, "footnotes": ["2,4"], "codes": [],
            "group": "Curriculum in Agriculture"}
    indexed = {"item:1:1": slot, "item:1:2": slot, "item:1:3": note}
    codes = {"ANSC 1000", "POUL 1000", "CSES 1000", "HORT 2010"}
    flat = {"key": "1:N1", "l4_items": [{"source": "item:1:3", "codes": sorted(codes)}],
            "overlay": {"requirement_operator": "all"}}
    words = _words()
    groups, consumed = _paired_elective_groups([flat], list(indexed), indexed, codes, words)
    assert consumed == {"item:1:3"} and len(groups) == 3
    parent, first, second = groups
    assert parent["operator"] == "all" and "members" not in parent
    for group, menu in ((first, {"ANSC 1000", "POUL 1000"}), (second, {"CSES 1000", "HORT 2010"})):
        assert group["parent"] == parent["key"] and group["operator"] == "one_of"
        assert group["count_min"] == group["count_max"] == 1
        assert {indexed[ref]["codes"][0] for ref in group["members"]} == menu
    blocked, consumed = _paired_elective_groups([flat, {"key": "child", "parent": flat["key"]}],
                                               ["item:1:1", "item:1:2", "item:1:3"], indexed, codes, words)
    assert len(blocked) == 2 and not consumed


def test_accelerated_credit_policy_keeps_local_cap_and_marked_substitutions_scoped():
    from catalog_extractor.assemble import _apply_abm_conditions, _words
    from catalog_extractor.catalog_facts import accelerated_credit_policy
    from catalog_extractor.pipeline import load_profile

    heading = "Accelerated Bachelor’s/Master’s Degree Plan"
    progress = "Students must earn the bachelor’s degree and meet departmental admission criteria to be fully admitted into the graduate program."
    performance = ("Students earning a B or higher in a graduate course can apply the course credit toward the undergraduate and graduate degree "
                   "(if admitted to the graduate program). A passing grade less than a B cannot count towards the graduate degree but may "
                   "count toward the undergraduate degree if allowed by the degree program.")
    blocks = {f"p0002:b{i:03d}": {"text": text, "page": 2, "kind": "text"}
              for i, text in enumerate((heading, progress, "Performance Expectations", performance))}
    blocks["p0001:b000"] = {"text": heading, "page": 1, "kind": "text"}
    cfg = load_profile("default")["catalog_facts"]
    policy = accelerated_credit_policy(blocks, [{"title": "Graduate School", "pos": [2, 0], "end_pos": [3, 0]}], cfg)
    assert policy == ("p0002:b001", "p0002:b003")
    note = ("Courses marked with an asterisk are those that can be substituted by graduate level courses by students enrolled in the ABM program "
            "to meet nine undergraduate hours during their junior and senior year and nine graduate hours to be used toward their graduate degree.")
    local = {"p0001:b003": note, **{b: d["text"] for b, d in blocks.items()}}
    local_cap = "The ABM program allows these exceptional students to count up to 9 hours."
    items = {"cap": {"kind": "shared_credit_rule", "text": local_cap},
             "marked": {"kind": "grid_item", "blocks": ["p0001:b004"], "text": "*HORT 1000", "year_label": "Junior"},
             "plain": {"kind": "grid_item", "blocks": ["p0001:b005"], "text": "HORT 1001", "year_label": "Junior"},
             "stage": {"kind": "plan_heading", "blocks": ["p0001:b006"]},
             "later": {"kind": "grid_item", "blocks": ["p0001:b007"], "text": "*HORT 5000", "year_label": "Fifth Year"}}
    groups = [{"source": "shared_credit", "rule": ["cap"]}]
    earned_note = _apply_abm_conditions({"blocks": ["p0001:b003"]}, groups, list(items), items, local, policy, _words())
    overlay = groups[0]["overlay"]
    assert overlay["double_counting_allowed_flag"] == 1
    assert overlay["double_counting_rule_raw"] == f"{local_cap}\n{performance}"
    assert overlay["requirement_condition_raw"] == f"{progress}\n{performance}"
    assert items["marked"]["substitution_raw"] == note and items["marked"]["substitution_source"] == "p0001:b003"
    assert all("substitution_raw" not in items[key] for key in ("plain", "later"))
    assert earned_note == ("p0001:b003", note, {"marked"})


def test_abm_substitution_group_requires_every_mark_to_share_one_plan():
    from catalog_extractor.assemble import _abm_substitution_group

    note = "p0001:b003"
    text = "Printed rule with\na line break."
    items = {"a": {"table": 2}, "b": {"table": 2}, "previous": {"text": text}}
    plan = {"key": "plan", "source": "table", "path": ["Plan"]}
    term_a = {"key": "a-term", "source": "term", "parent": "plan", "members": ["a"]}
    term_b = {"key": "b-term", "source": "term", "parent": "plan", "members": []}
    choice = {"key": "b-choice", "source": "selection", "parent": "b-term", "members": ["b"]}
    groups = [plan, term_a, term_b, choice]
    substitution = (note, text, {"a", "b"})
    result = _abm_substitution_group(groups, items, substitution)
    assert result["parent"] == "plan" and result["operator"] == "rule_only" and not result.get("members")
    assert result["export_anchor"] == (1, note)
    assert result["overlay"] == {"requirement_rule_raw": text}
    assert result["overlay_sources"] == {"requirement_rule_raw": [note]}
    assert not _abm_substitution_group([*groups, result], items, substitution)
    assert not _abm_substitution_group([*groups, {"key": "previous", "rule": ["previous"]}], items, substitution)
    duplicate = {"key": "prior", "overlay": {"substitution_rule_raw": "Printed rule with a line break."}}
    assert not _abm_substitution_group([*groups, duplicate], items, substitution)
    assert not _abm_substitution_group(groups[:-1], items, substitution)
    assert not _abm_substitution_group(groups, {**items, "b": {"table": 3}}, substitution)
    other = {"key": "other", "source": "table"}
    split_scope = [plan, other, term_a, {**term_b, "parent": "other"}, choice]
    assert not _abm_substitution_group(split_scope, items, substitution)


def test_accelerated_admission_policy_keeps_the_numbered_application_and_stops_at_the_advisory():
    from catalog_extractor.catalog_facts import accelerated_admission_policy
    from catalog_extractor.pipeline import load_profile

    passages = (
        "Admission Criteria",
        "To be considered for admission, students must apply on time.",
        "Progression rule.",
        "Admission Procedures",
        "Students must submit an application with materials including:",
        "1. A transcript.",
        "2. A statement.",
        "Students in the Honors College remain eligible to graduate with Honors.",
        "Performance Expectations",
        "Performance rule.",
    )
    ids = [f"p0002:b{i:03d}" for i in range(len(passages))]
    blocks = {b: {"text": text, "page": 2, "kind": "text"} for b, text in zip(ids, passages)}
    sections = [{"title": "Graduate School", "pos": [2, 0], "end_pos": [3, 0]}]
    cfg = load_profile()["catalog_facts"]
    anchors = (ids[2], ids[9])
    assert accelerated_admission_policy(blocks, sections, cfg, anchors) == ("\n".join(passages[:7]), ids[:7])
    for index, value in [(0, "Other Criteria"), (3, "Other Procedures"), (6, "3. A statement."),
                         (7, "This additional form is required."), (8, "Another Heading")]:
        altered = {**blocks, ids[index]: {**blocks[ids[index]], "text": value}}
        assert accelerated_admission_policy(altered, sections, cfg, anchors) == ("", [])
    assert accelerated_admission_policy(blocks, [], cfg, anchors) == ("", [])


def test_description_repair_and_experience_keep_only_supported_source_text():
    import re

    from catalog_extractor.assemble import _description_openings, _program_field_scope, _repair_description, _required_program_experience, _words
    from catalog_extractor.pipeline import load_profile

    cfg = load_profile("default")["programs"]
    title = "Coastal Studies — MS"
    directory = title + " (https://example.edu/catalog/)"
    opening = "The Coastal Studies degree offers advanced field training."
    footnote = "1 Consult the college for university core requirements."
    book = {"p0001:b001": directory, "p0001:b002": opening, "p0001:b003": footnote,
            "p0001:b004": "CS 6100\nPracticum\n3"}
    program = {"title": title, "blocks": list(book)}
    fields = {"degree_description_raw": f"{directory} {opening}"}
    sources = {"degree_description_raw": ["p0001:b001", "p0001:b002"]}
    _repair_description(program, fields, sources, book, [], {})
    assert fields["degree_description_raw"] == opening and sources["degree_description_raw"] == ["p0001:b002"]
    fields = {"degree_description_raw": footnote}
    sources = {"degree_description_raw": ["p0001:b003"]}
    _repair_description(program, fields, sources, book, [{"kind": "footnote", "blocks": ["p0001:b003"]}], {})
    assert not fields and not sources
    headings = {"p0001:b002": "Coastal Studies — MS", "p0001:b003": "Coastal Studies — PhD"}
    fields = {"degree_description_raw": " ".join(headings.values())}
    sources = {"degree_description_raw": list(headings)}
    _repair_description(program, fields, sources, headings, [], {}, _words())
    assert not fields and not sources
    candidates = _description_openings(book, re.compile(cfg["named_degree_opening"]))
    assert candidates["coastal studies"] == [(opening, "p0001:b002")]
    body = f"{opening}\nThe program prepares students for public service."
    other = "The Inland Studies program provides training in agriculture."
    candidates = _description_openings({"p0001:b002": f"{body} {other}\n\n{footnote}"},
                                      re.compile(cfg["named_degree_opening"]))
    assert candidates == {"coastal studies": [(body, "p0001:b002")], "inland studies": [(other, "p0001:b002")]}

    fields = ("stated_experiential_requirement_raw",)
    programs = [{"degree_id": name, "degree_year_id": name + ":year", **dict.fromkeys(fields, "")} for name in ("fixed", "option")]
    required = {"degree_id": "fixed", "course_id": "CS6100", "required_for_all_students": "1", "group_course_required_flag": "1",
                "requirement_item_raw": "CS 6100 Practicum", "requirement_source_block_ids": '["p0001:b004"]'}
    choices = {**required, "degree_id": "option", "required_for_all_students": "0"}
    course = {"course_id": "CS6100", "course_code_raw": "CS 6100", "course_title_raw": "Practicum"}
    evidence = _required_program_experience(programs, [required, choices], [course], book,
                                            re.compile(cfg["required_experiential_course"]), "catalog")
    assert all(programs[0][f] == book["p0001:b004"] and not programs[1][f] for f in fields)
    assert {(e["column"], e["source_block_id"]) for e in evidence} == {(f, "p0001:b004") for f in fields}
    patterns = {key: re.compile(cfg[key]) for key in ("program_catalog_table_header", "program_enrollment_only")}
    selected = {"program_catalog_rights_policy_raw": "Fall Hours Spring Hours",
                "residency_requirement_raw": "Doctoral students must enroll each semester during their program."}
    clean, _ = _program_field_scope(selected, {}, {}, {}, _words(), patterns, {})
    assert clean == {}
    explicit = {"residency_requirement_raw": "Students must enroll each semester. Twelve credit hours must be completed in residence."}
    clean, _ = _program_field_scope(explicit, {}, {}, {}, _words(), patterns, {})
    assert clean == explicit


def test_explicit_department_and_program_policy_cite_only_applicable_prose():
    import re

    from catalog_extractor.assemble import _explicit_department_description, _own_policy_sections, _printed_college, _words
    from catalog_extractor.pipeline import load_profile

    profile = load_profile("default")
    cfg = profile["programs"]
    words = _words(profile)
    geology = "The curriculum in geology provides a background in the geosciences."
    geography = "The curriculum in geography provides an introduction to mapping."
    graduation = "Students must complete thirty hours and pass a comprehensive examination."
    book = {"p0001:b001": geology, "p0001:b002": geography, "p0002:b001": "Graduation Requirements",
            "p0002:b002": graduation,
            "p0003:b001": "The Auburn University Harrison College of Pharmacy o#ers graduate programs with Medicinal Chemistry."}
    program = {"title": "Curriculum in Geology — Earth System Science Option", "level": "undergraduate",
               "award": "BS", "blocks": ["p0002:b001", "p0002:b002"]}
    pat = {"department_curriculum_opening": re.compile(cfg["department_curriculum_opening"])}
    fields = {"department_description_raw": f"{geology}\n{geography}"}
    sources = {"department_description_raw": ["p0001:b001", "p0001:b002"]}
    assert _explicit_department_description(program, fields, sources, book, pat, words) == (geology, ["p0001:b001"])
    applied = "The Department of Mathematics offers degree curricula in Applied Mathematics."
    listing = {"department_program_listing": re.compile(cfg["department_program_listing"])}
    assert _explicit_department_description({"title": "Curriculum in Mathematics"}, {"department_description_raw": applied},
                                            {"department_description_raw": ["p0001:b003"]}, {"p0001:b003": applied}, listing, words) == ("", [])
    headings = cfg["exact_program_policy_headings"]
    assert _own_policy_sections(program, headings, book, []) == {"program_graduation_requirements_raw": (graduation, ["p0002:b002"])}
    assert _own_policy_sections({**program, "award": "MS, PhD"}, headings, book, []) == {}
    college = re.compile(cfg["printed_college_offering"])
    assert _printed_college({"title": "Medicinal Chemistry — PhD", "blocks": ["p0003:b001"]},
                            book, college, "auburn-university", words) == ("Harrison College of Pharmacy", ["p0003:b001"])
    assert _printed_college({"title": "Engineering — PhD", "blocks": ["p0003:b001"]},
                            book, college, "auburn-university", words) == ("", [])


def test_group_id_keeps_same_heading_distinct():
    a = group_id("auburn-university:undergraduate:music:minor", "doc", 994, "p0994:b002", "9:1", "")
    b = group_id("auburn-university:undergraduate:music:minor", "doc", 994, "p0994:b002", "9:2", "")
    assert a != b
    assert a.rsplit(":", 1)[-1] != b.rsplit(":", 1)[-1]
    assert len(a.rsplit(":", 1)[-1]) == 16


def test_program_keys_follow_the_id_rule():
    programs = [
        {"title": "Aerospace Engineering — ABM", "record_type": "degree", "award": "ABM", "level": "combined", "section_id": 1},
        {"title": "Agribusiness Minor", "record_type": "minor", "award": "", "level": "undergraduate", "section_id": 2},
        {"title": "Biology — MS", "record_type": "degree", "award": "MS", "level": "graduate", "section_id": 3},
        {"title": "Biology — MS", "record_type": "degree", "award": "MS", "level": "graduate", "section_id": 4},
    ]
    keys = program_keys(programs, "auburn-university")
    assert keys[1] == "auburn-university:combined:aerospace-engineering:award-unstated"
    assert keys[2] == "auburn-university:undergraduate:agribusiness-minor:minor"
    assert keys[3] == "auburn-university:graduate:biology:ms"
    assert keys[4] == "auburn-university:graduate:biology:ms:s4"
    tracks = [
        {"title": "BFA Curriculum in Theatre — Design/Technology", "record_type": "degree", "award": "", "level": "undergraduate", "section_id": 5},
        {"title": "BFA Curriculum in Theatre — Performance", "record_type": "degree", "award": "", "level": "undergraduate", "section_id": 6},
    ]
    track_ids = program_keys(tracks, "auburn-university")
    assert track_ids[5] != track_ids[6]
    assert ":s" not in track_ids[5] and ":s" not in track_ids[6]


def _write(dir, name, rows):
    with open(dir / name, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def test_joins_and_a_failed_l4_value_is_dropped(tmp_path):
    det, l4 = tmp_path / "det", tmp_path / "l4"
    det.mkdir()
    l4.mkdir()
    (det / "run.json").write_text(json.dumps({
        "school": "Auburn University", "year": "2022-2023", "profile": "default", "pdf": ""}))
    _write(det, "courses.jsonl", [{"fields": {
        "course_code_raw": "AGEC 1000", "course_title_raw": "GLOBAL ISSUES",
        "course_year_id": "auburn-university:AGEC1000:2022-2023", "course_id": "auburn-university:AGEC1000",
        "school_year_id": "auburn-university:2022-2023", "school_id": "auburn-university", "catalog_year": "2022-2023",
        "credits_min": 3, "course_description_spans": [], "course_description_raw": "From the catalog.",
    }, "flags": [], "occurrences": []}])
    _write(det, "programs.jsonl", [{"title": "Agribusiness Minor", "record_type": "minor", "award": "",
                                    "level": "undergraduate", "start_page": 207, "end_page": 207, "section_id": 77,
                                    "path": ["Undergraduate", "College of Agriculture", "Department of Economics"],
                                    "blocks": ["p0207:b010"], "list_refs": [], "occurrences": []}])
    _write(det, "req_items.jsonl", [
        {"kind": "table_item", "text": "AGEC 1000 Agribusiness Marketing", "hours": "3", "codes": ["AGEC 1000"],
         "blocks": ["p0207:b013"], "pages": [207], "group": "Agribusiness Minor", "order": 1, "program_id": 77,
         "footnotes": [], "year_number": None, "term_number": None, "term_label": ""},
        {"kind": "rule", "text": "Select 15 hours.", "hours": "", "codes": [], "blocks": ["p0207:b012"],
         "pages": [207], "group": "Agribusiness Minor", "order": 2, "program_id": 77, "footnotes": [],
         "year_number": None, "term_number": None, "term_label": ""},
    ])
    _write(det, "groups.jsonl", [{"key": "77:1", "program_id": 77, "source": "table", "name": "Agribusiness Minor",
                                  "path": ["Agribusiness Minor"], "parent": None, "operator": "all",
                                  "credits_min": 15, "credits_max": 15, "count_min": None, "count_max": None,
                                  "rule": ["item:77:1"], "members": ["item:77:0"], "prose": []}])
    (l4 / "results_course.json").write_text(json.dumps({
        "AGEC 1000": {"fields": {"course_title_raw": "SHOULD NOT REPLACE"}, "error": "not extracted: bad segment", "blocks": {}}}))
    built = build(det, l4)
    assert problems(built) == []
    assert built["03"][0]["course_title_raw"] == "GLOBAL ISSUES"
    assert built["03"][0]["course_description_raw"] == "From the catalog."
    assert built["02"][0]["program_record_type"] == "minor"
    assert built["02"][0]["degree_level_detail"] == "minor"
    assert built["04"][0]["link_row_type"] == "course_membership"
    assert built["04"][0]["course_year_id"] == "auburn-university:AGEC1000:2022-2023"
    assert built["04"][0]["group_course_credits_counted"] == "3.0"
    assert built["04"][0]["degree_year_id"] == built["02"][0]["degree_year_id"]
    assert built["04"][0]["requirement_rule_raw"] == "Select 15 hours."
    assert built["01"][0]["school_year_id"] == "auburn-university:2022-2023"
    assert built["01"][0]["institution_city"] == ""
    assert all(v != "0" or k.endswith("flag") or "observed" in k or "available" in k or k.endswith("_flag")
               for row in built["01"] for k, v in row.items())


def test_award_words_come_from_the_profile_and_unknown_awards_stay_blank():   # review 12-06: AA/AS were 'bachelors'
    from catalog_extractor.assemble import _detail, _words
    w = _words()
    assert _detail("undergraduate", "AA", "degree", w) == "" and _detail("undergraduate", "AS", "degree", w) == ""
    assert _detail("graduate", "MS", "degree", w) == "masters" and _detail("graduate", "MS, PhD", "degree", w) == ""
    assert "DVM" in w.professional
    assert _detail("undergraduate", "Bachelor of Computer Science", "degree", w) == "bachelors"
    assert _detail("graduate", "M.S.", "degree", w) == "masters"
    assert _detail("graduate", "MEM", "degree", w) == "masters"


def test_model_group_rows_carry_page_and_block_provenance_and_parents():   # review 12-06: 1,886 rows had none
    from catalog_extractor.assemble import _src, _with_l4
    items = {"item:5:0": {"pages": [12], "blocks": ["p0012:b003"], "text": "BIOL 1010"}}
    assert _src(["item:5:0", "p0013:b001"], items) == ([12, 13], ["p0012:b003", "p0013:b001"])
    l3 = [{"key": "5:1", "program_id": 5, "parent": None, "members": [], "rule": [], "prose": []}]
    res = {"fields": {"groups": [
        {"key": "G1", "l3": "5:1", "fields": {"requirement_rule_raw": "Take 6 hours."}, "sources": {"requirement_rule_raw": ["p0012:b002"]}},
        {"key": "N1", "l3": None, "parent": "G1", "fields": {"requirement_rule_raw": "Select one."}, "items": [{"text": "x", "source": "item:5:0"}]},
        {"key": "N2", "l3": None, "parent": "N1", "fields": {"requirement_rule_raw": "Or two."}, "items": []}]}, "error": None}
    out = _with_l4(l3, res, 5, items)
    assert out[0]["overlay_sources"] == {"requirement_rule_raw": ["p0012:b002"]}
    assert [g["key"] for g in out[1:]] == ["5:N1", "5:N2"] and out[1]["parent"] == "5:1" and out[2]["parent"] == "5:N1"
    assert _with_l4(l3, {**res, "error": "x"}, 5, items) == l3          # a failed unit keeps its L3 groups only


def test_bundles_and_within_alternatives_only():   # G2b-09: one id per AND bundle an item states
    from catalog_extractor.assemble import _words, bundles
    w = _words()
    t = "BIOL 1020 Principles of Biology & BIOL 1021 Principles of Biology Laboratory"
    assert bundles(t, ["BIOL 1020", "BIOL 1021"], "k", w) == {"BIOL 1020": "k:b1", "BIOL 1021": "k:b1"}
    t2 = "BIOL 3000 Genetics or BIOL 3100 Plant Biology & BIOL 3101 Plant Biology Lab"
    assert bundles(t2, ["BIOL 3000", "BIOL 3100", "BIOL 3101"], "k", w) == {"BIOL 3100": "k:b1", "BIOL 3101": "k:b1"}
    assert bundles("BIOL 3000 or BIOL 3100", ["BIOL 3000", "BIOL 3100"], "k", w) == {}


def test_heading_and_course_level_cite_the_block_that_prints_them():   # L6 QA 12-06: 6,493 + 13,562 values cited none
    from catalog_extractor.assemble import _courses, _evidence_04, _heading_block
    heads = [("p0208:b001", {"Curriculum in X"}), ("p0208:b003", {"Fall Hours Spring Hours", "Fall", "Hours", "Spring"}),
             ("p0209:b001", {"Fall Hours Spring Hours"}), ("p0209:b004", {"Fall"})]
    assert _heading_block(heads, "Fall", "p0209:b002") == ["p0209:b001"]      # nearest before the anchor, word match
    assert _heading_block(heads, "Fall", "p0209:b009") == ["p0209:b004"]
    assert _heading_block(heads, "Fall", "") == ["p0208:b003"]
    assert _heading_block(heads, "Term 1", "p0209:b009") == [] and _heading_block(heads, "", "x") == []
    assert _heading_block(heads, "Fal", "p0209:b009") == []                   # never a partial word
    assert _evidence_04("d:2022|g", {"requirement_heading_raw": ["p0208:b003"]}, "doc")[0]["pdf_page"] == 208
    course = {"fields": {"course_year_id": "c", "course_code_raw": "AGEC 1000", "course_level_raw": "Undergraduate courses primarily\nfor freshmen",
                         "course_numbering_source_pages": [124]}}
    blocks = {"p0124:b001": "Course Numbering", "p0124:b002": "1XXX — Undergraduate courses primarily\nfor freshmen\n"}
    _, ev = _courses([course], {}, ["course_year_id"], "doc", blocks)
    assert [(e["column"], e["source_block_id"]) for e in ev] == [("course_level_raw", "p0124:b002")]
    _, ev = _courses([course], {}, ["course_year_id"], "doc", {"p0125:b002": blocks["p0124:b002"]})
    assert ev == []                                                            # only the cited page counts


def test_review_fixes_bundle_credits_structural_parents_pools_and_requirement_text(tmp_path):   # Codex review of 068f225
    det, l4 = tmp_path / "det", tmp_path / "l4"
    det.mkdir()
    l4.mkdir()
    (det / "run.json").write_text(json.dumps({"school": "Auburn University", "year": "2022-2023", "profile": "default", "pdf": ""}))
    base = {"school_year_id": "auburn-university:2022-2023", "school_id": "auburn-university", "catalog_year": "2022-2023",
            "course_description_spans": [], "course_description_raw": ""}
    _write(det, "courses.jsonl", [{"fields": {**base, "course_code_raw": c, "course_year_id": f"auburn-university:{c.replace(' ', '')}:2022-2023",
                                              "course_id": f"auburn-university:{c.replace(' ', '')}"}, "flags": [], "occurrences": []}
                                  for c in ("BIOL 1020", "BIOL 1021", "CHEM 1030")])
    _write(det, "programs.jsonl", [{"title": "Biology Minor", "record_type": "minor", "award": "", "level": "undergraduate",
                                    "start_page": 207, "end_page": 207, "section_id": 77, "path": ["Undergraduate"],
                                    "blocks": ["p0207:b000", "p0207:b001", "p0207:b002", "p0207:b003", "p0207:b004", "p0207:b005"],
                                    "list_refs": [], "occurrences": []}])
    _write(det, "blocks.jsonl", [{"id": b, "kind": k, "text": t} for b, k, t in (
        ("p0207:b000", "header", "207\nBiology Minor"), ("p0207:b001", "text", "The minor needs 15 hours."),
        ("p0207:b002", "text", "Required Courses"), ("p0207:b003", "text", "BIOL 1020 & BIOL 1021 Principles of Biology\n4"),
        ("p0207:b004", "text", "CHEM 1030 Fundamentals\n3"), ("p0207:b005", "text", "1\nMay be substituted."))])
    item = {"pages": [207], "group": "Biology Minor", "program_id": 77, "footnotes": [], "year_number": None,
            "term_number": None, "term_label": ""}
    _write(det, "req_items.jsonl", [
        {**item, "kind": "table_item", "text": "BIOL 1020 & BIOL 1021 Principles of Biology", "hours": "4",
         "codes": ["BIOL 1020", "BIOL 1021"], "blocks": ["p0207:b003"], "order": 1},
        {**item, "kind": "table_item", "text": "CHEM 1030 Fundamentals", "hours": "3", "codes": ["CHEM 1030"], "blocks": ["p0207:b004"], "order": 2},
        {**item, "kind": "footnote", "text": "1 May be substituted.", "hours": "", "codes": [], "blocks": ["p0207:b005"], "order": 3}])
    g = {"program_id": 77, "source": "table", "operator": "all", "count_min": None, "count_max": None, "rule": [], "prose": []}
    _write(det, "groups.jsonl", [
        {**g, "key": "77:1", "name": "Biology Minor", "path": ["Biology Minor"], "parent": None, "credits_min": 15, "credits_max": 15, "members": []},
        {**g, "key": "77:2", "name": "Required Courses", "path": ["Biology Minor", "Required Courses"], "parent": "77:1",
         "credits_min": None, "credits_max": None, "members": ["item:77:0"]}])
    (l4 / "results_requirements.json").write_text(json.dumps({"Biology Minor": {"error": None, "fields": {"groups": [
        {"key": "N1", "l3": None, "parent": "G1", "fields": {"requirement_group_name": "Chemistry", "requirement_operator": "one_of"},
         "items": [{"text": "CHEM 1030 Fundamentals", "codes": ["CHEM 1030"], "source": "item:77:1"}]}]}}}))
    built = build(det, l4)
    assert problems(built) == []
    rows = built["04"]
    bio = [r for r in rows if r["course_id"].endswith(("BIOL1020", "BIOL1021"))]
    assert len(bio) == 2 and all(r["group_course_credits_counted"] == "" for r in bio)   # 4 is the pair's, not each
    assert bio[0]["group_bundle_id"] == bio[1]["group_bundle_id"] != ""
    gids = {r["requirement_group_id"] for r in rows}
    assert all(r["parent_requirement_group_id"] in gids for r in rows if r["parent_requirement_group_id"])
    top = [r for r in rows if r["requirement_group_name"] == "Biology Minor"]
    assert top and top[0]["link_row_type"] == "requirement_only" and top[0]["requirement_group_credits_min"] == "15"
    chem = next(r for r in rows if r["requirement_group_name"] == "Chemistry")
    assert json.loads(chem["eligible_course_codes"]) == ["CHEM 1030"]
    assert json.loads(chem["group_link_basis"]) == ["directly_listed"]
    p = built["02"][0]
    assert p["program_requirements_raw"] == "Required Courses\nBIOL 1020 & BIOL 1021 Principles of Biology\n4\nCHEM 1030 Fundamentals\n3"
    assert p["program_requirements_footnotes_raw"] == "1\nMay be substituted."


def test_course_field_evidence_maps_segments_to_source_offsets():   # Codex review of 068f225 (P2 x2)
    from catalog_extractor.assemble import _courses
    desc = "Global issues in food. Careers in the field."
    spans = [{"start": 0, "end": 23, "source_start": 87, "source_end": 110, "pdf_page": 1755, "source_block_id": "p1755:b018"},
             {"start": 23, "end": 44, "source_start": 0, "source_end": 21, "pdf_page": 1756, "source_block_id": "p1756:b001"}]
    course = {"fields": {"course_year_id": "c", "course_code_raw": "AGEC 1000", "course_description_raw": desc, "course_description_spans": spans}}
    l4 = {"AGEC 1000": {"error": None, "fields": {"course_topics_raw": "Careers in the field."}, "segments": {"course_topics_raw": [2]}, "blocks": {}}}
    _, ev = _courses([course], l4, ["course_year_id"], "doc", {})
    got = [(e["column"], e["source_block_id"], e["char_start"], e["char_end"]) for e in ev]
    assert got == [("course_description_raw", "p1755:b018", 87, 110), ("course_description_raw", "p1756:b001", 0, 21),
                   ("course_topics_raw", "p1756:b001", 0, 21)]


def test_core_slots_expand_to_the_menus_they_name():   # PLAN section 4 Tier A: rule_derived_core_menu (template 7,929 rows)
    from catalog_extractor.assemble import _words, core_menus, slot_menus
    w = _words()
    core = lambda b, grp, text, codes, kind="core_table_item", sub="": {"kind": kind, "group": grp, "subgroup": sub, "text": text,
                                                                         "codes": codes, "blocks": [b], "pages": [int(b[1:5])]}
    items = [core("p0115:b017", "Literature (at least 3 hours)", "ENGL 2200 World Lit", ["ENGL 2200"]),
             core("p0115:b029", "Fine Arts (at least 3 hours)", "ARTS 1510 Looking at Art", ["ARTS 1510"]),
             core("p0116:b010", "Other Humanities Choices", "COMM 1000 Public Speaking", ["COMM 1000"]),
             core("p0116:b032", "Mathematics (3-4 hours)", "MATH 1100 Finite Math", ["MATH 1100"]),
             core("p0117:b006", "Science sequence (8 hours)", "BIOL 1020 & BIOL 1021", ["BIOL 1020", "BIOL 1021"], sub="Series B"),
             core("p0118:b029", "History (at least 3 hours)", "HIST 1010 World History I", ["HIST 1010"]),
             core("p0118:b036", "Other Social Sciences (at least 3 hours)", "AFRI 2000 Intro", ["AFRI 2000"]),
             core("p0119:b016", "Locate, evaluate, and use information (SL-A).", "ENGL 1120", ["ENGL 1120"]),
             core("p0119:b013", "Other Social Sciences (at least 3 hours)", "outcomes", [], "core_rule", "General Education Student Learning Outcomes")]
    items = items[:7] + items[8:] + items[7:8]   # the outcome table starts after the end marker
    blocks = {"p0115:b014": "Humanities: 12 total hours required\nLiterature (at least 3 hours)", "p0115:b025": "Fine Arts (at least 3 hours)",
              "p0116:b007": "Other Humanities Choices", "p0116:b028": "Science and Mathematics: 11-12 hours required\nMathematics (3-4 hours)",
              "p0116:b038": "Science sequence (8 hours)", "p0118:b026": "Social Sciences: 12 hours total required\nHistory (at least 3 hours)",
              "p0118:b033": "Other Social Sciences (at least 3 hours)"}
    menus = core_menus(items, blocks, w)
    assert [(a, h[:12]) for a, h, _ in menus] == [("Humanities", "Literature ("), ("Humanities", "Fine Arts (a"), ("Humanities", "Other Humani"),
                                                ("Science and Mathematics", "Mathematics "), ("Science and Mathematics", "Science sequ"),
                                                ("Social Sciences", "History (at "), ("Social Sciences", "Other Social")]
    names = lambda text: [menus[i][1].split(" (")[0] for i in slot_menus(text, menus, w, {"COMM 1000"})[0]]
    assert names("Core History 1") == names("CORE HISTORY II") == names("Core History l") == ["History"]
    assert names("Core Humanities") == names("Humanity Core") == ["Literature", "Fine Arts", "Other Humanities Choices"]
    assert names("Core Social Science") == ["History", "Other Social Sciences"]     # the area, not the word 'Science'
    assert names("Core Science ll") == names("Core Science Sequence (1 of 2)") == ["Science sequence"]
    assert names("Core Math") == ["Mathematics"]
    assert names("Core History or Literature") == names("Core History/Literature") == ["History", "Literature"]
    assert names("Core History to complete sequence") == ["History"]
    assert names("Core Fine Arts (Humanities)") == ["Fine Arts"]                    # a note, not a second area
    assert slot_menus("Core Humanities (except COMM 1000)", menus, w, {"COMM 1000"})[1] == ["COMM 1000"]
    assert names("Core Philosophy") == names("Foreign Language I (College Core)") == names("GENE CORE Elective") == []


def test_core_rows_are_conditional_options_with_provenance(tmp_path):
    det, l4 = tmp_path / "det", tmp_path / "l4"
    det.mkdir()
    l4.mkdir()
    (det / "run.json").write_text(json.dumps({"school": "Auburn University", "year": "2022-2023", "profile": "default", "pdf": ""}))
    base = {"school_year_id": "auburn-university:2022-2023", "school_id": "auburn-university", "catalog_year": "2022-2023",
            "course_description_spans": [], "course_description_raw": ""}
    codes = ("HIST 1010", "HIST 1017", "AFRI 2000", "COMM 1000")
    _write(det, "courses.jsonl", [{"fields": {**base, "course_code_raw": c, "course_year_id": f"auburn-university:{c.replace(' ', '')}:2022-2023",
                                              "course_id": f"auburn-university:{c.replace(' ', '')}"}, "flags": [], "occurrences": []} for c in codes])
    prog = {"record_type": "major", "award": "BS", "level": "undergraduate", "path": ["Undergraduate"], "list_refs": [], "occurrences": []}
    _write(det, "programs.jsonl", [{**prog, "title": "Core Curriculum", "start_page": 118, "end_page": 118, "section_id": 35, "blocks": ["p0118:b026"]},
                                   {**prog, "title": "Curriculum in History", "start_page": 900, "end_page": 900, "section_id": 80, "blocks": ["p0900:b003"]}])
    _write(det, "blocks.jsonl", [{"id": b, "kind": "text", "text": t} for b, t in (
        ("p0118:b026", "Social Sciences: 12 hours total required\nHistory (at least 3 hours)"), ("p0118:b029", "HIST 1010/1017 World History I"),
        ("p0118:b033", "Other Social Sciences (at least 3 hours)"), ("p0118:b036", "AFRI 2000 Intro African American Studies"),
        ("p0900:b003", "Core History 1\n3"), ("p0900:b004", "Core Social Science\n3"), ("p0900:b005", "Core Social Science3\n3"),
        ("p0900:b009", "3\nSelect one course from the Other Social Sciences section."))])
    it = {"footnotes": [], "year_number": None, "term_number": None, "term_label": "", "hours": ""}
    _write(det, "req_items.jsonl", [
        {**it, "program_id": 35, "kind": "core_table_item", "group": "History (at least 3 hours)", "subgroup": "", "text": "HIST 1010/1017 World History I",
         "codes": ["HIST 1010", "HIST 1017"], "blocks": ["p0118:b029"], "pages": [118], "order": 1},
        {**it, "program_id": 35, "kind": "core_table_item", "group": "Other Social Sciences (at least 3 hours)", "subgroup": "",
         "text": "AFRI 2000 Intro African American Studies", "codes": ["AFRI 2000"], "blocks": ["p0118:b036"], "pages": [118], "order": 2},
        {**it, "program_id": 80, "kind": "grid_item", "group": "Curriculum in History", "text": "Core History 1", "codes": [], "blocks": ["p0900:b003"], "pages": [900], "order": 1},
        {**it, "program_id": 80, "kind": "grid_item", "group": "Curriculum in History", "text": "Core Social Science", "codes": [], "blocks": ["p0900:b004"], "pages": [900], "order": 2},
        {**it, "program_id": 80, "kind": "grid_item", "group": "Curriculum in History", "text": "Core Social Science", "codes": [], "blocks": ["p0900:b005"], "pages": [900], "order": 3,
         "footnotes": ["3"]},
        {**it, "program_id": 80, "kind": "footnote", "group": "Curriculum in History", "text": "Select one course from the Other Social Sciences section.",
         "codes": [], "blocks": ["p0900:b009"], "pages": [900], "order": 4, "footnotes": ["3"]}])
    _write(det, "groups.jsonl", [])
    built = build(det, l4)
    assert problems(built) == []
    core = [r for r in built["04"] if "rule_derived_core_menu" in r["group_link_basis"]]
    by = {}
    for r in core:
        by.setdefault((r["requirement_group_name"], r["requirement_footnote_raw"]), []).append(r["course_id"].split(":")[1])
    note = "Select one course from the Other Social Sciences section."
    assert by == {("Core History 1", ""): ["HIST1010", "HIST1017"], ("Core Social Science", ""): ["HIST1010", "HIST1017", "AFRI2000"],
                  ("Core Social Science", note): ["AFRI2000"]}   # the footnote restricts its slot and is kept
    fn = next(r for r in core if r["requirement_footnote_raw"] == note)
    assert [e["source_block_id"] for e in built["evidence"] if e["row_key"] == fn["requirement_group_year_id"] and e["column"] == "requirement_footnote_raw"] == ["p0900:b009"]
    r = next(r for r in core if r["requirement_group_name"] == "Core Social Science" and r["course_id"].endswith("AFRI2000") and not r["requirement_footnote_raw"])
    assert r["group_relationship_types"] == '["option_in_required_group"]' and r["group_link_resolution_status"] == '["conditional"]'
    assert r["course_reference_source_block_ids"] == '["p0118:b036"]' and json.loads(r["requirement_source_block_ids"])[:2] == ["p0900:b004", "p0118:b036"]
    assert r["requirement_heading_raw"] == "Other Social Sciences (at least 3 hours)" and r["requirement_inheritance_source"] == "university"
    assert json.loads(r["requirement_group_path_raw"]) == ["Social Sciences", "Other Social Sciences (at least 3 hours)"]
    hist = [r for r in core if r["course_id"].endswith("HIST1010")]
    assert len(hist) == 2 and all(r["group_membership_scope_status"] == "multi_group_pair_unallocated" for r in hist)   # two memberships kept


def test_requirement_text_starts_at_prose_rules_and_table_headers():   # Codex review of 81746c9 (P1)
    from catalog_extractor.assemble import requirement_text
    blocks = {b: {"kind": "text", "text": t} for b, t in (
        ("p1448:b012", "Business Analytics"), ("p1448:b013", "This certificate builds data skills."),
        ("p1448:b015", "Students must take the two required courses. The remaining 6 hours may come from any BUAL course."),
        ("p1448:b016", "Code\nTitle\nHours"), ("p1448:b017", "BUAL 6600\nPredictive Modeling\n3"))}
    prog = {"blocks": list(blocks)}
    items = [{"kind": "table_item", "blocks": ["p1448:b017"]}]
    assert requirement_text(prog, items, blocks)[1] == ["p1448:b017"]
    assert requirement_text(prog, items, blocks, table_header=["Code", "Title", "Hours"])[1] == ["p1448:b016", "p1448:b017"]
    got = requirement_text(prog, items, blocks, anchors=["p1448:b015"], table_header=["Code", "Title", "Hours"])
    assert got[1] == ["p1448:b015", "p1448:b016", "p1448:b017"] and got[0].startswith("Students must take")
    assert requirement_text(prog, [], blocks, anchors=["p1448:b015"])[1] == ["p1448:b015"]   # prose-only requirements


def test_core_listing_outcomes_levels_and_required_flags():   # PLAN_REMAINING v2 item 2 (blank-column repair)
    from catalog_extractor.assemble import _courses, _pair_fields, _words, core_listing
    w = _words()
    items = [{"kind": "core_table_item", "group": "Other Social Sciences (at least 3 hours)", "subgroup": "", "text": "AFRI 2000 Intro",
              "codes": ["AFRI 2000"], "blocks": ["p0118:b036"], "pages": [118]},
             {"kind": "core_rule", "group": "Other Social Sciences (at least 3 hours)", "subgroup": "General Education Student Learning Outcomes",
              "text": "In addition", "codes": [], "blocks": ["p0119:b013"], "pages": [119]},
             {"kind": "core_table_item", "group": "Interact in intercultural situations (SL-G).", "subgroup": "", "text": "AFRI 2000 Intro",
              "codes": ["AFRI 2000"], "blocks": ["p0120:b042"], "pages": [120]}]
    blocks = {"p0118:b036": "AFRI 2000\nIntro", "p0119:b013": "In addition", "p0120:b040": "Interact in intercultural situations (SL-G).",
              "p0120:b042": "AFRI 2000\nIntro\n3"}
    listed, outs = core_listing(items, blocks, w)
    assert listed == {"AFRI 2000": [{"pdf_page": 118, "source_block_id": "p0118:b036", "course_code_reference_raw": "AFRI 2000"}]}
    assert outs["AFRI 2000"] == [{"code": "SL-G", "label_raw": "Interact in intercultural situations (SL-G).", "label_pdf_page": 120,
                                  "label_source_block_id": "p0120:b040", "pdf_page": 120, "source_block_id": "p0120:b042", "course_code_reference_raw": "AFRI 2000"}]
    cols = ["core_curriculum_listed", "general_education_outcome_codes", "course_level_standardized"]
    mk = lambda code, level: {"fields": {"course_year_id": code, "course_code_raw": code, "course_level_raw": level}}
    rows, _ = _courses([mk("AFRI 2000", "Undergraduate courses primarily for sophomores"), mk("CIVL 7990", "Graduate courses. Not available"),
                        mk("ARCH 5010", "Courses (1) for professional students in Architecture"), mk("PHRM 9000", "Graduate courses exclusively in the professional")],
                       {}, cols, "doc", blocks, (listed, outs), w)
    assert [tuple(r.values()) for r in rows] == [("1", '["SL-G"]', "undergraduate"), ("", "[]", "graduate"),
                                                 ("", "[]", "undergraduate_or_professional"), ("", "[]", "professional_practice_doctoral")]
    pair = lambda rel: {"link_row_type": "course_membership", "degree_id": "d", "course_id": "c", "requirement_group_id": rel or "x",
                        "group_relationship_types": [rel] if rel else []}
    for rels, want in ((["individually_required", "option_in_required_group"], "1"), (["option_in_required_group"], "0"), ([None], "")):
        rows = [pair(r) for r in rels]
        _pair_fields(rows, {})
        assert {r["required_for_all_students"] for r in rows} == {want}
    direct, core = pair("individually_required"), pair("option_in_required_group")
    direct["requirement_pdf_pages"] = [20]
    core["requirement_pdf_pages"] = [5, 21]
    _pair_fields([direct, core], {5: "iv", 20: "17", 21: "18"})
    assert direct["requirement_pdf_pages"] == core["requirement_pdf_pages"] == [5, 20, 21]
    assert direct["requirement_printed_page_labels"] == core["requirement_printed_page_labels"] == ["iv", "17", "18"]


def test_core_slot_qualifiers_footnotes_exclusions_and_mixed_lines():   # Codex review of 709c617 (3 P1, 2 P2)
    from catalog_extractor.assemble import _words, slot_menus
    w = _words()
    it = lambda grp, code: {"kind": "core_table_item", "group": grp, "codes": [code]}
    menus = [("Humanities", "Literature (at least 3 hours)", [it("", "ENGL 2200")]),
             ("Humanities", "Fine Arts (at least 3 hours)", [it("", "THEA 2010"), it("", "MDIA 2350"), it("", "ARTS 1510")]),
             ("Humanities", "Other Humanities Choices", [it("", "COMM 1000")]),
             ("Social Sciences", "History (at least 3 hours)", [it("", "HIST 1010")]),
             ("Social Sciences", "Other Social Sciences (at least 3 hours)", [it("", "ANTH 1000")])]
    known = {"ENGL 2200", "THEA 2010", "THEA 4980", "MDIA 2350", "ARTS 1510", "COMM 1000", "HIST 1010", "ANTH 1000"}
    pick = lambda t, notes=(): slot_menus(t, menus, w, known, notes)
    assert pick("Core Humanities (Literature)")[0] == [0] and pick("Core Humanities (Other)")[0] == [2]
    assert pick("Core Humanities (Fine Arts)")[0] == [1] and pick("Core Fine Arts (Humanities)")[0] == [1]
    assert pick("Core Fine Arts (excluding THEA)") == ([1], ["THEA 2010"])     # a subject; only codes the menu offers
    assert pick("Core Fine Arts (Other than MDIA 2350 Introduction to Film Studies)") == ([1], ["MDIA 2350"])
    assert pick("Core Fine Arts (MDIA 2350 will not count)") == ([1], ["MDIA 2350"])
    assert pick("Core Social Science", ["Select one course from the Other Social Sciences section of the Core Curriculum"])[0] == [4]
    assert pick("Core Social Science", ["Courses in boldface require a 2.0 GPA."])[0] == [3, 4]
    assert pick("Core literature I")[0] == [0]


def test_core_slot_review_of_191be11():   # Codex review of 191be11 (1 P1, 2 P2)
    from catalog_extractor.assemble import _words, slot_menus
    w = _words()
    it = lambda code: {"kind": "core_table_item", "group": "", "codes": [code]}
    menus = [("Humanities", "Literature (at least 3 hours)", [it("ENGL 2200")]),
             ("Humanities", "Fine Arts (at least 3 hours)", [it("THEA 2010")]),
             ("Social Sciences", "History (at least 3 hours)", [it("HIST 1010"), it("HIST 1020")]),
             ("Social Sciences", "Other Social Sciences (at least 3 hours)", [it("ANTH 1000")])]
    known = {"ENGL 2200", "THEA 2010", "HIST 1010", "HIST 1020", "ANTH 1000"}
    pick = lambda t, notes=(): slot_menus(t, menus, w, known, notes)
    # a qualifier restricts its own alternative only
    assert pick("Core Humanities (Literature) or Core History")[0] == [0, 2]
    # a footnote naming menus of two slots is a condition across slots, not a restriction of either
    seq = ["Students must complete a sequence in either Literature or History."]
    assert pick("Core Social Science", seq)[0] == [2, 3] and pick("Core Humanities", seq)[0] == [0, 1]
    # advice in a footnote never excludes courses
    advice = ["Students who choose a HIST sequence other than HIST 1010 and HIST 1020 should talk to an advisor."]
    assert pick("Core Social Science", advice) == ([2, 3], [])
    assert pick("Core History (except HIST 1020)") == ([2], ["HIST 1020"])   # the line itself still excludes


def test_award_name_printed_for_a_single_award():   # parity C3 12-06: 02.award_name was blank on every row
    from catalog_extractor.assemble import _words, award_name
    w = _words()
    text = {"p1:b1": "Accountancy — MAcc", "p1:b2": "The Master of Accountancy prepares students.",
            "p2:b1": "Graduate studies lead to the degrees of master of\nscience and doctor of philosophy.",
            "p3:b1": "The Master of Building Construction (MBC) is offered."}
    assert award_name("MAcc", [["p1:b1", "p1:b2"]], text, w) == ("Master of Accountancy", "p1:b2")
    assert award_name("MS", [["p1:b1"], ["p2:b1"]], text, w) == ("master of science", "p2:b1")   # department text, as printed
    assert award_name("MBC", [["p3:b1"]], text, w) == ("Master of Building Construction", "p3:b1")   # capitals spell the name
    assert award_name("MS, PhD", [["p2:b1"]], text, w) == ("", "")   # several awards: no single name
    assert award_name("", [["p2:b1"]], text, w) == ("", "")


def test_footnote_options_of_a_slot():   # parity C3 12-06: a slot line whose footnote prints its options got no rows
    from catalog_extractor.assemble import _words, _footnote_rows, footnote_options
    w = _words()
    ag = ("Select one Agriculture Elective from Group I, II, III, and IV: (Group I-Animal Sciences): ANSC 1000, POUL 1000; "
          "(Group II-Plant Sciences): HORT 2010; (Group IV-Food, Environment, and Society): FDSC 1000, RSOC 3190.")
    codes = ["ANSC 1000", "POUL 1000", "HORT 2010", "FDSC 1000", "RSOC 3190"]
    known = set(codes)
    men = [(c,) for c in codes]   # mentions are the codes the footnote prints
    of = lambda t: [(c,) for c in codes if c in t]
    assert footnote_options(ag, men, known, w, "Ag Group II") == (["HORT 2010"], [])
    assert footnote_options(ag, men, known, w, "Ag Group IV") == (["FDSC 1000", "RSOC 3190"], [])   # label holds commas
    assert footnote_options(ag, men, known, w, "Agriculture Elective")[0] == codes   # no label: the whole list
    hort = "Group 1 (Business Emphasis) : ANSC 1000; HORT 2010. Group 2 (Science Emphasis) : FDSC 1000."
    assert footnote_options(hort, of(hort), known, w, "Group 1 or 2")[0] == ["ANSC 1000", "HORT 2010", "FDSC 1000"]   # either group
    assert footnote_options(hort, of(hort), known, w, "Group 2 (Science Emphasis)")[0] == ["FDSC 1000"]
    assert footnote_options("Select any 3000-level course except HORT 2010; or ANSC 1000.", [("ANSC 1000",), ("HORT 2010",)], known, w) == (["ANSC 1000"], ["HORT 2010"])
    # end to end: the slot gets its own group under the line's group, one directly listed option row per code
    p = {"section_id": "s", "start_page": 7}
    indexed = {"item:s:1": {"kind": "item", "text": "Ag Group II", "footnotes": ["1"], "blocks": ["p7:b1"], "pages": [7]},
               "item:s:2": {"kind": "item", "text": "Core History", "footnotes": ["1"], "blocks": ["p7:b2"], "pages": [7]},
               "item:s:3": {"kind": "footnote", "footnotes": ["1"], "text": ag, "mentions": men, "blocks": ["p8:b1"], "pages": [8]}}
    by_code = {c: {"course_year_id": f"u:{c}:y", "course_id": f"u:{c}"} for c in codes}
    parent = {"requirement_item_raw": "Ag Group II", "requirement_source_block_ids": ["p7:b1"], "requirement_group_id": "g0"}
    core = {}
    rows, ev = _footnote_rows(p, "d", "y", indexed, known, by_code, w, "doc", {}, "sy", "u", core, [parent])
    assert [r["course_id"] for r in rows] == ["u:HORT 2010"]   # the core slot line is the core expansion's, not this one's
    r = rows[0]
    assert r["parent_requirement_group_id"] == "g0" and r["group_link_basis"] == ["directly_listed"]
    assert r["requirement_source_block_ids"] == ["p7:b1", "p8:b1"] and r["requirement_pdf_pages"] == [7, 8]
    assert core == {"footnote_option_rows": 1, "footnote_option_slots": 1} and ev


def test_footnote_options_review_of_901f6b1():   # Codex review of 901f6b1 (2 P2 in assemble)
    from catalog_extractor.assemble import _words, _footnote_rows, footnote_options
    w = _words()
    codes = ["FINC 3630", "BUAL 2600", "STAT 2010", "HIST 3800", "HIST 4950", "JRNL 1AA0", "JRNL 1100", "INSY 3600", "BIOL 5521", "CHEM 3160"]
    known = set(codes)
    opt = lambda t: footnote_options(t, [(c,) for c in codes if c in t], known, w)[0]
    # a code named in advice or a condition is no option; the list after a cue is
    assert opt("Any course that will serve as the statistics prerequisite for FINC 3630. See advisor for approved courses, "
               "currently BUAL 2600 or STAT 2010.") == ["BUAL 2600", "STAT 2010"]
    assert opt("Students must successfully complete HIST 3800 before they can take 5000-level courses. In addition, they must "
               "complete HIST 3800 with at least a C to enroll in HIST 4950.") == []
    assert opt("If students do not pass JRNL 1AA0 Journalism Fundamentals Entrance Exam, they must take JRNL 1100 Journalism "
               "Fundamentals as a Group 2 course. If students pass JRNL 1AA0, choose an additional course from Group 2.") == []
    assert opt("For students completing the ROTC program, the second ROTC course may be substituted for INSY 3600.") == []
    # a list sentence needs no cue; a period inside parentheses does not end the sentence
    assert opt("BUAL 2600 or STAT 2010.") == ["BUAL 2600", "STAT 2010"]
    assert opt("BMSC Electives : BIOL 5521 (Gene Express. Lab); CHEM 3160 (Physical Chem).") == ["BIOL 5521", "CHEM 3160"]
    # Fall and Spring cells sharing text and block: each slot joins its own occurrence's group (p.208)
    p = {"section_id": "s", "start_page": 208}
    note = {"kind": "footnote", "footnotes": ["1"], "text": "Select from: BUAL 2600.", "mentions": [("BUAL 2600",)], "blocks": ["p208:b9"], "pages": [208]}
    slot = lambda o, t: {"kind": "item", "text": "Professional Elective", "footnotes": ["1"], "blocks": ["p208:b3"], "pages": [208], "order": o, "term_number": t}
    indexed = {"item:s:36": slot(36, 7), "item:s:40": slot(40, 8), "item:s:99": note}
    prow = lambda o, g: {"requirement_item_raw": "Professional Elective", "requirement_source_block_ids": ["p208:b3"], "requirement_item_order": o, "requirement_group_id": g}
    rows, _ = _footnote_rows(p, "d", "y", indexed, {"BUAL 2600"}, {"BUAL 2600": {"course_year_id": "u:B:y", "course_id": "u:B"}},
                             w, "doc", {}, "sy", "u", {}, [prow(36, "fall"), prow(40, "spring")])
    assert sorted((r["requirement_item_order"], r["parent_requirement_group_id"]) for r in rows) == [(36, "fall"), (40, "spring")]


def test_footnote_options_counted_as_and_short_forms():   # 12-06, after the cue rule dropped real options
    from catalog_extractor.assemble import _words, footnote_options
    w = _words()
    codes = ["CSES 2040", "INSY 3600", "PHYS 1500", "PHYS 1510", "CHEM 2070", "CHEM 2080"]
    opt = lambda t: footnote_options(t, [(c,) for c in codes], set(codes), w)[0]
    assert opt("Select from any 3000-level course. Basic Soil Science (CSES 2040) may also be counted as a professional elective.") == ["CSES 2040"]
    assert opt("The first ROTC course may be used as the free elective, and the second may be substituted for INSY 3600.") == []
    assert opt("Foundational Electives: PHYS 1500/1510 and labs for PT; CHEM 2070/2080 and labs.") == ["PHYS 1500", "PHYS 1510", "CHEM 2070", "CHEM 2080"]


def test_core_slot_footnote_example_is_no_restriction():   # 12-06: '(for example, World History 1 and 2 ...)' narrowed the slot to History
    from catalog_extractor.assemble import _words, slot_menus
    w = _words()
    it = lambda code: {"kind": "core_table_item", "group": "", "codes": [code]}
    menus = [("Humanities", "Literature (at least 3 hours)", [it("ENGL 2200")]),
             ("Social Sciences", "History (at least 3 hours)", [it("HIST 1010")])]
    note = ["Students must complete a two-course sequence in either HIST or LIT (for example, World History 1 and 2 or American Lit 1 and 2)."]
    assert slot_menus("Core History or Literature", menus, w, {"ENGL 2200", "HIST 1010"}, note)[0] == [1, 0]
    assert slot_menus("Core Humanities", menus, w, {"ENGL 2200"}, ["Must be a Literature course."])[0] == [0]   # a real restriction stays


def test_track_name_last_qualifier_and_variant():   # parity C3 owner adjudication 12-06
    from catalog_extractor.assemble import track_name, _words
    from catalog_extractor.pipeline import load_profile
    w = _words(load_profile("default"))
    assert track_name("Curriculum in Nutrition — Wellness Option", w) == "Wellness Option"
    assert track_name("Applied Economics (Liberal Arts Track) — PhD", w) == "Liberal Arts Track"
    assert track_name("Marriage and Family Therapy Option — MS (Thesis/Non-Thesis)", w) == "Thesis/Non-Thesis"
    assert track_name("Statistics (Non-Thesis) — MS", w) == "Non-Thesis"
    assert track_name("Applied Mathematics Non-Thesis — MAM", w) == ""      # no qualifier of its own
    assert track_name("Economics (Forestry) — PhD", w) == ""


def test_item_rel_example_plan_and_or_line():   # parity C3 owner adjudication 12-06
    from catalog_extractor.assemble import _item_rel, _words
    from catalog_extractor.pipeline import load_profile
    w = _words(load_profile("default"))
    order = {"b1": 0, "b2": 1, "b3": 2}
    grid = {"kind": "grid_item", "blocks": ["b3"]}
    assert _item_rel("all", grid, "ANTH 2000", ["ANTH 2000"], w, 1, order) == ["recommended_only"]       # after 'an example curriculum'
    assert _item_rel("all", {"kind": "grid_item", "blocks": ["b1"]}, "ANTH 2000", ["ANTH 2000"], w, 1, order) == ["individually_required"]
    line = "ANTH 2000 Ethnographic Methods or 3700 Methods of Social Research"
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, line, ["ANTH 2000", "ANTH 3700"], w, None, order) == ["option_in_required_group"]
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, "ANTH 2000 and 3700", ["ANTH 2000", "ANTH 3700"], w, None, order) == ["individually_required"]
    both = ["BIOL 1010", "CHEM 1010"]   # review of f394054: a grading phrase is no alternative
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, "BIOL 1010 and CHEM 1010 (C or better required)", both, w, None, order) == ["individually_required"]
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, "BIOL 1010 and CHEM 1010, C or better required", both, w, None, order) == ["individually_required"]
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, "BIOL 1010 or CHEM 1010", both, w, None, order) == ["option_in_required_group"]
    assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, "AGRI 3000 Agricultural Genetics (OR BIOL 3000", ["AGRI 3000", "BIOL 3000"], w, None, order) == ["option_in_required_group"]  # p.228
    for line, cs in (("CS 101 or CS-102", ["CS 101", "CS 102"]), ("ACCT 301 or ACCT/FIN 302", ["ACCT 301", "ACCT/FIN 302"]),
                     ("AERO 4000 (or AERO 4AA0)", ["AERO 4000", "AERO 4AA0"])):   # review of 75b447c: every code form the parser reads
        assert _item_rel("all", {"kind": "line", "blocks": ["b1"]}, line, cs, w, None, order) == ["option_in_required_group"], line


def test_printed_slash_honors_alternative_preserves_lecture_lab_pair():
    from catalog_extractor.assemble import _item_rel, _words

    courses = {"ENGL 1100": {"lecture_contact_hours": "3"},
               "ENGL 1107": {"lecture_contact_hours": "3", "honors_flag": "1"},
               "CHEM 1120": {"lecture_contact_hours": "3"},
               "CHEM 1128": {"lab_contact_hours": "3", "honors_flag": "1"}}
    w = _words()
    item = {"kind": "grid_item"}
    assert _item_rel("all", item, "ENGL 1100/1107 English Composition I",
                     ["ENGL 1100", "ENGL 1107"], w, None, {}, courses) == ["option_in_required_group"]
    assert _item_rel("all", item, "CHEM 1120/1128 Chemistry II",
                     ["CHEM 1120", "CHEM 1128"], w, None, {}, courses) == ["individually_required"]


def test_program_college_skips_level_heading():   # 'Graduate School' is a level, not a college (owner adjudication 12-06)
    from catalog_extractor.pipeline import load_profile, unit_of
    from catalog_extractor.assemble import _Section
    cfg = load_profile("default")
    assert unit_of(_Section(["Graduate School", "Graduate Programs"], "Nutrition — MS"), cfg, own=False)[0] == ""
    assert unit_of(_Section(["College of Agriculture", "Entomology and Plant Pathology"], "Entomology — MS"), cfg, own=False) == ("College of Agriculture", "Entomology and Plant Pathology")


def test_split_awards_one_row_per_printed_award():   # owner 12-06: 02 grain; review of bc7ad65 (routing by position)
    from catalog_extractor.assemble import award_plan, route_awards, split_02, _words
    from catalog_extractor.pipeline import load_profile
    w = _words(load_profile("default"))
    keys = {1: "u:graduate:hied:med-phd", 2: "u:graduate:aero:ms-phd", 3: "u:graduate:aero:ms", 4: "u:graduate:aero:phd"}
    prog = lambda n, blocks=(): {"section_id": n, "level": "graduate", "record_type": "degree", "blocks": list(blocks)}
    programs = [prog(1, ["b1", "b2", "b3", "b4", "b5", "b6"]), prog(2), prog(3), prog(4)]
    text = {"b1": "Higher Education — MEd, PhD", "b2": "Higher Education - MEd", "b3": "Select 33 Credits",
            "b4": "Higher Education - PhD", "b5": "Select 81 Credits", "b6": "HIED 8990 Research and Dissertation"}
    row = lambda d, aw: {"degree_id": d, "degree_year_id": f"{d}:2022", "award_abbreviation": aw, "degree_level_detail": "",
                         "award_name": "", "award_source_pdf_pages": "", "award_source_block_ids": "", "program_family_id": d, "parent_degree_id": ""}
    c02 = [row(keys[1], "MEd, PhD"), row(keys[2], "MS, PhD"), row(keys[3], "MS"), row(keys[4], "PhD")]
    plan, kept = award_plan(c02, programs, keys)
    assert list(plan) == [keys[1]] and kept == []                     # the aero record heads its own per-award records
    d = keys[1]
    r4 = lambda gid, blocks, path, parent="": {"degree_id": d, "requirement_group_id": f"{d}:rg:{gid}", "requirement_source_block_ids": blocks,
                                               "requirement_group_path_raw": path, "parent_requirement_group_id": f"{d}:rg:{parent}" if parent else ""}
    rows = [r4("m", ["b3"], ["Higher Education - MEd"]),
            r4("s", ["b5"], ["Higher Education - MEd", "Select 81 Credits"], "m"),     # stale parsed path: printed after the PhD heading
            r4("s", ["b6"], ["Higher Education - MEd", "Select 81 Credits"], "m"),
            r4("i", ["b1"], [])]                                                  # before any award heading: every award
    ev = [{"table": "04", "row_key": f"{d}:2022|{d}:rg:s"}]
    out, oe = route_awards(rows, ev, plan, {d: programs[0]}, text, w, "2022")
    got = sorted((r["degree_id"].rsplit(":", 1)[1], r["requirement_group_id"].rsplit(":", 1)[1], r["parent_requirement_group_id"]) for r in out)
    assert got == [("med", "i", ""), ("med", "m", ""), ("phd", "i", ""), ("phd", "s", ""), ("phd", "s", "")]   # no dangling parent
    assert [e["row_key"] for e in oe] == ["u:graduate:hied:phd:2022|u:graduate:hied:phd:rg:s"]
    o2, e2 = split_02(c02, [{"table": "02", "row_key": f"{d}:2022", "column": "x"}], plan, {d: programs[0]}, "2022", w, text, "doc")
    assert [r["degree_id"] for r in o2][:2] == ["u:graduate:hied:med", "u:graduate:hied:phd"]
    assert [r["degree_level_detail"] for r in o2[:2]] == ["masters", "doctorate"]
    assert [e["row_key"] for e in e2] == ["u:graduate:hied:med:2022", "u:graduate:hied:phd:2022"]



def test_route_awards_headings_not_bullets_or_prose():   # review of e5af472: navigation bullets and prose are not headings
    from catalog_extractor.assemble import award_plan, route_awards, _words
    from catalog_extractor.pipeline import load_profile
    w = _words(load_profile("default"))
    d = "u:graduate:poultry:mag-ms-phd"
    blocks = [f"b{i}" for i in range(1, 11)]
    text = {"b1": "Poultry Science — MAg, MS, PhD",                     # the record's title names every award: no heading
            "b2": "• Poultry Science — MS (p. 1621)",                    # navigation bullet with a page pointer
            "b3": "The MS requires at least 30 semester hours.",        # prose naming one award
            "b4": "Both degrees require a final examination.",
            "b5": "MS/MAg Degree Requirements",                         # a heading naming two awards
            "b6": "All students take 2 credits of seminar.",
            "b7": "PhD_SCI",                                             # a caption joined by an underscore
            "b8": "Total Hours 60",
            "b9": "M.S. Thesis Option",                                  # dotted form
            "b10": "Select 6 Credits",
            "b0": "All MS-Poultry or MAg students take one seminar."}     # an award joined to a name by a hyphen (p.1630)
    programs = [{"section_id": 1, "level": "graduate", "record_type": "degree", "blocks": blocks}]
    c02 = [{"degree_id": d, "degree_year_id": f"{d}:2022", "award_abbreviation": "MAg, MS, PhD", "program_family_id": d, "parent_degree_id": ""}]
    plan, _ = award_plan(c02, programs, {1: d})
    row = lambda b, rule="": {"degree_id": d, "requirement_group_id": f"{d}:rg:{b}", "requirement_source_block_ids": [b],
                              "requirement_rule_raw": rule, "requirement_group_path_raw": [], "parent_requirement_group_id": ""}
    rows = [row("b0", text["b0"]), row("b3", text["b3"]), row("b4", text["b4"]), row("b6"), row("b8"), row("b10")]
    out, _ = route_awards(rows, [], plan, {d: programs[0]}, text, w, "2022")
    got = {}
    for r in out:
        got.setdefault(r["requirement_group_id"].rsplit(":", 1)[1], []).append(r["degree_id"].rsplit(":", 1)[1])
    assert {k: sorted(v) for k, v in got.items()} == {"b0": ["mag", "ms"], "b3": ["ms"], "b4": ["mag", "ms", "phd"], "b6": ["mag", "ms"], "b8": ["phd"], "b10": ["ms"]}


def test_route_awards_hyphenated_headings():
    from catalog_extractor.assemble import _words, route_awards

    degree = "u:graduate:biology:shared"
    plan = {degree: [(award, f"u:graduate:biology:{award.lower()}") for award in ("MS", "PhD", "MAg")]}
    rows = [{"degree_id": degree, "requirement_group_id": f"{degree}:rg:shared", "requirement_source_block_ids": ["item"]}]
    programs = {degree: {"blocks": ["heading", "item"]}}
    for heading in ("MS-PhD Degree Requirements", "Master of Science-Doctor of Philosophy Requirements"):
        routed, _ = route_awards(rows, [], plan, programs, {"heading": heading}, _words(), "2022")
        assert {row["degree_id"].rsplit(":", 1)[1] for row in routed} == {"ms", "phd"}, heading


def test_route_awards_ignores_award_in_explanatory_parenthesis():
    from catalog_extractor.assemble import _words, route_awards

    degree = "u:graduate:education:ms-eds-phd"
    plan = {degree: [(a, f"u:graduate:education:{a.lower()}") for a in ("MS", "EdS", "PhD")]}
    program = {degree: {"blocks": ["phd", "credit_scope", "dissertation", "eds", "project"]}}
    text = {"phd": "Education — PhD", "credit_scope": "Teaching Field (Usually transferred from an EdS degree.) 30-45",
            "dissertation": "Research and Dissertation", "eds": "Education Requirements (EdS)", "project": "Field Project"}
    rows = [{"degree_id": degree, "requirement_group_id": f"{degree}:rg:{key}", "requirement_source_block_ids": [key]}
            for key in ("dissertation", "project")]
    routed, _ = route_awards(rows, [], plan, program, text, _words(), "2022")
    awards = {row["requirement_source_block_ids"][0]: row["degree_id"].rsplit(":", 1)[1] for row in routed}
    assert awards == {"dissertation": "phd", "project": "eds"}
    unheaded = {**rows[0], "requirement_source_block_ids": ["unknown"],
                "requirement_group_path_raw": [text["credit_scope"]]}
    routed, _ = route_awards([unheaded], [], plan, program, text, _words(), "2022")
    assert {r["degree_id"].rsplit(":", 1)[1] for r in routed} == {"ms", "eds", "phd"}



def test_route_awards_keeps_an_explicit_award_restriction():
    from catalog_extractor.assemble import _words, route_awards

    degree = "u:graduate:education:ms-phd"
    plan = {degree: [("MS", "u:graduate:education:ms"), ("PhD", "u:graduate:education:phd")]}
    blocks = {"phd": "Doctoral Requirements (PhD)", "ms": "Degree Requirements (MS only)",
              "thesis": "EDUC 7990 Research and Thesis"}
    programs = {degree: {"blocks": list(blocks)}}
    row = {"degree_id": degree, "requirement_group_id": f"{degree}:rg:thesis", "requirement_source_block_ids": ["thesis"]}
    got, _ = route_awards([row], [], plan, programs, blocks, _words(), "2022")
    assert [r["degree_id"] for r in got] == ["u:graduate:education:ms"]


def test_department_list_blocks_rank_names_and_require_distinct_alternatives():
    from catalog_extractor.assemble import _department_list_blocks, _words

    w = _words()
    text = {"behavior": "• Applied Behavior Analysis (Non-Thesis) — MS (p. 10)",
            "same_page": "• Industrial Psychology (Non-Thesis) — MS (p. 10)",
            "correct": "• Industrial & Organizational Psychology (Non-Thesis) — MS (p. 10)",
            "wrong_award": "• Industrial & Organizational Psychology (Non-Thesis) — PhD (p. 10)"}
    psych = {"title": "Industrial & Organizational Psychology (Non-Thesis) — MS", "start_page": 10}
    assert _department_list_blocks(psych, text, text, w) == ["correct"]
    assert _department_list_blocks(psych, ["behavior", "wrong_award"], text, w) == []
    assert _department_list_blocks(psych, ["same_page", "behavior"], text, w) == ["same_page"]
    for award in ("M.S.", "Master of Science"):
        text["alias"] = f"• Industrial & Organizational Psychology (Non-Thesis) — {award} (p. 10)"
        assert _department_list_blocks(psych, ["behavior", "alias"], text, w) == ["alias"]

    music = {"title": "Music Education: Instrumental or Vocal — MS", "start_page": 11}
    text = {"strings": "• Music Education: Instrumental Strings — MS (p. 11)",
            "winds": "• Music Education: Instrumental Winds — MS (p. 11)",
            "vocals": "• Music Education: Vocal — MS (p. 11)"}
    assert _department_list_blocks(music, ["strings", "vocals"], text, w) == ["strings", "vocals"]
    assert _department_list_blocks(music, text, text, w) == []


def test_built_graduate_units_from_print():   # owner adjudication 12-06; on the built Auburn tables when present
    import csv, sys
    from pathlib import Path
    f = Path(__file__).resolve().parents[1] / "output/auburn-university-2022-2023/02_program_year.csv"
    if not f.exists():
        import pytest
        pytest.skip("Auburn tables not built")
    csv.field_size_limit(sys.maxsize)
    rows = {r["degree_title_raw"]: r for r in csv.DictReader(open(f, encoding="utf-8-sig"))}
    if "Horticulture — MS" not in rows:
        import pytest
        pytest.skip("not the full Auburn build (e.g. the quickstart sample)")
    unit = lambda t: (json.loads(rows[t]["degree_college_names"] or "[]"), json.loads(rows[t]["degree_department_names"] or "[]"))
    assert unit("Horticulture — MS") == (["College of Agriculture"], ["Horticulture"])               # department of its shared record, p.1559
    assert unit("Biomedical Sciences — MS") == (["College of Veterinary Medicine"], [])             # printed p.1436, not the name match
    assert unit("Applied Economics (Liberal Arts Track) — PhD")[0] != ["College of Forestry, Wildlife and Environment"]   # jointly offered
    assert unit("Economics (Forestry) — PhD")[0] == ["College of Forestry, Wildlife and Environment"]
    assert all("Graduate School" not in r["degree_college_names"] for r in rows.values())
    # a program nested under a shared record takes its department only when that record's list prints it
    assert unit("Business Administration — MBA")[1] == []                                          # outline puts it under Finance — MS, PhD
    assert unit("Business - (Concentrations in Finance, Information Systems, and Management) — PhD")[1] == []
    assert unit("Music Education: Instrumental or Vocal — MS, MEd, EdS, PhD")[1] == ["Curriculum and Teaching"]
    # or names its page in other words, with one of its awards when it prints any (review of 644a478)
    assert unit("Master of Technical and Professional Communication — MTPC")[1] == ["English"]   # 'Technical and Professional Communication — MTPC (p. 1537)'
    assert unit("Collaborative Teacher Special Education: K–12 — MEd/MS, EdS")[1] == ["Special Education, Rehabilitation, and Counseling"]
    ev = {}
    for e in csv.DictReader(open(f.parent / "evidence.csv", encoding="utf-8-sig")):
        if e["table"] == "02":
            ev.setdefault((e["row_key"], e["column"]), set()).add(e["source_block_id"])
    bio = rows["Biomedical Sciences — MS"]
    assert (bio["degree_year_id"], "degree_college_names") in ev                                     # college override carries its block
    psych = rows["Industrial & Organizational Psychology (Non-Thesis) — MS"]
    assert ev[(psych["degree_year_id"], "degree_department_names")] == {"p1621:b035"}


def test_blocks_naming_spans_blocks():   # review of 644a478: a college name printed across two blocks
    from catalog_extractor.assemble import blocks_naming
    text = {"a": "All graduate faculty of the College of Veterinary", "b": "Medicine participate.", "c": "Other text."}
    assert blocks_naming(["a", "b", "c"], text, "College of Veterinary Medicine") == ["a", "b"]
    assert blocks_naming(["c"], text, "College of Veterinary Medicine") == []


def test_grid_choice_claims_only_the_unpriced_rows_in_its_column():
    from catalog_extractor.assemble import _attach_grid_choices, _words

    refs = [f"item:7:{index}" for index in range(7)]

    def item(text, codes=(), hours="", term=1):
        return {"kind": "grid_item", "table": 1, "year_number": 1, "term_number": term,
                "text": text, "codes": list(codes), "hours": hours}

    indexed = dict(zip(refs, [
        item("Select one of the following:", hours="4"),
        item("BIOL 1000 & BIOL 1001", ("BIOL 1000", "BIOL 1001")),
        item("CHEM 1000", ("CHEM 1000",), term=2),
        item("BIOL 1020", ("BIOL 1020",)),
        item("ENGL 1100", ("ENGL 1100",), hours="3"),
        item("BIOL 1090", ("BIOL 1090",)),
        item("CHEM 1100", ("CHEM 1100",), hours="4", term=2),
    ]))
    term = {"key": "fall", "source": "term", "members": [refs[i] for i in (1, 3, 4, 5)]}
    other = {"key": "spring", "source": "term", "members": [refs[i] for i in (2, 6)]}
    choice = {"key": "choice", "source": "selection", "rule": [refs[0]], "parent": "fall",
              "operator": "choose_credits", "credits_min": 4, "credits_max": 4, "members": []}
    fall, spring, selected = _attach_grid_choices([term, other, choice], refs, indexed, _words())
    assert fall["members"] == [refs[4], refs[5]]
    assert spring == other
    assert selected["members"] == [refs[1], refs[3]]
    assert selected["operator"] == "one_of"
    assert selected["count_min"] is None and selected["count_max"] is None
    assert "single_choice_credit" not in selected
    assert selected["credits_min"] == selected["credits_max"] == 4
    assert choice["members"] == []

    indexed[refs[1]] = item("BIOL 1000", ("BIOL 1000",))
    _, _, single = _attach_grid_choices([term, other, choice], refs, indexed, _words())
    assert single["count_min"] == single["count_max"] == 1
    assert single["single_choice_credit"] == 4

    indexed[refs[0]]["hours"] = "3-4"
    _, _, variable = _attach_grid_choices([term, other, choice], refs, indexed, _words())
    assert "single_choice_credit" not in variable

    indexed[refs[0]]["hours"] = "4"
    indexed[refs[3]]["mentions"] = [("MATH 1100", "reference")]
    _, _, multi_reference = _attach_grid_choices([term, other, choice], refs, indexed, _words())
    assert "single_choice_credit" not in multi_reference


def test_printed_recommendation_cannot_become_a_required_experience():
    from catalog_extractor.assemble import _requirements, _required_program_experience
    import re

    text = "BIOL 6920 Internship (strongly recommended)"
    program = {"section_id": 1, "title": "Biology", "blocks": ["p0001:b001"], "start_page": 1}
    item = {"program_id": 1, "kind": "table_item", "text": text, "codes": ["BIOL 6920"],
            "blocks": program["blocks"], "pages": [1], "hours": "3"}
    group = {"program_id": 1, "key": "1:1", "operator": "all", "members": ["item:1:0"]}
    course = {"course_id": "biology:BIOL6920", "course_year_id": "biology:BIOL6920:year",
              "course_code_raw": "BIOL 6920", "course_title_raw": "Internship"}
    cols = {"degree_id", "course_id", "group_course_required_flag", "required_for_all_students",
            "group_relationship_types", "requirement_item_raw", "requirement_source_block_ids"}
    blocks = {"p0001:b001": f"{text}\n3"}
    rows, _, _ = _requirements([program], [item], [group], {1: "biology"}, {"BIOL 6920": course}, {},
                               "school", "year", cols, "catalog", {}, block_text=blocks)
    assert rows[0]["group_relationship_types"] == '["recommended_only"]'
    assert rows[0]["group_course_required_flag"] == "" and rows[0]["required_for_all_students"] == "0"
    program_row = {"degree_id": "biology", "degree_year_id": "biology:year", "stated_experiential_requirement_raw": ""}
    assert not _required_program_experience([program_row], rows, [course], blocks, re.compile("Internship"), "catalog")
    assert program_row["stated_experiential_requirement_raw"] == ""


def test_marked_credit_waiver_keeps_ordinary_and_reduced_totals_separate():
    from catalog_extractor.assemble import _conditional_table_credits, _group_bounds, _words

    text = ("If a survey of special education course was completed prior to unconditional admission, the 3-hour course "
            "requirement for RSED 6000 will be waived resulting in 21 hours in Professional Studies and 33 total program hours.")
    root = {"key": "plan", "source": "table", "rule": ["total"], "credits_min": 36, "credits_max": 36,
            "overlay": {"requirement_group_credits_min": 33, "requirement_group_credits_max": 33},
            "overlay_sources": {"requirement_group_credits_min": ["note"], "requirement_group_credits_max": ["note"]}}
    component = {"key": "component", "source": "heading", "parent": "plan", "name": "Professional Studies: 24 hours",
                 "members": ["waived"], "credits_min": 24, "credits_max": 24}
    indexed = {"total": {"kind": "total", "table": 1},
               "waived": {"codes": ["RSED 6000"], "table": 1, "hours": "3", "footnotes": ["2"]}}
    note = {"text": text, "blocks": ["p0001:b002"], "table": 1, "footnotes": ["2"]}
    pattern = _words().marked_credit_waiver
    groups = [root, component]
    normal, _, reduced_component, reduced_total = _conditional_table_credits(groups, indexed, {(1, "2"): [note]}, pattern)
    assert _group_bounds(normal, normal["overlay"])["requirement_group_credits_min"] == 36
    assert root["overlay"]["requirement_group_credits_min"] == 33
    assert (reduced_component["parent"], reduced_component["credits_min"]) == ("component", 21)
    assert (reduced_total["parent"], reduced_total["credits_max"]) == ("plan", 33)
    assert reduced_total["overlay"]["conditional_requirement_rule_raw"] == text
    assert indexed[reduced_total["rule"][0]]["blocks"] == note["blocks"]
    assert _conditional_table_credits(groups, indexed, {(2, "2"): [note]}, pattern) == groups
    assert _conditional_table_credits(groups, indexed, {(1, "2"): [note, note]}, pattern) == groups


def test_marked_residency_clearance_applies_to_residency_and_keeps_it_required():
    from catalog_extractor.assemble import _requirements

    text = ("Clearance for Clinical Residency includes completion of all other coursework. "
            "Exceptions require approval using the Student Petition Form.")
    blocks = {"p0001:b001": "EDU 6250 Seminar in Clinical Residency",
              "p0001:b002": "EDU 7920 Clinical Residency", "p0001:b003": text}
    program = {"section_id": 1, "title": "Education", "blocks": list(blocks), "start_page": 1}
    owner = {"program_id": 1, "table": 1, "pages": [1], "footnotes": ["3"]}
    codes = ("EDU 6250", "EDU 7920")
    items = [{**owner, "kind": "table_item", "codes": [code], "text": blocks[b], "blocks": [b]}
             for code, b in zip(codes, blocks)]
    items.append({**owner, "kind": "footnote", "text": text, "blocks": ["p0001:b003"]})
    group = {"program_id": 1, "key": "1:1", "operator": "all", "members": ["item:1:0", "item:1:1"]}
    courses = {code: {"course_id": code, "course_year_id": code + ":year"} for code in codes}
    cols = {"course_id", "required_for_all_students", "requirement_condition_raw", "conditional_requirement_rule_raw"}
    rows, _, ev = _requirements([program], items, [group], {1: "education"}, courses, {}, "school", "year", cols,
                                "catalog", {}, block_text=blocks)
    assert rows[0]["requirement_condition_raw"] == ""
    assert rows[1]["requirement_condition_raw"] == text
    assert all(r["required_for_all_students"] == "1" and not r["conditional_requirement_rule_raw"] for r in rows)
    assert [e["source_block_id"] for e in ev if e["column"] == "requirement_condition_raw"] == ["p0001:b003"]


def test_marked_experience_emits_the_course_and_its_certification_qualification():
    import re

    from catalog_extractor.assemble import _requirements, _required_program_experience, _words

    note = "Successful completion of a practicum shall be required for certification in a new area of special education."
    blocks = {"p0001:b001": "EDU 7910\nPracticum 2", "p0001:b002": f"2\n{note}"}
    p = {"section_id": 1, "title": "Education", "blocks": list(blocks), "start_page": 1}
    marker = {"program_id": 1, "table": 1, "pages": [1], "footnotes": ["2"]}
    course = {"course_id": "EDU7910", "course_year_id": "EDU7910:year", "course_code_raw": "EDU 7910",
              "course_title_raw": "Practicum"}
    items = [{**marker, "kind": "table_item", "codes": ["EDU 7910"], "text": "EDU 7910 Practicum", "blocks": ["p0001:b001"]},
             {**marker, "kind": "footnote", "text": note, "blocks": ["p0001:b002"]}]
    group = {"program_id": 1, "key": "1:1", "operator": "all", "members": ["item:1:0"]}
    cols = {"course_id", "degree_id", "required_for_all_students", "group_course_required_flag", "requirement_group_year_id",
            "group_link_resolution_status", "requirement_item_raw", "requirement_source_block_ids", "conditional_requirement_rule_raw"}
    rows, _, evidence = _requirements([p], items, [group], {1: "edu"}, {"EDU 7910": course}, {}, "school", "year",
                                      cols, "catalog", {}, block_text=blocks)
    assert rows[0]["required_for_all_students"] == "0" and rows[0]["group_course_required_flag"] == ""
    assert rows[0]["conditional_requirement_rule_raw"] == note
    program_row = {"degree_id": "edu", "degree_year_id": "edu:year", "stated_experiential_requirement_raw": ""}
    ev = _required_program_experience([program_row], rows, [course], blocks, re.compile("Practicum"), "catalog",
                                      _words().marked_experience_applicability, evidence)
    assert program_row["stated_experiential_requirement_raw"] == f'{blocks["p0001:b001"]}\n{note}'
    assert [e["source_block_id"] for e in ev] == list(blocks)


def test_outside_unit_elective_rule_stays_on_the_unique_marked_slot():
    from catalog_extractor.assemble import _outside_elective_slots, _words

    marked = {"table": 1, "kind": "grid_item", "text": "Electives", "footnotes": ["5"], "hours": "6",
              "blocks": ["p0001:b001"], "pages": [1]}
    indexed = {"marked": marked, "same_marker_other_table": {**marked, "table": 2},
               "unmarked": {**marked, "footnotes": []}}
    rule = "Electives must be selected from courses outside the School of Engineering."
    note = {"text": f"{rule} Students must see their advisors for appropriate electives.",
            "blocks": ["p0001:b002"], "pages": [1]}
    group = {"key": "term", "source": "term", "members": list(indexed)}
    pattern = _words().marked_outside_elective
    term, slot = _outside_elective_slots([group], indexed, {(1, "5"): [note]}, pattern)
    assert term["members"] == ["same_marker_other_table", "unmarked"]
    assert slot["members"] == ["marked"] and slot["parent"] == term["key"]
    assert slot["operator"] == "choose_credits" and slot["credits_min"] == slot["credits_max"] == 6
    assert slot["overlay"] == {"eligible_course_rule_raw": rule, "eligible_pool_complete_flag": 0}
    assert indexed[slot["rule"][0]]["blocks"] == ["p0001:b002"]

    conflicting = {**note, "text": f"{rule} Select from the following: EDU 1234 or EDU 2345."}
    assert _outside_elective_slots([group], indexed, {(1, "5"): [conflicting]}, pattern) == [group]


def test_marked_plan_rules_keep_condition_and_sequence_in_their_printed_scopes():
    from catalog_extractor.assemble import _requirements

    condition = ("If students do not pass the EDU 1AA0 Education Entrance Exam, "
                 "they must take EDU 1100 Education Fundamentals as a Group 2 course.")
    sequence = ("Students are required to complete a two-course history sequence or a two-course literature sequence. "
                "They are also required to complete one Core History or Core Literature in the discipline not selected as the sequence.")
    advice = "See an adviser about appropriate courses from Group 2."
    labels = ("Course from Education Group 1 or 2", "Core History", "Core Literature")
    texts = (*labels, condition, sequence, advice)
    blocks = {f"p0001:b{i + 1:03d}": text for i, text in enumerate(texts)}
    program = {"section_id": 1, "title": "Education", "blocks": list(blocks), "start_page": 1}
    items = [{"program_id": 1, "kind": "grid_item" if i < 3 else "footnote", "codes": [],
              "table": 1, "text": text, "blocks": [block], "pages": [1], "hours": "",
              "footnotes": [marker]}
             for i, ((block, text), marker) in enumerate(zip(blocks.items(), ("3 & 4", "1", "1", "3", "1", "4")))]
    groups = [{"program_id": 1, "key": "plan", "source": "table", "operator": "all", "credits_min": 120},
              {"program_id": 1, "key": "spring", "source": "term", "operator": "all", "credits_min": 15,
               "parent": "plan", "members": ["item:1:0", "item:1:1"]},
              {"program_id": 1, "key": "fall", "source": "term", "operator": "all", "credits_min": 15,
               "parent": "plan", "members": ["item:1:2"]}]
    cols = {"course_id", "link_row_type", "requirement_operator", "requirement_rule_raw", "requirement_footnote_raw",
            "conditional_requirement_rule_raw", "alternative_path_rule_raw", "sequence_mandatory_flag",
            "requirement_group_id", "requirement_group_year_id", "parent_requirement_group_id", "requirement_item_raw",
            "requirement_group_credits_min", "group_rule_source_block_ids"}

    def assemble(known=("EDU 1AA0", "EDU 1100"), slot_items=items, plan_groups=groups):
        return _requirements([program], slot_items, plan_groups, {1: "education"}, dict.fromkeys(known, {}),
                             {}, "school", "year", cols, "catalog", {}, block_text=blocks)

    rows, _, evidence = assemble()
    rule, = [r for r in rows if r["conditional_requirement_rule_raw"]]
    route, = [r for r in rows if r["sequence_mandatory_flag"]]
    slot, = [r for r in rows if r["requirement_item_raw"] == labels[0]]
    plan, = [r for r in rows if r["requirement_group_credits_min"] == "120"]
    assert rule["link_row_type"] == route["link_row_type"] == "requirement_only"
    assert rule["course_id"] == route["course_id"] == ""
    assert rule["requirement_rule_raw"] == condition and route["requirement_rule_raw"] == sequence
    assert slot["requirement_footnote_raw"] == f"{condition}\n{advice}"
    assert rule["parent_requirement_group_id"] == slot["requirement_group_id"]
    assert route["parent_requirement_group_id"] == plan["requirement_group_id"]
    assert route["alternative_path_rule_raw"] == sequence and route["sequence_mandatory_flag"] == "1"
    assert rule["group_rule_source_block_ids"] == '["p0001:b004"]'
    assert {(e["column"], e["source_block_id"]) for e in evidence if e["column"] in
            {"conditional_requirement_rule_raw", "sequence_mandatory_flag", "alternative_path_rule_raw"}} == {
        ("conditional_requirement_rule_raw", "p0001:b004"), ("sequence_mandatory_flag", "p0001:b005"),
        ("alternative_path_rule_raw", "p0001:b005")}
    assert all(not r["conditional_requirement_rule_raw"] for r in assemble(("EDU 1AA0",))[0])
    mismatched = [{**items[0], "text": "Course from Education Group 3"}, *items[1:]]
    assert all(not r["conditional_requirement_rule_raw"] for r in assemble(slot_items=mismatched)[0])
    already = {**groups[0], "key": "prior", "rule": ["item:1:4"], "operator": "rule_only"}
    assert len([r for r in assemble(plan_groups=[*groups, already])[0] if r["requirement_rule_raw"] == sequence]) == 1


def test_course_condition_requires_the_matching_table_footnote():
    from catalog_extractor.assemble import _course_condition, _merge_condition, _pair_fields, _words

    condition = "The following courses or equivalents are required if not previously completed: BIOL 1000, BIOL 1001."
    blocks = {"a": condition, "b": "Required if not previously completed."}
    notes = {(1, "2"): [{"text": condition, "blocks": ["a"]}],
             (2, "2"): [{"text": blocks["b"], "blocks": ["b"]}]}
    item = {"table": 1, "footnotes": ["1,2"]}
    w = _words()
    assert _course_condition(item, "BIOL 1000", notes, blocks, w) == (condition, ["a"], True)
    assert _course_condition(item, "BIOL 1030", notes, blocks, w) == ("", [], False)
    assert _course_condition({**item, "table": 2}, "BIOL 1030", notes, blocks, w) == (blocks["b"], ["b"], False)
    waiver = "If equivalents of the following courses were completed at an undergraduate level, the credit hours will be waived: BIOL 1000."
    notes[(1, "2")] = [{"text": waiver, "blocks": ["c"]}]
    assert _course_condition(item, "BIOL 1000", notes, {"c": waiver}, w) == (waiver, ["c"], True)
    assert _course_condition(item, "BIOL 1001", notes, {"c": waiver}, w) == ("", [], False)
    prior = "Take BIOL 1100 if the introductory course was completed."
    assert _merge_condition(prior, waiver) == prior + "\n" + waiver
    wrapped = prior + "\n" + waiver.replace("courses were", "courses\nwere")
    assert _merge_condition(wrapped, waiver) == wrapped

    row = {"link_row_type": "course_membership", "degree_id": "d", "course_id": "b",
           "requirement_group_id": "g", "group_relationship_types": ["individually_required"],
           "group_link_resolution_status": ["conditional"]}
    _pair_fields([row], {})
    assert row["required_for_all_students"] == "0"
    other = {**row, "requirement_group_id": "independent", "group_link_resolution_status": ["resolved"]}
    _pair_fields([row, other], {})
    assert row["required_for_all_students"] == other["required_for_all_students"] == "1"


def test_credential_family_follows_variant_evidence_instead_of_the_shared_heading():
    from catalog_extractor.assemble import _credential_parent_evidence, _words

    outline = "Life Science — Graduate Certificate, MS, PhD"
    degree = "Life Science — MS"
    option = "Life Science — MS (Non-Thesis Option)"
    stats = "Statistics — MS"
    stats_option = "Statistics (Non-Thesis) — MS"
    text = {"p0001:b001": outline, "p0002:b001": degree, "p0002:b002": option,
            "p0003:b001": stats_option, "p0005:b001": stats,
            "p0005:b002": "• Statistics (Non-Thesis) — M.S. (p. 3)"}
    rows = [{"degree_id": key, "degree_year_id": f"{key}:2022", "degree_title_raw": title,
             "parent_degree_id": parent, "program_family_id": parent or key, "program_record_type": kind}
            for key, title, parent, kind in (
                ("overview", outline, "", "certificate"),
                ("life-ms", degree, "overview", "degree"),
                ("life-option", option, "overview", "option"),
                ("stats", stats, "", "degree"),
                ("stats-option", stats_option, "math", "degree"),
            )]
    sources = {key: {"title": title, "start_page": page, "blocks": blocks}
               for key, title, page, blocks in (
                   ("overview", outline, 1, ["p0001:b001"]),
                   ("life-ms", degree, 2, ["p0002:b001"]),
                   ("life-option", option, 2, ["p0002:b002"]),
                   ("stats", stats, 5, ["p0005:b001", "p0005:b002"]),
                   ("stats-option", stats_option, 3, ["p0003:b001"]),
               )}
    evidence = _credential_parent_evidence(rows, sources, text, _words(), "doc")
    assert [(r["parent_degree_id"], r["program_family_id"]) for r in rows] == [
        ("", "overview"), ("", "life-ms"), ("life-ms", "life-ms"), ("", "stats"), ("stats", "stats"),
    ]
    assert {e["source_block_id"] for e in evidence if e["row_key"] == "stats-option:2022"} == {
        "p0003:b001", "p0005:b001", "p0005:b002",
    }


def test_credential_variant_can_be_listed_with_a_different_family_name():
    from catalog_extractor.assemble import _listed_credential_families, _words

    text = {"cross_reference": "• Human Development & Family Science — Marriage and Family Therapy Option — MS (p. 4)",
            "correct_page": "• Human Development & Family Science — Marriage and Family Therapy Option — M.S. (p. 3)",
            "different_award": "• Human Development & Family Science — Marriage and Family Therapy Option — PhD (p. 3)"}
    program = {"title": "Marriage and Family Therapy Option — MS (Thesis/Non-Thesis)", "start_page": 3}
    assert _listed_credential_families(program, {"blocks": list(text)}, text, _words()) == {
        "human development & family science": ["correct_page"],
    }


def test_combined_record_keeps_credit_totals_at_the_printed_scope():
    from catalog_extractor.assemble import _programs, columns
    from catalog_extractor.pipeline import load_profile

    program = {"title": "Computing — ABM", "record_type": "degree", "award": "ABM", "level": "combined",
               "section_id": 1, "start_page": 10, "end_page": 10, "path": [], "blocks": ["p0010:b001"]}
    item = {"kind": "total", "hours": "21", "blocks": ["p0010:b001"]}
    args = ([program], {1: [item]}, {}, {}, {}, "school", "2022-2023",
            load_profile("default"), columns("02"), "doc")
    result, _, _ = _programs(*args, blocks={"p0010:b001": {"text": "Total Hours: 21"}})
    assert result[0]["total_required_credits_min"] == result[0]["total_required_credits_max"] == ""

    item["hours"] = "141"
    result, _, _ = _programs(*args, blocks={"p0010:b001": {"text": "Total Hours for Both Degrees: 141"}})
    assert result[0]["total_required_credits_min"] == result[0]["total_required_credits_max"] == "141"


def test_printed_award_suffix_keeps_slash_awards_and_distinguishing_qualifiers():
    from catalog_extractor.assemble import _printed_awards, _words

    w = _words()
    base = {"level": "graduate", "record_type": "degree", "award": "", "section_id": 1}
    multi_award = _printed_awards({**base, "title": "Education — MEd/MS, EdS, PhD"}, w)
    assert multi_award["award"] == "MEd, MS, EdS, PhD"
    assert program_keys([multi_award], "u")[1] == "u:graduate:education:med-ms-eds-phd"
    distance = _printed_awards({**base, "title": "Education — M.S. (Distance)"}, w)
    assert distance["award"] == "MS"
    assert program_keys([distance], "u")[1] == "u:graduate:education-distance:ms"
    unknown = _printed_awards({**base, "title": "Education — Professional Track"}, w)
    assert unknown["award"] == ""
    established = {**base, "title": "Business - (Concentrations in Finance and Management) — PhD", "award": "PhD"}
    assert program_keys([established], "u")[1] == "u:graduate:business-concentrations-in-finance-and-management-phd:phd"


def test_printed_bullet_lists_keep_their_rules_and_stop_at_prose():
    from catalog_extractor.assemble import _printed_list_groups, _src, _words

    blocks = {
        "p0001:b001": "Required Courses: (6 hours, 3 credit hours each)",
        "p0001:b002": "• CSCE 2100 Programming",
        "p0001:b003": "• CSCE 2110 Programming II",
        "p0001:b004": "Computing Electives: (3 hours - choose one course)",
        "p0001:b005": "• CSCE 3100 Systems\n• CSCE 3200 Algorithms",
        "p0001:b006": "Students should see their advisor.",
        "p0001:b007": "• CSCE 9900 Project",
    }
    program = {"section_id": 4, "blocks": list(blocks)}
    indexed = {}
    groups = _printed_list_groups(program, [], [], indexed, blocks, _words())
    required, choice = groups
    assert (required["operator"], required["credits_min"]) == ("all", 6)
    assert [indexed[k]["hours"] for k in required["members"]] == ["3", "3"]
    assert (choice["operator"], choice["count_min"], choice["count_max"], choice["credits_max"]) == ("choose_courses", 1, 1, 3)
    assert [indexed[k]["codes"] for k in choice["members"]] == [["CSCE 3100"], ["CSCE 3200"]]
    assert _src(choice["rule"], indexed) == ([1], ["p0001:b004"])
    assert _src(choice["members"], indexed) == ([1], ["p0001:b005"])

    claimed = {"item:4:0": {"codes": ["CSCE 2100"], "blocks": ["p0001:b002"]}}
    got = _printed_list_groups(program, [], list(claimed), claimed, blocks, _words())
    assert [g["operator"] for g in got] == ["choose_courses"]
    blocks["p0001:b005"] = "• CSCE 3100 Systems\n• Contact the department."
    assert _printed_list_groups(program, [], list(claimed), claimed, blocks, _words()) == []


def test_named_footnote_requires_an_exact_unique_slot_in_the_same_table():
    from catalog_extractor.assemble import _footnote_rows, _words

    slot = {"kind": "grid_item", "text": "Professional Elective", "table": 1, "blocks": ["p0007:b009"]}
    note = {"kind": "footnote", "text": "Professional elective options: CSCE 3200 Algorithms.", "table": 1,
            "footnotes": ["1"], "mentions": [["CSCE 3200"]], "pages": [8], "blocks": ["p0008:b002"]}
    courses = {"CSCE 3200": {"course_year_id": "d:2023", "course_id": "d"}}

    def rows(*notes):
        indexed = {f"item:4:{i}": item for i, item in enumerate([slot, *notes])}
        return _footnote_rows({"section_id": 4, "start_page": 7}, "p", "y", indexed,
                              set(courses), courses, _words(), "doc", {}, "sy", "u", {}, [])[0]

    row, = rows(note)
    assert row["course_id"] == "d"
    assert row["requirement_source_block_ids"] == ["p0007:b009", "p0008:b002"]
    assert row["course_reference_source_block_ids"] == ["p0008:b002"]
    assert rows(dict(note, table=2)) == []
    assert rows(dict(note, text="Additional professional elective options: CSCE 3200 Algorithms.")) == []
    assert rows(note, dict(note, footnotes=["2"])) == []
    assert rows(note, dict(note, table=2, footnotes=["2"])) == [row]


def test_assembly_uses_only_l4_records_for_compatible_units(tmp_path, monkeypatch):
    from catalog_extractor import l4
    from catalog_extractor.assemble import _assembly_results

    def make_run(name, source=None, records=None):
        path = tmp_path / name
        path.mkdir()
        (path / "run.json").write_text(json.dumps({"source_run": str(source)} if source else {}))
        if records is not None:
            (path / "results_requirements.json").write_text(json.dumps(records))
        return path

    first = make_run("old")
    current = make_run("current")
    units = {first: [("changed", "old context"), ("stable", "same context"), ("missing", "old block")],
             current: [("changed", "new context"), ("stable", "same context"), ("missing", "new block")]}
    monkeypatch.setattr(l4, "load_units", lambda run, kind: units[run])
    old = make_run("prior_results", first, {"stable": {"fields": {"all": "old valid"}},
                                           "changed": {"fields": {"all": "stale"}},
                                           "missing": {"fields": {"all": "stale"}}})
    targeted = make_run("spot_results", current, {"stable": {"error": "failed retry"},
                                                   "changed": {"fields": {"all": "new valid"}}})
    combined, missing = _assembly_results(current, [old, targeted])
    assert combined["requirements"] == {"stable": {"fields": {"all": "old valid"}},
                                        "changed": {"fields": {"all": "new valid"}}}
    assert missing == {"requirements": ["missing"]}


def test_bullet_group_explicit_choice_and_credit_scopes():
    from catalog_extractor.assemble import _printed_list_groups, _words

    blocks = {"p0001:b001": "", "p0001:b002": "• CSCE 2100 Programming", "p0001:b003": "• CSCE 2110 Programming II"}
    p = {"section_id": 4, "blocks": list(blocks)}
    for heading, operator, credits, count, per_course in (
        ("Required Courses: (3 hours - choose one course)", "choose_courses", 3, 1, ""),
        ("Required Courses: (3 credit hours each, 6 hours total)", "all", 6, None, "3"),
        ("Required Courses: (3 credit hours each)", "all", None, None, "3"),
        ("Degree Electives: (3 credit hours each; choose one course)", "choose_courses", None, 1, "3"),
        ("Degree Electives: (choose 3 hours)", "choose_credits", 3, None, ""),
        ("Degree Electives: (two courses, 6 hours total)", "choose_courses", 6, 2, ""),
    ):
        indexed = {}
        blocks["p0001:b001"] = heading
        group, = _printed_list_groups(p, [], [], indexed, blocks, _words())
        assert group["operator"] == operator
        assert group["credits_min"] == group["credits_max"] == credits
        assert group["count_min"] == group["count_max"] == count
        assert [indexed[k]["hours"] for k in group["members"]] == [per_course, per_course]


def test_scoped_footnote_cannot_change_another_requirement_group():
    from catalog_extractor.assemble import _with_l4

    item = {"kind": "grid_item", "table": 1, "footnotes": ["5"]}
    note = {"kind": "footnote", "table": 1, "footnotes": ["5"]}
    indexed = {"item:4:0": item, "item:4:1": {"kind": "grid_item", "table": 1}, "item:4:2": note}
    target = {"key": "4:1", "members": ["item:4:1"], "operator": "all", "credits_min": 12}
    model = {"l3": "4:1", "l3_values": {"requirement_operator": "all"},
             "fields": {"requirement_operator": "one_of", "requirement_rule_raw": "Choose one.",
                        "requirement_group_credits_min": 3},
             "sources": {"requirement_rule_raw": ["item:4:2"]}}
    result = {"fields": {"groups": [model]}}
    got, = _with_l4([target], result, 4, indexed)
    assert got["operator"] == "all" and got["overlay"] == {} and got["overlay_sources"] == {}
    got, = _with_l4([dict(target, members=["item:4:0", "item:4:1"])], result, 4, indexed)
    assert got["overlay"] == {}
    got, = _with_l4([dict(target, members=["item:4:0"])], result, 4, indexed)
    assert got["overlay"]["requirement_operator"] == "one_of"


def test_overview_links_follow_printed_awards_to_existing_degree_rows():
    from catalog_extractor.assemble import _overview_award_routes, _words, route_awards

    degree, ma, phd = "u:graduate:history:certificate", "u:graduate:history:ma", "u:graduate:history:phd"
    common = {"degree_level": "graduate", "degree_pdf_pages": "[10, 11]"}
    umbrella = {**common, "degree_id": degree, "program_record_type": "certificate",
                "degree_title_raw": "History — MA, PhD, Graduate Certificate", "award_abbreviation": ""}
    masters = {**common, "degree_id": ma, "program_record_type": "degree",
               "degree_title_raw": "History — MA", "award_abbreviation": "MA"}
    doctorate = {**common, "degree_id": phd, "program_record_type": "degree",
                 "degree_title_raw": "History — PhD", "award_abbreviation": "PhD"}
    words = _words()
    plan = _overview_award_routes([umbrella, masters, doctorate], words)
    assert _overview_award_routes([umbrella, masters], words) == {}
    assert _overview_award_routes([umbrella, masters, dict(doctorate, degree_pdf_pages="[16]")], words) == {}
    blocks = {"a": "Shared program policy", "b": "PhD Requirements", "c": "HIST 8700 Historical Methods",
              "d": "Graduate Certificate in Public History", "e": "HIST 7910 Public History Internship"}
    rows = [{"degree_id": degree, "requirement_group_id": f"{degree}:rg:{key}", "requirement_source_block_ids": [key]}
            for key in ("a", "c", "e")]
    routed, _ = route_awards(rows, [], plan, {degree: {"blocks": list(blocks)}}, blocks, words, "2023")
    got = {r["requirement_source_block_ids"][0]: r["degree_id"] for r in routed}
    assert got == {"a": degree, "c": phd, "e": degree}


def test_heading_and_trailing_credit_lists_keep_prerequisites_out_of_membership():
    from catalog_extractor.assemble import _printed_list_groups, _words

    blocks = {"p0001:b001": "Required (6 hours)", "p0001:b002": "CIVL 6820 Materials (3) (Required)",
              "p0002:b001": "CIVL 7870 Design (3) (Required - prerequisite CIVL 6820)",
              "p0002:b002": "Electives (3 hours)", "p0002:b003": "CIVL 6810 Pavement (3)",
              "p0002:b004": "CIVL 6970 Topics (3, e.g. Binders)"}
    p = {"section_id": 2, "blocks": list(blocks)}
    indexed = {}
    required, choices = _printed_list_groups(p, [], [], indexed, blocks, _words())
    assert (required["operator"], required["credits_min"]) == ("all", 6)
    assert (choices["operator"], choices["credits_min"]) == ("choose_credits", 3)
    assert [indexed[k]["codes"] for k in required["members"]] == [["CIVL 6820"], ["CIVL 7870"]]
    assert all(indexed[k]["hours"] == "3" for k in required["members"] + choices["members"])
    blocks["p0002:b004"] = "CIVL 6970 Topics"
    assert [g["operator"] for g in _printed_list_groups(p, [], [], {}, blocks, _words())] == ["all"]


def test_grid_inline_alternatives_keep_a_printed_choice_under_the_term():
    from catalog_extractor.assemble import _split_inline_grid_alternatives, _words

    term = {"key": "term", "source": "term", "operator": "all", "path": ["Year 1", "Fall"], "members": ["a", "b", "c"]}
    indexed = {"a": {"codes": ["HIST 1210", "HIST 1010"], "text": "HIST 1210 History or 1010 World History",
                     "hours": "3", "blocks": ["p0007:b010"], "pages": [7]},
               "b": {"codes": ["BIOL 1010", "BIOL 1011"], "text": "BIOL 1010 Biology & BIOL 1011 Lab",
                     "hours": "4", "blocks": ["p0007:b020"], "pages": [7]},
               "c": {"codes": ["AGRI 3000", "BIOL 3000"], "text": "AGRI 3000 Genetics (or BIOL 3000 & 3001)",
                     "hours": "4", "blocks": ["p0007:b030"], "pages": [7]}}
    parent, choice = _split_inline_grid_alternatives([term], indexed, _words())
    assert parent["members"] == ["b", "c"] and parent["export_anchor"] == (7, "p0007:b010")
    assert choice["operator"] == "one_of" and choice["parent"] == "term" and choice["credits_min"] == 3
    assert choice["members"] == choice["rule"] == ["a"]


def test_grid_core_choice_uses_one_printed_credited_slot_without_course_links():
    from catalog_extractor.assemble import _marked_plan_rules, _split_inline_grid_alternatives, _words

    terms = ("Core Literature II or Core Humanities", "Core History or Core", "Core History / Core Humanities",
             "Core Literature or Core History")
    items = {
        str(i): {"codes": [], "text": text, "hours": "3" if i < 3 else "", "pages": [1], "blocks": [f"p0001:b{i:03d}"],
                 "kind": "grid_item", "table": 1, "footnotes": ["2"] if not i else []}
        for i, text in enumerate(terms)
    }
    plan = {"key": "plan", "source": "table"}
    group = {"key": "spring", "parent": "plan", "source": "term", "members": list(items), "credits_min": 15}
    menus = [("Humanities", "Literature", []), ("Social Sciences", "History", [])]
    w = _words()
    parent, choice = _split_inline_grid_alternatives([group], items, w, menus)
    assert parent["members"] == ["1", "2", "3"] and parent["credits_min"] == 15
    assert choice["operator"] == "one_of" and choice["parent"] == "spring"
    assert choice["rule"] == choice["members"] == ["0"]
    assert choice["credits_min"] == choice["credits_max"] == 3
    assert not items["0"]["codes"]
    note = {"kind": "footnote", "text": "Students are required to complete a two-course history sequence or a two-course literature sequence."
            " They are also required to complete one Core History or Core Literature in the discipline not selected as the sequence."}
    items["note"] = note
    rule, = _marked_plan_rules([plan, parent, choice], ["note"], items, {(1, "2"): [note]}, set(), w)
    assert rule["parent"] == "plan" and rule["rule"] == ["note"]


def test_group_bounds_guard_reversed_printed_ranges_and_mis_scoped_overlays():
    from catalog_extractor.assemble import _group_bounds

    assert list(_group_bounds({"credits_min": 19, "credits_max": 17}, {}).values()) == [17, 19, None, None]
    assert list(_group_bounds({"credits_min": 27, "credits_max": 27}, {
        "requirement_group_credits_max": 18}).values()) == [27, 27, None, None]
    assert list(_group_bounds({}, {"requirement_group_course_count_min": 3,
                                  "requirement_group_course_count_max": 1}).values()) == [None, None, None, None]
    assert list(_group_bounds({"credits_min": 0, "credits_max": 3}, {
        "requirement_group_credits_max": 2}).values()) == [0, 2, None, None]


def test_raw_term_heading_uses_the_printed_column_label():
    from catalog_extractor.assemble import _printed_requirement_heading

    printed = [("p0001:b001", {"Term Course 1 Hours Course 2 Hours", "Term"})]
    assert _printed_requirement_heading(printed, "Term 2", "p0001:b007", "term", "Term") == ("Term", ["p0001:b001"])
    assert _printed_requirement_heading(printed, "Term 2", "p0001:b007", "table", "Term") == ("Term 2", [])
    literal = [("p0001:b001", {"Term 2"})]
    assert _printed_requirement_heading(literal, "Term 2", "p0001:b007", "term", "Term") == ("Term 2", ["p0001:b001"])
    headings = [("p1592:b015", {"Admission and Progression"}), ("p1592:b024", {"Practitioner Specific Courses"})]
    assert _printed_requirement_heading(headings, "Admission and Progression", "p1592:b025", "table", "Term",
                                        "Practitioner Specific Courses") == ("Practitioner Specific Courses", ["p1592:b024"])
    assert _printed_requirement_heading(headings, "Admission and Progression", "p1592:b025", "table", "Term",
                                        "An absent heading") == ("Admission and Progression", ["p1592:b015"])


def test_catalog_policy_facts_have_section_sources_and_entry_precedence():
    from catalog_extractor import catalog_facts
    from catalog_extractor.pipeline import load_profile

    cfg = load_profile()["catalog_facts"]
    source = {
        "p0001:b001": {"kind": "text", "page": 1, "text": "Example University Catalog — Volume 10 May 2023"},
        "p0002:b001": {"kind": "text", "page": 2, "text": "Example University is located in Delta, Oregon."},
        "p0003:b001": {"kind": "text", "page": 3, "text": "Figures denote the number of hours of semester credit for the course. The listed contact hours show hours per week."},
        "p0004:b001": {"kind": "text", "page": 4, "text": "Parking and Transit Services Mission"},
    }
    sections = [{"title": "Catalog Home", "pos": [1, 1], "end_pos": [2, 1]},
                {"title": "Course Numbering", "pos": [3, 1], "end_pos": [4, 1]}]
    meta = {"school": "Example University", "year": "2022-2023"}
    facts, policies = catalog_facts.facts(meta, source, sections, cfg)
    assert facts["catalog_publication_date"] == ("2023-05", ["p0001:b001"])
    assert facts["institution_city"] == ("Delta", ["p0002:b001"])
    assert facts["institution_state"] == ("Oregon", ["p0002:b001"])
    assert "university_mission_raw" not in facts
    course = {"course_entry_raw": "CIVL 1000 Example (3). Contact hours are scheduled per semester.",
              "credits_min": "3", "lecture_contact_hours": "3", "course_source_block_ids": ["p0100:b001"]}
    values = catalog_facts.course_values(course, policies, cfg)
    assert values["course_credit_unit"] == ("semester credit", ["p0003:b001"])
    assert values["contact_hours_period"] == ("per semester", ["p0100:b001"])
    assert "contact_hours_period" not in catalog_facts.course_values(dict(course, lecture_contact_hours=""), policies, cfg)


def test_program_narrative_keeps_only_the_named_degree_scope():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    field = "noncredit_requirements_raw"
    block = {"a": "Degree requirements for MEd programs. An internship is required.",
             "b": "Specialist programs require students to complete a field project.",
             "c": "All doctoral programs require doctoral candidacy. Students must defend a dissertation."}
    row = {"degree_year_id": "p", "degree_level_detail": "education_specialist", field:
           "An internship is required. Specialist programs require students to complete a field project. Students must defend a dissertation."}
    evidence = [{"row_key": "p", "column": field, "source_block_id": b} for b in block]
    kept = _scope_program_requirements([row], evidence, block, load_profile()["programs"])
    assert row[field] == "Specialist programs require students to complete a field project."
    assert [r["source_block_id"] for r in kept] == ["b"]


def test_marked_conditions_split_clauses_by_printed_course():
    from catalog_extractor.assemble import _course_condition, _item_notes, _words

    text = "CTSE 7520 required if a graduate-level curriculum course was not completed; CTSE 7540 required if a graduate-level evaluation course was not completed."
    marked = {"table": 4, "footnotes": ["3"]}
    note = {"text": text, "blocks": ["p0003:b009"], "footnotes": ["3"]}
    notes = {(4, "3"): [note], (3, "3"): [{"text": "Other degree rule"}]}
    a, source, _ = _course_condition(marked, "CTSE 7520", notes, {"p0003:b009": text}, _words())
    b, _, _ = _course_condition(marked, "CTSE 7540", notes, {"p0003:b009": text}, _words())
    assert "7520" in a and "7540" not in a and "7540" in b
    assert source == ["p0003:b009"] and _item_notes(marked, notes) == [note]


def test_degree_course_cap_does_not_override_a_printed_pool():
    from catalog_extractor.assemble import _named_selection_members, _separate_degree_caps, _words

    raw = "A maximum of 18 hours of COMP 8990 can be applied toward the degree."
    choice = {"key": "g", "operator": "choose_credits", "credits_min": 27, "credits_max": 27, "rule": ["item:1:0"],
              "overlay": {"requirement_rule_raw": f"Select 27 credits. {raw}", "requirement_group_credits_max": 18},
              "overlay_sources": {"requirement_rule_raw": ["item:1:0", "p0001:b003"]}}
    indexed = {"item:1:0": {"blocks": ["p0001:b002"], "pages": [1], "text": "Select 27 credits.", "codes": []}}
    pool, cap = _separate_degree_caps([choice], indexed, {"p0001:b003": raw}, 1, _words())
    assert pool["overlay"] == {"requirement_rule_raw": "Select 27 credits."}
    assert cap["operator"] == "rule_only" and indexed[cap["rule"][0]]["text"] == raw
    indexed["item:1:0"]["codes"] = ["MECH 7990"]
    assert _named_selection_members([choice], indexed)[0]["members"] == ["item:1:0"]


def test_certificate_coursework_scope_uses_unique_printed_title_and_heading():
    from catalog_extractor.assemble import _certificate_coursework_routes, _words, route_awards

    umbrella = {"title": "Education Programs", "record_type": "degree", "blocks": ["title", "description", "hours", "list", "other"]}
    certificate = {"title": "Teaching w/ Technology & Design — Graduate Certificate", "record_type": "certificate", "blocks": []}
    source = {"title": "Teaching with Technology and Design", "description": "This graduate certificate...",
              "hours": "Coursework– 15 hours", "list": "EDUC 7000 (fall)", "other": "More education courses."}
    programs = {"u:umbrella": umbrella, "u:certificate": certificate}
    w = _words()
    routes = _certificate_coursework_routes(programs, source, w)
    assert routes == {"u:umbrella": {"hours": "u:certificate"}}
    rows = [{"degree_id": "u:umbrella", "requirement_group_id": "u:umbrella:rg:1",
             "requirement_source_block_ids": ["list"], "group_rule_source_block_ids": ["hours"]},
            {"degree_id": "u:umbrella", "requirement_group_id": "u:umbrella:rg:2",
             "requirement_source_block_ids": ["other"], "group_rule_source_block_ids": ["other"]}]
    evidence = [{"row_key": f'u:umbrella:2023|{row["requirement_group_id"]}',
                 "source_block_id": row["group_rule_source_block_ids"][0]} for row in rows]
    routed, routed_evidence = route_awards(rows, evidence, {}, programs, source, w, "2023", routes)
    assert [row["degree_id"] for row in routed] == ["u:certificate", "u:umbrella"]
    assert [r["row_key"] for r in routed_evidence] == [
        "u:certificate:2023|u:certificate:rg:1", "u:umbrella:2023|u:umbrella:rg:2"]
    assert [r["source_block_id"] for r in routed_evidence] == ["hours", "other"]


def test_program_requirement_scope_can_change_inside_a_cross_page_source():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    field = "noncredit_requirements_raw"
    source = {"p0001:b010": "The MS program requires a project. The PhD program requires an exam during the first",
              "p0002:b001": "two years. Students defend a thesis."}
    row = {"degree_year_id": "p", "degree_level_detail": "doctorate", field:
           "The MS program requires a project. The PhD program requires an exam during the first\ntwo years."}
    evidence = [{"row_key": "p", "column": field, "source_block_id": b} for b in source]
    kept = _scope_program_requirements([row], evidence, source, load_profile()["programs"])
    assert row[field] == "The PhD program requires an exam during the first\ntwo years."
    assert [r["source_block_id"] for r in kept] == list(source)


def test_degree_overview_keeps_unconfirmed_group_scope_when_routing_a_printed_option():
    from catalog_extractor.assemble import _words, route_awards

    old, masters = "u:graduate:engineering:ms-phd", "u:graduate:engineering:ms"
    plan = {old: [("MS", masters), ("PhD", "u:graduate:engineering:phd"), ("", old)]}
    blocks = {"a": "The master of science may be earned under either option.",
              "b": "Students in the thesis option should take a research course.",
              "c": "Other coursework mentioned in the program overview."}
    rows = [{"degree_id": old, "requirement_group_id": f"{old}:rg:{key}", "requirement_source_block_ids": [key]}
            for key in ("b", "c")]
    rows[0]["_scoped_overview_rule"] = True
    got, _ = route_awards(rows, [], plan, {old: {"blocks": list(blocks)}}, blocks, _words(), "2023")
    assert {r["requirement_source_block_ids"][0]: r["degree_id"] for r in got} == {"b": masters, "c": old}

def test_residency_accepts_minimum_credits_completed_at_the_institution():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    field = "residency_requirement_raw"
    texts = {
        "minor": "At least 9 hours required for the minor must be completed at Example.",
        "phd": "The PhD degree requires 60 hours, of which a minimum of 31 hours must be taken through Example University.",
        "foreign": "At least 9 hours must be completed at Example Community College.",
        "gpa": "Students must maintain a 2.0 GPA at Example University.",
        "shared": "PhD students must complete 12 credit hours at Example University.",
    }
    levels = {"phd": "doctorate", "shared": ""}
    rows = [{"degree_year_id": k, "degree_level_detail": levels.get(k, "minor"), field: text}
            for k, text in texts.items()]
    evidence = [{"row_key": k, "column": field, "source_block_id": k} for k in texts]
    kept = _scope_program_requirements(rows, evidence, texts, load_profile()["programs"], "Example University")
    assert [r[field] for r in rows] == [texts["minor"], texts["phd"], "", "", ""]
    assert [r["row_key"] for r in kept] == ["minor", "phd"]


def test_combined_pathway_preserves_applicable_component_requirements():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    field = "program_admission_requirements_raw"
    bachelor = "The bachelor's program requires an approved study plan."
    master = "The MS program has separate admission. Students must apply to the Graduate School."
    doctorate = "The doctoral program has separate requirements. An examination is required."
    sources = {"p0001:b001": bachelor, "p0001:b002": master, "p0001:b003": doctorate}
    row = {"degree_year_id": "p", "degree_level_detail": "bachelors_masters_pathway",
           field: f"{bachelor} Students must apply to the Graduate School. An examination is required."}
    evidence = [{"row_key": "p", "column": field, "source_block_id": b} for b in sources]
    kept = _scope_program_requirements([row], evidence, sources, load_profile()["programs"])
    assert row[field] == f"{bachelor}\nStudents must apply to the Graduate School."
    assert [r["source_block_id"] for r in kept] == ["p0001:b001", "p0001:b002"]


def test_printed_credit_choices_keep_indentation_and_single_subject_numbers():
    from catalog_extractor.assemble import _named_selection_members, _printed_table_choices, _words

    w = _words()
    items = {
        label: {"kind": kind, "text": text, "hours": hours, "blocks": [f"p0001:b{n:03}"],
                "pages": [1], "order": n, "codes": [text[:9]] if kind == "table_item" else []}
        for n, (label, kind, text, hours) in enumerate([
            ("select", "rule", "Select 3 credit hours from the following:", "3"),
            ("a", "table_item", "MATH 5010 Methods I", ""),
            ("b", "table_item", "MATH 5020 Methods II", ""),
            ("fixed", "table_item", "MATH 5030 Seminar", "3"),
            ("pool", "rule", "25 Credit hours in @ 6000-8999 (approved electives)", "25"),
        ], 1)
    }
    root = {"key": "root", "source": "table", "members": []}
    choice = {"key": "choice", "source": "selection", "parent": "root", "rule": ["select"],
              "members": ["a", "b", "fixed"], "prose": ["pool"],
              "overlay": {"eligible_course_level_min": 6000, "eligible_course_level_max": 8999}}
    items["fixed"]["blocks"] = ["p0002:b001"]
    items["pool"]["blocks"] = ["p0002:b002"]
    columns = {item["blocks"][0]: x for (item, x) in zip(items.values(), (37, 47, 47, 37, 37))}
    parent, option, pool = _printed_table_choices([root, choice], items, columns, w.approved_credit_range)
    assert parent["members"] == ["fixed"] and option["members"] == ["a", "b"]
    assert not option["overlay"] and pool["parent"] == "root" and pool["credits_max"] == 25
    items["select"] = {**items["select"], "text": "Select 3 credits in MATH 5010, 5020, or 5030", "codes": ["MATH 5010"]}
    rule = {**choice, "operator": "choose_credits", "members": []}
    known = {"MATH 5010", "MATH 5020", "MATH 5030"}
    assert not _named_selection_members([rule], items, known - {"MATH 5030"}, w.shorthand_credit_list)[0]["members"]
    assert _named_selection_members([rule], items, known, w.shorthand_credit_list)[0]["members"] == ["select"]
    assert items["select"]["codes"] == ["MATH 5010", "MATH 5020", "MATH 5030"]
    assert not items["select"]["hours"]


def test_scoped_credit_quotas_apply_independent_levels_and_bounds():
    from catalog_extractor.assemble import _scoped_credit_quotas, _words

    source = {"p0001:b001": "At least 18 hours must be at the 4000-level or above; no more than 6 hours at 2000-level."}
    original = {"key": "root", "overlay": {"eligible_course_level_min": 4000, "eligible_course_level_max": 2000},
                "overlay_sources": {"requirement_rule_raw": list(source)}}
    indexed = {}
    root, minimum, maximum = _scoped_credit_quotas([original], indexed, source, _words())
    assert root["overlay"] == {}
    assert minimum["credits_min"] == 18 and "credits_max" not in minimum
    assert minimum["overlay"]["eligible_course_level_min"] == "4000" and "eligible_course_level_max" not in minimum["overlay"]
    assert maximum["credits_max"] == 6 and "credits_min" not in maximum
    assert maximum["overlay"]["eligible_course_level_min"] == maximum["overlay"]["eligible_course_level_max"] == "2000"
    assert minimum["parent"] == maximum["parent"] == "root"


def test_wrapped_course_credit_cap_keeps_its_adjacent_credits_scope():
    from catalog_extractor.assemble import _wrapped_course_caps, _words

    target = "Nine hours of CHEM credit at the 3000-level or higher"
    marker = "Maximum 3 hours of CHEM 4980 can"
    blocks = {"p1195:b015": f"{target} {marker}", "p1195:b016": "be used", "p1195:b017": "9"}
    first = {"kind": "rule", "text": target, "table": 1, "order": 5, "hours": "9",
             "blocks": ["p1195:b015", "p1195:b017"], "footnotes": [marker]}
    second = {"kind": "rule", "text": "be used", "table": 1, "order": 6, "blocks": ["p1195:b016"]}
    group = {"key": "parent", "source": "table", "path": ["Chemistry Minor"],
             "prose": ["slot", "continuation"], "members": ["fixed"]}
    known = {"CHEM 4980"}
    words = _words()
    indexed = {"slot": first, "continuation": second}
    cap, = _wrapped_course_caps([group], indexed, blocks, list(blocks), known, words)
    assert cap["parent"] == group["key"] and group["members"] == ["fixed"]
    assert cap["operator"] == "rule_only" and cap["credits_max"] == 3 and "members" not in cap
    rule = indexed[cap["rule"][0]]
    assert rule["text"] == "Maximum 3 hours of CHEM 4980 can be used"
    assert rule["blocks"] == ["p1195:b015", "p1195:b016"]
    assert cap["overlay_sources"]["requirement_rule_raw"] == cap["rule"]
    assert not _wrapped_course_caps([group], indexed, blocks, ["p1195:b015", "p1195:b017", "p1195:b016"], known, words)
    assert not _wrapped_course_caps([group], indexed, blocks, list(blocks), set(), words)
    indexed["continuation"] = {**second, "table": 2}
    assert not _wrapped_course_caps([group], indexed, blocks, list(blocks), known, words)


def test_marked_slots_and_required_awards_preserve_scope():
    from catalog_extractor.assemble import _marked_table_rules, _required_in_marked_award, _words

    items = {"anchor": {"kind": "rule", "text": "Select 3 hours in education (e.g., speech or",
                        "blocks": ["p0001:b001"]},
             "continued": {"kind": "rule", "text": "writing)", "footnotes": ["1"], "blocks": ["p0001:b001"]},
             "support": {"kind": "rule", "text": "Other advisor-approved supporting courses 6000 level and above",
                         "footnotes": ["5"], "blocks": ["p0001:b002"]}}
    groups = [{"key": "choice", "rule": ["anchor"], "prose": ["continued"]},
              {"key": "extra", "prose": ["support"], "members": ["course"]}]
    w = _words()
    selection, parent, support = list(_marked_table_rules(groups, items, w))
    assert selection["members"] == ["anchor"]
    assert items["anchor"]["text"].endswith("or writing)") and items["anchor"]["footnotes"] == ["1"]
    assert support["parent"] == parent["key"] and support["members"] == ["support"]
    note = "CTSE 7910 is required for certain certifications only. CTSE 8980 is required for those seeking the EdS degree."
    assert _required_in_marked_award("CTSE 8980", note, ["Education — EdS (Certification)"], w)
    assert not _required_in_marked_award("CTSE 7910", note, ["Education — EdS (Certification)"], w)
    assert not _required_in_marked_award("CTSE 8980", note, ["Education — MEd (Certification)"], w)


def test_course_field_recovery_revalidates_exact_current_segments():
    from catalog_extractor.assemble import _remap_course_fields
    from catalog_extractor.l4 import course_unit

    approved = "Comparative field surveys and quantitative methods."
    removed = "Enrollment is limited to majors."
    item = {"course_code_raw": "ECOL 5400", "course_title_raw": "Ecology"}
    before = course_unit({**item, "course_description_raw": f"{removed} {approved} {approved}"})
    after = course_unit({**item, "course_description_raw": approved})
    record = {"fields": {"course_topics_raw": approved, "course_objectives_raw": f"{removed} {approved}"},
              "segments": {"course_topics_raw": [2], "course_objectives_raw": [1, 2]}}
    got = _remap_course_fields(record, before, after)
    assert got["fields"] == {"course_topics_raw": approved}
    assert got["segments"] == {"course_topics_raw": [1]}
    duplicate = course_unit({**item, "course_description_raw": f"{approved} {approved}"})
    assert _remap_course_fields(record, before, duplicate) is None
    assert _remap_course_fields({**record, "error": "failed"}, before, after) is None
    designation = "Science Core."
    before = course_unit({**item, "course_description_raw": f"{designation} {removed} {approved}"})
    edited = course_unit({**item, "course_description_raw": f"{designation} {approved}"})
    record = {"fields": {"course_special_designations_raw": designation, "course_topics_raw": approved,
                         "course_objectives_raw": f"{removed} {approved}"},
              "segments": {"course_special_designations_raw": [1], "course_topics_raw": [3], "course_objectives_raw": [2, 3]}}
    assert _remap_course_fields(record, before, edited)["fields"] == {
        "course_special_designations_raw": designation, "course_topics_raw": approved}
    reordered = course_unit({**item, "course_description_raw": f"{approved} {designation}"})
    assert _remap_course_fields(record, before, reordered) is None


def test_table_note_scope_follows_printed_award_and_includes_prior_degree_mentions():
    from catalog_extractor.assemble import _scope_program_requirements, _table_note_awards, _words
    from catalog_extractor.pipeline import load_profile

    thesis = "The MS program requires a thesis."
    doctoral = "If a student has a non-thesis Master's degree, a manuscript is required before dissertation research."
    blocks = {"p0001:b001": thesis, "p0001:b002": "The PhD focuses on research.", "p0001:b003": "Course table",
              "p0001:b004": doctoral}
    programs = [{"section_id": 1, "blocks": list(blocks)}]
    items = {1: [{"kind": "table_item", "table": 1, "blocks": ["p0001:b003"]},
                 {"kind": "footnote", "group": "Degree Program:", "table": 1, "blocks": ["p0001:b004"]}]}
    cfg = load_profile()["programs"]
    scopes = _table_note_awards(items, programs, blocks, cfg, _words())
    assert scopes == {"p0001:b004": {"doctorate"}}
    field = "thesis_requirement_raw"
    row = {"degree_year_id": "program", "degree_level_detail": "masters", field: f"{thesis} {doctoral}"}
    evidence = [{"row_key": "program", "column": field, "source_block_id": k} for k in ("p0001:b001", "p0001:b004")]
    kept = _scope_program_requirements([row], evidence, blocks, cfg, table_scopes=scopes)
    assert row[field] == thesis and kept == evidence[:1]


def test_program_field_scope_keeps_rights_and_reclassifies_degree_overview():
    import re

    from catalog_extractor.assemble import _program_field_scope, _words
    from catalog_extractor.pipeline import load_profile

    profile = load_profile()["programs"]
    patterns = {key: re.compile(profile[key]) for key in
                ("degree_overview_opening", "program_catalog_cross_reference", "practice_experience_only",
                 "program_catalog_grade_misclassification", "degree_overview_directory_heading")}
    rights, college, degree = "program_catalog_rights_policy_raw", "college_description_raw", "degree_description_raw"
    passage = "The Doctor of Pharmacy (PharmD) degree program is a four-year course of study."
    continuation = "Students complete supervised clinical practice in the final year."
    selected_entry = "• Molecular Sciences — PhD (p. 31)"
    blocks = {"a": passage, "b": continuation, "c": "Graduate Programs",
              "d": f"{selected_entry}\n• Applied Science — MS (p. 44)"}
    overview = {college: f'{passage} {continuation}\n{blocks["c"]}\n{selected_entry}'}
    practice = "Students complete 40 weeks of Practice Experiences and a Summative Experience Sequence."
    got = {rights: "For all elective options, see the Bulletin.", "capstone_requirement_raw": practice,
           "stated_experiential_requirement_raw": practice}
    fields, evidence = _program_field_scope(got, overview, {rights: ["r"], college: list(blocks)},
                                            {"award": "Doctor of Pharmacy"}, _words(), patterns, blocks)
    assert fields[degree] == f"{passage} {continuation}" and evidence[degree] == ["a", "b"]
    assert rights not in fields and college not in fields and "capstone_requirement_raw" not in fields
    assert fields["stated_experiential_requirement_raw"] == practice
    got[rights] = "Students may complete the degree under the catalog in effect upon entry."
    fields, evidence = _program_field_scope(got, overview, {rights: ["r"], college: ["a", "b"]},
                                            {"award": "MS"}, _words(), patterns, blocks)
    assert fields[rights] == got[rights] and evidence[rights] == ["r"] and fields[college] == overview[college]
    got[rights] = "A minimum GPA of 3.50 is required for students admitted after July 1."
    fields, evidence = _program_field_scope(got, {}, {rights: ["r"]}, {"award": "EdS"}, _words(), patterns, blocks)
    assert rights not in fields and rights not in evidence


def test_award_prose_and_parallel_thesis_tables_retain_printed_scope():
    from catalog_extractor.assemble import _required_award_courses, _thesis_table_tracks, _words

    words = _words()
    prose = "2. Master of Agriculture (MAg) earned on campus. MAg students must register for GRAD 7000 during the exam term."
    source = {"p0001:b001": prose}
    original = {"key": "prose", "overlay_sources": {"requirement_rule_raw": list(source)}}
    indexed = {}
    groups = _required_award_courses({"section_id": 1, "blocks": list(source)}, [original], indexed,
                                     source, {"GRAD 7000"}, words)
    assert len(groups) == 1 and groups[0]["scoped_overview_rule"]
    member = indexed[groups[0]["members"][0]]
    assert member["codes"] == ["GRAD 7000"] and member["text"].endswith("during the exam term.")
    assert _required_award_courses({"section_id": 1, "blocks": list(source)}, [original], {},
                                  source, set(), words) == []

    headings = {"p0001:b001": "Engineering (MS - Thesis Option)", "p0001:b004": "Engineering (MS - Non Thesis Option)"}
    program = {"title": "Engineering — MS", "award": "MS", "blocks": list(headings)}
    indexed = {"item:1:0": {"pages": [1], "blocks": ["p0001:b003"]},
               "item:1:1": {"pages": [1], "blocks": ["p0001:b005"]}}
    groups = [{"key": "t", "source": "table", "rule": ["item:1:0"], "path": ["Engineering — MS"]},
              {"key": "t-child", "parent": "t", "rule": ["item:1:0"], "path": ["Engineering — MS", "Research"]},
              {"key": "nt", "source": "table", "rule": ["item:1:1"], "path": ["Engineering — MS"]}]
    result, tracks = _thesis_table_tracks(program, groups, indexed, "eng", headings, words)
    assert [name for name, _ in tracks] == ["Thesis Option", "Non Thesis Option"]
    assert result[1]["path"] == ["Engineering (MS - Thesis Option)", "Research"]
    assert result[1]["overlay"]["group_track_ids"] == ["eng:track:thesis-option"]
    assert result[2]["overlay"]["group_track_ids"] == ["eng:track:non-thesis-option"]
    assert result[0]["overlay"]["alternative_path_rule_raw"] == "\n".join(headings.values())


def test_marked_sequence_substitution_requires_two_complete_bundles():
    from catalog_extractor.assemble import _detach_sequence_overlays, _sequence_substitutions, _words

    bases = ("CHEM 1030", "CHEM 1031", "CHEM 1040", "CHEM 1041")
    alternates = ("CHEM 1110", "CHEM 1111", "CHEM 1120", "CHEM 1121")
    refs = ["a", "b", "c", "d", "f"]
    existing = {ref: {"kind": "grid_item", "table": 1, "codes": [code], "footnotes": ["1"] if i in (0, 2) else []}
                for i, (ref, code) in enumerate(zip(refs, bases))}
    existing["f"] = {"kind": "footnote", "table": 1, "footnotes": ["1"], "blocks": ["p0001:b005"], "pages": [1],
                    "text": "The Chemistry 1110/1111-1120/1121 sequence can substitute for CHEM1030/1031-1040/1041. See advisor."}
    known = {*bases, *alternates}
    w = _words()
    assert _sequence_substitutions(1, refs, existing, known - {alternates[3]}, w) == []
    assert _sequence_substitutions(1, refs[1:], existing, known, w) == []
    group, = _sequence_substitutions(1, refs, existing, known, w)
    assert group["operator"] == "one_of"
    assert [existing[m]["codes"] for m in group["members"]] == [list(bases), list(alternates)]
    assert [existing[m]["sequence_bundle"] for m in group["members"]] == [1, 2]
    assert {existing[r]["substitution_source"] for r in refs[:-1]} == {"f"}
    assert group["overlay_sources"]["substitution_rule_raw"] == ["f"]
    stray = {"key": "fall", "overlay": {"substitution_rule_raw": existing["f"]["text"]},
             "overlay_sources": {"substitution_rule_raw": ["f"]}}
    assert list(_detach_sequence_overlays([stray], [group]))[0]["overlay"] == {}


def test_thesis_track_applicability_and_requirement_flags_are_pair_wide():
    from catalog_extractor.assemble import _pair_fields

    first = {"degree_id": "eng", "course_id": "MATH5010", "requirement_group_id": "thesis", "link_row_type": "course_membership",
             "_printed_option_track": "Thesis Option", "concentration_track_applicability": ["Thesis Option"],
             "required_in_any_track": "1", "group_relationship_types": ["individually_required"]}
    second = {**first, "requirement_group_id": "other", "_printed_option_track": "Non Thesis Option",
              "concentration_track_applicability": ["Non Thesis Option"], "required_in_any_track": "",
              "group_relationship_types": ["option_in_required_group"]}
    _pair_fields([first, second], {}, {"eng": [("Thesis Option", "a"), ("Non Thesis Option", "b")]})
    for row in (first, second):
        assert row["concentration_track_applicability"] == ["Thesis Option", "Non Thesis Option"]
        assert row["required_in_any_track"] == "1" and row["required_for_all_students"] == "0"


def test_conditional_year_rule_is_scoped_to_the_printed_alternative_year():
    from catalog_extractor.assemble import _conditional_plan_years, _words

    raw = "Students can complete a year of professional school. In the event the professional school alternative is not followed, the indicated senior year courses must be completed."
    result = _conditional_plan_years({"blocks": ["p0001:b001"]}, {"p0001:b001": raw},
                                     _words().conditional_plan_year)
    assert list(result) == ["senior"]
    assert result["senior"] == [(raw.split(". ", 1)[1], "p0001:b001")]

def test_program_footnote_and_certification_scope_follows_named_award():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    blocks = {"p0001:b001": "1\nCoursework used to meet Class B requirements may not be used for Class A certification.",
              "p0001:b002": "1\nCoursework used to meet Class A requirements may not be used for Class AA certification.",
              "p0001:b003": "A 3.50 GPA is required on all courses used to meet specialist-level certification program requirements."}
    sources = {"p0001:b001": {"masters"}, "p0001:b002": {"education_specialist"}}
    foot = "program_requirements_footnotes_raw"
    cert = "professional_certification_raw"
    row = {"degree_year_id": "eds", "degree_level_detail": "education_specialist",
           foot: f'{blocks["p0001:b001"]}\n{blocks["p0001:b002"]}'}
    phd = {"degree_year_id": "phd", "degree_level_detail": "doctorate", cert: blocks["p0001:b003"]}
    evidence = [{"row_key":"eds","column":foot,"source_block_id":b} for b in sources]
    evidence.append({"row_key":"phd","column":cert,"source_block_id":"p0001:b003"})
    got = _scope_program_requirements([row, phd], evidence, blocks, load_profile()["programs"], table_scopes=sources)
    assert row[foot] == blocks["p0001:b002"] and phd[cert] == ""
    assert got == evidence[1:2]


def test_doctoral_research_clause_overrides_an_earlier_masters_scope():
    from catalog_extractor.assemble import _scope_program_requirements
    from catalog_extractor.pipeline import load_profile

    masters = "The MS requires a research project."
    doctoral = "A dissertation based on an independent research project is required to earn a PhD degree."
    blocks = {"p0001:b001": masters, "p0001:b002": f"3. Examinations. {doctoral}"}
    field = "research_project_requirement_raw"
    phd = {"degree_year_id": "phd", "degree_level_detail": "doctorate", field: f"{masters} {doctoral}"}
    evidence = [{"row_key": "phd", "column": field, "source_block_id": b} for b in blocks]
    actual = _scope_program_requirements([phd], evidence, blocks, load_profile()["programs"])
    assert phd[field] == doctoral and actual == evidence[1:]


def test_printed_program_labels_keep_major_and_option_separate():
    from catalog_extractor.assemble import _printed_program_labels, _words

    words = _words()
    assert _printed_program_labels(
        {"record_type": "degree", "award": "PhD"}, "History — PhD", words) == ("History", "")
    assert _printed_program_labels(
        {"record_type": "option", "award": ""}, "Journalism — Sports Production Option", words
    ) == ("Journalism", "Sports Production Option")
    assert _printed_program_labels(
        {"record_type": "degree", "award": "ABM"}, "Horticulture — ABM", words) == ("Horticulture", "")
    assert _printed_program_labels(
        {"record_type": "minor", "award": ""}, "Mathematics Minor", words) == ("", "")
    assert _printed_program_labels(
        {"record_type": "degree", "award": ""}, "Interdisciplinary Studies", words) == ("", "")
    assert _printed_program_labels(
        {"record_type": "option", "award": "MNR"}, "Professional Forester Option — MNR", words
    ) == ("", "Professional Forester Option")
    assert _printed_program_labels(
        {"record_type": "option", "award": "PhD"}, "Business (Finance Concentration) — PhD", words
    ) == ("Business", "Finance Concentration")
    assert _printed_program_labels(
        {"record_type": "option", "award": ""}, "Curriculum in Economics: Primary Track", words
    ) == ("Economics", "Primary Track")
    assert _printed_program_labels(
        {"record_type": "degree", "award": "MS"}, "Statistics (Non-Thesis) — MS", words
    ) == ("Statistics", "")


def test_abm_overview_recovers_consecutive_local_prose_and_sources():
    import re

    from catalog_extractor.assemble import _abm_program_overview
    from catalog_extractor.pipeline import load_profile

    pats = load_profile()["programs"]
    patterns = {name: re.compile(pats[name]) for name in ("abm_curriculum_heading", "abm_program_opening", "abm_degree_path")}
    heading, opening, path = "p0001:b001", "p0001:b002", "p0001:b003"
    blocks = {
        heading: "Accelerated Bachelor’s/Master’s Curriculum for the Department of Mathematics",
        opening: "The Accelerated Bachelor’s/Master’s Program (ABM) offers an accelerated route. The program shares 9 credits.",
        path: "The Bachelor of Science in Mathematics can lead to a Master of Science in Mathematics in the ABM track.",
    }
    program = {"blocks": list(blocks)}
    key = "degree_description_raw"
    unrelated_sources = {key: ["p0002:b001"]}
    unrelated_fields = {key: "A different source passage."}
    _abm_program_overview(program, unrelated_fields, unrelated_sources, {opening}, blocks, patterns)
    assert unrelated_fields == {key: "A different source passage."}
    fields, sources = {}, {}
    _abm_program_overview(program, fields, sources, set(), blocks, patterns)
    assert not fields and not sources
    _abm_program_overview(program, fields, sources, {opening}, blocks, patterns)
    assert fields[key] == blocks[opening] + "\n" + blocks[path]
    assert sources[key] == [opening, path]
    assert fields["program_delivery_format_raw"] == "Accelerated Bachelor’s/Master’s"
    assert sources["program_delivery_format_raw"] == [heading]
