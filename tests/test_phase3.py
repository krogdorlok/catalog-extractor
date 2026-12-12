"""Phase 3 (L4) contracts: strict schema, verbatim slicing, value grounding, D16 as amended 11-30. No API calls."""
from pathlib import Path

import pytest

from catalog_extractor.l4 import (REQUEST_TYPES, fields_of, finish_groups, expand_ids, load_prompt, merge_overviews, merge_university,
                                  overview_units, program_units, requirement_units, slice_fields, university_units, validate, validate_groups)
from catalog_extractor.llm import segments
from catalog_extractor.schemas import l4_fields

TEXT = "The major core consists of 30 hours.\nOf the 65 hours, 43 must be at the 7000-level."
SEGS = [(0, 36), (37, len(TEXT))]
F02 = l4_fields("02")


def test_schema_counts_match_dictionary():
    assert [len(l4_fields(t)) for t in ("01", "02", "03", "04")] == [17, 42, 12, 26]   # 04.group_bundle_id is generated at assembly (G2b-09)


@pytest.mark.parametrize("rtype", list(REQUEST_TYPES))
def test_prompts_name_exactly_the_schema_fields(rtype):
    rt = REQUEST_TYPES[rtype]
    load_prompt(rt["prompt"], fields_of(rtype))


def test_segment_runs():
    assert expand_ids([2, "4-7", 9], 10) == [2, 4, 5, 6, 7, 9]
    assert expand_ids(["8-3"], 10) is None and expand_ids([11], 10) is None


def test_value_must_be_printed_and_name_its_category():
    assert validate({"major_core_credits_required": {"value": 30, "segment": 1}}, F02, TEXT, SEGS)[1] is None
    assert validate({"major_core_credits_required": {"value": 48, "segment": 2}}, F02, TEXT, SEGS)[1]   # a sum, never printed (History PhD)
    assert validate({"major_core_credits_required": {"value": 43, "segment": 2}}, F02, TEXT, SEGS)[1]   # printed, wrong category


def test_last_attempt_drops_only_the_bad_value():   # D16 amended 11-30
    dropped = {}
    clean, err = validate({"major_core_credits_required": {"value": 43, "segment": 2}, "degree_description_raw": [1]}, F02, TEXT, SEGS, dropped)
    assert err is None and clean == {"degree_description_raw": [1]} and "major_core_credits_required" in dropped
    assert validate({"degree_description_raw": "1"}, F02, TEXT, SEGS, {})[1]   # format errors still fail


def test_slices_are_verbatim():
    out = slice_fields(TEXT, SEGS, {"degree_description_raw": [1, 2]})
    assert out["degree_description_raw"] in TEXT


def test_abbreviations_are_not_sentence_ends():
    t = "Pr. AERO 3120. LEC. 3. Topics include fluids."
    assert [t[a:z] for a, z in segments(t)] == ["Pr. AERO 3120.", "LEC. 3.", "Topics include fluids."]


def test_gold_import_columns_and_new_rows(tmp_path):   # university rows have a Split column; missing-value rows keep their unit
    import importlib.util
    import json as _json
    spec = importlib.util.spec_from_file_location("apply_review", Path(__file__).resolve().parents[1] / "qa/gold/apply_review.py")
    ar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ar)
    sheet = tmp_path / "REVIEW.md"
    sheet.write_text("| id | Field | Split | Codex value | Pages | Verdict |\n|---|---|---|---|---|---|\n"
                     "| u:academic_calendar_system | `academic_calendar_system` | dev | semester | 154 | ok |\n"
                     "| c:AGEC 4967:course_learning_outcomes_raw | | | 1756 | fix: a ⏎ b |\n", encoding="utf-8")
    ar.main(sheet=sheet, out=tmp_path / "gold.json")
    g = _json.loads((tmp_path / "gold.json").read_text())
    assert g["university_01"]["academic_calendar_system"]["value"] == "semester"
    assert g["courses"]["AGEC 4967"]["course_learning_outcomes_raw"]["value"] == "a\nb"
    sheet.write_text("| new | `course_learning_outcomes_raw` | | | fix: x |\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        ar.main(sheet=sheet, out=tmp_path / "gold2.json")


def test_gold_import_titles_with_colons(tmp_path):   # a program title may contain ':' (Social Science Education: ...)
    import importlib.util
    import json as _json
    spec = importlib.util.spec_from_file_location("apply_review", Path(__file__).resolve().parents[1] / "qa/gold/apply_review.py")
    ar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ar)
    t = "A: B — MEd"
    sheet = tmp_path / "REVIEW.md"
    sheet.write_text(f"| id | Field | Codex value | Pages | Verdict |\n|---|---|---|---|---|\n"
                     f"| p:{t}:major_name_raw | `major_name_raw` | A | 1 | ok |\n"
                     f"| g:{t}:3 | **group** x | rule | 1 | ok |\n"
                     f"| i:{t}:3:2 | item 2 | {{}} | 1 | ok |\n"
                     f"| g:{t}:new1 | | | 1 | fix: operator=rule_only |\n", encoding="utf-8")
    ar.main(sheet=sheet, out=tmp_path / "gold.json")
    p = _json.loads((tmp_path / "gold.json").read_text())["programs"]
    assert list(p) == [t]
    assert set(p[t]["groups"]) == {"3", "new1"} and list(p[t]["items"]) == ["3:2"] and "major_name_raw" in p[t]["fields"]


def test_score_reads_nested_program_gold(tmp_path, monkeypatch):   # program gold nests fields beside groups and items
    import importlib.util
    spec = importlib.util.spec_from_file_location("score_l4", Path(__file__).resolve().parents[1] / "qa/score_l4.py")
    sc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sc)
    _, ref = sc.reference("dev", "program")
    assert ref and all("groups" not in u and "fields" not in u for u in ref.values())
    assert any("degree_description_raw" in u for u in ref.values())


def test_number_value_printed_as_word():   # gold: "a four-year degree track" states 4 years
    from catalog_extractor.l4 import validate
    text = "The BFA is a four-year degree track."
    fields = {"program_duration_years_min": {"kind": "number"}}
    clean, err = validate({"program_duration_years_min": {"value": 4, "segment": 1}}, fields, text, [(0, len(text))])
    assert err is None and clean["program_duration_years_min"]["value"] == 4
    _, err = validate({"program_duration_years_min": {"value": 5, "segment": 1}}, fields, text, [(0, len(text))])
    assert err


# ---- PLAN Phase 3 step 3a merged with the 04 group semantics: program requirements ----
RT = "Select 12 hours from the following:\n• HIST 7700 Seminar\n• HIST 8700 Historiography (Replaces HIST 7800)\nOf the 65 hours, 43 must be at the 7000-level."
RSEGS, _a = [], 0
for _line in RT.split("\n"):   # units segment block by block (program_unit); here one block per line
    RSEGS.append((_a, _a + len(_line)))
    _a += len(_line) + 1
GF = fields_of("requirements")
MIN, MAX, OP = "requirement_group_credits_min", "requirement_group_credits_max", "requirement_operator"


def test_requirement_groups_validate_and_finish():
    resp = {"groups": [{"requirement_rule_raw": [1], "members": ["2-3"], OP: "choose_credits", MIN: {"value": 12, "segment": 1}, MAX: {"value": "12", "segment": 1}},
                       {"requirement_rule_raw": [4], OP: "rule_only", "parent": 1, "eligible_course_level_min": {"value": 7000, "segment": 4}}]}
    clean, err = validate_groups(resp, GF, RT, RSEGS)
    assert err is None and clean["groups"][0]["members"] == [2, 3]
    out, _ = finish_groups(RT, RSEGS, clean, ["b1", "item:7", "item:8", "b4"])
    g1, g2 = out["groups"]
    assert g1["fields"]["requirement_rule_raw"] == "Select 12 hours from the following:" and g1["fields"][MIN] == 12 and g1["fields"][OP] == "choose_credits"
    assert [i["codes"] for i in g1["items"]] == [["HIST 7700"], ["HIST 8700"]] and [i["source"] for i in g1["items"]] == ["item:7", "item:8"]
    assert g1["items"][1]["mentions"] == [["HIST 7800", "replaced"]]          # the replaced course is not a member
    assert g2["fields"]["parent"] == 1 and g2["items"] == [] and g2["sources"]["requirement_rule_raw"] == ["b4"]
    clean, err = validate_groups({"groups": [{"requirement_rule_raw": [1], "members": [2], "eligible_subject_prefixes": ["HIST"]}]}, GF, RT, RSEGS)
    out, _ = finish_groups(RT, RSEGS, clean, ["b1", "b2", "b3", "b4"])   # a LIST value is a value, not segment numbers
    assert err is None and out["groups"][0]["fields"]["eligible_subject_prefixes"] == ["HIST"]


def test_requirement_group_errors_and_drops():
    bad = lambda g: validate_groups({"groups": [g]}, GF, RT, RSEGS)[1]
    assert bad({OP: "all"})                                                       # no segment at all
    assert bad({"requirement_rule_raw": [9]})                                    # out of range
    assert bad({"requirement_rule_raw": [1], "operator": "all"})                 # unknown key
    assert bad({"requirement_rule_raw": [1], OP: "some"})                        # not in the vocabulary
    clean, err = validate_groups({"groups": [{"requirement_rule_raw": [1], "parent": 1}]}, GF, RT, RSEGS)
    assert err is None and "parent" not in clean["groups"][0] and "normalized" in clean["groups"][0]   # invalid parent dropped, recorded
    assert bad({"requirement_rule_raw": [1], MIN: {"value": 43, "segment": 4}})  # value from another group's segment
    assert bad({"requirement_rule_raw": [1], MIN: {"value": 15, "segment": 1}})  # not printed
    assert bad({"requirement_rule_raw": [1], "excluded_course_codes": ["HIST 9999"]})   # not printed in the group's segments
    assert bad({"requirement_rule_raw": [1], "excluded_course_codes": "HIST 7700"})     # not a list
    assert validate_groups({"groups": [{"members": [2]}, {"members": [2]}]}, GF, RT, RSEGS)[1]   # a member of two groups
    clean, err = validate_groups({"groups": [{"requirement_rule_raw": ["1-3"], "members": ["2-3"]}]}, GF, RT, RSEGS)
    assert err is None and clean["groups"][0]["requirement_rule_raw"] == [1] and "normalized" in clean["groups"][0]   # members win, recorded
    dropped = {}
    clean, err = validate_groups({"groups": [{"requirement_rule_raw": [1], MIN: {"value": 15, "segment": 1}}]}, GF, RT, RSEGS, dropped)
    assert err is None and MIN not in clean["groups"][0] and f"1.{MIN}" in dropped   # D16 amended: dropped on the retry
    assert validate_groups({"group": []}, GF, RT, RSEGS)[1]


