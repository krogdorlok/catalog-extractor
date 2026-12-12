"""--fields-mode blocks (owner 12-11): label validation, packing, and per-program fields with the model stubbed."""
import json

from catalog_extractor import l4


def test_validate_labels_skeleton_and_retry():
    f = {"degree_description_raw": {}, "thesis_requirement_raw": {}}
    segs = [(0, 1), (1, 2)]
    assert l4.validate_labels({"1": ["degree_description_raw"], "2": ["none"]}, f, "", segs) == ({1: ["degree_description_raw"]}, None)
    assert l4.validate_labels({"3": ["none"]}, f, "", segs)[1]                      # no passage 3
    assert l4.validate_labels({"1": ["made_up"]}, f, "", segs)[1]                   # unknown label fails first time
    dropped = {}
    assert l4.validate_labels({"1": ["made_up", "thesis_requirement_raw"]}, f, "", segs, dropped) == ({1: ["thesis_requirement_raw"]}, None)
    assert dropped == {"1": ["made_up"]}
    for bad in ({"1": [["degree_description_raw"]]}, {"1": [{"a": 1}]}, {"²": ["none"]}):   # malformed answers fail, never raise
        assert l4.validate_labels(bad, set(f), "", segs)[1]


def test_failed_unit_keeps_the_base_record(tmp_path, monkeypatch):
    """A unit that fails after its retries leaves its programs as they were, not blank."""
    blocks = [{"id": "p1:b0", "kind": "text", "text": "History — PhD"},
              {"id": "p1:b1", "kind": "text", "text": "The PhD trains historians."}]
    progs = [{"title": "History — PhD", "section_id": 1, "path": [], "blocks": ["p1:b0", "p1:b1"]}]
    for name, rows in (("blocks", blocks), ("programs", progs), ("req_items", [])):
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    (tmp_path / "run.json").write_text('{"profile": "default"}')
    monkeypatch.setattr(l4, "run", lambda units, *a, **k: {u[0]: {"blocks": {}, "usd": 0.0, "error": "length"} for u in units})
    base = {"History — PhD": {"fields": {"degree_description_raw": "old", "description_scope": "program"}, "blocks": {}, "segments": {}}}
    out, meta = l4.run_blocks(tmp_path, base=base)
    assert out["History — PhD"] == base["History — PhD"] and meta["programs_kept_from_base"] == ["History — PhD"]
    out, _ = l4.run_blocks(tmp_path)
    assert out["History — PhD"]["error"]                                            # no base: the record says it failed


def test_pack_headings_and_limits():
    ps = [(f"b{i}", "Rec A" if i < 3 else "Rec B", "Some words here.") for i in range(5)]
    (u,) = l4.pack(ps, "p:")
    uid, head, text, segs, owner, labels = u
    assert owner == [p[0] for p in ps] and [text[a:z] for a, z in segs] == ["Some words here."] * 5
    assert labels == {0: "Record: Rec A", 3: "Record: Rec B"}
    assert len(l4.pack(ps * 20, "p:")) == 2                                        # 100 passages, 60 per pack


def test_run_blocks_fields_and_sentence_split(tmp_path, monkeypatch):
    blocks = [{"id": "p1:b0", "kind": "text", "text": "History — PhD"},
              {"id": "p1:b1", "kind": "text", "text": "The PhD trains historians. Admission needs a master's degree."},
              {"id": "p1:b2", "kind": "text", "text": "HIST 8990 Research 10"}]
    progs = [{"title": "History — PhD", "section_id": 1, "path": [], "blocks": ["p1:b0", "p1:b1", "p1:b2"]}]
    items = [{"program": "History — PhD", "program_id": 1, "kind": "table_item", "text": "HIST 8990 Research", "code": "HIST 8990", "codes": ["HIST 8990"], "blocks": ["p1:b2"]},
             {"program": "History — PhD", "program_id": 1, "kind": "footnote", "text": "A comprehensive exam is required.", "code": "", "codes": [], "blocks": ["p1:b2"]}]
    for name, rows in (("blocks", blocks), ("programs", progs), ("req_items", items)):
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    (tmp_path / "run.json").write_text('{"profile": "default"}')
    scope = l4.label_scope(tmp_path)
    assert [p[0] for p in scope["History — PhD"]] == ["p1:b1", "p1:b2|1"]          # heading and coded row left out; covered block via its cell
    answers = {"p1:b1": ["degree_description_raw", "program_admission_requirements_raw"], "p1:b2|1": ["noncredit_requirements_raw"],
               "p1:b1~0": ["degree_description_raw"], "p1:b1~1": ["program_admission_requirements_raw"]}
    def fake(units, rtype, *a, **k):
        return {u[0]: {"blocks": {o: answers[o] for o in u[4] if o in answers}, "usd": 0.0, "error": None} for u in units}
    monkeypatch.setattr(l4, "run", fake)
    base = {"History — PhD": {"fields": {"degree_description_raw": "old", "description_scope": "program"},
                              "blocks": {"description_scope": ["p1:b1"]}, "segments": {"description_scope": {"value": "program", "segment": 1}}}}
    out, meta = l4.run_blocks(tmp_path, base=base)
    r = out["History — PhD"]
    assert r["fields"] == {"degree_description_raw": "The PhD trains historians.",   # base scope judged the old text: dropped
                           "program_admission_requirements_raw": "Admission needs a master's degree.",
                           "noncredit_requirements_raw": "A comprehensive exam is required."}
    assert r["blocks"]["noncredit_requirements_raw"] == ["p1:b2"] and meta["sentence_split"] == 1


def test_overview_sentences_about_a_sibling_award_left_out(tmp_path):   # 'The MA requires 31 hours' is not the PhD's
    blocks = [{"id": "p1:b0", "kind": "text", "text": "History — MA, PhD"},
              {"id": "p1:b1", "kind": "text", "text": "The MA requires 31 hours and a thesis. The PhD requires 65 hours. All students take HIST 7700."},
              {"id": "p2:b0", "kind": "text", "text": "History — PhD"}]
    progs = [{"title": "History — MA, PhD", "section_id": 1, "path": [], "blocks": ["p1:b0", "p1:b1"]},
             {"title": "History — PhD", "section_id": 2, "path": ["History — MA, PhD"], "blocks": ["p2:b0"]}]
    for name, rows in (("blocks", blocks), ("programs", progs), ("req_items", [])):
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    (tmp_path / "run.json").write_text('{"profile": "default"}')
    scope = l4.label_scope(tmp_path)
    assert [x[2] for x in scope["History — PhD"]] == ["The PhD requires 65 hours.", "All students take HIST 7700."]
    assert [x[0] for x in scope["History — MA, PhD"]] == ["p1:b1"]   # the overview's own unit keeps the whole block


def test_columns_come_from_config_and_match_templates():   # a fresh clone has no data/raw (regression, 12-11)
    import csv
    from catalog_extractor.assemble import ROOT, TABLES, columns
    for t, name in TABLES.items():
        template = ROOT / "data" / "raw" / name
        if template.exists():
            assert columns(t) == csv.DictReader(open(template, encoding="utf-8-sig", newline="")).fieldnames
        assert columns(t)
