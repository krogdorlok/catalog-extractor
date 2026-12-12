import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
from parity_c3 import group_maps, translate   # noqa: E402


def test_assembled_score_normalizes_layout_in_verbatim_text():
    from score_assembled import check_fields

    field = "program_requirements_raw"
    expected = {"program": {field: "Complete the program.\nSubmit the final portfolio."}}
    actual = {"program": {field: "Complete the program. Submit the final portfolio."}}
    tally, complete = check_fields(expected, actual, {field: "verbatim text; proposed"})
    assert tally[field]["exact"] == tally[field]["supported"] == 1
    assert complete == {"program"}

    actual["program"][field] = "Complete the program."
    tally, complete = check_fields(expected, actual, {field: "verbatim text; proposed"})
    assert tally[field]["supported"] == 1 and tally[field]["exact"] == 0
    assert complete == set()


def test_assembled_score_requires_exact_numeric_and_flag_values():
    from score_assembled import check_fields

    expected = {"program": {"credits": 1, "flag": "1"}}
    actual = {"program": {"credits": "1.004", "flag": "1.004"}}
    types = {"credits": "number; proposed", "flag": "flag 0/1"}
    tally, complete = check_fields(expected, actual, types)
    assert all(stats["exact"] == stats["supported"] == 0 for stats in tally.values())
    assert complete == set()
    actual["program"] = {"credits": "1.0", "flag": "1"}
    tally, complete = check_fields(expected, actual, types)
    assert all(stats["exact"] == stats["supported"] == 1 for stats in tally.values())
    assert complete == {"program"}


def test_review_redactions_match_only_literal_whole_terms(tmp_path):
    from parity_c3 import review_redactions

    terms = tmp_path / "terms.txt"
    terms.write_text("# ignored\nExample Ltd.\n")
    pattern = review_redactions(terms)
    assert pattern.subn("[redacted]", "example ltd. and Example Ltd.X and # ignored") == (
        "[redacted] and Example Ltd.X and # ignored", 1)
    terms.write_text("# only a comment\n")
    assert review_redactions(terms) is None


def test_group_maps_and_translation_review_of_594c167():   # Codex review of 594c167 (4 P2)
    t = lambda c, g, b: {"degree_id": "d", "course_id": c, "requirement_group_id": g,
                         "requirement_source_block_ids": json.dumps([b]), "group_course_credits_counted": ""}
    o = lambda c, g, b: {"link_row_type": "course_membership", "degree_id": "d", "course_id": c, "requirement_group_id": g,
                         "requirement_source_block_ids": json.dumps([b])}
    # one template group whose two courses land in two of our groups: uncertain on both rows, never two unique maps
    t04 = [t("MATH2630", "tg", "b1"), t("MATH2650", "tg", "b2"), t("STAT3010", "tg2", "b3")]
    maps = group_maps(t04, [o("MATH2630", "g1", "b1"), o("MATH2650", "g2", "b2"), o("STAT3010", "g3", "b3")])
    assert [m[0] for m in (maps[0], maps[1])] == ["uncertain", "uncertain"] and maps[2][:2] == ("unique", "g3")
    # group-id arrays compare in our ids, sorted; an id without a unique map never agrees by accident
    alloc = json.dumps([{"requirement_group_id": "tg2", "credits": 3.0}, {"requirement_group_id": "tx", "credits": 1.0}])
    got = json.loads(translate(alloc, {"tg2": "g3"}))
    assert got == [{"credits": 3.0, "requirement_group_id": "g3"}, {"credits": 1.0, "requirement_group_id": "unmapped:tx"}]
    assert translate(json.dumps(["tg2", "tx"]), {"tg2": "g3"}) == json.dumps(["g3", "unmapped:tx"])
    assert translate(json.dumps(["b", "a"]), None) == json.dumps(["a", "b"]) and translate("", None) == ""


def test_group_split_seen_through_an_ambiguous_member():   # Codex review of 901f6b1 (P2 in parity)
    t = lambda c, g, b: {"degree_id": "d", "course_id": c, "requirement_group_id": g,
                         "requirement_source_block_ids": json.dumps(b), "group_course_credits_counted": ""}
    o = lambda c, g, b: {"link_row_type": "course_membership", "degree_id": "d", "course_id": c, "requirement_group_id": g,
                         "requirement_source_block_ids": json.dumps([b])}
    # AGEC 6010 maps uniquely to g1; AGEC 5010 of the same template group is ambiguous between g2 and g3, never g1
    t04 = [t("AGEC6010", "tg", ["b1"]), t("AGEC5010", "tg", ["b2", "b3"])]
    maps = group_maps(t04, [o("AGEC6010", "g1", "b1"), o("AGEC5010", "g2", "b2"), o("AGEC5010", "g3", "b3")])
    assert maps[0][0] == "uncertain" and maps[1][0] == "uncertain"


def test_assembled_gold_membership_uses_printed_items_instead_of_core_menu_choices():
    from score_assembled import assembled_groups

    common = {"degree_year_id": "u:program:2023", "requirement_rule_raw": "", "requirement_group_name": "",
              "requirement_footnote_raw": "", "eligible_course_codes": "", "requirement_item_id": "item"}
    derived = dict(common, course_year_id="u:menu:2023", group_link_basis='["rule_derived_core_menu"]',
                   requirement_group_year_id="menu", requirement_item_raw="Core Science")
    direct = dict(common, course_year_id="u:course:2023", group_link_basis='["directly_listed"]',
                  requirement_group_year_id="printed", requirement_item_raw="BIOL 1000 General Biology")
    result = assembled_groups([derived, direct], {"Program": {"degree_year_id": "u:program:2023"}},
                              {"u:menu:2023": "BIOL 2000", "u:course:2023": "BIOL 1000"})
    assert result["Program"]["codes"] == {"BIOL 1000"}
    assert result["Program"]["groups"][0]["items"] == []


def test_assembled_gold_keeps_number_only_alternatives_with_a_marked_note():
    from score_assembled import assembled_groups

    common = {"degree_year_id": "u:p:y", "requirement_group_year_id": "g", "requirement_group_name": "",
              "requirement_rule_raw": "", "requirement_operator": "one_of", "requirement_item_id": "i",
              "requirement_item_raw": "HIST 1210 History or 1010 World History",
              "requirement_footnote_raw": "Students must choose the required sequence.",
              "eligible_course_codes": '["HIST 1210","HIST 1010"]', "group_link_basis": '["directly_listed"]'}
    rows = [dict(common, course_year_id=f"course:{n}") for n in ("1210", "1010")]
    result = assembled_groups(rows, {"History": {"degree_year_id": "u:p:y"}},
                              {"course:1210": "HIST 1210", "course:1010": "HIST 1010"})
    assert result["History"]["groups"][0]["items"] == [(common["requirement_item_raw"], {"HIST 1210", "HIST 1010"})]