def test_requirement_units_rows_labels_governing_and_gate():
    blocks = {"a0": {"kind": "text", "text": "History — MA, PhD"}, "a1": {"kind": "text", "text": "Of the 65 hours, 43 must be at the 7000-level."},
              "a2": {"kind": "text", "text": "Major fields include the following:"}, "a3": {"kind": "text", "text": "HIST 7700 Seminar 3"},
              "c1": {"kind": "text", "text": "The program prepares historians."}}
    parent = {"title": "History — MA, PhD", "section_id": 1, "path": [], "blocks": ["a0", "a1", "a2", "a3"]}
    child = {"title": "History — PhD", "section_id": 2, "path": ["History — MA, PhD"], "blocks": []}
    other = {"title": "Other", "section_id": 3, "path": [], "blocks": ["c1"]}
    items = [{"kind": "table_item", "text": "HIST 7700 Seminar", "hours": "3", "group": "Required", "subgroup": "", "blocks": ["a3"], "program_id": 1},
             {"kind": "grid_item", "text": "HIST 1010", "hours": "3", "group": "Plan", "subgroup": "", "blocks": ["a9"], "program_id": 1}]
    units = {u[0]: u for u in requirement_units([parent, child, other], blocks, items)}
    assert set(units) == {"History — MA, PhD", "History — PhD", "Other"}    # G2b-01: code-free prose is sent too (a non-credit rule)
    uid, head, text, segs, owner, labels = units["History — MA, PhD"]
    assert owner[0] == "item:1:0" and "item:1:1" not in owner and labels[0] == "Table: Required"   # grid rows stay deterministic
    assert text[slice(*segs[0])] == "HIST 7700 Seminar" and "a3" not in owner              # an L3 row's block is not resent as prose
    from catalog_extractor.llm import numbered
    assert "[1] HIST 7700 Seminar [3]" in numbered(text, segs, labels)                     # hours shown, never sliced
    assert "Major fields include the following:" in units["History — PhD"][2]


def test_d16_amended_12_03_bad_values_dropped_on_retry_skeleton_still_fails():
    dropped = {}
    resp = {"groups": [{"requirement_rule_raw": [1], "eligible_pool_complete_flag": 1, OP: "some", "excluded_course_codes": "x"}]}
    assert validate_groups(resp, GF, RT, RSEGS)[1]                                   # first attempt: fails
    clean, err = validate_groups(resp, GF, RT, RSEGS, dropped)                       # retry or escalation: dropped, unit kept
    assert err is None and set(dropped) == {"1.eligible_pool_complete_flag", f"1.{OP}", "1.excluded_course_codes"}
    assert clean["groups"][0]["requirement_rule_raw"] == [1]
    assert validate_groups({"groups": [{"requirement_rule_raw": ["x"]}]}, GF, RT, RSEGS, {})[1]   # bad segment list: skeleton
    assert validate_groups({"groups": "none"}, GF, RT, RSEGS, {})[1]
    d2 = {}
    clean, err = validate({"program_delivery_format_raw": [1], "program_effective_start_date": {"value": "soon", "segment": 1}}, F02, TEXT, SEGS, d2)
    assert err is None and "program_effective_start_date" in d2 and "program_delivery_format_raw" in clean
    assert validate({"no_such_field": [1]}, F02, TEXT, SEGS)[1]                         # unknown field: fails the first attempt
    d3 = {}   # D16 amended 12-03 (owner): on the retry and the escalation an unknown key is dropped, recorded, unit kept
    clean, err = validate({"no_such_field": [1], "program_delivery_format_raw": [1]}, F02, TEXT, SEGS, d3)
    assert err is None and "no_such_field" in d3 and set(clean) == {"program_delivery_format_raw"}
    clean, err = validate_groups({"groups": [{"requirement_rule_raw": [1], "excluded_subject_prefixes": ["X"]}]}, GF, RT, RSEGS, d3)
    assert err is None and "1.unknown" in d3 and clean["groups"][0] == {"requirement_rule_raw": [1]}


def test_d15_cache_replays_identical_request_at_zero_cost(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from catalog_extractor import llm
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    sent = []
    usage = NS(prompt_tokens=10, completion_tokens=5, cost=0.001, model_extra={}, completion_tokens_details=None)
    create = lambda **kw: sent.append(kw) or NS(usage=usage, model="m", choices=[NS(finish_reason="stop", message=NS(content='{"a": 1}'))])
    cl = llm.Client(run_dir=tmp_path / "run")
    cl._client = NS(chat=NS(completions=NS(create=create)))
    r1, rec1 = cl.call("u1", "sys", "user", 50)
    r2, rec2 = cl.call("u2", "sys", "user", 50)            # identical request: replayed, not sent
    r3, _ = cl.call("u3", "sys", "user changed", 50)       # different request: sent
    assert r1 == r2 == {"a": 1} and len(sent) == 2
    assert rec1["usd"] == 0.001 and rec2["usd"] == 0.0 and rec2["cached"] and rec2["unit"] == "u2"
    assert abs(llm.Client.spent() - 0.002) < 1e-12        # the replay adds nothing to spend


def test_university_units_whole_sections_intros_skips_and_chunks():   # PLAN 3b, owner 12-03
    B = lambda pg, i, t: (f"p{pg:04d}:b{i:03d}", {"id": f"p{pg:04d}:b{i:03d}", "page": pg, "kind": "text", "text": t})
    blocks = dict([B(1, 1, "Mission. We serve the state."), B(2, 1, "Index"), B(3, 1, "College of Arts intro."),
                   B(3, 2, "History program text."), B(4, 1, "ENGL 1100 Composition.")])
    sec = lambda t, lvl, a, z, pg, kind="text": {"title": t, "level": lvl, "pos": a, "end_pos": z, "start": pg[0], "end": pg[1], "kind": kind}
    sections = [sec("About", 1, [1, 1], [2, 1], (1, 1)), sec("Index", 1, [2, 1], [3, 1], (2, 2)),
                sec("Colleges", 1, [3, 1], [4, 1], (3, 3)), sec("History", 2, [3, 2], [4, 1], (3, 3)),
                sec("Courses", 1, [4, 1], [5, 0], (4, 4), "courses")]
    units = university_units(sections, blocks, [{"start_page": 3}], ["index"])
    assert len(units) == 1 and units[0][0] == "01:1"
    uid, head, text, segs, owner, labels = units[0]
    assert "We serve the state." in text and "College of Arts intro." in text and "ENGL 1100" in text   # courses kind: its intro (no child)
    assert "Index" not in text and "History program text." not in text and "p0003:b002" not in owner   # skip title; program body out
    assert labels[0] == "Section: About" and "Section: Colleges (intro)" in labels.values()
    assert len(university_units(sections, blocks, [{"start_page": 3}], ["index"], chunk_tokens=5)) > 1   # chunks split at blocks


def test_merge_university_joins_text_keeps_first_value_and_builds_source():
    res = {"01:2": {"fields": {"university_mission_raw": "Second.", "academic_calendar_system": "quarter"},
                    "segments": {"university_mission_raw": [1], "academic_calendar_system": 1}, "blocks": {"university_mission_raw": ["p0009:b001"]}},
           "01:1": {"fields": {"university_mission_raw": "First.", "academic_calendar_system": "semester", "catalog_rights_policy_raw": "Catalog of entry."},
                    "segments": {"university_mission_raw": [1], "academic_calendar_system": 1, "catalog_rights_policy_raw": [2]},
                    "blocks": {"catalog_rights_policy_raw": ["p0012:b003"]}}}
    m = merge_university(res)
    assert m["fields"]["university_mission_raw"] == "First.\n\nSecond."            # chunk order, not dict order
    assert m["fields"]["academic_calendar_system"] == "semester" and m["conflicts"][0]["other"] == "quarter"
    assert m["fields"]["catalog_rights_policy_source"] == [{"source_block_id": "p0012:b003", "pdf_page": 12}]


def test_token_estimate_covers_list_heavy_text():   # 12-03: chars/4 billed 2.3x over on a page-reference list
    from catalog_extractor.llm import estimate_tokens
    lst = "\n".join(f"[{i}] • Program {i} (p.\n[{i + 1}] {600 + i})" for i in range(100))
    assert estimate_tokens(lst) > 1.25 * len(lst) // 4      # pieces, not chars/4, decide here
    assert estimate_tokens("word " * 400) >= int(1.25 * 500)  # chars/4 floor for plain prose


def test_failed_request_counts_its_bound_as_spent_and_stops(tmp_path, monkeypatch):   # 12-03 hang
    from types import SimpleNamespace as NS
    from catalog_extractor import llm
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    def create(**kw):
        raise TimeoutError("timed out")
    cl = llm.Client(run_dir=tmp_path / "run")
    cl._client = NS(chat=NS(completions=NS(create=create)))
    with pytest.raises(llm.TransportError):
        cl.call("u1", "sys", "user", 50)
    recs = [__import__("json").loads(x) for x in (tmp_path / "run" / "usage.jsonl").read_text().splitlines()]
    assert len(recs) == 4 and all(r["assumed"] and r["error"] == "TimeoutError" for r in recs)   # 1 + 3 retries (D9)
    assert abs(llm.Client.spent() - sum(r["usd"] for r in recs)) < 1e-12
    assert [f.name.endswith(".failed.json") for f in (tmp_path / "cache").iterdir()] == [True]   # no answer cached: a rerun sends it again
    # G2b-05: a resumed run (fresh allocation) still counts the earlier failures, once; then a replay counts them too
    paid = sum(r["usd"] for r in recs)
    cl._client = NS(chat=NS(completions=NS(create=lambda **kw: NS(usage=NS(prompt_tokens=1, completion_tokens=1, cost=1e-6, model_extra={},
                    completion_tokens_details=None), model="m", choices=[NS(finish_reason="stop", message=NS(content="{}"))]))))
    cl.allocation = llm.Allocation(1.0, 0.0)
    cl.call("u1", "sys", "user", 50)
    assert abs(cl.allocation.spent - (paid + 1e-6)) < 1e-12 and not any(f.name.endswith(".failed.json") for f in (tmp_path / "cache").iterdir())
    cl.allocation = llm.Allocation(1.0, 0.0)
    cl.call("u1", "sys", "user", 50)
    assert abs(cl.allocation.spent - (paid + 1e-6)) < 1e-12   # replay: first billed cost plus the failures before it


def test_list_value_may_cite_several_segments():   # owner 12-03: names in one paragraph, several sentences
    text = "Founded as East Alabama Male College. Later named Alabama Polytechnic Institute."
    segs = segments(text)
    f = {"institution_alternate_names": {"kind": "list"}}
    ok = {"institution_alternate_names": {"value": ["East Alabama Male College", "Alabama Polytechnic Institute"], "segment": [1, 2]}}
    assert validate(ok, f, text, segs)[1] is None
    one = {"institution_alternate_names": {"value": ok["institution_alternate_names"]["value"], "segment": 1}}
    assert "printed" in validate(one, f, text, segs)[1]                                   # one segment still must print them all
    assert "segment" in validate({"institution_alternate_names": {"value": ["X"], "segment": [1, 9]}}, f, text, segs)[1]


def test_merge_university_short_text_keeps_first():   # owner 12-03: only '_raw' passages are joined
    res = {"01:1": {"fields": {"institution_campus_name": "Main Campus"}, "segments": {"institution_campus_name": [2]}, "blocks": {"institution_campus_name": ["p0001:b002"]}},
           "01:2": {"fields": {"institution_campus_name": "Other"}, "segments": {"institution_campus_name": [5]}, "blocks": {"institution_campus_name": ["p0050:b001"]}}}
    m = merge_university(res)
    assert m["fields"]["institution_campus_name"] == "Main Campus" and m["blocks"]["institution_campus_name"] == ["p0001:b002"]
    assert m["conflicts"] == [{"field": "institution_campus_name", "kept": "Main Campus", "other": "Other", "unit": "01:2"}]


def _ov_outline():   # Undergraduate > College > (Departments heading) > History > BA; Graduate School > Programs > History — MA, PhD > PhD
    sec = lambda i, lvl, t, par, pos, end: {"id": i, "level": lvl, "title": t, "parent": par, "path": [], "pos": pos, "end_pos": end}
    sections = [sec(1, 1, "Undergraduate", None, [1, 1], [9, 1]), sec(2, 2, "College of Arts", 1, [1, 2], [9, 1]),
                sec(3, 3, "Departments", 2, [3, -1], [3, -1]), sec(4, 3, "History", 2, [3, 1], [9, 1]),
                sec(5, 4, "History — BA", 4, [4, 1], [9, 1]), sec(6, 1, "Graduate School", None, [10, 1], [20, 1]),
                sec(7, 2, "Graduate Programs", 6, [10, 2], [20, 1]), sec(8, 3, "History — MA, PhD", 7, [11, 1], [20, 1]),
                sec(9, 4, "History — PhD", 8, [12, 1], [20, 1]), sec(10, 3, "Music — MM", 7, [15, 1], [20, 1])]
    progs = [{"title": t, "section_id": i} for i, t in [(5, "History — BA"), (8, "History — MA, PhD"), (9, "History — PhD"), (10, "Music — MM")]]
    return sections, progs


OV_ARGS = (r"\b(College|School)\b", ["departments"], r"\s[—–]\s", r"(?i)^curriculum in\s+")


def test_program_units_path_name_and_ledger():   # PLAN 3c, owner 12-03
    sections, progs = _ov_outline()
    m = program_units(sections, progs, *OV_ARGS)
    assert m["History — BA"] == {"college": 2, "department": 4, "governing": None, "via": "path"}
    assert m["History — PhD"] == {"college": 2, "department": None, "governing": 8, "via": "name"}   # department text: its governing parent
    assert m["Music — MM"]["via"] == "unit_unmatched" and m["Music — MM"]["college"] is None


def test_program_units_match_program_titles_when_no_department_title():   # owner 12-03: 'Civil Engineering — ABM'
    sections, progs = _ov_outline()
    sections[4]["title"] = progs[0]["title"] = "Curriculum in Classics"
    sections.append({"id": 11, "level": 2, "title": "ABM Programs", "parent": 1, "path": [], "pos": [8, 1], "end_pos": [9, 1]})
    sections.append({"id": 12, "level": 3, "title": "Classics — ABM", "parent": 11, "path": [], "pos": [8, 2], "end_pos": [9, 1]})
    m = program_units(sections, progs + [{"title": "Classics — ABM", "section_id": 12}], *OV_ARGS)
    assert m["Classics — ABM"] == {"college": 2, "department": 4, "governing": None, "via": "name"}   # no governing parent: department too


def test_overview_units_intro_only_minus_excluded_and_merge():
    sections, progs = _ov_outline()
    B = lambda pg, i, t: (f"p{pg:04d}:b{i:03d}", {"id": f"p{pg:04d}:b{i:03d}", "page": pg, "kind": "text", "text": t})
    blocks = dict([B(1, 2, "College of Arts"), B(1, 3, "The college prepares artists."), B(2, 1, "ARTS 1010 DRAWING (3)."),
                   B(3, 1, "History"), B(3, 2, "The department studies the past."), B(4, 1, "History — BA")])
    units = {u[0]: u for u in overview_units(sections, blocks, {2, 4}, exclude={"p0002:b001"})}
    assert units["ov:2"][2] == "The college prepares artists."                  # heading left out, course entry excluded, stops at History
    assert units["ov:4"][2] == "The department studies the past."
    res = {"ov:2": {"fields": {"college_description_raw": "C."}, "blocks": {"college_description_raw": ["p0001:b003"]}},
           "ov:4": {"fields": {"college_description_raw": "D."}, "blocks": {"college_description_raw": ["p0003:b002"]}}}   # wrong key still accepted
    res["ov:8"] = {"fields": {"department_description_raw": "G."}, "blocks": {"department_description_raw": ["p0011:b002"]}}
    out = merge_overviews(program_units(sections, progs, *OV_ARGS), res)
    assert out["History — BA"]["fields"] == {"college_description_raw": "C.", "department_description_raw": "D."}
    assert out["History — PhD"]["fields"] == {"college_description_raw": "C.", "department_description_raw": "G."}
    assert out["Music — MM"]["fields"] == {"college_description_raw": "", "department_description_raw": ""}


def test_transport_errors_retry_then_unit_not_extracted(tmp_path, monkeypatch):   # D9, owner 12-03 (SYNCE-03)
    from types import SimpleNamespace as NS
    from catalog_extractor import llm, l4
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    usage = NS(prompt_tokens=10, completion_tokens=5, cost=0.001, model_extra={}, completion_tokens_details=None)
    def create(**kw):   # unit A: two timeouts then an answer; unit B: always times out
        calls.append(kw["messages"][1]["content"])
        if "B" in kw["messages"][1]["content"] or len(calls) <= 2:
            raise TimeoutError("timed out")
        return NS(usage=usage, model="m", choices=[NS(finish_reason="stop", message=NS(content='{"course_topics_raw": [1]}'))])
    monkeypatch.setattr(llm.Client, "client", lambda self: NS(chat=NS(completions=NS(create=create))))
    units = [("A", "Course A\n", "Text one.", [(0, 9)], ["p0001:b001"]), ("B", "Course B\n", "Text two.", [(0, 9)], ["p0001:b002"])]
    res = l4.run(units, "course", run_dir=tmp_path / "run")
    assert res["A"]["error"] is None and res["A"]["fields"]["course_topics_raw"] == "Text one."
    assert res["B"]["error"].startswith("not extracted: transport") and len(calls) == 3 + 4   # B: 1 + 3 retries, then listed
    rows = [__import__("json").loads(x) for x in (tmp_path / "run" / "usage.jsonl").read_text().splitlines()]
    assert sum(r.get("assumed", False) for r in rows) == 6 and llm.Client.spent() > 6 * min(r["usd"] for r in rows if r.get("assumed"))


def test_repeated_titles_get_distinct_unit_ids_and_run_refuses_repeats():   # 4 titles have two records (12-03)
    from catalog_extractor import l4
    progs = [{"title": "Spanish — MA, MHS", "section_id": 5}, {"title": "Spanish — MA, MHS", "section_id": 9}, {"title": "Other", "section_id": 7}]
    assert sorted(l4.unit_ids(progs).values()) == ["Other", "Spanish — MA, MHS#5", "Spanish — MA, MHS#9"]
    u = ("x", "h\n", "t", [(0, 1)], ["b"])
    with pytest.raises(ValueError, match="repeated unit ids"):
        l4.run([u, u], "course", dry_run=True)


def test_allocation_projects_spent_plus_outstanding_and_counts_replays():   # owner 12-03: $1.20 pause rule
    from catalog_extractor.llm import Allocation, PauseError
    a = Allocation(1.0, outstanding=0.6)
    a.check(0.3, first_bound=0.3)                  # a first call is already outstanding: projected 0.6
    a.record(0.2, first_bound=0.3)                 # billed less than its bound: spent 0.2, outstanding 0.3
    assert abs(a.projected(0.4) - 0.9) < 1e-12     # a retry adds its bound on top
    with pytest.raises(PauseError, match="passes the allocation"):
        a.check(0.6)


def _production_stub(tmp_path, monkeypatch, sent):
    """Two course units; unit B answers invalid first, valid on the retry. The stub bills each request its bound."""
    import json as js
    from types import SimpleNamespace as NS
    from catalog_extractor import l4, llm
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    units = [("A", "Course A\n", "Text one.", [(0, 9)], ["p0001:b001"]), ("B", "Course B\n", "Text two.", [(0, 9)], ["p0001:b002"])]
    monkeypatch.setattr(l4, "load_units", lambda run, t, keep=None: units)
    def create(**kw):
        system, user = kw["messages"][0]["content"], kw["messages"][1]["content"]
        sent.append(user)
        ok = "Course A" in user or "previous answer was invalid" in user
        cost = llm.Client().bound(system, user, kw["max_tokens"])
        return NS(usage=NS(prompt_tokens=10, completion_tokens=5, cost=cost, model_extra={}, completion_tokens_details=None), model="m",
                  choices=[NS(finish_reason="stop", message=NS(content=js.dumps({"course_topics_raw": [1]} if ok else {"course_topics_raw": [9]})))])
    monkeypatch.setattr(llm.Client, "client", lambda self: NS(chat=NS(completions=NS(create=create))))
    return units


def test_production_pauses_before_any_call_when_first_calls_exceed_allocation(tmp_path, monkeypatch):
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    meta, _ = production.run("src", types=["course"], dry_run=True)
    with pytest.raises(llm.PauseError):
        production.run("src", allocation=meta["first_call_bound_usd"] / 2, types=["course"], out_root=tmp_path)
    assert sent == []                                                   # nothing paid


def test_production_pauses_at_a_retry_then_resumes_from_the_cache(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    meta, _ = production.run("src", types=["course"], dry_run=True)
    with pytest.raises(llm.PauseError, match="finished results in"):   # A and B first calls fit; B's retry pushes it over
        production.run("src", allocation=meta["first_call_bound_usd"] + 1e-9, types=["course"], out_root=tmp_path / "p")
    out1 = next((tmp_path / "p").iterdir())
    m1 = js.loads((out1 / "run.json").read_text())
    assert len(sent) == 2 and m1["types"]["course"] == {"done": 1, "of": 2, "paused": True} and "paused" in m1
    assert set(js.loads((out1 / "results_course.json").read_text())) == {"A"}   # finished work kept
    paid = llm.Client.spent()
    meta2, out2 = production.run("src", allocation=1.0, types=["course"], out_root=tmp_path / "p")
    assert len(sent) == 3                                               # only B's retry is new; A and B's first call replay
    assert meta2["restored_usd"] == round(paid, 8) and meta2["types"]["course"]["errors"] == 0
    assert abs(meta2["spent_usd"] - llm.Client.spent()) < 1e-12        # G2bR-01: earlier charges restored once, replays at $0
    res = js.loads((out2 / "results_course.json").read_text())
    assert res["B"]["fields"]["course_topics_raw"] == "Text two." and res["B"]["attempts"] == 2


def test_payload_check_sends_only_the_kept_units_on_the_production_path(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    meta, out = production.run("src", allocation=1.0, types=["course"], out_root=tmp_path, keep={"course": {"A"}}, tag="payload_check")
    assert len(sent) == 1 and "Course A" in sent[0] and meta["units"] == {"course": 1} and out.name.startswith(tuple("0123456789"))
    assert "_payload_check_" in out.name and set(js.loads((out / "results_course.json").read_text())) == {"A"}


def test_escalation_is_checked_and_counted_by_the_same_allocation(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from catalog_extractor import l4, llm
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    models = []
    def create(**kw):   # flash answers invalid twice, plus answers valid
        models.append(kw["model"])
        good = kw["model"] == llm.load_config()["escalation_model"]
        return NS(usage=NS(prompt_tokens=10, completion_tokens=5, cost=0.01, model_extra={}, completion_tokens_details=None), model=kw["model"],
                  choices=[NS(finish_reason="stop", message=NS(content='{"course_topics_raw": [1]}' if good else '{"course_topics_raw": [9]}'))])
    monkeypatch.setattr(llm.Client, "client", lambda self: NS(chat=NS(completions=NS(create=create))))
    units = [("B", "Course B\n", "Text two.", [(0, 9)], ["p0001:b002"])]
    alloc = llm.Allocation(0.0201, l4.run(units, "course", dry_run=True)["bound_usd"])
    with pytest.raises(llm.PauseError):          # 2 flash calls billed $0.02; the plus bound (its 200-token cap alone $0.000256) passes $0.0201
        l4.run(units, "course", run_dir=tmp_path / "r", allocation=alloc)
    assert len(models) == 2 and abs(alloc.spent - 0.02) < 1e-12
    alloc = llm.Allocation(1.0, 0.0)
    res = l4.run(units, "course", run_dir=tmp_path / "r2", allocation=alloc)
    assert res["B"]["escalated"] and len(models) == 3 and abs(alloc.spent - 0.03) < 1e-12   # 2 replays at first cost + plus


# ---- M3 hybrid (owner 12-03): L3 groups fixed, the model adds prose groups, rule text and values ----
HT = ("SEMI 1000 Seminar\nLAB 2000 Lab\nTotal Hours 36\nStudents with prior credit are exempt from the seminar, resulting in 33 total hours.\n"
      "Concentrations include the following:\nEcology\nGenetics")
HSEGS = [(m.start(), m.end()) for m in __import__("re").finditer(r"[^\n]+", HT)]
HGROUPS = [{"key": "9:1", "program_id": 9, "program": "P", "source": "table", "name": "Core", "path": ["Core"], "parent": None, "operator": "all",
            "credits_min": 36, "credits_max": 36, "count_min": None, "count_max": None,
            "rule": ["item:9:2"], "members": ["item:9:0", "item:9:1", "item:9:7"], "prose": []}]
HOWN = ["item:9:0", "item:9:1", "item:9:2", "b1", "b2", "b3", "b4"]


def _hctx():
    from catalog_extractor.l4 import l3_context
    return l3_context(HGROUPS, HOWN)


def test_hybrid_context_lists_fixed_groups_in_segment_numbers():
    ctx, lines = _hctx()
    g = ctx["groups"][0]
    assert (g["rule"], g["members"], g["member_refs"][-1]) == ([3], [1, 2], "item:9:7") and ctx["fixed"] == [1, 2, 3]
    assert 'G1 table "Core": all; credits 36; rule [3]; members [1-2]; 1 plan rows (not shown)' in lines


def test_hybrid_override_needs_prose_evidence_and_new_groups_nest_under_g():
    from catalog_extractor.l4 import finish_hybrid, validate_hybrid
    ctx, _ = _hctx()
    ok = {"groups": [{"group": "G1", "requirement_rule_raw": [4], MIN: {"value": 33, "segment": 4}},
                     {"requirement_rule_raw": [5], "members": ["6-7"], OP: "one_of", "parent": "G1"}]}
    clean, err = validate_hybrid(ok, GF, HT, HSEGS, ctx=ctx)
    assert err is None
    out, _ = finish_hybrid(HT, HSEGS, clean, HOWN, ctx=ctx)
    g1, n1 = out["groups"]
    assert g1["fields"][MIN] == 33 and g1["fields"][MAX] == 36 and g1["l3_values"] == {MIN: 36}   # owner 12-03: code-read value kept
    assert g1["fields"]["requirement_rule_raw"].startswith("Total Hours 36\nStudents with prior credit") and g1["items"][-1] == {"source": "item:9:7", "segment": None}
    assert n1["parent"] == "G1" and [i["text"] for i in n1["items"]] == ["Ecology", "Genetics"] and n1["key"] == "N1"
    bad = lambda e, d=None: validate_hybrid({"groups": [e]}, GF, HT, HSEGS, d, ctx=ctx)
    assert bad({"group": "G1", MIN: {"value": 36, "segment": 3}})[1] is None                    # same value: no evidence needed
    assert bad({"group": "G1", MIN: {"value": 33, "segment": 3}})[1]                            # not printed there
    assert bad({"group": "G1", OP: "choose_credits"})[1]                                         # operator change, no prose cited
    assert bad({"group": "G1", "requirement_rule_raw": [4], OP: "choose_credits"})[1] is None    # with the prose sentence
    d = {}
    clean, err = bad({"group": "G1", OP: "one_of"}, d)
    assert err is None and OP not in clean["groups"][0] and f"1.{OP}" in d                      # D16 amended: dropped on the retry
    assert bad({"group": "G2", OP: "all"})[1] and bad({"group": "G1", "members": [5]})[1]       # unknown G; members are fixed
    assert bad({"requirement_rule_raw": [5], "members": [1]})[1]                                # an L3 member is not a new member
    assert validate_hybrid({"groups": [{"group": "G1"}, {"group": "G1"}]}, GF, HT, HSEGS, ctx=ctx)[1]   # one entry per G group
    clean, _ = bad({"group": "G1", "requirement_rule_raw": [1, 4]})
    assert clean["groups"][0]["requirement_rule_raw"] == [4] and "normalized" in clean["groups"][0]   # a member row is never the rule


def test_hybrid_units_carry_groups_and_rule_plan_rows(tmp_path, monkeypatch):
    import json as js
    from types import SimpleNamespace as NS
    from catalog_extractor import l4, llm
    blocks = {"b1": {"kind": "text", "text": "Students take 30 hours."}}
    prog = {"title": "P", "section_id": 9, "path": [], "blocks": ["b1"]}
    items = [{"kind": "grid_item", "text": "BIOL 1000 Intro", "hours": "3", "group": "Plan", "subgroup": "", "blocks": ["x1"], "program_id": 9},
             {"kind": "grid_item", "text": "Select 6 credits in 6000-8999", "hours": "6", "group": "Plan", "subgroup": "", "blocks": ["x2"], "program_id": 9}]
    groups = [dict(HGROUPS[0], source="term", rule=[], members=["item:9:0"], credits_min=None, credits_max=None),
              dict(HGROUPS[0], key="9:2", name="", source="selection", parent="9:1", rule=["item:9:1"], members=[], operator="choose_credits", credits_min=6, credits_max=6)]
    (u,) = requirement_units([prog], blocks, items, groups)
    uid, head, text, segs, owner, labels, ctx = u
    assert owner[0] == "item:9:1" and "item:9:0" not in owner and "G2 selection (in G1): choose_credits; credits 6; rule [1]" in head
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    ans = {"groups": [{"group": "G2", "eligible_course_level_min": {"value": 6000, "segment": 1}}]}
    usage = NS(prompt_tokens=10, completion_tokens=5, cost=0.0001, model_extra={}, completion_tokens_details=None)
    monkeypatch.setattr(llm.Client, "client", lambda self: NS(chat=NS(completions=NS(create=lambda **kw: NS(
        usage=usage, model="m", choices=[NS(finish_reason="stop", message=NS(content=js.dumps(ans)))])))))
    res = l4.run([u], "requirements", run_dir=tmp_path / "run")["P"]
    gs = res["fields"]["groups"]
    assert res["error"] is None and [g["key"] for g in gs] == ["G1", "G2"] and gs[1]["parent"] == "G1"
    assert gs[1]["fields"]["eligible_course_level_min"] == 6000 and gs[1]["fields"]["requirement_rule_raw"] == "Select 6 credits in 6000-8999"


def test_m3b_regressions_hours_never_sliced_one_rule_per_sentence_rule_only_has_no_members():   # dev run v7, 12-03
    from catalog_extractor.l4 import validate_hybrid
    rows = "Select 3 hours from the following:\nBIOL 1000 Intro"
    t = rows.split("\n")[0] + " [3]\n" + rows.split("\n")[1]
    segs = [(0, 34), (39, len(t))]
    assert slice_fields(t, segs, {"r": [1, 2]})["r"] == "Select 3 hours from the following: BIOL 1000 Intro"   # '[3]' is display only
    assert slice_fields(TEXT, SEGS, {"r": [1, 2]})["r"] == TEXT                                               # prose runs stay one slice
    ctx, _ = _hctx()
    two = {"groups": [{"requirement_rule_raw": [5], OP: "rule_only"}, {"requirement_rule_raw": [5], OP: "rule_only"}]}
    assert "already the rule" in validate_hybrid(two, GF, HT, HSEGS, ctx=ctx)[1]                        # one sentence, one group
    assert "already the rule" in validate_hybrid({"groups": [{"requirement_rule_raw": [3], OP: "rule_only"}]}, GF, HT, HSEGS, ctx=ctx)[1]   # G1's own rule row
    assert validate_hybrid({"groups": [{"group": "G1", "requirement_rule_raw": [3, 4]}]}, GF, HT, HSEGS, ctx=ctx)[1] is None   # G1 may cite it
    assert "rule_only" in validate_hybrid({"groups": [{"group": "G1", "requirement_rule_raw": [4], OP: "rule_only"}]}, GF, HT, HSEGS, ctx=ctx)[1]
    d = {}
    clean, err = validate_hybrid({"groups": [{"group": "G1", "requirement_rule_raw": [4], OP: "rule_only"}]}, GF, HT, HSEGS, d, ctx=ctx)
    assert err is None and OP not in clean["groups"][0] and "1.requirement_operator" in d                 # dropped on the retry (D16)


def test_sentence_split_across_blocks_is_cited_whole():   # owner 12-03: 132 of 8,480 block joints cut a sentence
    from catalog_extractor.l4 import whole
    t = "Of the 48 hours, 30 must be at the 5000-level,\n\nincluding two seminars.\n\nStudents take a thesis."
    segs = [(0, 46), (48, 71), (73, len(t))]
    assert whole([1], t, segs) == [1, 2] and whole([2], t, segs) == [1, 2] and whole([3], t, segs) == [3]
    assert whole([1], "A rule ends here.\n\nanother one", [(0, 17), (19, 30)]) == [1]          # a sentence end is a real end
    assert validate({"program_delivery_format_raw": [2]}, {"program_delivery_format_raw": {"kind": "text"}}, t, segs)[0] == {"program_delivery_format_raw": [1, 2]}


def test_first_group_to_claim_a_sentence_keeps_it_on_the_retry():   # owner 12-03 (M3b v9)
    from catalog_extractor.l4 import finish_hybrid, validate_hybrid
    ctx, _ = _hctx()
    resp = {"groups": [{"group": "G1", "requirement_rule_raw": [4]}, {"requirement_rule_raw": [4], OP: "rule_only"},
                       {"requirement_rule_raw": [5], "members": ["6-7"], "parent": 2}]}
    assert "already the rule" in validate_hybrid(resp, GF, HT, HSEGS, ctx=ctx)[1]                     # first attempt: refused, retried
    d = {}
    clean, err = validate_hybrid(resp, GF, HT, HSEGS, d, ctx=ctx)
    assert err is None and clean["groups"][1] == {"dropped": True} and "2" in d and "2.requirement_rule_raw" in d
    assert "parent" not in clean["groups"][2] and "3.parent" in d                                      # its parent was the dropped entry
    out, _ = finish_hybrid(HT, HSEGS, clean, HOWN, ctx=ctx)
    assert [g["key"] for g in out["groups"]] == ["G1", "N1"] and out["groups"][1]["parent"] is None


def test_g2b_02_skipped_and_failed_units_keep_their_l3_groups(tmp_path, monkeypatch):
    import json as js
    from types import SimpleNamespace as NS
    from catalog_extractor import l4, llm
    monkeypatch.setattr(llm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(llm, "SPEND", tmp_path / "spend.json")
    usage = NS(prompt_tokens=10, completion_tokens=5, cost=0.0001, model_extra={}, completion_tokens_details=None)
    monkeypatch.setattr(llm.Client, "client", lambda self: NS(chat=NS(completions=NS(create=lambda **kw: NS(
        usage=usage, model="m", choices=[NS(finish_reason="stop", message=NS(content=js.dumps({"groups": "none"})))])))))
    skip = ("S", "Program: S\n", "", [], [], {}, l4.l3_context(HGROUPS, [])[0])
    fail = ("F", "Program: F\n", HT, HSEGS, HOWN, {}, _hctx()[0])
    res = l4.run([skip, fail], "requirements", run_dir=tmp_path / "run")
    assert res["S"]["skipped"] and [g["key"] for g in res["S"]["fields"]["groups"]] == ["G1"]          # nothing to send: L3 kept
    assert res["F"]["error"] and res["F"]["escalated"] and res["F"]["fields"]["groups"][0]["fields"][MIN] == 36   # failed: L3 kept, error kept


def test_g2b_03_04_operator_cites_rule_text_flags_own_evidence_dates_real():
    from catalog_extractor.l4 import date_printed, validate_hybrid
    ctx, _ = _hctx()
    bad = lambda e: validate_hybrid({"groups": [e]}, GF, HT, HSEGS, ctx=ctx)[1]
    assert bad({"group": "G1", "conditional_requirement_rule_raw": [4], OP: "choose_credits"})   # prose cited in another field
    assert bad({"group": "G1", "requirement_rule_raw": [4], OP: "choose_credits"}) is None
    flag = {"requirement_rule_raw": [5], "members": ["6-7"], "double_counting_allowed_flag": {"value": 1, "segment": 4}}
    assert bad(flag) and bad(dict(flag, double_counting_allowed_flag={"value": 1, "segment": 5})) is None   # another group's sentence
    assert date_printed("2022", "The catalog is dated 2022.") and not date_printed("2022-12-31", "The catalog is dated 2022.")
    assert not date_printed("2022-99-77", "2022") and not date_printed("2022-02-30", "February 30, 2022")
    assert date_printed("2022-08-15", "Effective August 15, 2022") and date_printed("2022-08-15", "effective 8/15/2022")
    assert date_printed("2022-08-15", "Effective 2022-08-15.") and date_printed("2022-08", "Effective 2022-08")   # G2bR-02
    assert not date_printed("2022-08-15", "Effective May 1, 2022; next revision August 15, 2023.")             # parts of two dates
    import yaml
    cues = yaml.safe_load(open(Path(__file__).resolve().parents[1] / "config/profiles/default.yaml"))["requirements"]["operator_cues"]
    cctx = dict(ctx, cues=cues)
    cbad = lambda e: validate_hybrid({"groups": [e]}, GF, HT, HSEGS, ctx=cctx)[1]
    assert cbad({"group": "G1", "requirement_rule_raw": [5], OP: "choose_credits"})       # rule text states no credits (G2bR-03)
    assert cbad({"group": "G1", "requirement_rule_raw": [4], OP: "choose_credits"})       # '33 total hours' is a total, not a choice
    ht2 = HT.replace("Students with prior credit are exempt from the seminar, resulting in 33 total hours.", "Students select 9 hours from the list.")
    segs2 = [(m.start(), m.end()) for m in __import__("re").finditer(r"[^\n]+", ht2)]
    assert validate_hybrid({"groups": [{"group": "G1", "requirement_rule_raw": [4], OP: "choose_credits"}]}, GF, ht2, segs2, ctx=cctx)[1] is None
    ht3 = HT.replace("Students with prior credit are exempt from the seminar, resulting in 33 total hours.", "Students must submit a portfolio.")
    segs3 = [(m.start(), m.end()) for m in __import__("re").finditer(r"[^\n]+", ht3)]
    assert validate_hybrid({"groups": [{"group": "G1", "requirement_rule_raw": [4], OP: "choose_credits"}]}, GF, ht3, segs3, ctx=cctx)[1]   # unrelated rule sentence (G2bR-03)


def test_g2b_07_cache_key_includes_the_endpoint():
    from catalog_extractor import llm
    a = llm.Client()
    b = llm.Client(cfg={**a.cfg, "provider": {**a.cfg["provider"], "base_url": "https://other.example/v1"}})
    assert a.request_key("s", "u", 10) != b.request_key("s", "u", 10)


def test_g2b_06_scorer_counts_item_occurrences_and_non_course_items():
    import sys
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "qa"), str(root / "qa" / "gold")]
    from score_04 import pair_items, same_item
    assert same_item({"text": "Electives5", "footnote_markers": ["5"]}, ("Electives", []))            # marker and hours ignored
    assert not same_item({"text": "Core History1"}, ("Core Humanities", []))
    assert same_item({"course_codes": ["HIST 7700"], "text": "x"}, ("HIST 7700 Seminar", ["HIST 7700"]))
    assert not same_item({"text": "United States to 1865"}, ("United States to", []))              # only recorded markers and hours (G2bR-04)
    assert not same_item({"text": "Core History"}, ("Core History", ["HIST 1010"]))                  # a coded row is not a code-free item
    gold = [{"text": "Electives3", "hours": "3"}, {"text": "Electives3", "hours": "3"}]
    assert pair_items(gold, [("Electives", [])]) == 1 and pair_items(gold, [("Electives", []), ("Electives", [])]) == 2   # occurrences, not pairs


def _batch_env(tmp_path, monkeypatch):
    import sys
    from catalog_extractor import llm
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
    import test_batch as tb
    for name, path in (("CACHE", "cache"), ("SPEND", "spend.json"), ("RESERVE", "reservations.json")):
        monkeypatch.setattr(llm, name, tmp_path / path)
    return tb, llm


def test_test_batch_payload_is_the_realtime_body_and_lifecycle_books_cost(tmp_path, monkeypatch):
    import json as js
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, payload, bound = tb.build(tmp_path)
    assert list(payload) == ["endpoint", "model", "completion_window", "requests"] and payload["model"] == "qwen/qwen3.7-plus"
    assert payload["requests"][0]["body"]["reasoning"] == {"enabled": False} and payload["requests"][0]["body"]["response_format"] == {"type": "json_object"}
    assert len({r["custom_id"] for r in payload["requests"]}) == 3 and 0 < bound < 0.01
    calls = []
    ans = js.dumps({"course_topics_raw": [2]})
    def get(path, cast_to, options=None):
        calls.append(path)
        if path.endswith("/results"):
            return {"data": [{"custom_id": u, "response": {"status_code": 200, "body": {"model": "m", "usage": {"prompt_tokens": 9, "completion_tokens": 3, "cost": 1e-5},
                     "choices": [{"finish_reason": "stop", "message": {"content": ans}}]}}, "error": None} for u, *_ in tb.UNITS]}
        n = sum(1 for c in calls if c == "/batches/b1")
        return {"id": "b1", "status": "in_progress" if n == 1 else "completed", "usage": {"cost": 3e-5} if n > 1 else None}
    api = NS(post=lambda path, cast_to, body: (calls.append(("post", body)), {"id": "b1", "status": "validating"})[1], get=get)
    st = tb.submit(out, api)
    assert calls[0][1] == payload and llm.Client.reserved() == st["bound_usd"]            # exactly the built payload; bound held
    with pytest.raises(RuntimeError):
        tb.submit(out, api)                                                                  # never resubmitted
    assert tb.poll(out, api)["status"] == "in_progress" and llm.Client.reserved() > 0
    st = tb.poll(out, api)
    assert st["booked_usd"] == 3e-5 and llm.Client.spent() == 3e-5 and llm.Client.reserved() == 0   # reported cost booked, released
    rep = (out / "report.txt").read_text()
    assert rep.count("validator ok") == 3 and "missing results: none" in rep
    tb.poll(out, api)
    assert llm.Client.spent() == 3e-5                                                         # a repeated poll books nothing (G2bR-06)
    llm.add_spend(1e-6)
    assert js.loads(llm.SPEND.read_text())["batches"] == ["b1"]                               # a real-time charge keeps the booked ids


def test_test_batch_rejected_submit_reserves_nothing_unknown_outcome_keeps_the_bound(tmp_path, monkeypatch):
    import httpx2 as httpx
    import openai
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, _, bound = tb.build(tmp_path / "a")
    err = openai.APIStatusError("bad", response=httpx.Response(400, request=httpx.Request("POST", "https://x/batches")), body=None)
    with pytest.raises(openai.APIStatusError):
        tb.submit(out, NS(post=lambda *a, **k: (_ for _ in ()).throw(err)))
    assert llm.Client.reserved() == 0 and tb._state(out)["status"] == "rejected"
    e500 = openai.APIStatusError("oops", response=httpx.Response(500, request=httpx.Request("POST", "https://x/batches")), body=None)
    out3, _, _ = tb.build(tmp_path / "c")
    with pytest.raises(openai.APIStatusError):
        tb.submit(out3, NS(post=lambda *a, **k: (_ for _ in ()).throw(e500)))
    assert tb._state(out3)["status"] == "submit_outcome_unknown" and llm.Client.reserved() == tb._state(out3)["bound_usd"]   # G2bR-07
    llm.RESERVE.unlink()
    out2, _, _ = tb.build(tmp_path / "b")
    with pytest.raises(TimeoutError):
        tb.submit(out2, NS(post=lambda *a, **k: (_ for _ in ()).throw(TimeoutError("t"))))
    assert llm.Client.reserved() == tb._state(out2)["bound_usd"] > 0 and tb._state(out2)["status"] == "submit_outcome_unknown"
    with pytest.raises(RuntimeError):
        tb.submit(out2, NS(post=None))                                                       # unknown outcome: no second submit


def test_g2br_01_resume_restores_earlier_charges_before_any_paid_request(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    meta, _ = production.run("src", types=["course"], dry_run=True)
    earlier = tmp_path / "p" / "20261203T000000_production_src"   # an earlier run: transport failures and an escalation billed
    earlier.mkdir(parents=True)
    (earlier / "usage.jsonl").write_text("\n".join(js.dumps({"unit": u, "usd": 0.01, "assumed": True}) for u in ("A", "A", "B")))
    with pytest.raises(llm.PauseError):
        production.run("src", allocation=0.03 + meta["first_call_bound_usd"] / 2, types=["course"], out_root=tmp_path / "p")
    assert sent == []                                                   # paused before any new paid request


def test_g2br_05_retry_feedback_is_cut_to_the_priced_cap():
    from types import SimpleNamespace as NS
    from catalog_extractor import l4
    sent = []
    cl = NS(allocation=None, bound=lambda *a: 0.0, call=lambda uid, system, user, mt, **k: (sent.append(user), ({}, {"usd": 0, "finish": "stop"}))[1])
    checks = iter([({}, "x" * 6830), ({"a": 1}, None)])
    l4._run_unit(cl, "u", "S", "U", "t", [(0, 1)], None, 10, [], lambda *a: next(checks), lambda t, s, c, o: (c, {}), "v", None)
    assert len(sent) == 2 and len(sent[1]) == len("U" + l4.RETRY.format("x" * l4.FEEDBACK_CHARS))


def test_g2br_06_interrupted_reconciliation_books_once(tmp_path, monkeypatch):
    import json as js
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, _, _ = tb.build(tmp_path)
    st = dict(tb._state(out), id="b2", status="completed", booked_usd=2e-5, cost_reported=True, submitted_at=0, finished_at=1,
              last={"status": "completed"})   # booked_usd saved, spend write lost, report never written
    tb._save(out, st)
    (out / "results.json").write_text("[]")
    tb._reserve("b2", st["bound_usd"])
    tb.poll(out)
    tb.poll(out)
    assert llm.Client.spent() == 2e-5 and llm.Client.reserved() == 0 and js.loads(llm.SPEND.read_text())["batches"] == ["b2"]
    assert "missing results: ['TEST 1010', 'TEST 2020', 'TEST 3030']" in (out / "report.txt").read_text()   # report resumed (TB-03)


def test_g2br2_01_retry_bound_at_runtime_never_exceeds_the_dry_run_allowance():
    from catalog_extractor import l4, llm
    from catalog_extractor.cost import load_config
    cl = llm.Client("qwen/qwen3.7-flash", cfg=load_config())
    for err in ("." * 6800, "a " * 3400, "1" * 6800, "x" * 6800, "ab.1\n" * 1500):
        rt = cl.bound("S" * 500, "U" * 900 + l4.RETRY.format(err[:l4.FEEDBACK_CHARS]), 100)
        assert rt <= cl.bound("S" * 500, "U" * 900 + l4.RETRY.format(""), 100, l4.FEEDBACK_TOKENS)


def test_g2br2_02_number_words_state_a_credit_choice():
    import re
    import yaml
    cues = yaml.safe_load(open(Path(__file__).resolve().parents[1] / "config/profiles/default.yaml"))["requirements"]["operator_cues"]["choose_credits"]
    hit = lambda t: any(re.search(c, t, re.I) for c in cues)
    assert hit("Complete at least nine semester hours from a list of approved core courses") and hit("twenty-one credit hours")
    assert not hit("Students must submit a portfolio.") and not hit("33 total hours")


def test_g2br2_03_each_recorded_annotation_removed_once():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
    from score_04 import gold_text, same_item
    assert gold_text({"text": "United States to 18655", "footnote_markers": ["5"]}) == "united states to 1865"
    assert gold_text({"text": "Option 11", "footnote_markers": ["1"]}) == "option 1"
    assert gold_text({"text": "Group 3 3", "hours": 3}) == "group 3" and gold_text({"text": "Electives5 3", "footnote_markers": ["5"], "hours": 3}) == "electives"
    assert gold_text({"text": "Electives5 35", "footnote_markers": ["5"], "hours": 35}) == "electives"   # overlapping annotations (G2bR3-02)
    assert gold_text({"text": "Electives1 11", "footnote_markers": ["1"], "hours": 11}) == "electives"
    assert same_item({"text": "Group 3 3", "hours": 3}, ("Group 3", [])) and not same_item({"text": "United States to 18655", "footnote_markers": ["5"]}, ("United States to 186", []))


def test_g2br2_04_printed_date_forms():
    from catalog_extractor.l4 import date_printed
    for v, s in (("2022-08-15", "Effective 8-15-2022"), ("2022-08-15", "Effective 8-15-2022."), ("2022-08-15", "Effective August 15,2022"),
                 ("1972-09", "Sept. 1972"), ("2017-09-01", "Sept. 1. 2017"), ("2017-09-01", "Effective Sept. 1.2017"), ("2017", "Effective Sept. 1.2017")):
        assert date_printed(v, s), (v, s)
    assert not date_printed("2022-08-15", "8-15/2022") and not date_printed("2022-08-15", "Effective May 1, 2022; next revision August 15, 2023.")
    for s in ("Version 8.15.2022.1", "Revision version 8.15.2022.1 applies to this program.", "Release 2022-08-15.1", "Effective 8.15.2022"):
        assert not date_printed("2022-08-15", s), s   # version numbers, not dates (G2bR3-01)


def test_g2br_cr_merged_mode_says_items_not_measured(monkeypatch, capsys):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
    import score_04
    monkeypatch.setattr(score_04, "gold", lambda split: {})
    monkeypatch.setattr(score_04, "ours", lambda r, run: {})
    score_04.main("r", "run", "dev", "--merged")
    out = capsys.readouterr().out
    assert "not measured in --merged mode" in out and "items (occurrences, G2b-06)" not in out


def test_tb_01_interrupted_or_repeated_submit_never_posts_twice(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, _, _ = tb.build(tmp_path / "a")
    bound = tb._state(out)["bound_usd"]   # the saved, rounded bound is what is reserved
    posts = []
    def post(*a, **k):
        posts.append(1)
        raise KeyboardInterrupt   # the server may have stored the batch; the answer never arrived
    with pytest.raises(KeyboardInterrupt):
        tb.submit(out, NS(post=post))
    assert tb._state(out)["status"] == "submit_outcome_unknown" and llm.Client.reserved() == bound
    st = dict(tb._state(out), status="built")   # even a state reset cannot re-open it: the lock stays
    tb._save(out, st)
    with pytest.raises(RuntimeError):
        tb.submit(out, NS(post=post))
    assert posts == [1] and llm.Client.reserved() == bound
    out2, _, _ = tb.build(tmp_path / "b")
    st = tb.submit(out2, NS(post=lambda *a, **k: {"id": "b9", "status": "validating"}))
    assert tb._reservations() == {f"pending:{out.resolve()}": bound, "b9": st["bound_usd"]}   # the hold moved to the batch id


def test_tb_02_all_result_pages_and_partial_results_of_a_failed_batch(tmp_path, monkeypatch):
    import httpx2 as httpx
    import openai
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, _, _ = tb.build(tmp_path / "a")
    tb.submit(out, NS(post=lambda *a, **k: {"id": "b1", "status": "validating"}))
    row = lambda u: {"custom_id": u, "response": {"status_code": 200, "body": {"choices": [{"message": {"content": "{}"}}]}}, "error": None}
    pages = {None: {"data": [row("TEST 1010")], "next_cursor": "c1"}, "c1": {"data": [row("TEST 2020"), row("TEST 3030")], "next_cursor": None}}
    def get(path, cast_to, options=None):
        if path.endswith("/results"):
            return pages[(options or {}).get("params", {}).get("cursor")]
        return {"id": "b1", "status": "failed", "usage": {"cost": 1e-6}}
    tb.poll(out, NS(get=get))
    assert len(__import__("json").loads((out / "results.json").read_text())) == 3 and "missing results: none" in (out / "report.txt").read_text()
    out2, _, _ = tb.build(tmp_path / "b")
    tb.submit(out2, NS(post=lambda *a, **k: {"id": "b2", "status": "validating"}))
    e404 = openai.APIStatusError("no", response=httpx.Response(404, request=httpx.Request("GET", "https://x/r")), body=None)
    def get404(path, cast_to, options=None):
        if path.endswith("/results"):
            raise e404
        return {"id": "b2", "status": "expired"}
    st = tb.poll(out2, NS(get=get404))
    assert st["results_note"] == "results unavailable: 404" and st["booked_usd"] == st["bound_usd"] and llm.Client.reserved() == 0


def test_tb_04_an_interrupted_ledger_write_keeps_the_previous_content(tmp_path, monkeypatch):
    import json as js
    import os
    tb, llm = _batch_env(tmp_path, monkeypatch)
    llm.add_spend(1e-3)
    real = os.replace
    def boom(a, b):
        raise KeyboardInterrupt
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(KeyboardInterrupt):
        tb._book("b1", 5e-4)
    monkeypatch.setattr(os, "replace", real)
    assert js.loads(llm.SPEND.read_text()) == {"usd": 1e-3}   # whole previous content, parseable
    tb._book("b1", 5e-4)
    assert llm.Client.spent() == 0.0015


def test_tb2_01_transient_results_errors_stay_retryable(tmp_path, monkeypatch):
    import json as js
    import httpx2 as httpx
    import openai
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    row = lambda u: {"custom_id": u, "response": {"status_code": 200, "body": {"choices": [{"message": {"content": "{}"}}]}}, "error": None}
    e429 = openai.APIStatusError("slow", response=httpx.Response(429, request=httpx.Request("GET", "https://x/r")), body=None)
    for fail_on in (None, "c1"):   # first page, then second page
        out, _, _ = tb.build(tmp_path / str(fail_on))
        tb.submit(out, NS(post=lambda *a, **k: {"id": "b1", "status": "validating"}))
        broken = [True]
        def get(path, cast_to, options=None):
            if not path.endswith("/results"):
                return {"id": "b1", "status": "completed", "usage": {"cost": 1e-6}}
            cur = (options or {}).get("params", {}).get("cursor")
            if cur == fail_on and broken[0]:
                broken[0] = False
                raise e429
            return {"data": [row("TEST 1010")], "next_cursor": "c1"} if cur is None else {"data": [row("TEST 2020"), row("TEST 3030")]}
        with pytest.raises(openai.APIStatusError):
            tb.poll(out, NS(get=get))
        assert "booked_usd" not in tb._state(out) and llm.Client.reserved() > 0   # nothing booked on a transient error
        st = tb.poll(out, NS(get=get))
        assert len(js.loads((out / "results.json").read_text())) == 3 and st["results_note"] is None
        llm.SPEND.unlink()


def test_tb2_02_concurrent_submits_cannot_both_pass_one_budget(tmp_path, monkeypatch):
    import threading
    import time as tm
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    a, _, _ = tb.build(tmp_path / "a")
    b, _, _ = tb.build(tmp_path / "b")
    bound = tb._state(a)["bound_usd"]
    cap = llm.Client("qwen/qwen3.7-plus").cfg["budget_usd_total"]
    llm.add_spend(cap - 1.5 * bound)   # room for one bound, not two
    real = llm.Client.check_budget
    def slow(self, x, *a, **k):
        real(self, x, *a, **k)
        tm.sleep(0.3)   # widen the window between the check and the hold
    monkeypatch.setattr(llm.Client, "check_budget", slow)
    errs = []
    def go(d):
        try:
            tb.submit(d, NS(post=lambda *a, **k: {"id": f"id-{d.parent.name}", "status": "validating"}))
        except Exception as e:
            errs.append(type(e).__name__)
    ts = [threading.Thread(target=go, args=(d,)) for d in (a, b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errs == ["BudgetError"] and llm.Client.spent() + llm.Client.reserved() <= cap
    assert sum((d / "submit.lock").exists() for d in (a, b)) == 1   # the refused one is left submittable


def test_tb2_03_client_failure_before_anything_irreversible(tmp_path, monkeypatch):
    tb, llm = _batch_env(tmp_path, monkeypatch)
    out, _, _ = tb.build(tmp_path)
    def no_key(self):
        raise RuntimeError("no API key")
    monkeypatch.setattr(llm.Client, "client", no_key)
    with pytest.raises(RuntimeError):
        tb.submit(out)
    assert tb._state(out)["status"] == "built" and not (out / "submit.lock").exists() and llm.Client.reserved() == 0


def test_g2br4_01_version_numbers_give_no_year_through_the_validator():
    from catalog_extractor.l4 import validate
    for text in ("Version 8.15.2022.1", "Revision version 8.15.2022.1 applies to this program.", "Version 2022.1"):
        segs = [(0, len(text))]
        for v in ("2022", "2022-08", "2022-08-15"):
            assert validate({"program_effective_start_date": {"value": v, "segment": 1}}, F02, text, segs)[1], (text, v)
    ok = "This program is effective Fall 2022. See the 2021-2022 catalog."
    assert validate({"program_effective_start_date": {"value": "2022", "segment": 1}}, F02, ok, [(0, len(ok))])[1] is None


def test_g2br4_02_one_spender_at_a_time_across_processes(tmp_path, monkeypatch):
    import subprocess
    import sys
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    lock = tmp_path / ".spender.lock"
    holder = subprocess.Popen([sys.executable, "-c", "import fcntl,sys,time; f=open(sys.argv[1],'w'); fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(30)", str(lock)],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"   # another process (a production run) is spending
        out, _, _ = tb.build(tmp_path / "a")
        with pytest.raises(llm.BudgetError):
            tb.submit(out, NS(post=lambda *a, **k: pytest.fail("posted while another process spends")))
        assert llm.Client.reserved() == 0 and not (out / "submit.lock").exists() and tb._state(out)["status"] == "built"
        cl = llm.Client("qwen/qwen3.7-flash", run_dir=tmp_path)
        monkeypatch.setattr(cl, "client", lambda: pytest.fail("real-time request sent while another process spends"))
        with pytest.raises(llm.BudgetError):
            cl.call("u", "S", "U", 10)
    finally:
        holder.kill()
        holder.wait()
    tb.submit(out, NS(post=lambda *a, **k: {"id": "b1", "status": "validating"}))   # free again: this process spends
    assert llm._SPENDER is not None


def test_g2br5_01_a_booking_cannot_land_between_the_budget_reads(tmp_path, monkeypatch):
    import threading
    import time as tm
    tb, llm = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    cl = llm.Client("qwen/qwen3.7-flash")
    cap, rt = cl.cfg["budget_usd_total"], 2.6e-5
    tb._reserve("b1", 1.06789e-3)
    llm.add_spend(cap - 1.06789e-3 - 1.3e-5 - llm._spend()["usd"])   # room for 1.3e-5, the request needs 2.6e-5
    real, th = llm._spend, []
    def spend_then_book():   # the batch is booked right after the spend file is read
        v = real()
        if not th:
            th.append(threading.Thread(target=tb._book, args=("b1", 1.06789e-3)))
            th[0].start()
            tm.sleep(0.3)
        return v
    monkeypatch.setattr(llm, "_spend", spend_then_book)
    with pytest.raises(llm.BudgetError):
        cl.check_budget(rt)
    th[0].join()
    monkeypatch.setattr(llm, "_spend", real)
    assert llm.committed() <= cap


def test_g2br5_02_an_interrupted_request_keeps_its_bound_committed(tmp_path, monkeypatch):
    import subprocess
    import sys
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    cl = llm.Client("qwen/qwen3.7-flash")
    bound = round(cl.bound("S", "U", 10), 8)
    def interrupted(**k):
        raise KeyboardInterrupt
    cl._client = NS(chat=NS(completions=NS(create=interrupted)))
    with pytest.raises(KeyboardInterrupt):
        cl.call("u", "S", "U", 10)
    assert llm.Client.spent() == 0 and abs(llm.committed() - bound) < 1e-12   # held, not lost
    llm._SPENDER.close()   # the process ends: the next spender counts the hold as billed
    monkeypatch.setattr(llm, "_SPENDER", None)
    llm.spend_lock()
    assert abs(llm.Client.spent() - bound) < 1e-12 and abs(llm.committed() - bound) < 1e-12 and llm._spend()["interrupted_usd"] == bound
    llm._SPENDER.close()
    monkeypatch.setattr(llm, "_SPENDER", None)
    script = ("import sys,time; sys.path.insert(0, sys.argv[2]); from pathlib import Path; from types import SimpleNamespace as NS\n"
              "from catalog_extractor import llm\n"
              "d = Path(sys.argv[1]); llm.SPEND, llm.RESERVE, llm.CACHE = d / 'spend.json', d / 'reservations.json', d / 'cache'\n"
              "cl = llm.Client('qwen/qwen3.7-flash')\n"
              "cl._client = NS(chat=NS(completions=NS(create=lambda **k: (print('sent', flush=True), time.sleep(60)))))\n"
              "cl.call('u2', 'S', 'U2', 10)\n")
    p = subprocess.Popen([sys.executable, "-c", script, str(tmp_path), str(Path(__file__).resolve().parents[1])], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "sent"
    p.kill()   # SIGKILL after the request left: no handler runs
    p.wait()
    b2 = round(cl.bound("S", "U2", 10), 8)
    assert abs(llm.committed() - bound - b2) < 1e-12   # the killed request's hold survived
    llm.spend_lock()
    assert abs(llm.Client.spent() - bound - b2) < 1e-12 and not llm._spend()["inflight"]


def test_g2br6_01_a_repeated_request_after_an_interrupt_keeps_both_holds(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    tb, llm = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    cl = llm.Client("qwen/qwen3.7-flash")
    bound = round(cl.bound("S", "U", 10), 8)
    llm.add_spend(cl.cfg["budget_usd_total"] - 2.5 * bound)   # room for two holds, not three
    sent = []
    def accepted_then_interrupted(**k):
        sent.append(1)
        raise KeyboardInterrupt
    cl._client = NS(chat=NS(completions=NS(create=accepted_then_interrupted)))
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            cl.call("u", "S", "U", 10)   # the same request, caught and repeated in one process
    with pytest.raises(llm.BudgetError):
        cl.call("u", "S", "U", 10)
    assert len(sent) == 2 and abs(llm.committed() - (llm.Client("qwen/qwen3.7-flash").cfg["budget_usd_total"] - 0.5 * bound)) < 1e-9   # both held


def test_g2br6_02_a_recovered_hold_reaches_the_production_allocation_once(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    meta, _ = production.run("src", types=["course"], dry_run=True)
    first = meta["first_call_bound_usd"]
    killed = tmp_path / "p" / "20261203T000000_production_src"   # a production run killed after the provider accepted a request
    killed.mkdir(parents=True)
    llm.write_atomic(llm.SPEND, js.dumps({"usd": 0.0, "inflight": {"h1": {"usd": first, "run": str(killed), "unit": "A", "model": "m"}}}))
    with pytest.raises(llm.PauseError):
        production.run("src", allocation=1.5 * first, types=["course"], out_root=tmp_path / "p")
    rows = [js.loads(x) for x in (killed / "usage.jsonl").read_text().splitlines()]
    assert sent == [] and [r["hold"] for r in rows] == ["h1"] and abs(llm.Client.spent() - first) < 1e-12   # restored before any request
    llm._SPENDER.close()
    monkeypatch.setattr(llm, "_SPENDER", None)
    with pytest.raises(llm.PauseError):
        production.run("src", allocation=1.5 * first, types=["course"], out_root=tmp_path / "p")   # a second resume counts it once
    assert len((killed / "usage.jsonl").read_text().splitlines()) == 1 and abs(llm.Client.spent() - first) < 1e-12
    llm._SPENDER.close()
    monkeypatch.setattr(llm, "_SPENDER", None)
    logged = tmp_path / "p" / "20261203T000001_production_src"   # killed after its usage row was written, before settling
    logged.mkdir()
    (logged / "usage.jsonl").write_text(js.dumps({"unit": "B", "usd": 1e-7, "hold": "h2"}) + "\n")
    llm.write_atomic(llm.SPEND, js.dumps({**llm._spend(), "inflight": {"h2": {"usd": first, "run": str(logged)}}}))
    llm.spend_lock()
    assert abs(llm.Client.spent() - first - 1e-7) < 1e-12 and len((logged / "usage.jsonl").read_text().splitlines()) == 1   # the row's cost, once


def test_g2br7_01_same_process_resume_counts_a_caught_interrupt(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    meta, _ = production.run("src", types=["course"], dry_run=True)
    first = meta["first_call_bound_usd"]
    real = llm.Client.client
    def interrupted(self):
        return NS(chat=NS(completions=NS(create=lambda **k: (_ for _ in ()).throw(KeyboardInterrupt))))
    monkeypatch.setattr(llm.Client, "client", interrupted)
    with pytest.raises(KeyboardInterrupt):
        production.run("src", allocation=10 * first, types=["course"], out_root=tmp_path / "p")   # caught; the process lives on
    held = llm.committed()
    assert held > 0 and llm._SPENDER is not None
    monkeypatch.setattr(llm.Client, "client", real)
    with pytest.raises(llm.PauseError):   # the held charge is restored into the allocation, so the resume pauses at once
        production.run("src", allocation=held + first / 2, types=["course"], out_root=tmp_path / "p")
    assert sent == [] and abs(llm.Client.spent() - held) < 1e-12 and not llm._spend()["inflight"]


def test_g2br7_cr_legacy_holds_and_cut_rows_are_recovered(tmp_path, monkeypatch):
    import json as js
    tb, llm = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    run = tmp_path / "r"
    run.mkdir()
    (run / "usage.jsonl").write_text(js.dumps({"unit": "A", "usd": 0.002, "hold": "x"}) + '\n{"unit": "B", "usd": 0.0')   # last write cut short
    llm.write_atomic(llm.SPEND, js.dumps({"usd": 0.1, "inflight": {"old": 0.01, "h": {"usd": 0.004, "run": str(run)}}}))
    assert abs(llm.committed() - 0.114) < 1e-12
    llm.spend_lock()
    rows = llm.usage_rows(run / "usage.jsonl")
    assert abs(llm.Client.spent() - 0.114) < 1e-12 and [r.get("hold") for r in rows] == ["x", "h"] and rows[1]["usd"] == 0.004


def test_g2br8_01_cut_cache_files_never_block_a_resume(tmp_path, monkeypatch):
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    production.run("src", allocation=1.0, types=["course"], out_root=tmp_path / "p")
    n, files = len(sent), sorted((tmp_path / "cache").glob("*.json"))
    assert n and files
    for f in files:   # a kill while each cache file was being written
        t = f.read_text()
        f.write_text(t[: len(t) // 2])
        f.with_name(f.stem + ".failed.json").write_text('{"usd": 0.0')
    meta, _ = production.run("src", allocation=1.0, types=["course"], out_root=tmp_path / "p")
    assert len(sent) == 2 * n and all(llm._read_json(f) for f in files)   # sent again and cached whole; no crash


def test_g2br8_cr_an_unaccounted_cut_row_stops_production_restore(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    old = tmp_path / "p" / "20261203T000000_production_src"   # an earlier revision logged after settling: a cut row may be a settled charge
    old.mkdir(parents=True)
    (old / "usage.jsonl").write_text('{"unit": "A", "usd": 0.02, "ho\n' + js.dumps({"unit": "B", "usd": 0.01}) + "\n")
    with pytest.raises(llm.BudgetError, match="reconcile"):
        production.run("src", allocation=1.0, types=["course"], out_root=tmp_path / "p")
    assert sent == []


def test_g2br9_01_a_cut_replay_row_never_blocks_a_resume(tmp_path, monkeypatch):
    import json as js
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    old = tmp_path / "p" / "20261203T000000_production_src"
    old.mkdir(parents=True)
    paid = js.dumps({"hold": "h1", "unit": "A", "usd": 0.001})
    (old / "usage.jsonl").write_text(paid + "\n" + '{"hold": null, "unit": "A", "usd": 0.0, "cac')   # a replay row cut by a kill
    meta, _ = production.run("src", allocation=1.0, types=["course"], out_root=tmp_path / "p")
    assert meta["restored_usd"] == 0.001 and sent                                     # resumed; the paid row counted, the replay row skipped
    llm.append_row(old / "usage.jsonl", {"hold": "h2", "unit": "B", "usd": 0.002})   # a later append never joins the cut row
    rows = llm.usage_rows(old / "usage.jsonl")
    assert [r["hold"] for r in rows] == ["h1", "h2"] and (old / "usage.jsonl").read_text().startswith('{"hold": "h1"')


def test_g2br9_cache_file_is_never_left_partial(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace as NS
    from catalog_extractor import llm
    tb, _ = _batch_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "_SPENDER", None)
    cl = llm.Client("qwen/qwen3.7-flash")
    ok = NS(usage=NS(prompt_tokens=1, completion_tokens=1, cost=1e-6, model_extra={}, completion_tokens_details=None), model="m",
            choices=[NS(finish_reason="stop", message=NS(content="{}"))])
    cl._client = NS(chat=NS(completions=NS(create=lambda **k: ok)))
    real = os.replace
    def killed(a, b):   # the kill lands while the cache file is being published (other atomic writes go through)
        if Path(b).parent == tmp_path / "cache":
            raise KeyboardInterrupt
        return real(a, b)
    monkeypatch.setattr(os, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        cl.call("u", "S", "U", 10)
    monkeypatch.setattr(os, "replace", real)
    assert not [f for f in (tmp_path / "cache").glob("*.json")] and list((tmp_path / "cache").glob("*.tmp"))   # final file whole or absent


def test_g2br10_01_a_real_replay_row_cut_by_a_kill_never_blocks_resumes(tmp_path, monkeypatch):
    from catalog_extractor import llm, production
    sent = []
    _production_stub(tmp_path, monkeypatch, sent)
    monkeypatch.setattr(llm, "RESERVE", tmp_path / "reservations.json")
    monkeypatch.setattr(llm, "_SPENDER", None)
    out = tmp_path / "p"
    m1, _ = production.run("src", allocation=1.0, types=["course"], out_root=out)   # paid
    paid, n = m1["spent_usd"], len(sent)
    before = set(out.glob("*_production_src"))
    production.run("src", allocation=1.0, types=["course"], out_root=out)            # every request replays (written by Client._log)
    (replay_dir,) = set(out.glob("*_production_src")) - before
    use = replay_dir / "usage.jsonl"
    rows = use.read_text().splitlines()
    assert len(sent) == n and rows and all(r.startswith('{"hold": null') for r in rows)
    use.write_text("\n".join(rows[:-1] + [rows[-1][: len(rows[-1]) // 2]]))   # a kill cut the last replay row
    for _ in range(2):   # repeated resumes complete; the charge counts once
        m, _ = production.run("src", allocation=1.0, types=["course"], out_root=out)
        assert abs(m["restored_usd"] - paid) < 1e-12 and len(sent) == n



def test_fresh_dev_sample_sends_again_and_bills_replay_default_unchanged(tmp_path, monkeypatch):   # owner 12-04
    from catalog_extractor import l4, llm
    sent = []
    units = _production_stub(tmp_path, monkeypatch, sent)
    l4.run(units[:1], "course", run_dir=tmp_path / "r1")
    paid = llm.Client.spent()
    l4.run(units[:1], "course", run_dir=tmp_path / "r2")                 # default: replayed from the cache at $0
    assert len(sent) == 1 and llm.Client.spent() == paid
    r = l4.run(units[:1], "course", run_dir=tmp_path / "r3", replay=False)
    assert len(sent) == 2 and llm.Client.spent() > paid and not r["A"].get("cached")   # sent and billed again
    assert not llm._spend().get("inflight")                             # its hold settled like any request
