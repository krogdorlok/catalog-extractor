"""L5: write the four template tables and evidence.csv from a deterministic run plus whatever L4 results exist.

Column names and order are the template headers (D6). A cell is filled only from a value the parsers or an L4
result already hold. An empty cell stays blank, never zero (D13). Requirement group ids are a hash of the source
occurrence (document, page, block, structural position, parent id), not of the heading (D6).
"""
import csv
import hashlib
import json
import re
from bisect import bisect_right
from collections import Counter
from os import PathLike
from pathlib import Path

import pymupdf

from . import catalog_facts, pipeline
from .llm import segments
from .parsers.groups import GroupBuilder
from .parsers.requirements import RequirementParser

ROOT = Path(__file__).resolve().parents[1]
TABLES = {
    "01": "01_university_year.csv",
    "02": "02_program_year.csv",
    "03": "03_course_year.csv",
    "04": "04_program_course_requirement_year.csv",
}
EVIDENCE_COLUMNS = ["table", "row_key", "column", "source_document_id", "pdf_page", "source_block_id",
                    "char_start", "char_end", "occurrence", "selected", "note"]   # note: what a selected=0 occurrence is (D14)


def _award_id(text):
    return re.sub(r"\W", "", text).lower()


class _Words:
    """Catalog words from the profile (rule 10: nothing catalog-specific in code): award -> level detail,
    professional awards, the title prefix and the family separator."""
    def __init__(self, profile):
        pr = profile["programs"]
        self.detail = {_award_id(a): d for d, awards in (pr.get("award_detail") or {}).items() for a in awards}
        credit_unit = pr.get("stated_program_credit_unit")
        self.stated_program_credit_unit = re.compile(credit_unit) if credit_unit else None
        exact_total = pr.get("stated_exact_program_total")
        self.stated_exact_program_total = re.compile(exact_total) if exact_total else None
        shared_overview = pr.get("shared_award_overview")
        self.shared_award_overview = re.compile(shared_overview) if shared_overview else None
        self.professional = set(pr.get("professional_awards") or [])
        self.award_names = {_award_id(a): names for a, names in (pr.get("award_names") or {}).items()}
        self.award_aliases = {_award_id(name): award for award, names in self.award_names.items() for name in names}
        self.award_labels = {_award_id(a): a for a in pr.get("degree_abbreviations") or []}
        self.award_heads = pr.get("award_name_heads") or {}
        self.award_restriction = re.compile(pr["award_restriction"]) if pr.get("award_restriction") else None
        self.certificate_awards = {_award_id(x): x for x in pr.get("certificate_awards", [])}
        self.certificate_title_aliases = [(re.compile(rx), replacement) for rx, replacement in (pr.get("certificate_title_aliases") or [])]
        self.certificate_coursework_heading = re.compile(pr["certificate_coursework_heading"]) if pr.get("certificate_coursework_heading") else None
        self.award_overview_opening = re.compile(pr["award_overview_opening"]) if pr.get("award_overview_opening") else None
        seg = (profile.get("requirements") or {}).get("footnote_segment")
        self.footnote_segment = re.compile(seg) if seg else None
        cue = (profile.get("requirements") or {}).get("footnote_option_cue")
        self.footnote_cue = re.compile(cue) if cue else None
        req = profile.get("requirements") or {}
        self.paired_elective_intro = re.compile(req["paired_elective_intro"]) if req.get("paired_elective_intro") else None
        self.paired_elective_heading = re.compile(req["paired_elective_heading"]) if req.get("paired_elective_heading") else None
        self.named_footnote_options = re.compile(req["named_footnote_options"]) if req.get("named_footnote_options") else None
        self.bullet_group = re.compile(req["bullet_group"]) if req.get("bullet_group") else None
        self.bullet_item = re.compile(req["bullet_item"]) if self.bullet_group else None
        self.bullet_hours = re.compile(req["bullet_hours_each"]) if self.bullet_group else None
        self.bullet_choice = re.compile(req["bullet_choice"]) if self.bullet_group else None
        self.credit_list_group = re.compile(req["credit_list_group"]) if req.get("credit_list_group") else None
        self.credit_list_item = re.compile(pipeline.code_template(req["credit_list_item"], profile)) if self.credit_list_group else None
        has_list_rules = self.bullet_group or self.credit_list_group or req.get("scoped_thesis_choice") or self.paired_elective_intro
        self.list_codes = RequirementParser(profile) if has_list_rules else None
        self.list_quantity = GroupBuilder(profile) if has_list_rules else None
        ex = req.get("example_clause")
        self.example_clause = re.compile(ex) if ex else None
        self.example_plan = re.compile(req["example_curriculum"]) if req.get("example_curriculum") else None
        self.item_recommendation = re.compile(req["item_recommendation"]) if req.get("item_recommendation") else None
        self.item_or = re.compile(pipeline.code_template(req["item_alternative"], profile)) if req.get("item_alternative") else None
        self.inline_bundle = re.compile(pipeline.code_template(req["inline_choice_bundle"], profile)) if req.get("inline_choice_bundle") else None
        self.track_word = re.compile(pr["record_types"]["option"][0], re.I) if (pr.get("record_types") or {}).get("option") else None
        self.track_variant = re.compile(pr["track_variant"], re.I) if pr.get("track_variant") else None
        self.family_variant = re.compile(pr["family_variant"], re.I) if pr.get("family_variant") else None
        self.combined_total = re.compile(pr["combined_total"], re.I) if pr.get("combined_total") else None
        counts = (profile.get("requirements") or {}).get("footnote_counts_as")
        self.footnote_counts = re.compile(counts) if counts else None
        self.prefix = re.compile(pr["family_prefix"])
        self.dash = re.compile(pr["family_separator"])
        rq = profile.get("requirements") or {}
        self.bundle = re.compile(rq["bundle_split"]) if rq.get("bundle_split") else None
        self.page_ref = re.compile(pr["page_reference"]) if pr.get("page_reference") else None
        self.numbered_term_word = rq.get("term_column_word") or ""
        self.grid_choice_list = re.compile(rq["grid_choice_list"]) if rq.get("grid_choice_list") else None
        self.shorthand_credit_list = re.compile(pipeline.code_template(rq["shorthand_credit_list"], profile)) if rq.get("shorthand_credit_list") else None
        self.fixed_course_credit_slot = re.compile(pipeline.code_template(rq["fixed_course_credit_slot"], profile)) if rq.get("fixed_course_credit_slot") else None
        self.approved_credit_range = re.compile(rq["approved_credit_range"]) if rq.get("approved_credit_range") else None
        self.conditional_plan_year = re.compile(rq["conditional_plan_year"]) if rq.get("conditional_plan_year") else None
        self.marked_support_slot = re.compile(rq["marked_support_slot"]) if rq.get("marked_support_slot") else None
        cap = rq.get("wrapped_course_cap")
        self.wrapped_course_cap = re.compile(pipeline.code_template(cap, profile)) if cap else None
        scope = rq.get("wrapped_course_cap_scope")
        self.wrapped_course_cap_scope = re.compile(scope) if scope else None
        waiver = rq.get("marked_credit_waiver")
        self.marked_credit_waiver = re.compile(pipeline.code_template(waiver, profile)) if waiver else None
        self.marked_residency_clearance = re.compile(rq["marked_residency_clearance"]) if rq.get("marked_residency_clearance") else None
        self.marked_experience_applicability = re.compile(rq["marked_experience_applicability"]) if rq.get("marked_experience_applicability") else None
        self.marked_outside_elective = re.compile(rq["marked_outside_elective"]) if rq.get("marked_outside_elective") else None
        conditional_pool = rq.get("marked_conditional_pool_course")
        self.marked_conditional_pool_course = re.compile(pipeline.code_template(conditional_pool, profile)) if conditional_pool else None
        self.marked_pool_slot = re.compile(rq["marked_pool_slot"]) if rq.get("marked_pool_slot") else None
        self.marked_core_sequence = re.compile(rq["marked_core_sequence"]) if rq.get("marked_core_sequence") else None
        self.replacement_clause = re.compile(rq["replacement_clause"]) if rq.get("replacement_clause") else None
        self.abm_marked_substitution = re.compile(rq["abm_marked_substitution"]) if rq.get("abm_marked_substitution") else None
        self.sequence_substitution = re.compile(rq["sequence_substitution"]) if rq.get("sequence_substitution") else None
        self.sequence_course_numbers = re.compile(rq["sequence_course_numbers"]) if rq.get("sequence_course_numbers") else None
        self.marked_award_required = re.compile(pipeline.code_template(rq["marked_award_required"], profile)) if rq.get("marked_award_required") else None
        self.required_course_prose = [re.compile(pipeline.code_template(expr, profile)) for expr in rq.get("required_course_prose", ())]
        self.credit_level_quota = re.compile(rq["credit_level_quota"]) if rq.get("credit_level_quota") else None
        self.thesis_table_heading = re.compile(rq["thesis_table_heading"]) if rq.get("thesis_table_heading") else None
        self.scoped_thesis_choice = re.compile(pipeline.code_template(rq["scoped_thesis_choice"], profile)) if rq.get("scoped_thesis_choice") else None
        self.degree_credit_cap = re.compile(rq["degree_credit_cap"]) if rq.get("degree_credit_cap") else None
        self.both_option_credit_rule = re.compile(rq["both_option_credit_rule"]) if rq.get("both_option_credit_rule") else None
        self.course_if_missing = re.compile(rq["course_if_missing"]) if rq.get("course_if_missing") else None
        self.marked_course_condition = re.compile(rq["marked_course_condition"]) if rq.get("marked_course_condition") else None
        self.marked_condition_pronoun = re.compile(rq["marked_condition_pronoun"]) if rq.get("marked_condition_pronoun") else None
        self.unit_match_stopwords = set((profile.get("unit_words") or {}).get("program_match_stopwords") or [])
        self.core_slot = re.compile(rq["core_slot"]) if rq.get("core_slot") else None
        self.core_area = re.compile(rq["core_area"]) if rq.get("core_area") else None
        self.core_end = re.compile(rq["core_menu_end"]) if rq.get("core_menu_end") else None
        self.core_filler = {x.lower() for x in rq.get("core_filler") or []}
        self.core_exclusion = re.compile(rq["core_exclusion"]) if rq.get("core_exclusion") else None
        self.core_exclusion_after = re.compile(rq["core_exclusion_after"]) if rq.get("core_exclusion_after") else None
        self.core_outcome = re.compile(rq["core_outcome_code"]) if rq.get("core_outcome_code") else None
        self.levels = [(re.compile(a), b) for a, b in (profile.get("numbering_policy") or {}).get("level_standardized") or []]
        self.excluded = re.compile(rq["excluded_words"], re.I) if rq.get("excluded_words") else None
        self.alternative = re.compile(rq["alternative_split"]) if rq.get("alternative_split") else None


def _words(profile=None):
    return _Words(profile or pipeline.load_profile("default"))


def columns(table):
    """Template header, in order (config/columns.json, copied from the template headers so a fresh clone without
    data/ can write tables). The templates are a format contract, not a source of cell values."""
    return json.loads((ROOT / "config" / "columns.json").read_text(encoding="utf-8"))[table]


def cell(value):
    """One CSV cell. Blank stays blank. Lists and objects are compact JSON."""
    if value is None or value == "":
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else format(value, "g")
    return str(value)


def one_decimal(value):
    """Credits a group's own item lists, one decimal place. A range is not a single credit value: blank."""
    if value is None or value == "":
        return ""
    text = str(value).strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return ""
    return f"{float(text):.1f}"


def _hours(text):
    m = re.match(r"^\s*(\d+(?:\.\d+)?)(?:\s*(?:[-–]|to|or)\s*(\d+(?:\.\d+)?))?\s*$", text or "")
    if not m:
        return None, None
    num = lambda s: float(s) if "." in s else int(s)
    return num(m[1]), num(m[2] or m[1])


def group_id(degree_id, document_id, page, block, position, parent_id):
    """<degree_id>:rg:<16 hex> of the source occurrence. Position keeps two groups on one heading distinct."""
    raw = "\n".join([document_id, str(page), block or "", str(position), parent_id or ""])
    return f"{degree_id}:rg:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


def item_id(degree_id, page, block, line, path):
    raw = "\n".join([str(page), block or "", line or "", " / ".join(path or [])])
    return f"{degree_id}:ri:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


def _jsonl(path):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _result(path):
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _remap_course_fields(record, original, current):
    """Recover selected narrative fields only if their whole source segments survive the edit."""
    from .l4 import slice_fields

    if record.get("error") or not (original and current) or original[:2] != current[:2] or not current[2]:
        return None
    old_text, old_spans = original[2:4]
    text, spans = current[2:4]
    disjoint = text not in old_text
    if disjoint:
        old_segments = iter(old_text[a:z] for a, z in old_spans)
        if not all(any(previous == text[a:z] for previous in old_segments) for a, z in spans):
            return None
    exact = {}
    for i, (start, end) in enumerate(spans, 1):
        exact.setdefault(text[start:end], []).append(i)
    fields = ("course_topics_raw", "course_instructional_methods_raw", "course_student_activities_raw",
              "course_objectives_raw", "course_learning_outcomes_raw", "course_required_deliverables_raw", "course_workload_raw")
    if disjoint:
        fields += ("course_special_designations_raw",)
    recovered, segments_by_field = {}, {}
    for field in fields:
        ids = (record.get("segments") or {}).get(field)
        value = (record.get("fields") or {}).get(field)
        if not (value and isinstance(ids, list) and ids and all(type(i) is int and 1 <= i <= len(old_spans) for i in ids)):
            continue
        selected = [exact.get(old_text[slice(*old_spans[i - 1])], []) for i in ids]
        if any(len(matches) != 1 for matches in selected):
            continue
        mapped = [matches[0] for matches in selected]
        if mapped != sorted(set(mapped)) or slice_fields(text, spans, {field: mapped})[field] != value:
            continue
        recovered[field], segments_by_field[field] = value, mapped
    return {"fields": recovered, "segments": segments_by_field, "recovered_exact_spans": True} if recovered else None


def _assembly_results(det, run_dirs):
    """Load L4 results whose source units agree with the deterministic run being assembled."""
    from .l4 import PRODUCTION_TYPES, load_units

    results = {kind: {} for kind in PRODUCTION_TYPES}
    current_by_kind, incompatible, recovered = {}, {}, {}
    for directory in run_dirs:
        recorded = _result(directory / "run.json").get("source_run")
        source = None
        if recorded:
            path = Path(recorded)
            source = next((p for p in (path, ROOT / path, directory.parent / path.name)
                           if (p / "run.json").is_file()), None)
            if source is None:
                raise ValueError(f"cannot verify L4 source {recorded!r} for {directory}; restore its deterministic run")
        for kind, chosen in results.items():
            records = _result(directory / f"results_{kind}.json")
            if not records:
                continue
            if source is not None and source.resolve() != det.resolve():
                if kind not in current_by_kind:
                    current_by_kind[kind] = {u[0]: u for u in load_units(det, kind)}
                current = current_by_kind[kind]
                original = {u[0]: u for u in load_units(source, kind)}
                stale = {key for key in records if key not in current or original.get(key) != current[key]}
                if stale:
                    incompatible.setdefault(kind, set()).update(stale)
                    if kind == "course":
                        for key in stale:
                            candidate = _remap_course_fields(records[key], original.get(key), current.get(key))
                            if candidate:
                                recovered[key] = candidate
                    records = {key: value for key, value in records.items() if key not in stale}
            for key, value in records.items():
                if key not in chosen or not value.get("error"):
                    chosen[key] = value
    still_missing = {kind: unresolved for kind, keys in incompatible.items()
                     if (unresolved := sorted(keys - results[kind].keys()))}
    for key, fields in recovered.items():
        results["course"].setdefault(key, fields)
    return results, still_missing


def _page_of(block):
    m = re.match(r"p(\d+):", block or "")
    return int(m[1]) if m else ""


def _labels(pdf, pages):
    if not pdf or not Path(pdf).exists() or not pages:
        return {}
    doc = pymupdf.open(pdf)
    try:
        return {p: (doc[p - 1].get_label() or str(p)) for p in sorted(set(pages)) if 1 <= p <= doc.page_count}
    finally:
        doc.close()


def _award_slug(award, record_type, level):
    if level == "combined":
        return "award-unstated"
    if record_type == "minor" and award in ("", "Minor"):
        return "minor"
    if record_type == "certificate" and award in ("", "Certificate"):
        return "certificate"
    if not award:
        return "award-unstated"
    return pipeline.slug(award)


def _detail(level, award, record_type, w):
    """Section and a single printed award. A graduate record with several awards, or none, stays blank."""
    if level == "combined":
        return "bachelors_masters_pathway"
    if record_type == "minor":
        return "minor"
    if record_type == "certificate" and (not award or _award_id(award) in w.certificate_awards):
        return "certificate"
    one = [t.strip() for t in (award or "").split(",") if t.strip()]
    if len(one) == 1:
        key = _award_id(one[0])
        detail = w.detail.get(w.award_aliases.get(key, key))
        if detail:
            return detail
    if not award and level == "undergraduate":
        return "bachelors"
    return ""


def _degree_level(level, award, w):
    if level == "combined":
        return "combined"
    if award in w.professional:
        return "professional"
    return level or ""


def _title_award_parts(tail, w):
    """Known award abbreviations printed as a list, with parenthetical qualifiers removed."""
    qualifiers = re.findall(r"\(([^()]*)\)", tail)
    printed = re.sub(r"\([^()]*\)", "", tail)
    if w.dash.search(printed):
        return [], []
    ids = [_award_id(part) for part in re.split(r"[,/]", printed)]
    if ids and all(value in w.award_labels for value in ids):
        return [w.award_labels[value] for value in ids], qualifiers
    return [], []


def _printed_awards(program, w):
    """Fill an unparsed award from the program's own printed title."""
    if program["award"] or program["level"] == "combined" or program["record_type"] not in ("degree", "option"):
        return program
    parts = w.dash.split(program["title"])
    awards, _ = _title_award_parts(parts[-1], w) if len(parts) > 1 else ([], [])
    if awards:
        return {**program, "award": ", ".join(awards)}
    return program


def _name(title, record_type, award, w):
    """Name used in the id. An award after the dash is dropped; any other tail is kept so two
    concentrations of one program do not share an id."""
    text = w.prefix.sub("", title).strip()
    parts = w.dash.split(text, maxsplit=1)
    if len(parts) == 2 and award:
        if parts[1].strip().lower() == award.strip().lower():
            return parts[0].strip()
        printed, qualifiers = _title_award_parts(parts[1], w)
        if printed and ", ".join(printed) == award:
            return " ".join([parts[0].strip(), *(f"({q})" for q in qualifiers)])
    return text


def _record_type(program):
    if program["level"] == "combined":
        return "combined_pathway"
    return {"minor": "minor", "certificate": "certificate", "option": "option"}.get(program["record_type"], "degree")


class _Section:
    def __init__(self, path, title):
        self.path, self.title = path, title


def program_keys(programs, school_id, profile=None):
    """degree_id per section_id. A second record with the same key gains its section id so keys stay unique."""
    seen, out, w = {}, {}, _words(profile)
    for p in programs:
        level = _degree_level(p["level"], p["award"], w) or "unspecified"
        base = f"{school_id}:{level}:{pipeline.slug(_name(p['title'], p['record_type'], p['award'], w))}:{_award_slug(p['award'], p['record_type'], p['level'])}"
        key = base if base not in seen else f"{base}:s{p['section_id']}"
        seen[base] = seen.get(base, 0) + 1
        out[p["section_id"]] = key
    return out


def _unit_ids(programs):
    n = {}
    for p in programs:
        n[p["title"]] = n.get(p["title"], 0) + 1
    return {p["section_id"]: p["title"] + (f"#{p['section_id']}" if n[p["title"]] > 1 else "") for p in programs}


def _overlay(record):
    """L4 field values. A unit that failed validation contributes nothing (the error stays in the report)."""
    if not record or record.get("error"):
        return {}, record.get("blocks") if record else {}
    return record.get("fields") or {}, record.get("blocks") or {}


def _courses(courses, l4, cols, doc_id, block_text=None, core=None, w=None, policies=None, policy_cfg=None):
    """03 rows. Evidence: description spans (source-block offsets), each L4 text field's segments mapped through those
    spans to block offsets (a course unit is the description, so its segments index it), and for course_level_raw the
    numbering-policy block on the cited page that prints the level text (the record keeps only the page)."""
    rows, evidence, level_block = [], [], {}
    by_page = {}
    for b, t in (block_text or {}).items():
        by_page.setdefault(_page_of(b), []).append((b, " ".join(t.split())))
    for c in courses:
        fields = dict(c["fields"])
        fields.setdefault("source_document_id", doc_id)
        got, blocks = _overlay(l4.get(fields.get("course_code_raw")))
        for k, v in got.items():
            if v not in (None, "", [], {}):
                fields[k] = v
        for field, (value, bids) in catalog_facts.course_values(fields, policies or {}, policy_cfg or {}).items():
            fields[field] = value
            blocks = {**(blocks or {}), field: bids}
        listed, outs = (core or ({}, {}))[0].get(fields.get("course_code_raw")), (core or ({}, {}))[1].get(fields.get("course_code_raw"))
        if listed:
            fields["core_curriculum_listed"], fields["core_curriculum_source"] = "1", listed
        fields.setdefault("general_education_outcome_codes", [])   # always filled (dictionary): [] when the course is in no outcome table
        if outs:
            fields["general_education_outcome_codes"] = list(dict.fromkeys(o["code"] for o in outs))
            fields["general_education_outcomes_raw"] = "\n".join(dict.fromkeys(o["label_raw"] for o in outs))
            fields["general_education_outcome_source"] = outs
        if w and fields.get("course_level_raw") and not fields.get("course_level_standardized"):
            fields["course_level_standardized"] = next((v for rx, v in w.levels if rx.search(fields["course_level_raw"])), "")
        if not fields.get("course_offering_unit_source") and fields.get("course_offering_unit_source_block_ids"):
            col, dep = fields.get("course_offering_college_names") or [None], fields.get("course_offering_department_names") or [None]
            fields["course_offering_unit_source"] = [{"college": col[0], "department": dep[0], "pdf_page": _page_of(b), "source_block_id": b,
                                                      "section_bookmark_pdf_page": None, "section_bookmark_top": None}
                                                     for b in fields["course_offering_unit_source_block_ids"]]
        raw = fields.get("course_learning_outcomes_raw") or ""
        fields["learning_outcomes_available"] = "1" if str(raw).strip() else "0"
        rows.append({k: cell(fields.get(k, "")) for k in cols})
        spans = c["fields"].get("course_description_spans") or []
        for i, s in enumerate(spans):
            evidence.append({"table": "03", "row_key": fields.get("course_year_id", ""), "column": "course_description_raw",
                             "source_document_id": fields.get("source_document_id", ""), "pdf_page": s.get("pdf_page", ""),
                             "source_block_id": s.get("source_block_id", ""), "char_start": s.get("source_start", s.get("start", "")),
                             "char_end": s.get("source_end", s.get("end", "")), "occurrence": i + 1, "selected": 1})
        for i, o in enumerate(outs or []):
            evidence.append({"table": "03", "row_key": fields.get("course_year_id", ""), "column": "general_education_outcomes_raw",
                             "source_document_id": doc_id, "pdf_page": o["label_pdf_page"], "source_block_id": o["label_source_block_id"],
                             "char_start": "", "char_end": "", "occurrence": i + 1, "selected": 1})
        evidence += [{**e, "note": f"other occurrence: printed {e.get('printed_code', '')}, published id {e.get('published_id', '')}"
                      if str(e.get("selected")) == "0" else ""}
                     for e in c.get("evidence_extra") or []]   # offerings bundles: merged-field lines (selected) and other occurrences
        evidence += _segment_evidence(fields.get("course_year_id", ""), l4.get(fields.get("course_code_raw")),
                                      c["fields"].get("course_description_raw") or "", spans, fields["source_document_id"])
        level = " ".join(str(fields.get("course_level_raw") or "").split())
        if level:
            pages = tuple(fields.get("course_numbering_source_pages") or [])
            if (level, pages) not in level_block:
                level_block[(level, pages)] = next((b for pg in pages for b, t in sorted(by_page.get(pg, [])) if level in t), "")
            if level_block[(level, pages)]:
                blocks = {**(blocks or {}), "course_level_raw": [level_block[(level, pages)]]}
        for col, bids in (blocks or {}).items():
            for i, b in enumerate(bids or []):
                evidence.append({"table": "03", "row_key": fields.get("course_year_id", ""), "column": col,
                                 "source_document_id": fields["source_document_id"], "pdf_page": _page_of(b), "source_block_id": b,
                                 "char_start": "", "char_end": "", "occurrence": i + 1, "selected": 1})
    return rows, evidence


def _parents(programs, keys):
    by_title = {}
    for p in programs:
        by_title.setdefault(p["title"], p["section_id"])
    out = {}
    for p in programs:
        parent = next((by_title[t] for t in reversed(p["path"]) if t in by_title and by_title[t] != p["section_id"]), None)
        out[p["section_id"]] = keys[parent] if parent is not None else ""
    return out


def requirement_text(program, items, blocks, headings=(), anchors=(), table_header=()):
    """(program_requirements_raw, its blocks, program_requirements_footnotes_raw, its blocks), verbatim block text
    joined by a line break: the requirements are the program's blocks from the first block holding a parsed
    requirement item other than a footnote, or the earlier block printing one of its groups' headings as a whole line
    ('Freshman', 'Fall Hours'), a requirement table's column header (profile table_header), or a block the
    requirements model cited (anchors: prose rules before the first table), to the last of them (headers and prose
    between tables included; page headers and footnote blocks left out); the footnotes are the footnote items' blocks
    in order. blocks: {id: block record}."""
    own = program["blocks"]
    foot = list(dict.fromkeys(b for it in items if it["kind"] == "footnote" for b in it.get("blocks") or [] if b in blocks))
    at = [own.index(b) for it in items if it["kind"] != "footnote" for b in it.get("blocks") or [] if b in own]
    at += [own.index(b) for b in anchors if b in own and b not in foot]
    header = [h.lower() for h in table_header]
    at += [i for i, b in enumerate(own) if header and [x.strip().lower() for x in blocks.get(b, {}).get("text", "").splitlines() if x.strip()] == header]
    heads = {" ".join(h.split()) for h in headings if h and h.strip()}
    at += [i for i, b in enumerate(own[:min(at)] if at else []) if heads & {" ".join(t.split()) for t in blocks.get(b, {}).get("text", "").splitlines()}]
    req = [b for b in own[min(at):max(at) + 1] if b not in foot and blocks.get(b, {}).get("kind") != "header"] if at else []
    text = lambda bids: "\n".join(blocks[b]["text"].strip() for b in bids if blocks[b]["text"].strip())
    return text(req), req, text(foot), foot


def _cited_blocks(record):
    """Block ids a requirements result cites (group sources and item sources), in order; none for a failed unit."""
    if not record or record.get("error"):
        return []
    out = []
    for g in (record.get("fields") or {}).get("groups") or []:
        refs = [r for v in (g.get("sources") or {}).values() for r in v or []] + [it.get("source") for it in g.get("items") or []]
        out += [r for r in refs if isinstance(r, str) and BLOCK_ID.fullmatch(r) and r not in out]
    return out


BLOCK_ID = re.compile(r"p\d{4}:b\d{3}")


def _program_description_heading(program, fields, sources, owners, printed_titles, w=None):
    """Resolve a description to a printed heading when every cited block has one program owner."""
    field = "degree_description_raw"
    if not fields.get(field):
        fields.pop("description_scope", None)
        sources.pop("description_scope", None)
        return
    blocks = sources.get(field) or []
    description_owners = {owners.get(b) for b in blocks}
    if len(description_owners) != 1 or None in description_owners:
        return
    owner = next(iter(description_owners))
    heading, block, kind, title, awards = printed_titles.get(owner, ("", "", "", "", ""))
    if not heading or block > min(blocks):
        return
    own = owner == program["section_id"]
    if not own and title not in program.get("path", []):
        return
    fields["description_source_heading_raw"] = heading
    sources["description_source_heading_raw"] = [block]
    if not fields.get("description_scope"):
        if not own:
            scope = "shared"
        elif not re.search(r"[,/]", awards):
            scope = "concentration" if kind == "option" else "program"
        else:
            phrase = fields[field]
            _, end = _sentences(phrase)[0]
            labels = [token.strip() for token in re.split(r"[,/]", awards)]
            first = " ".join(phrase[:end].split())
            shared = (w and w.shared_award_overview and w.shared_award_overview.match(first)
                      and all(label and _award_forms(label, w).search(first) for label in labels))
            scope = "shared" if shared else ""
        if scope:
            fields["description_scope"], sources["description_scope"] = scope, [block]


def _section_description_heading(program, fields, sources, headings):
    """Use the nearest printed ancestor whose section contains the entire description."""
    refs = sources.get("degree_description_raw") or []
    if not refs or not fields.get("degree_description_raw") or fields.get("description_source_heading_raw"):
        return
    own_title = program.get("title") or ""
    for title in reversed([*(program.get("path") or []), own_title]):
        if title != own_title and fields.get("description_scope") in {"program", "concentration"}:
            continue
        hits = [(b, text) for b, end, text in headings.get(title, ()) if b < min(refs) and max(refs) < end]
        if len(hits) == 1:
            block, heading = hits[0]
            fields["description_source_heading_raw"], sources["description_source_heading_raw"] = heading, [block]
            if not fields.get("description_scope"):
                scope = "shared"
                if title == own_title and program.get("record_type") == "option":
                    scope = "concentration"
                elif title == own_title and program.get("award") and not re.search(r"[,/]", program["award"]):
                    scope = "program"
                fields["description_scope"], sources["description_scope"] = scope, [block]
            return


def _printed_award_heading(text, w):
    """Return the title and known award tokens from a standalone printed award heading."""
    text = " ".join(text.split())
    if not text or not text[0].isalpha() or len(text.split()) > 18 or (w.page_ref and w.page_ref.search(text)):
        return "", set()
    title, awards = _department_program_title(text, w)
    return (title, awards) if awards and awards <= (w.award_labels.keys() | w.certificate_awards.keys()) else ("", set())


def _program_heading(program, block_text, w):
    """Find its literal heading, including a verified expansion or contraction of the bookmark title."""
    title = " ".join(program["title"].split()).casefold()
    name, awards = _department_program_title(program["title"], w)
    blocks = program["blocks"]
    for b in blocks:
        raw = block_text.get(b, "").strip()
        for heading in (raw, raw.split("\n", 1)[0].strip()):
            if " ".join(heading.split()).casefold() == title:
                return heading, b
            if b != blocks[0] or not awards:
                continue
            printed, actual = _printed_award_heading(heading, w)
            if actual == awards and (printed == name or printed.startswith(name + " ") or name.startswith(printed + " ")):
                return heading, b
    return "", ""


def _printed_program_labels(program, heading, w):
    """Separate only the subject and option shown by the owned printed heading."""
    kind = program["record_type"]
    if kind not in ("degree", "option") or not heading:
        return "", ""
    subject = w.prefix.sub("", heading)
    primary, *tails = [part.strip() for part in w.dash.split(subject)]
    track = track_name(heading, w) if kind == "option" else ""
    qualification = re.fullmatch(r"(.+?)\s+\(([^()]+)\)", primary, re.DOTALL)
    if qualification and (qualifier := track_name(qualification[2], w)):
        primary = qualification[1]
        if kind == "option" and w.track_word.search(qualifier):
            track = qualifier
    main, _, suffix = primary.partition(":")
    if suffix and (qualifier := track_name(suffix, w)):
        primary = main.rstrip()
        if kind == "option":
            track = qualifier
    if track_name(primary, w):
        primary = ""
    if track and tails and track == tails[-1]:
        return primary, track
    if subject != heading:
        return primary, track
    tail = tails[0] if len(tails) == 1 else ""
    stated_awards = _title_award_parts(tail, w)[0]
    if stated_awards or (tail and _award_id(tail) == _award_id(program.get("award") or "")):
        return primary, track
    return "", track


def _abm_program_overview(program, fields, sources, local_credits, block_text, patterns):
    """Keep the complete introduction beneath the printed accelerated curriculum heading."""
    heading_rx = patterns.get("abm_curriculum_heading")
    opening_rx = patterns.get("abm_program_opening")
    path_rx = patterns.get("abm_degree_path")
    if not (heading_rx and opening_rx and path_rx):
        return
    blocks = program["blocks"]
    matches = []
    for heading, opening, path in zip(blocks, blocks[1:], blocks[2:]):
        label, body, continuation = [block_text.get(b, "").strip() for b in (heading, opening, path)]
        fmt = heading_rx.fullmatch(label)
        first_sentence = _sentences(continuation)
        if not (fmt and opening in local_credits and opening_rx.match(" ".join(body.split())) and first_sentence):
            continue
        start, end = first_sentence[0]
        if path_rx.fullmatch(" ".join(continuation[start:end].split())):
            matches.append((heading, opening, path, label, body, continuation, fmt["format"]))
    if len(matches) != 1:
        return
    heading, opening, path, label, body, continuation, fmt = matches[0]
    field = "degree_description_raw"
    represented = set(sources.get(field) or [])
    if fields.get(field) and (not represented or not represented <= {opening, path}):
        return
    fields[field], sources[field] = f"{body}\n{continuation}", [opening, path]
    fields["description_source_heading_raw"], sources["description_source_heading_raw"] = label, [heading]
    fields["description_scope"], sources["description_scope"] = "program", [heading]
    if not fields.get("program_delivery_format_raw"):
        fields["program_delivery_format_raw"], sources["program_delivery_format_raw"] = fmt, [heading]


def _stated_program_credit_unit(program, block_text, pattern, award_scope=None):
    """Return a unit from an explicit program credit requirement with consistent wording."""
    if not pattern or program["level"] == "combined" or (not award_scope and re.search(r"[,/]", program.get("award") or "")):
        return "", []
    hits = []
    for block in program["blocks"]:
        text = block_text.get(block, "")
        for start, end in _sentences(text):
            match = pattern.match(" ".join(text[start:end].split()))
            if match and (not award_scope or award_scope.search(match["subject"])):
                hits.append((match["unit"], block))
    if len({value.casefold() for value, _ in hits}) != 1:
        return "", []
    return hits[0][0], list(dict.fromkeys(block for _, block in hits))


def _description_openings(block_text, pattern):
    """Index an explicitly named degree's narrative to the next paragraph or named opening."""
    found = {}
    if pattern:
        for block, text in block_text.items():
            flat = " ".join(text.casefold().split())
            if " degree " not in flat and " program " not in flat:
                continue
            for paragraph in re.split(r"\n[ \t]*\n|\n(?=\s*\d+[.)]\s)", text):
                starts = [(start, match["name"].casefold()) for start, end in _sentences(paragraph)
                          if (match := pattern.match(" ".join(paragraph[start:end].split())))]
                for (start, name), (stop, _) in zip(starts, [*starts[1:], (len(paragraph), "")]):
                    found.setdefault(name, []).append((paragraph[start:stop].strip(), block))
    return found


def _repair_description(program, fields, sources, block_text, items, patterns, words=None):
    """Keep narrative text in its source scope and strip verifiable heading and rule material."""
    field = "degree_description_raw"
    text = fields.get(field)
    refs = list(sources.get(field) or [])
    if not text or not refs:
        return
    title = " ".join(program["title"].split()).casefold()
    while refs:
        raw = block_text.get(refs[0], "").strip()
        stripped = re.sub(r"\s*\(https?://[^)]+\)", "", raw).strip()
        if " ".join(stripped.split()).casefold() != title or not text.startswith(raw):
            break
        text = text[len(raw):].strip()
        refs.pop(0)
    footnotes = {b for it in items if it["kind"] == "footnote" for b in it.get("blocks") or []}
    cond = patterns.get("conditional_degree_award")
    department = patterns.get("cross_award_department_opening")
    credit_only = patterns.get("degree_credit_only_description")
    flattened = " ".join(text.split())
    sentences = [text[a:z].strip() for a, z in _sentences(text) if text[a:z].strip()]
    award_condition = (cond and cond.match(flattened)
                       and all(t.casefold().startswith("in the event ") for t in sentences[1:]))
    heading_only = words and refs and all(_printed_award_heading(block_text.get(b, ""), words)[1] for b in refs)
    if refs and (heading_only or set(refs) <= footnotes or award_condition or (credit_only and credit_only.fullmatch(flattened))
                 or (department and department.match(flattened) and not set(refs).intersection(program["blocks"])
                     and re.search(r"\bDegree Programs?\s*\([A-Z/]+\)", flattened, re.I))):
        text = ""
    bridge = patterns.get("degree_description_bridge")
    if text and bridge and len(refs) == 1 and refs[0] in program["blocks"]:
        raw = block_text.get(refs[0], "").strip()
        sentences = [raw[a:z].strip() for a, z in _sentences(raw)]
        if len(sentences) == 3 and bridge.match(" ".join(sentences[1].split())):
            if flattened == " ".join(f"{sentences[0]} {sentences[2]}".split()):
                text = raw
    if text:
        fields[field], sources[field] = text, refs
    else:
        fields.pop(field, None)
        sources.pop(field, None)


def _program_field_scope(got, overview, cited, p, w, patterns, block_text):
    """Keep administrative scope and reject a bare cross-reference as a catalog policy."""
    result = {k: v for k, v in {**overview, **got}.items() if v not in (None, "", [], {})}
    cited = dict(cited)
    college, degree = "college_description_raw", "degree_description_raw"
    intro = patterns.get("degree_overview_opening")
    if intro and (m := intro.match(" ".join((result.get(college) or "").split()))):
        key = _award_id(p.get("award") or "")
        label = w.award_labels.get(w.award_aliases.get(key, key))
        if label and _award_forms(label, w).search(m["award"]):
            value = result.pop(college)
            source = cited.pop(college, [])
            if not result.get(degree) and source:
                directory = patterns.get("degree_overview_directory_heading")
                for i, block in enumerate(source[1:-1], 1):
                    heading = " ".join(block_text.get(block, "").split())
                    entry = " ".join(block_text.get(source[i + 1], "").split())
                    if not (directory and directory.fullmatch(heading) and entry.startswith("•")
                            and w.page_ref and w.page_ref.search(entry)):
                        continue
                    literal = r"(?<!\w)" + r"\s+".join(map(re.escape, heading.split())) + r"(?=\s*•(?:\s|$))"
                    matches = list(re.finditer(literal, value))
                    if len(matches) == 1 and matches[0].start():
                        value, source = value[:matches[0].start()].strip(), source[:i]
                        break
                result[degree], cited[degree] = value, source
    rights = "program_catalog_rights_policy_raw"
    crossref = patterns.get("program_catalog_cross_reference")
    misplaced_grade = patterns.get("program_catalog_grade_misclassification")
    table_header = patterns.get("program_catalog_table_header")
    rights_text = " ".join((result.get(rights) or "").split())
    if ((crossref and crossref.fullmatch(rights_text)) or (misplaced_grade and misplaced_grade.search(rights_text))
            or (table_header and table_header.fullmatch(rights_text))):
        result.pop(rights, None)
        cited.pop(rights, None)
    residency = "residency_requirement_raw"
    enrollment_only = patterns.get("program_enrollment_only")
    if enrollment_only and enrollment_only.search(" ".join((result.get(residency) or "").split())):
        result.pop(residency, None)
        cited.pop(residency, None)
    capstone = "capstone_requirement_raw"
    practice = patterns.get("practice_experience_only")
    value = result.get(capstone)
    if (practice and value and value == result.get("stated_experiential_requirement_raw")
            and practice.search(value) and not re.search(r"\bcapstone\b", value, re.I)):
        result.pop(capstone)
        cited.pop(capstone, None)
    return result, cited


def _explicit_department_description(program, scoped, sources, block_text, patterns, words):
    """Use governing prose only when its printed subject or named program applies."""
    name = " ".join(words.dash.split(words.prefix.sub("", program["title"]))[0].split()).casefold()
    refs = sources.get("department_description_raw") or []
    department = scoped.get("department_description_raw") or ""
    for block in refs:
        raw = block_text.get(block, "").strip()
        text = " ".join(raw.split())
        curriculum = patterns.get("department_curriculum_opening")
        listing = patterns.get("department_program_listing")
        careers = patterns.get("named_graduate_careers")
        if curriculum and (match := curriculum.match(text)) and match["name"].casefold() == name:
            return raw, [block]
        exact_entry = rf"(?:^|,\s*|\band\s+(?:in\s+)?){re.escape(name)}(?=\s*(?:$|[,;(]|\band\b))"
        if listing and (match := listing.match(text)) and re.search(exact_entry, match["listing"].casefold()):
            return raw, [block]
        if careers and (match := careers.match(text)) and match["name"].casefold() == name and department:
            return department, refs
    return "", []


def _printed_college(program, text, pattern, school_id, words):
    """An offering statement must explicitly name both the college and the program."""
    if not pattern:
        return "", []
    title, _ = _department_program_title(program["title"], words)
    if not title:
        return "", []
    campuses = {}
    for block in program["blocks"]:
        raw = " ".join(text.get(block, "").split())
        match = pattern.match(raw)
        if match and re.search(rf"(?<!\w){re.escape(title)}(?!\w)", raw[match.end():].casefold()):
            college = re.sub(rf"^{re.escape(school_id.replace('-', ' '))}\s+", "", match["college"], flags=re.I)
            campuses.setdefault(college, []).append(block)
    return next(iter(campuses.items())) if len(campuses) == 1 else ("", [])


def _own_policy_sections(program, headings, block_text, items):
    """Read the opening prose under an unambiguous policy heading in a single award's own text."""
    if not headings or program["level"] == "combined" or re.search(r"[,/]", program.get("award") or ""):
        return {}
    table_blocks = {b for it in items for b in it.get("blocks") or []}
    out = {}
    for heading, field in headings.items():
        at = [i for i, b in enumerate(program["blocks"][:-1]) if " ".join(block_text.get(b, "").split()).casefold() == heading.casefold()]
        if len(at) != 1:
            continue
        source = program["blocks"][at[0] + 1]
        body = block_text.get(source, "").strip()
        if source not in table_blocks and len(body.split()) >= 8 and body.endswith("."):
            out[field] = body, [source]
    return out


def _unique_program_sentence(pattern, blocks, block_text):
    if not pattern:
        return "", []
    hits = []
    for block in blocks:
        paragraph = block_text.get(block, "")
        for start, end in _sentences(paragraph):
            sentence = paragraph[start:end].strip()
            if pattern.fullmatch(" ".join(sentence.split())):
                hits.append((sentence, block))
    return (hits[0][0], [hits[0][1]]) if len(hits) == 1 else ("", [])


def _programs(programs, items_by, l4, overview, labels, school_id, year, profile, cols, doc_id, blocks=None, groups=(), req_l4=None, unit_names=None, college_titles=(), abm_policy=None, sections=(), abm_admission=("", ())):
    keys, w = program_keys(programs, school_id, profile), _words(profile)
    parents = _parents(programs, keys)
    children = {}
    for p in programs:
        if p["record_type"] == "option" and parents[p["section_id"]]:
            children.setdefault(parents[p["section_id"]], []).append(track_name(p["title"], w) or p["title"])
    rows, evidence, uids = [], [], _unit_ids(programs)
    sy = f"{school_id}:{year}"
    heads_by = {}   # group headings below the program title, per program
    for g in groups:
        heads_by.setdefault(g.get("program_id"), set()).update((g.get("path") or [])[1:])
    btext = {b: (r.get("text") or "") for b, r in (blocks or {}).items()}
    section_headings = {}
    directory = (profile.get("programs") or {}).get("degree_overview_directory_heading")
    directories = re.compile(directory) if directory else None
    printed_by_page = {(s["pos"][0], " ".join(s["title"].split()).casefold()): [] for s in sections
                       if s.get("pos") and s["pos"][1] < 0}
    unanchored_pages = {page for page, _ in printed_by_page}
    for b, raw in btext.items():
        page = _page_of(b)
        if page in unanchored_pages:
            key = page, " ".join(raw.split()).casefold()
            if key in printed_by_page:
                printed_by_page[key].append(b)
    for section in sections:
        start, end = section.get("pos"), section.get("end_pos")
        title = " ".join(section["title"].split())
        if not start or not end or section.get("level", 0) < 2 or (directories and directories.fullmatch(title)):
            continue
        block, end_block = (f"p{page:04d}:b{number:03d}" for page, number in (start, end))
        if start[1] < 0:
            candidates = printed_by_page.get((start[0], title.casefold()), [])
            if len(candidates) != 1:
                continue
            block = candidates[0]
        raw = btext.get(block, "").strip()
        if " ".join(raw.split()).casefold() == title.casefold():
            section_headings.setdefault(section["title"], []).append((block, end_block, raw))
    by_key = {keys[q["section_id"]]: q for q in programs}
    colleges = sorted(set(college_titles or ()) | {v[0] for v in (unit_names or {}).values() if v[0]}, key=len, reverse=True)
    dm = (profile.get("unit_words") or {}).get("department_mention")
    dept_mention = re.compile(dm) if dm else None
    settings = profile.get("programs") or {}
    owners, printed_titles = {}, {}
    for p in programs:
        sid = p["section_id"]
        for b in p["blocks"]:
            owners[b] = sid if b not in owners else None
        heading, b = _program_heading(p, btext, w)
        if heading:
            awards = p.get("award") or ",".join(sorted(_printed_award_heading(heading, w)[1]))
            printed_titles[sid] = heading, b, p["record_type"], p["title"], awards
    field_patterns = {key: re.compile(settings[key]) for key in
                      ("degree_overview_opening", "program_catalog_cross_reference", "practice_experience_only",
                       "program_catalog_grade_misclassification", "degree_overview_directory_heading",
                       "named_degree_opening", "conditional_degree_award", "cross_award_department_opening",
                       "degree_description_bridge", "department_curriculum_opening", "department_program_listing",
                       "named_graduate_careers", "degree_credit_only_description", "printed_college_offering",
                       "program_catalog_table_header", "program_enrollment_only", "graduate_career_preparation",
                       "abm_degree_path", "abm_curriculum_heading", "abm_program_opening",
                       "named_service_learning") if settings.get(key)}
    candidates = _description_openings(btext, field_patterns.get("named_degree_opening"))
    ordered_blocks = sorted(btext)
    preceding = dict(zip(ordered_blocks[1:], ordered_blocks))
    program_names = Counter(_name(p["title"], p["record_type"], p["award"], w).casefold() for p in programs)
    for p in programs:
        degree = keys[p["section_id"]]
        got, got_blocks = _overlay(l4.get(uids[p["section_id"]]))
        ov = (overview or {}).get(uids[p["section_id"]]) or {}
        ov_fields, ov_blocks = (ov.get("fields") or {}), (ov.get("blocks") or {})
        college, dept = pipeline.unit_of(_Section(p["path"], p["title"]), profile, own=False)
        unit_cite = {}   # evidence for a unit taken from print rather than the outline path
        if not college and (unit_names or {}).get(uids[p["section_id"]]):   # no college on the path: the unit matched by name
            college, dept, dept_blocks = unit_names[uids[p["section_id"]]]
            if dept_blocks:
                unit_cite["degree_department_names"] = dept_blocks
        if not college:
            college, college_blocks = _printed_college(p, btext, field_patterns.get("printed_college_offering"), school_id, w)
            if college_blocks:
                unit_cite["degree_college_names"] = college_blocks
                unit_cite["degree_college_ids"] = college_blocks
        if not pipeline.unit_of(_Section(p["path"], p["title"]), profile, own=False)[0] and colleges:
            # a college the record's own opening text (or its parent record's) prints beats a name match: 'All graduate
            # faculty of the College of Veterinary Medicine participate ...' (p.1436; owner adjudication 12-06)
            # Several units named ('offered jointly by the Department of Economics, ... and the College of Forestry'): the
            # college counts only if the title shares a word with it ('Economics (Forestry)').
            head = [b for q in (p, by_key.get(parents[p["section_id"]])) if q for b in q["blocks"][:6]]
            text = " ".join(" ".join(btext.get(b, "").split()) for b in head)
            named = [c for c in colleges if re.search(rf"(?<![\w-]){re.escape(c)}(?![\w-])", text)]
            words = lambda t: {x for x in re.findall(r"[a-z]{5,}", t.lower())} - {"college", "school"}
            alone = not (dept_mention and dept_mention.search(text))
            if len(named) == 1 and named[0] != college and (alone or words(named[0]) & words(p["title"])):
                college, dept = named[0], ""
                unit_cite = {"degree_college_names": blocks_naming(head, btext, named[0])}
        totals = [it for it in items_by.get(p["section_id"], []) if it["kind"] == "total"]
        if p["level"] == "combined":
            totals = [it for it in totals if w.combined_total and any(
                w.combined_total.search(btext.get(b, "")) for b in it.get("blocks", []))]
        lo, hi = _hours(totals[0]["hours"]) if len(totals) == 1 else (None, None)
        desc = got.get("degree_description_raw") or ""
        outcomes = got.get("program_learning_outcomes_raw") or ""
        pages = list(range(p["start_page"], p["end_page"] + 1))
        own = track_name(p["title"], w) if w else ""
        tracks = children.get(degree, []) or ([own] if own else [])   # an option record names itself (owner adjudication 12-06)
        fields = {
            "school_year_id": sy, "school_id": school_id, "catalog_year": year,
            "degree_year_id": f"{degree}:{year}", "degree_id": degree,
            "program_family_id": parents[p["section_id"]] or degree,
            "parent_degree_id": parents[p["section_id"]],
            "degree_id_origin": "local_deterministic",
            "degree_title_raw": p["title"],
            "program_name_standardized": _name(p["title"], p["record_type"], p["award"], w),
            "award_abbreviation": "" if p["level"] == "combined" else p["award"],   # a pathway label is not an award
            "award_name": "",   # below: the printed name of a single award
            "combined_component_award_names": [],
            "degree_level": _degree_level(p["level"], p["award"], w),
            "combined_degree_flag": "1" if _degree_level(p["level"], p["award"], w) == "combined" else "0",
            "concentration_track_names": tracks,
            "concentration_track_ids": [f"{degree}:track:{pipeline.slug(t)}" for t in tracks],
            "degree_college_names": [college] if college else [],
            "degree_college_ids": [f"{school_id}:unit:{pipeline.slug(college)}"] if college else [],
            "degree_department_names": [dept] if dept else [],
            "total_required_credits_min": lo if lo is not None else "",
            "total_required_credits_max": hi if hi is not None else "",
            "degree_pdf_pages": pages,
            "degree_printed_page_labels": [labels.get(n, "") for n in pages],
            "degree_source_block_ids": p["blocks"],
            "degree_review_status": "automated",
            "degree_level_detail": _detail(p["level"], p["award"], p["record_type"], w),
            "degree_description_observed": "1" if str(desc).strip() else "0",
            "degree_learning_outcomes_available": "1" if str(outcomes).strip() else "0",
            "program_record_type": _record_type(p),
            "concentration_name_raw": _name(p["title"], "option", p["award"], w) if p["record_type"] == "option" else "",
            "concentration_id": f"{degree}:track:{pipeline.slug(_name(p['title'], 'option', p['award'], w))}" if p["record_type"] == "option" else "",
        }
        req_raw, req_b, foot_raw, foot_b = requirement_text(p, items_by.get(p["section_id"], []), blocks or {},
                                                            heads_by.get(p["section_id"], ()), _cited_blocks((req_l4 or {}).get(uids[p["section_id"]])),
                                                            (profile.get("requirements") or {}).get("table_header") or ())
        fields.update({"program_requirements_raw": req_raw, "program_requirements_footnotes_raw": foot_raw})
        scoped, scoped_sources = _program_field_scope(got, ov_fields, {**ov_blocks, **(got_blocks or {})}, p, w, field_patterns, btext)
        _repair_description(p, scoped, scoped_sources, btext, items_by.get(p["section_id"], []), field_patterns, w)
        named = fields["program_name_standardized"].casefold()
        if (not scoped.get("degree_description_raw") and program_names[named] == 1
                and len(candidates.get(named, [])) == 1 and p["record_type"] == "degree"):
            passage, block = candidates[named][0]
            scoped["degree_description_raw"], scoped_sources["degree_description_raw"] = passage, [block]
            scoped["description_scope"], scoped_sources["description_scope"] = "program", [block]
            learning = field_patterns.get("named_service_learning")
            if learning and not scoped.get("program_experiential_learning_raw"):
                value, cites = _unique_program_sentence(learning, [block], {block: passage})
                if value:
                    scoped["program_experiential_learning_raw"], scoped_sources["program_experiential_learning_raw"] = value, cites
            before = preceding.get(block, "")
            heading = btext.get(before, "").strip()
            if (before and _page_of(before) == _page_of(block) and " ".join(heading.split()).casefold() == named
                    and any(" ".join(label.split()).casefold() == named for label in p["path"])):
                scoped["description_source_heading_raw"], scoped_sources["description_source_heading_raw"] = heading, [before]
        if not scoped.get("degree_description_raw"):
            passage, cited = _explicit_department_description(p, scoped, scoped_sources, btext, field_patterns, w)
            if passage:
                scoped["degree_description_raw"], scoped_sources["degree_description_raw"] = passage, cited
                scoped["description_scope"], scoped_sources["description_scope"] = "shared", cited
        for field, (value, cited) in _own_policy_sections(p, settings.get("exact_program_policy_headings"), btext,
                                                          items_by.get(p["section_id"], [])).items():
            if not scoped.get(field):
                scoped[field], scoped_sources[field] = value, cited
        if p["level"] == "graduate" and p["record_type"] == "degree" and not scoped.get("program_career_outcomes_raw"):
            parent = by_key.get(parents[p["section_id"]]) or {}
            career, cited = _unique_program_sentence(field_patterns.get("graduate_career_preparation"),
                                                      [*p["blocks"], *parent.get("blocks", [])], btext)
            if career:
                scoped["program_career_outcomes_raw"], scoped_sources["program_career_outcomes_raw"] = career, cited
        local_credits = {b for it in items_by.get(p["section_id"], []) if it["kind"] == "shared_credit_rule"
                         for b in it.get("blocks") or []}
        if local_credits and scoped.get("degree_description_raw"):
            path, cited = _unique_program_sentence(field_patterns.get("abm_degree_path"), p["blocks"], btext)
            if path and " ".join(path.split()) not in " ".join(scoped["degree_description_raw"].split()):
                scoped["degree_description_raw"] += "\n" + path
                scoped_sources["degree_description_raw"] = list(dict.fromkeys([*(scoped_sources.get("degree_description_raw") or []), *cited]))
        _program_description_heading(p, scoped, scoped_sources, owners, printed_titles, w)
        _section_description_heading(p, scoped, scoped_sources, section_headings)
        if local_credits:
            _abm_program_overview(p, scoped, scoped_sources, local_credits, btext, field_patterns)
            if w.abm_marked_substitution and not foot_raw:
                note, note_blocks = _unique_program_sentence(w.abm_marked_substitution, p["blocks"], btext)
                if note:
                    fields["program_requirements_footnotes_raw"], foot_b = note, note_blocks
        if abm_policy and local_credits:
            performance = abm_policy[1]
            if not scoped.get("program_graduation_requirements_raw"):
                scoped["program_graduation_requirements_raw"] = btext[performance].strip()
                scoped_sources["program_graduation_requirements_raw"] = [performance]
            admission, admission_sources = abm_admission
            field = "program_admission_requirements_raw"
            before = scoped.get(field) or ""
            progression = abm_policy[0]
            if admission and (not before or (scoped_sources.get(field) == [progression]
                                             and " ".join(before.split()) == " ".join(btext[progression].split()))):
                scoped[field], scoped_sources[field] = admission, admission_sources
            for field, block in zip(("program_admission_requirements_raw", "program_curriculum_structure_raw"), abm_policy):
                passage = btext[block].strip()
                before = scoped.get(field) or ""
                if " ".join(passage.split()) not in " ".join(before.split()):
                    scoped[field] = "\n".join(v for v in (before, passage) if v)
                    scoped_sources[field] = list(dict.fromkeys([*(scoped_sources.get(field) or []), block]))
        heading, heading_block, *_ = printed_titles.get(p["section_id"], ("", ""))
        major, option = _printed_program_labels(p, heading, w)
        for field, value in (("major_name_raw", major), ("concentration_name_raw", option)):
            if value and not scoped.get(field):
                scoped[field], scoped_sources[field] = value, [heading_block]
        fields.update(scoped)
        if not fields.get("credit_unit"):
            _, printed_awards = _department_program_title(p["title"], w)
            known_awards = printed_awards & (w.award_labels.keys() | w.certificate_awards.keys())
            unit, unit_blocks = ("", []) if len(known_awards) > 1 else _stated_program_credit_unit(p, btext, w.stated_program_credit_unit)
            if not unit and p.get("award") and not re.search(r"[,/]", p["award"]) and parents[p["section_id"]] in by_key:
                parent = by_key[parents[p["section_id"]]]
                unit, unit_blocks = _stated_program_credit_unit(parent, btext, w.stated_program_credit_unit, _award_forms(p["award"], w))
            if unit:
                fields["credit_unit"], scoped_sources["credit_unit"] = unit, unit_blocks
        if p["level"] != "combined" and not fields.get("award_name"):
            scopes = [p["blocks"], ov_blocks.get("department_description_raw") or [], ov_blocks.get("college_description_raw") or []]
            name, b = award_name(p["award"], scopes, btext, w)
            if name:
                fields.update({"award_name": name, "award_source_pdf_pages": [_page_of(b)], "award_source_block_ids": [b]})
        # derived flags follow the text actually written, including an L4 value
        fields["degree_description_observed"] = "1" if str(fields.get("degree_description_raw") or "").strip() else "0"
        fields["degree_learning_outcomes_available"] = "1" if str(fields.get("program_learning_outcomes_raw") or "").strip() else "0"
        if not str(fields.get("degree_description_raw") or "").strip() and not l4:
            fields["degree_missing_reason"] = "not extracted"
        rows.append({k: cell(fields.get(k, "")) for k in cols})
        cited = {**scoped_sources, "program_requirements_raw": req_b, "program_requirements_footnotes_raw": foot_b, **unit_cite}
        if fields.get("award_source_block_ids") and "award_name" not in cited:
            cited["award_name"] = fields["award_source_block_ids"]
        for col, bids in cited.items():
            for i, b in enumerate(bids or []):
                evidence.append({"table": "02", "row_key": fields["degree_year_id"], "column": col,
                                 "source_document_id": doc_id, "pdf_page": _page_of(b), "source_block_id": b,
                                 "char_start": "", "char_end": "", "occurrence": i + 1, "selected": 1})
    return rows, evidence, keys


def award_name(award, scopes, block_text, w):
    """(printed award name, block) for a single printed award ('MAcc' -> 'Master of Accountancy'): the first block of
    the program's own text, else its department's, else its college's, that prints one of the profile's name forms
    for it as whole words (any case; line breaks as spaces). Several awards ('MA, PhD') or none: ('', '')."""
    parts = [x for x in re.split(r"\s*[,/]\s*", award or "") if x.strip()]
    if len(parts) != 1:
        return "", ""
    names = w.award_names.get(_award_id(parts[0]))
    if names:
        pats = [r"(?<!\w)" + r"\s+".join(map(re.escape, n.split())) + r"(?!\w)" for n in sorted(names, key=len, reverse=True)]
    else:   # the capitals spell the name: head word, 'of', one word per remaining capital
        caps = re.findall(r"[A-Z]", parts[0])
        head = w.award_heads.get(caps[0]) if caps else None
        pats = [rf"(?<!\w){head}\s+of\s+" + r"\s+".join(rf"{c}[a-z]+" for c in caps[1:]) + r"(?!\w)"] if head and len(caps) > 1 else []
    for scope in scopes if pats else []:
        for b in scope:
            text = block_text.get(b, "")
            for pat in pats:
                m = re.search(pat, text, re.I if names else 0)
                if m:
                    return " ".join(m.group().split()), b
    return "", ""


def _honors_alternative(text, codes, courses):
    if len(codes) != 2 or not all(codes):
        return False
    first, second = codes
    first_subject, _, first_number = first.rpartition(" ")
    second_subject, _, second_number = second.rpartition(" ")
    if not first_subject or first_subject != second_subject or first_number[:-1] != second_number[:-1]:
        return False
    slash = rf"^\s*{_code_rx(first)}\s*/\s*(?:{re.escape(second_subject)}\s*)?{re.escape(second_number)}(?![A-Za-z0-9])"
    if not re.search(slash, text):
        return False
    listings = [courses.get(code, {}) for code in codes]
    roles = {(bool(course.get("lecture_contact_hours")), bool(course.get("lab_contact_hours"))) for course in listings}
    return len(roles) == 1 and (False, False) not in roles and sum(course.get("honors_flag") == "1" for course in listings) == 1


def _item_rel(op, it, text, codes, w, plan_at, order_of, courses=None):
    """The group's relationship, narrowed by the printed line: a line in an example plan is recommended_only; members
    of one line joined by 'or' before a course code ('ANTH 2000 Ethnographic Methods or 3700 Methods of Social Research') are
    options, inside parentheses too ('AGRI 3000 Agricultural Genetics (OR BIOL 3000 & BIOL 3001)'); an 'or' before other
    words ('(C or better required)') is not (review of f394054)."""
    if it and plan_at is not None and it.get("kind") == "grid_item" and min((order_of.get(b, -1) for b in it.get("blocks") or []), default=-1) > plan_at:
        return ["recommended_only"]
    rel = _rel(op)
    if it and rel == ["individually_required"]:
        explicit_alternative = len([c for c in codes if c]) > 1 and w.item_or and w.item_or.search(text)
        if explicit_alternative or (courses and _honors_alternative(text, codes, courses)):
            return ["option_in_required_group"]
    return rel


def track_name(title, w):
    """The option, track or concentration a program record is ('Curriculum in Nutrition — Wellness Option': 'Wellness
    Option'; 'Applied Economics (Liberal Arts Track) — PhD': 'Liberal Arts Track'); '' if none. The last qualifier
    naming one wins, a printed variant alone too ('Marriage and Family Therapy Option — MS (Thesis/Non-Thesis)':
    'Thesis/Non-Thesis', owner adjudication 12-06; profile programs.track_variant)."""
    if not w.track_word:
        return ""
    parts = [x.strip() for x in re.split(r"\s[—–-]\s|[():]", title) if x.strip()]
    hit = [x for x in parts if w.track_word.search(x) or (w.track_variant and w.track_variant.fullmatch(x))]
    return hit[-1] if hit else ""


def _rel(operator):
    if operator == "all":
        return ["individually_required"]
    if operator in ("one_of", "choose_courses", "choose_credits"):
        return ["option_in_required_group"]
    return []


def _basis(item):
    if str(item.get("kind", "")).startswith("core_"):
        return ["rule_derived_core_menu"]
    if item.get("codes"):
        return ["directly_listed"]
    return []


def _src(refs, items):
    """(pages, block ids) of source refs: an L3 item key ('item:<program_id>:<k>') or a block id ('p0207:b011')."""
    pages, blocks = [], []
    for ref in refs or []:
        it = items.get(ref) if str(ref).startswith("item:") else None
        for pg, b in (zip(it.get("pages") or [], it.get("blocks") or []) if it else [(_page_of(ref), ref)]):
            if b and b not in blocks:
                blocks.append(b)
            if pg != "" and pg not in pages:
                pages.append(pg)
        if it:   # an item may list more blocks than pages
            for b in it.get("blocks") or []:
                if b not in blocks:
                    blocks.append(b)
                    pg = _page_of(b)
                    if pg != "" and pg not in pages:
                        pages.append(pg)
    return pages, blocks


def bundles(text, codes, item_key, w):
    """{code: bundle id} for the AND bundles one item states ('BIOL 1020 ... & BIOL 1021 ...'), after splitting its
    alternatives ('A or B & C' bundles only B and C). Id: '<requirement_item_id>:b<n>' (G2b-09)."""
    if not w.bundle or not text or len(codes) < 2:
        return {}
    out, n = {}, 0
    for alt in (w.alternative.split(text) if w.alternative else [text]):
        parts = w.bundle.split(alt)
        members = [c for c in codes if any(re.search(r"\b" + re.escape(c).replace(r"\ ", r"\s?") + r"\b", part) for part in parts)]
        if len(parts) > 1 and len(members) > 1:
            n += 1
            for c in members:
                out.setdefault(c, f"{item_key}:b{n}")
    return out


def _anchor(g, items):
    for ref in (g.get("members") or []) + (g.get("rule") or []) + (g.get("prose") or []):
        it = items.get(ref)
        if it and it.get("blocks"):
            return it["pages"][0] if it.get("pages") else "", it["blocks"][0]
    return "", ""


def core_menus(items, block_text, w):
    """The core section's menus [(area, heading, [item])]: core items in order, grouped by their printed heading, up to
    the first whose heading or subgroup matches core_menu_end (outcome tables list courses too, but are not menus).
    A menu's area is the last core_area line printed before its heading ('Humanities: 12 total hours required')."""
    core = [it for it in items if str(it.get("kind", "")).startswith("core_")]
    menus, order = {}, []
    for it in core:
        if w.core_end and any(w.core_end.search(it.get(k) or "") for k in ("group", "subgroup")):
            break
        menus.setdefault(it.get("group") or "", []).append(it)
        if it.get("group") not in order:
            order.append(it.get("group") or "")
    pages = sorted({n for it in core for n in it.get("pages") or []})
    area, areas = "", {}
    for b in sorted(b for b in block_text if pages and pages[0] <= (_page_of(b) or 0) <= pages[-1]):
        for line in block_text[b].splitlines():
            line = " ".join(line.split())
            m = w.core_area.match(line) if w.core_area else None
            area = m["area"].strip() if m else area
            if line in menus:
                areas.setdefault(line, area)
    return [(areas.get(h, ""), h, menus[h]) for h in order]


def _code_ref(code, blocks, block_text):
    """The printed reference to a course code: the first line of its item's blocks naming the code's number
    ('ENGL 2200/2207' for ENGL 2207), else the code."""
    num = code.split()[-1]
    for b in blocks:
        for line in (block_text.get(b) or "").splitlines():
            if re.search(rf"(?<!\d){re.escape(num)}(?!\d)", line):
                return line.strip()
    return code


def core_listing(items, block_text, w):
    """Per course code: ({core menu listings}, {outcome table listings}) as the 03 source objects. Menus are
    core_menus(); outcome tables are the core items after them under a heading ending with an outcome code
    (core_outcome_code), each listing with its label block."""
    menus = core_menus(items, block_text, w)
    listed, outcomes = {}, {}
    in_menu = {id(m) for _, _, ms in menus for m in ms}
    core = [it for it in items if str(it.get("kind", "")).startswith("core_")]
    heads = [(b, {" ".join(t.split()) for t in [txt, *txt.splitlines()]}) for b, txt in sorted(block_text.items())
             if _page_of(b) in {n for it in core for n in it.get("pages") or []}]
    for it in core:
        if it.get("kind") not in ("core_table_item", "core_alternative"):
            continue
        b = (it.get("blocks") or [""])[0]
        for code in it.get("codes") or []:
            src = {"pdf_page": _page_of(b), "source_block_id": b, "course_code_reference_raw": _code_ref(code, it.get("blocks") or [], block_text)}
            if id(it) in in_menu:
                listed.setdefault(code, []).append(src)
                continue
            m = w.core_outcome.search(it.get("group") or "") if w.core_outcome else None
            if m:
                label = it["group"]
                lb = (_heading_block(heads, label, b) or [""])[0]
                outcomes.setdefault(code, []).append({"code": m["code"], "label_raw": label, "label_pdf_page": _page_of(lb),
                                                      "label_source_block_id": lb, **src})
    return listed, outcomes


def _name_words(text, w, cut=True):
    """Words that name a core area, in order: letters only ('History1' -> History), filler and roman numerals left out
    ('Science ll' -> Science), cut at the first lowercase word after the first ('History to complete sequence' ->
    History; 'literature I' -> literature) unless cut is False (a printed menu heading)."""
    out = []
    for x in re.findall(r"[A-Za-z]+", text):
        if x.lower() in w.core_filler or re.fullmatch(r"[IVX]+|l+", x):
            continue
        if cut and out and x[0].islower() and x.lower() not in ("and",):   # 'Core literature I' keeps its first word
            break
        out.append(x)
    return out


def _same(a, b):
    a, b = a.lower(), b.lower()
    return b.startswith(a[:5]) if len(a) >= 5 else b.startswith(a)


def _restrict(picked, hit):
    """picked narrowed to hit when they share a menu, else unchanged (a qualifier naming no picked menu is a note)."""
    both = [i for i in picked if i in hit]
    return both or picked


def _alternatives(text):
    """The 'or' and '/' parts of a slot line, split outside parentheses, each with its own qualifiers."""
    masked = re.sub(r"\([^)]*\)", lambda m: "\0" * len(m.group()), text)
    cuts = [(m.start(), m.end()) for m in re.finditer(r"(?i)\s+or\s+|/", masked)]
    bounds = [0] + [x for c in cuts for x in c] + [len(text)]
    return [text[bounds[k]:bounds[k + 1]] for k in range(0, len(bounds), 2)]


def _heads_named(words, menus):
    """Menus whose heading (parentheses dropped) starts with these words."""
    return [i for i, (_, head, _) in enumerate(menus)
            if words and len(hw := re.findall(r"[A-Za-z]+", re.sub(r"\([^)]*\)", "", head.split(":")[0]))) >= len(words)
            and all(map(_same, words, hw))]


def slot_menus(text, menus, w, known=(), notes=()):
    """(menu indexes, excluded codes) a core slot line names. Each 'or' part names one area: an area whose words it
    gives in full ('Social Science' = 'Social Sciences': History and Other Social Sciences), else the menus whose
    heading starts with its words ('Science' = 'Science sequence', 'Math' = 'Mathematics'). A parenthesis naming
    menus of its own part's picks restricts that part ('Core Humanities (Literature) or Core History': Literature
    or History); other parentheses are notes ('Core Fine Arts (Humanities)'). A footnote of the slot restricts it
    only when every menu it names is one the slot offers ('... from the Other Social Sciences section'); a footnote
    naming menus of other slots states a condition across slots ('a sequence in either Literature or History') and
    stays as text; names in an example ('for example, World History 1 and 2') are neither. A core_exclusion phrase in the line removes the codes and subjects it names ('(excluding THEA)');
    footnotes never exclude (review of 191be11: 'other than HIST 1010 ... should talk to an advisor' is advice)."""
    excl_rx = w.core_exclusion
    picked = []
    for alt in _alternatives(text):
        term = _name_words(re.sub(r"\([^)]*\)", " ", alt), w)
        if not term:
            continue
        hit = [i for i, (area, _, _) in enumerate(menus)
               if (aw := _name_words(area, w)) and len(aw) == len(term) and all(map(_same, term, aw))]
        if not hit:
            hit = [i for i, (_, head, _) in enumerate(menus)
                   if len(hw := _name_words(head.split(":")[0], w, cut=False)) >= len(term) and all(map(_same, term, hw))]
        for par in re.findall(r"\(([^)]*)\)", alt):
            if not (excl_rx and excl_rx.search(par)):
                hit = _restrict(hit, _heads_named(re.findall(r"[A-Za-z]+", par), menus))
        picked += [i for i in hit if i not in picked]
    for note in notes:
        note = w.example_clause.sub(" ", note) if w.example_clause else note   # '(for example, World History 1 and 2)' names no restriction
        hit = [i for i, (_, head, _) in enumerate(menus) if (name := " ".join(re.sub(r"\([^)]*\)", "", head.split(":")[0]).split()))
               and re.search(rf"(?i)\b{re.escape(name)}\b", note)]
        if hit and set(hit) <= set(picked):
            picked = [i for i in picked if i in hit]
    excluded = []
    subjects = {c.split()[0] for c in known}
    for m in (excl_rx.finditer(text) if excl_rx else []):
        tail = text[m.end():].split(")")[0]
        named = [c for c in sorted(known) if re.search(rf"(?<!\w){re.escape(c)}(?!\d)", tail)]
        subj = [x for x in re.findall(r"\b[A-Z]{2,5}\b(?!\s?\d)", tail) if x in subjects]
        excluded += [c for c in named + [c for c in sorted(known) if c.split()[0] in subj] if c not in excluded]
    for qualifier in re.findall(r"\(([^()]*)\)", text) if w.core_exclusion_after else []:
        match = w.core_exclusion_after.search(qualifier)
        if match:
            excluded.extend(c for c in sorted(known) if c not in excluded and re.search(_code_rx(c), qualifier[:match.start()]))
    listed = {c for i in picked for m in menus[i][2] for c in m.get("codes") or []}
    return picked, [c for c in excluded if c in listed]   # only what the picked menus would have offered


BOUNDS = ("requirement_group_credits_min", "requirement_group_credits_max", "requirement_group_course_count_min",
          "requirement_group_course_count_max")


def _group_bounds(group, overlay):
    """Keep interval bounds coherent. A conflicting prose overlay falls back to printed group values."""
    result = {}
    for i, stem in enumerate(("credits", "count")):
        names = BOUNDS[2 * i:2 * i + 2]
        base = [group.get(f"{stem}_min"), group.get(f"{stem}_max")]
        bounds = [overlay.get(name, value) for name, value in zip(names, base)]
        if all(v not in (None, "") for v in bounds) and float(bounds[0]) > float(bounds[1]):
            bounds = sorted(base, key=float) if all(v not in (None, "") for v in base) else base
        result.update(zip(names, bounds))
    return result


def _attach_grid_choices(groups, refs, indexed, w):
    """Attach the unpriced course rows under a printed choice to the choice's existing group."""
    if not w.grid_choice_list:
        return groups
    by_key = {g["key"]: g for g in groups}
    index = {ref: pos for pos, ref in enumerate(refs)}
    for original in groups:
        g = by_key[original["key"]]
        parent = by_key.get(g.get("parent"), {})
        rule = g.get("rule") or []
        if g.get("source") != "selection" or g.get("members") or parent.get("source") != "term" or len(rule) != 1:
            continue
        anchor = indexed.get(rule[0], {})
        if anchor.get("kind") != "grid_item" or not w.grid_choice_list.fullmatch(anchor["text"].strip()):
            continue
        column = (anchor["table"], anchor["year_number"], anchor["term_number"])
        parent_members = set(parent["members"])
        choices = []
        for ref in refs[index[rule[0]] + 1:]:
            item = indexed[ref]
            if (item["table"], item.get("year_number"), item.get("term_number")) != column:
                continue
            if item["kind"] != "grid_item" or not item["codes"] or item["hours"] or ref not in parent_members:
                break
            choices.append(ref)
        if len(choices) < 2:
            continue
        picked = set(choices)
        by_key[parent["key"]] = {**parent, "members": [ref for ref in parent["members"] if ref not in picked],
                                 "export_anchor": parent.get("export_anchor") or _anchor(parent, indexed)}
        overlay = dict(g.get("overlay") or {})
        overlay_sources = dict(g.get("overlay_sources") or {})
        if overlay.get("requirement_operator") == g.get("operator"):
            overlay.pop("requirement_operator", None)
        # One printed option can be a bundle of multiple courses.
        count = 1 if all(len(indexed[ref]["codes"]) == 1 for ref in choices) else None
        if count is None:
            for field in ("requirement_group_course_count_min", "requirement_group_course_count_max"):
                overlay.pop(field, None)
                overlay_sources.pop(field, None)
        by_key[g["key"]] = {**g, "members": choices, "operator": "one_of", "count_min": count, "count_max": count,
                            "keep_rule_row": True, "export_anchor": _anchor(g, indexed),
                            "overlay": overlay, "overlay_sources": overlay_sources}
        lo, hi = _hours(anchor["hours"])
        if count == 1 and lo is not None and lo > 0 and lo == hi and all(not indexed[ref].get("mentions") for ref in choices):
            # The one-course choices each fulfill the exact credit cell printed on the selection row.
            by_key[g["key"]]["single_choice_credit"] = lo
    return list(by_key.values())


def _separate_degree_caps(groups, indexed, block_text, program_id, w):
    """A course-specific cap toward a degree does not replace a selected pool's printed credit quantity."""
    if not w.degree_credit_cap:
        return groups
    caps, out = {}, []
    for group in groups:
        overlay = dict(group.get("overlay") or {})
        scope = overlay.get("requirement_rule_raw") or ""
        if group.get("operator") != "choose_credits" or not scope or not group.get("rule"):
            out.append(group)
            continue
        sources = dict(group.get("overlay_sources") or {})
        refs = sources.get("requirement_rule_raw") or []
        own = set(_src(group["rule"], indexed)[1])
        removed = set()
        for b in _src(refs, indexed)[1]:
            if b in own:
                continue
            raw = block_text.get(b, "")
            for i, (lo, hi) in enumerate(_sentences(raw)):
                text = raw[lo:hi].strip()
                if not w.degree_credit_cap.search(" ".join(text.split())):
                    continue
                pattern = r"\s+".join(map(re.escape, text.split()))
                scope, replaced = re.subn(pattern, "", scope)
                if not replaced:
                    continue
                removed.add(b)
                ref = f"item:{program_id}:degree-cap:{b}:{i}"
                indexed[ref] = {"kind": "rule", "text": text, "blocks": [b], "pages": [_page_of(b)]}
                caps[ref] = {"key": f"degree-cap:{b}:{i}", "operator": "rule_only", "rule": [ref]}
        if scope != (overlay.get("requirement_rule_raw") or ""):
            overlay["requirement_rule_raw"] = scope.strip()
            for field in BOUNDS[:2]:
                overlay.pop(field, None)
                sources.pop(field, None)
            remaining = " ".join(scope.split())
            drop_refs = {b for b in removed if not any(" ".join(block_text[b][lo:hi].split()) in remaining
                         for lo, hi in _sentences(block_text[b]) if block_text[b][lo:hi].strip())}
            sources["requirement_rule_raw"] = [ref for ref in refs if not set(_src([ref], indexed)[1]) <= drop_refs]
            group = {**group, "overlay": overlay, "overlay_sources": sources}
        out.append(group)
    return [*out, *caps.values()]


def _named_selection_members(groups, indexed, known=None, shorthand=None):
    """A selection line can supply its own membership, including a same-subject number list."""
    out = []
    for group in groups:
        if group.get("operator") == "choose_credits" and not (group.get("members") or group.get("l4_items")):
            refs = group.get("rule") or []
            if len(refs) == 1 and len((indexed.get(refs[0]) or {}).get("codes") or []) == 1:
                item = indexed[refs[0]]
                match = shorthand.fullmatch(" ".join(item["text"].split())) if shorthand else None
                if match:
                    code = item["codes"][0]
                    subject = code.rpartition(" ")[0]
                    numbers = re.split(r"(?i)(?:,|\bor\b|\s)+", match["rest"].strip(", "))
                    codes = list(dict.fromkeys([code, *(f"{subject} {n}" for n in numbers if n)]))
                    if not all(c in known for c in codes):
                        out.append(group)
                        continue
                    indexed[refs[0]] = {**item, "codes": codes, "hours": ""}
                group = {**group, "members": refs}
        out.append(group)
    return out


def _printed_table_choices(groups, indexed, block_x, range_rule):
    """Separate indented selections and their following priced rows, and keep printed level pools."""
    by_key = {g["key"]: g for g in groups}
    added = []
    for original in groups:
        g = by_key[original["key"]]
        members, rule = g.get("members") or [], g.get("rule") or []
        parent = by_key.get(g.get("parent"))
        if parent and g.get("source") == "selection" and len(rule) == 1 and members:
            anchor = indexed[rule[0]]
            block = (anchor.get("blocks") or [""])[0]
            left = block_x.get(block)
            options, fixed = [], []
            for ref in members:
                item = indexed[ref]
                source = (item.get("blocks") or [""])[0]
                x = block_x.get(source)
                page, anchor_page = _page_of(source), _page_of(block)
                if (left is None or x is None or not (page and anchor_page and anchor_page <= page <= anchor_page + 1)
                        or item["kind"] != "table_item"):
                    break
                if not fixed and x >= left + 6 and not item.get("hours"):
                    options.append(ref)
                elif options and abs(x - left) <= 2 and one_decimal(item.get("hours")):
                    fixed.append(ref)
                else:
                    break
            else:
                if len(options) >= 2 and fixed:
                    combined = sorted([*parent.get("members", []), *fixed], key=lambda ref: indexed[ref].get("order") or 0)
                    by_key[parent["key"]] = {**parent, "members": combined}
                    by_key[g["key"]] = {**g, "members": options}
        if not range_rule or g.get("source") not in ("selection", "table", "heading"):
            continue
        for ref in g.get("prose") or []:
            item = indexed[ref]
            match = range_rule.fullmatch(" ".join(item["text"].split()))
            if not match or item["kind"] != "rule" or item.get("codes"):
                continue
            credit = _hours(match["n"])[0]
            if credit != _hours(item.get("hours"))[0] or int(match["min"]) > int(match["max"]):
                continue
            fields = {"eligible_course_rule_raw": item["text"], "eligible_course_level_min": match["min"],
                      "eligible_course_level_max": match["max"]}
            owner = parent if parent and g.get("source") == "selection" else g
            if owner is not g and rule and not any(
                    match["min"] in indexed[k]["text"] and match["max"] in indexed[k]["text"] for k in rule):
                selection = by_key[g["key"]]
                overlay = selection.get("overlay") or {}
                misplaced = {col for col in ("eligible_course_level_min", "eligible_course_level_max")
                             if str(overlay.get(col)) == fields[col]}
                by_key[g["key"]] = {**selection, "overlay": {k: v for k, v in overlay.items() if k not in misplaced},
                                    "overlay_sources": {k: v for k, v in (selection.get("overlay_sources") or {}).items()
                                                        if k not in misplaced}}
            added.append({"key": f'level-pool:{ref}', "parent": owner["key"], "path": owner.get("path") or [],
                          "rule": [ref], "members": [ref], "operator": "choose_credits",
                          "credits_min": credit, "credits_max": credit, "overlay": fields,
                          "overlay_sources": {col: [ref] for col in fields}})
    return [*by_key.values(), *added]


def _explicit_core_choice(text, menus, w):
    """Two named core choices, joined by a printed 'or' outside any qualifier."""
    if not (w.core_slot and menus):
        return False
    parts = _alternatives(text)
    if len(parts) != 2:
        return False
    left, right = parts
    joiner = text[len(left):len(text) - len(right)]
    return (joiner.strip().casefold() == "or"
            and all(w.core_slot.match(part.strip()) and slot_menus(part, menus, w)[0] for part in parts))


def _split_inline_grid_alternatives(groups, indexed, w, menus=()):
    """Give a printed course or core-area choice its own group within the term."""
    if not (w.item_or or menus):
        return groups
    out = []
    for group in groups:
        if group.get("source") != "term":
            out.append(group)
            continue
        members, alternatives = [], []
        for ref in group.get("members") or []:
            item = indexed.get(ref, {})
            text = item.get("text") or ""
            low, high = _hours(item.get("hours"))
            codes = item.get("codes") or []
            course_choice = len(codes) == 2 and w.item_or and w.item_or.search(text)
            core_choice = not codes and low is not None and low > 0 and low == high and _explicit_core_choice(text, menus, w)
            if not (course_choice or core_choice) or (w.inline_bundle and w.inline_bundle.search(text)):
                members.append(ref)
                continue
            choice = {"key": f"{group['key']}:choice:{ref}", "name": "", "path": group.get("path") or [],
                      "parent": group["key"], "operator": "one_of", "credits_min": low, "credits_max": high,
                      "rule": [ref], "members": [ref]}
            if core_choice:
                choice["source"] = "core_choice"
            alternatives.append(choice)
        if alternatives:
            group = {**group, "members": members, "export_anchor": group.get("export_anchor") or _anchor(group, indexed)}
        out.extend([group, *alternatives])
    return out


def _table_note_keys(item):
    for marker in item.get("footnotes") or []:
        for part in re.split(r"[,&]", marker):
            if part.strip():
                yield item.get("table"), part.strip()


def _item_notes(item, notes):
    """Only a unique marker within the item's own table governs that occurrence."""
    matched = [notes[key][0] for key in _table_note_keys(item or {}) if len(notes.get(key, [])) == 1]
    return list({tuple((n.get("blocks") or []) + [n.get("text") or ""]): n for n in matched}.values())


def _marked_table_rules(groups, indexed, w):
    """Keep marked code-free slots and attach a wrapped marker to its printed rule."""
    for g in groups:
        rules = g.get("rule") or []
        parent_item = indexed.get(rules[0]) if len(rules) == 1 else None
        slots = []
        for ref in g.get("prose") or []:
            item = indexed[ref]
            if item["kind"] != "rule" or item.get("codes") or not item.get("footnotes"):
                continue
            text = item["text"]
            if w.marked_support_slot and (match := w.marked_support_slot.fullmatch(" ".join(text.split()))):
                fields = {"eligible_course_level_min": match["level"], "eligible_course_rule_raw": text}
                slots.append({"key": f"marked-slot:{ref}", "parent": g["key"], "path": g.get("path") or [],
                              "operator": "rule_only", "rule": [ref], "members": [ref],
                              "overlay": fields, "overlay_sources": {col: [ref] for col in fields}})
            elif (parent_item and not parent_item.get("codes") and not g.get("members")
                  and parent_item["text"].count("(") > parent_item["text"].count(")")
                  and text[:1].islower() and ")" in text and set(item["blocks"]) <= set(parent_item["blocks"])):
                old_text = parent_item["text"]
                combined = f"{old_text} {text}"
                indexed[rules[0]] = {**parent_item, "text": combined,
                                     "footnotes": list(dict.fromkeys([*parent_item.get("footnotes", []), *item["footnotes"]]))}
                g = {**g, "members": rules}
                overlay = g.get("overlay") or {}
                if " ".join((overlay.get("requirement_rule_raw") or "").split()) == " ".join(old_text.split()):
                    g["overlay"] = {**overlay, "requirement_rule_raw": combined}
                break
        yield g
        yield from slots


def _wrapped_course_caps(groups, indexed, block_text, program_blocks, known, w):
    """Recover a course cap printed at the end of a scoped credit row and its adjacent continuation."""
    if not (w.wrapped_course_cap and w.wrapped_course_cap_scope):
        return []
    flat = lambda text: " ".join(text.split())
    next_block = dict(zip(program_blocks, program_blocks[1:]))
    existing = []
    for group in groups:
        overlay = (group.get("overlay") or {}).get("requirement_rule_raw")
        refs = group.get("rule") or []
        text = overlay or " ".join(indexed[ref]["text"] for ref in refs if ref in indexed)
        sources = (group.get("overlay_sources") or {}).get("requirement_rule_raw") if overlay else refs
        if text and sources:
            existing.append((flat(text), set(_src(sources, indexed)[1])))
    out = []
    for group in groups:
        if group.get("source") != "table":
            continue
        prose = group.get("prose") or []
        for first, following in zip(prose, prose[1:]):
            item, continuation = indexed[first], indexed[following]
            if (item["kind"] != "rule" or continuation["kind"] != "rule" or item.get("codes") or continuation.get("codes")
                    or item.get("table") != continuation.get("table") or item.get("group") != continuation.get("group")
                    or item.get("subgroup") != continuation.get("subgroup")
                    or not item.get("order") or continuation.get("order") != item["order"] + 1
                    or len(continuation.get("blocks") or []) != 1):
                continue
            scope = w.wrapped_course_cap_scope.search(flat(item["text"]))
            slot_min, slot_max = _hours(item.get("hours"))
            if not scope or slot_min is None or slot_min != slot_max:
                continue
            tail = continuation["blocks"][0]
            if flat(block_text.get(tail, "")) != flat(continuation["text"]):
                continue
            for marker in item.get("footnotes") or []:
                text = flat(f"{marker} {continuation['text']}")
                match = w.wrapped_course_cap.fullmatch(text)
                if not match:
                    continue
                credit = _hours(match["credit"])[0]
                code = flat(match["course"])
                if code not in known or code.split()[0] != scope["subject"].upper() or not 0 < credit <= slot_max:
                    continue
                start = next((b for b in item["blocks"] if next_block.get(b) == tail and _page_of(b) == _page_of(tail)
                              and flat(block_text.get(b, "")) == flat(f"{item['text']} {marker}")), None)
                if start is None or any(text in rule and {start, tail} <= cites for rule, cites in existing):
                    continue
                ref = f"item:wrapped-course-cap:{start}"
                indexed[ref] = {"kind": "rule", "text": text, "blocks": [start, tail], "pages": [_page_of(start)]}
                out.append({"key": f"{group['key']}:wrapped-course-cap:{start}", "parent": group["key"],
                            "path": group.get("path") or [], "operator": "rule_only", "credits_max": credit,
                            "rule": [ref], "overlay": {"requirement_rule_raw": text, "eligible_course_rule_raw": text},
                            "overlay_sources": {"requirement_rule_raw": [ref], "eligible_course_rule_raw": [ref]}})
                existing.append((text, {start, tail}))
    return out


def _required_in_marked_award(code, text, path, w):
    if not code or not w.marked_award_required:
        return False
    for lo, hi in _sentences(text):
        match = w.marked_award_required.fullmatch(" ".join(text[lo:hi].split()))
        if match and _printed(code, match["code"]) and _award_id(match["award"]) in w.award_labels:
            form = _award_forms(match["award"], w)
            if any(form.search(heading) for heading in path):
                return True
    return False


def _conditional_table_credits(groups, indexed, notes, pattern):
    """Keep a marked waiver's reduced credit totals separate from the same table's normal totals."""
    if not pattern:
        return groups
    by_key = {g["key"]: g for g in groups}
    waivers = {}
    for group in groups:
        parent = by_key.get(group.get("parent"), {})
        if group.get("source") != "heading" or parent.get("source") != "table" or len(parent.get("rule") or []) != 1:
            continue
        total = indexed.get(parent["rule"][0], {})
        if total.get("kind") != "total":
            continue
        for ref in group.get("members") or []:
            item = indexed[ref]
            if len(item.get("codes") or []) != 1 or item.get("table") != total.get("table"):
                continue
            for note in _item_notes(item, notes):
                for a, z in _sentences(note["text"]):
                    text = note["text"][a:z].strip()
                    match = pattern.fullmatch(" ".join(text.split()))
                    if not match or not _printed(item["codes"][0], match["course"]):
                        continue
                    credit, component, waived_total = (float(match[key]) for key in ("credit", "component", "total"))
                    normal = component + credit, waived_total + credit
                    if (credit <= 0 or not 0 < component < waived_total or _hours(item.get("hours")) != (credit, credit)
                            or match["heading"].casefold() != group["name"].partition(":")[0].strip().casefold()
                            or any(g.get("credits_min") != value or g.get("credits_max") != value
                                   for g, value in zip((group, parent), normal))):
                        continue
                    waivers.setdefault(parent["key"], []).append((group, parent, ref, note, text, component, waived_total))
    revised, reduced = dict(by_key), []
    for hits in waivers.values():
        if len(hits) != 1:
            continue
        group, parent, ref, note, text, component, total = hits[0]
        source = f"{ref}:credit-waiver"
        indexed[source] = {**note, "kind": "rule", "text": text}
        for owner, credit in ((group, component), (parent, total)):
            key = owner["key"]
            fields, citations = dict(owner.get("overlay") or {}), dict(owner.get("overlay_sources") or {})
            for bound in BOUNDS[:2]:
                if fields.get(bound) == credit:
                    fields.pop(bound)
                    citations.pop(bound, None)
            revised[key] = {**owner, "overlay": fields, "overlay_sources": citations}
            reduced.append({"key": f"{key}:credit-waiver", "parent": key, "path": owner.get("path") or [],
                            "operator": "rule_only", "rule": [source], "credits_min": credit, "credits_max": credit,
                            "overlay": {"conditional_requirement_rule_raw": text},
                            "overlay_sources": {"conditional_requirement_rule_raw": [source]}})
    return [*revised.values(), *reduced]


def _outside_elective_slots(groups, indexed, notes, pattern):
    """A marked open-pool restriction applies to its elective credit slot within the term."""
    if not pattern:
        return groups
    result = []
    for group in groups:
        slots = []
        if group.get("source") == "term":
            for ref in group.get("members") or []:
                item = indexed[ref]
                label = item["text"].strip()
                if item.get("codes") or item["kind"] != "grid_item" or label.casefold() not in {"elective", "electives"}:
                    continue
                lo, hi = _hours(item.get("hours"))
                if not lo or lo != hi:
                    continue
                found = [(note, m["rule"]) for note in _item_notes(item, notes)
                         if (m := pattern.fullmatch(note["text"]))]
                if len(found) != 1:
                    continue
                note, rule = found[0]
                source = f"{ref}:elective-rule"
                indexed[source] = {**note, "kind": "rule", "text": rule}
                slots.append({"key": f"{group['key']}:elective:{ref}", "parent": group["key"],
                              "name": label, "path": [*(group.get("path") or []), label],
                              "operator": "choose_credits", "credits_min": lo, "credits_max": hi,
                              "rule": [source], "members": [ref], "export_anchor": _anchor({"members": [ref]}, indexed),
                              "overlay": {"eligible_course_rule_raw": rule, "eligible_pool_complete_flag": 0},
                              "overlay_sources": {"eligible_course_rule_raw": [source], "eligible_pool_complete_flag": [source]}})
        if slots:
            moved = {slot["members"][0] for slot in slots}
            group = {**group, "members": [ref for ref in group["members"] if ref not in moved],
                     "export_anchor": group.get("export_anchor") or _anchor(group, indexed)}
        result.extend([group, *slots])
    return result


def _marked_plan_rules(groups, refs, indexed, notes, known, words):
    """Export constraints on marked plan slots without adding new course occurrences."""
    pattern, pool_slot = words.marked_conditional_pool_course, words.marked_pool_slot
    sequence = words.marked_core_sequence
    if not (sequence or (pattern and pool_slot)):
        return []
    parents = {g["key"]: g for g in groups}
    note_refs = {id(indexed[ref]): ref for ref in refs if indexed[ref]["kind"] == "footnote"}
    scopes = {}
    for group in groups:
        term = parents.get(group.get("parent"), {}) if group.get("source") == "core_choice" else group
        if term.get("source") != "term":
            continue
        for ref in group.get("members") or []:
            slot = indexed[ref]
            if slot["kind"] != "grid_item" or slot.get("codes"):
                continue
            label = " ".join(slot["text"].split())
            for note in _item_notes(slot, notes):
                rule = " ".join(note["text"].split())
                if sequence and words.core_slot and words.core_slot.search(label) and sequence.fullmatch(rule):
                    key = (note_refs[id(note)], "sequence")
                    scopes.setdefault(key, set()).add(term.get("parent"))
                elif pattern and pool_slot and (match := pattern.fullmatch(rule)) and (pool := pool_slot.fullmatch(label)):
                    trigger, target = (" ".join(match[key].split()) for key in ("trigger", "target"))
                    if trigger != target and {trigger, target} <= known and match["group"] in re.findall(r"\d+", pool["groups"]):
                        key = (note_refs[id(note)], "condition")
                        scopes.setdefault(key, set()).add(term["key"])
    existing = [
        " ".join(rule.split())
        for g in groups
        for rule in [((g.get("overlay") or {}).get("requirement_rule_raw") or
                     "\n".join(indexed[ref]["text"] for ref in g.get("rule") or [] if ref in indexed))]
        if rule
    ]
    out = []
    for (ref, kind), possible in scopes.items():
        if len(possible) != 1:
            continue
        parent = next(iter(possible))
        rule = indexed[ref]["text"]
        if parent not in parents or any(" ".join(rule.split()) in text for text in existing):
            continue
        fields = ({"sequence_mandatory_flag": 1, "alternative_path_rule_raw": rule} if kind == "sequence"
                  else {"conditional_requirement_rule_raw": rule})
        out.append({"key": f"{parent}:marked-rule:{ref}", "parent": parent, "path": parents[parent].get("path") or [],
                    "operator": "rule_only", "rule": [ref], "overlay": fields,
                    "overlay_sources": {field: [ref] for field in fields}})
    return out


def _scoped_credit_quotas(groups, indexed, block_text, w):
    """Split different credit quotas if an overlay fused their course levels into an invalid interval."""
    for g in groups:
        overlay = g.get("overlay") or {}
        low, high = [overlay.get(f"eligible_course_level_{edge}") for edge in ("min", "max")]
        if not (w.credit_level_quota and str(low).isdigit() and str(high).isdigit() and int(low) > int(high)):
            yield g
            continue
        sources = g.get("overlay_sources") or {}
        quotas = []
        for b in _src(sources.get("requirement_rule_raw"), indexed)[1]:
            for match in w.credit_level_quota.finditer(" ".join(block_text.get(b, "").split())):
                credit = _hours(match["n"])[0]
                minimum = match["bound"].lower().startswith(("minimum", "at least"))
                text = match[0]
                fields = {"eligible_course_level_min": match["level"], "eligible_course_rule_raw": text}
                if not match["higher"]:
                    fields["eligible_course_level_max"] = match["level"]
                ref = f"item:credit-quota:{b}:{match.start()}"
                indexed[ref] = {"kind": "rule", "text": text, "blocks": [b], "pages": [_page_of(b)]}
                quotas.append({"key": f'quota:{g["key"]}:{ref}', "parent": g["key"], "path": g.get("path") or [],
                               "operator": "choose_credits", "rule": [ref], "members": [ref],
                               ("credits_min" if minimum else "credits_max"): credit,
                               "overlay": fields, "overlay_sources": {col: [ref] for col in fields}})
        invalid = {"eligible_course_level_min", "eligible_course_level_max"}
        yield {**g, "overlay": {k: v for k, v in overlay.items() if k not in invalid},
               "overlay_sources": {k: v for k, v in sources.items() if k not in invalid}}
        yield from quotas


def _required_award_courses(p, groups, indexed, block_text, known, w):
    """Recover explicit must-complete course mentions at a numbered award's prose occurrence."""
    if not (w.required_course_prose and w.award_overview_opening and w.list_codes):
        return []
    covered = {b for g in groups for ref in (g.get("overlay_sources") or {}).get("requirement_rule_raw") or []
               for b in _src([ref], indexed)[1] if not (g.get("members") or g.get("l4_items"))}
    linked = {b for g in groups for ref in g.get("members") or [] if (indexed.get(ref) or {}).get("codes")
              for b in _src([ref], indexed)[1]}
    linked.update(b for g in groups for item in g.get("l4_items") or [] if item.get("codes") and item.get("source")
                  for b in _src([item["source"]], indexed)[1])
    out = []
    for b in p["blocks"]:
        text = block_text.get(b, "").strip()
        if b not in covered or b in linked or not w.award_overview_opening.match(" ".join(text.split())):
            continue
        for lo, hi in _sentences(text):
            sentence = text[lo:hi].strip()
            line = " ".join(sentence.split())
            match = next((m for rx in w.required_course_prose if (m := rx.search(line))), None)
            if not match:
                continue
            codes = w.list_codes.codes_in(match[0])
            if not codes or not all(code in known for code in codes):
                continue
            ref = f"item:{p['section_id']}:required-clause:{b}:{lo}"
            indexed[ref] = {"kind": "rule", "text": sentence, "codes": codes, "blocks": [b], "pages": [_page_of(b)]}
            out.append({"key": f"required-clause:{b}:{lo}", "operator": "all", "rule": [ref], "members": [ref],
                        "scoped_overview_rule": True})
    return out


def _sequence_substitutions(program, refs, indexed, known, w):
    """A numbered substitution applies to each member of two whole, separately printed sequences."""
    if not (w.sequence_substitution and w.sequence_course_numbers):
        return []
    by_table = {}
    for ref in refs:
        item = indexed[ref]
        if item["kind"] in ("grid_item", "table_item"):
            by_table.setdefault(item.get("table"), []).append(ref)
    out, seen = [], set()
    for ref in refs:
        note = indexed[ref]
        if note["kind"] != "footnote":
            continue
        for lo, hi in _sentences(note["text"]):
            text = note["text"][lo:hi].strip()
            match = w.sequence_substitution.fullmatch(" ".join(text.split()))
            if not match or not all(w.sequence_course_numbers.fullmatch(match[k]) for k in ("listed", "substitute")):
                continue
            scope = note.get("table")
            prefixes = re.compile(r"[A-Z]{2,5}(?= *\d{4})")
            target = set(prefixes.findall(match["listed"]))
            if len(target) != 1:
                continue
            subject = next(iter(target))
            explicit = set(prefixes.findall(match["substitute"]))
            if explicit - {subject}:
                continue
            inferred_name = re.match(r"^([A-Z][a-z]+) ", match["substitute"])
            if not explicit and (not inferred_name or not inferred_name[1].upper().startswith(subject)):
                continue
            listed, alternate = [[f"{subject} {n}" for n in re.findall(r"\d{4}", match[k])] for k in ("listed", "substitute")]
            if not all(c in known for c in listed + alternate) or len(set(listed + alternate)) != 8:
                continue
            base = [i for i in by_table.get(scope, ()) if set(indexed[i].get("codes") or []) & set(listed)]
            if Counter(c for i in base for c in indexed[i]["codes"] if c in listed) != Counter(listed):
                continue
            if not any(set(_table_note_keys(indexed[r])) & set(_table_note_keys(note)) for r in base):
                continue
            signature = (scope, tuple(note["blocks"]), tuple(listed), tuple(alternate))
            if signature in seen:
                continue
            seen.add(signature)
            members = []
            for number, (side, codes) in enumerate((("listed", listed), ("substitute", alternate)), 1):
                k = f"item:{program}:sequence:{ref}:{lo}:{number}"
                indexed[k] = {**note, "text": match[side], "codes": codes, "sequence_bundle": number,
                              "substitution_raw": text, "substitution_source": ref}
                members.append(k)
            for i in base:
                item = indexed[i]
                if not item.get("substitution_raw"):
                    indexed[i] = {**item, "substitution_raw": text, "substitution_source": ref}
            fields = {"bundle_selection_rule_raw": text, "substitution_rule_raw": text}
            out.append({"key": f"sequence:{ref}:{lo}", "operator": "one_of", "rule": [ref], "members": members,
                        "overlay": fields, "overlay_sources": {col: [ref] for col in fields}})
    return out


def _detach_sequence_overlays(groups, substitution_groups):
    """Whole-sequence rules belong to the matched course rows and bundle, not unrelated term rows."""
    field = "substitution_rule_raw"
    rules = {" ".join(g["overlay"][field].split()) for g in substitution_groups}
    for group in groups:
        overlay = group.get("overlay") or {}
        value = overlay.get(field)
        if value:
            text = " ".join(value.split())
            for rule in rules:
                if text.startswith(rule):
                    remainder = text[len(rule):].strip()
                    advisor_only = re.fullmatch(r"(?i)see (?:an? |your )?advisor(?: for details)?[.]?", remainder)
                    revised = dict(overlay)
                    sources = dict(group.get("overlay_sources") or {})
                    if remainder and not advisor_only:
                        revised[field] = remainder
                    else:
                        revised.pop(field, None)
                        sources.pop(field, None)
                    group = {**group, "overlay": revised, "overlay_sources": sources}
                    break
        yield group


def _conditional_plan_years(program, block_text, cue):
    """Return a course-completion condition only for the printed year it names."""
    conditions = {}
    if cue:
        for b in program["blocks"]:
            text = block_text.get(b, "")
            for lo, hi in _sentences(text):
                sentence = text[lo:hi].strip()
                match = cue.match(" ".join(sentence.split()))
                if match:
                    conditions.setdefault(match["year"].casefold(), []).append((sentence, b))
    return conditions


def _thesis_table_tracks(program, groups, indexed, degree, block_text, w):
    """Scope both explicitly printed curricula to their theses or non-thesis option."""
    if not w.thesis_table_heading:
        return groups, []
    name = w.dash.split(program["title"], maxsplit=1)[0]
    heads = []
    for b in program["blocks"]:
        text = " ".join(block_text.get(b, "").split())
        match = w.thesis_table_heading.fullmatch(text)
        if match and match["name"].casefold() == name.casefold() and _award_id(match["award"]) == _award_id(program.get("award") or ""):
            heads.append((b, text, match["option"], bool(match["non"])))
    if len(heads) != 2 or heads[0][3] == heads[1][3]:
        return groups, []
    scopes = {}
    for g in groups:
        if g.get("source") != "table" or g.get("parent"):
            continue
        page, anchor = _anchor(g, indexed)
        before = [i for i, (b, *_) in enumerate(heads) if b <= anchor and page == _page_of(b)]
        if before:
            index = before[-1]
            if index in scopes.values():
                return groups, []
            scopes[g["key"]] = index
    if len(scopes) != 2:
        return groups, []
    result = []
    for g in groups:
        index = scopes.get(g["key"], scopes.get(g.get("parent")))
        if index is None:
            result.append(g)
            continue
        scopes[g["key"]] = index
        block, text, track, _ = heads[index]
        fields = {"group_track_ids": [f"{degree}:track:{pipeline.slug(track)}"], "group_track_rule_raw": text}
        cites = {col: [block] for col in fields}
        if not g.get("parent"):
            fields["alternative_path_rule_raw"] = "\n".join(h[1] for h in heads)
            cites["alternative_path_rule_raw"] = [h[0] for h in heads]
        result.append({**g, "path": [text, *(g.get("path") or [])[1:]], "printed_option": track,
                       "overlay": {**(g.get("overlay") or {}), **fields},
                       "overlay_sources": {**(g.get("overlay_sources") or {}), **cites}})
    return result, [(heading[2], heading[0]) for heading in heads]


def _course_condition(item, code, notes, block_text, w):
    """A uniquely marked table footnote may make an otherwise required course conditional."""
    if not item or not code or not w.course_if_missing:
        return "", [], False
    conditions = {}
    for note in _item_notes(item, notes):
        raw = note.get("text") or ""
        sole_code = {m[0] for m in note.get("mentions") or [] if m} == {code}
        for start, end in _sentences(raw):
            sentence = raw[start:end].strip()
            experience = w.marked_experience_applicability
            if experience and (qualifier := experience.fullmatch(" ".join(sentence.split()))):
                title = r"\s+".join(map(re.escape, qualifier["title"].split()))
                if re.fullmatch(rf"{_code_rx(code)}\s+{title}", " ".join(item["text"].split()), re.I):
                    blocks = blocks_naming(note.get("blocks") or [], block_text, " ".join(sentence.split()))
                    if blocks:
                        conditions[sentence] = (blocks, False)
                continue
            match = w.course_if_missing.search(sentence)
            default_scope = match and (not (match.start() or match["waiver"]) or _printed(code, sentence))
            if default_scope:
                blocks = blocks_naming(note.get("blocks") or [], block_text, " ".join(sentence.split()))
                if blocks:
                    conditions[sentence] = (blocks, bool(match["equivalents"] or match["waiver"]))
                continue
            for clause in re.split(r";\s+", sentence):
                if w.marked_course_condition and w.marked_course_condition.search(clause) and _printed(code, clause):
                    blocks = blocks_naming(note.get("blocks") or [], block_text, " ".join(clause.split()))
                elif sole_code and conditions and w.marked_condition_pronoun and w.marked_condition_pronoun.search(clause):
                    blocks = blocks_naming(note.get("blocks") or [], block_text, " ".join(clause.split()))
                else:
                    continue
                if blocks:
                    conditions[clause] = (blocks, False)
    names = list(dict.fromkeys(b for blocks, _ in conditions.values() for b in blocks))
    return "\n".join(conditions), names, any(e for _, e in conditions.values())


def _merge_condition(prior, footnote):
    if " ".join(footnote.split()) in " ".join(prior.split()):
        return prior
    return "\n".join(text for text in (prior, footnote) if text)


def _printed_list_groups(p, groups, refs, indexed, block_text, w):
    """Recover standalone, explicitly headed course lists that have no requirement table."""
    if not (w.bullet_group or w.credit_list_group):
        return []
    bodies = [(b, block_text.get(b, "").strip()) for b in p["blocks"]]
    covered = {b for k in refs if indexed[k].get("codes") for b in indexed[k].get("blocks") or []}
    covered.update(b for g in groups for item in g.get("l4_items") or [] if item.get("codes") and item.get("source")
                   for b in _src([item["source"]], indexed)[1])
    out = []
    for i, (head, title) in enumerate(bodies):
        heading = w.bullet_group.fullmatch(title) if w.bullet_group else None
        credit_heading = w.credit_list_group.fullmatch(title) if w.credit_list_group else None
        match = heading or credit_heading
        if not match:
            continue
        member_hours = w.bullet_hours.search(title) if heading else None
        group_text = w.bullet_hours.sub("", title) if heading else title
        lo, hi, count = w.list_quantity.quantity({"hours": "", "text": group_text})
        selected = not match["required"] and (credit_heading is not None or count is not None)
        selected |= bool(heading and w.bullet_choice.search(title))
        if selected and count:
            operator = "choose_courses"
        elif selected and lo is not None:
            operator = "choose_credits"
        elif not selected and match["required"] and (lo is not None or member_hours):
            operator = "all"
        else:
            continue
        count = count if operator == "choose_courses" else None
        members = []
        matcher = w.bullet_item.match if heading else w.credit_list_item.fullmatch
        for b, body in bodies[i + 1:]:
            lines = [line.strip() for line in body.splitlines() if line.strip()]
            if not lines or not matcher(lines[0]):
                if credit_heading and lines and w.list_codes.code.match(lines[0]):
                    members = []
                break
            for line in lines:
                item = matcher(line)
                if item:
                    entry = line[item.end():] if heading else item["entry"]
                    codes, mentions = w.list_codes.expand(entry)
                if not item or not w.list_codes.code.match(entry) or len(codes) != 1 or mentions or b in covered:
                    members = []
                    break
                hours = (member_hours["n"] if member_hours else "") if heading else item["hours"]
                members.append({"kind": "table_item", "text": line, "codes": codes, "blocks": [b], "pages": [_page_of(b)],
                                "hours": hours, "order": len(members) + 1})
            if not members:
                break
        if not members or (count is not None and count > len(members)):
            continue
        key = f"bullet:{p['section_id']}:{head}"
        item_prefix = f"item:{p['section_id']}:bullet:{head}"
        rule = f"{item_prefix}:heading"
        indexed[rule] = {"kind": "rule", "text": title, "blocks": [head], "pages": [_page_of(head)]}
        member_keys = [f"{item_prefix}:{item['order']}" for item in members]
        indexed.update(zip(member_keys, members))
        out.append({"key": key, "name": title, "path": [title], "rule": [rule], "members": member_keys,
                    "operator": operator, "credits_min": lo, "credits_max": hi,
                    "count_min": count, "count_max": count, "export_anchor": (_page_of(head), head)})
    return out


def _thesis_option_rules(p, groups, indexed, block_text, known, w):
    """Capture a printed scope-specific thesis alternative, including a resolved bare course number."""
    if not w.scoped_thesis_choice:
        return []
    used = {b for g in groups for ref in g.get("rule") or [] for b in _src([ref], indexed)[1]}
    used.update(b for g in groups for ref in (g.get("overlay_sources") or {}).get("requirement_rule_raw") or []
                for b in _src([ref], indexed)[1])
    out = []
    for b in p["blocks"]:
        text = block_text.get(b, "").strip()
        match = w.scoped_thesis_choice.search(" ".join(text.split()))
        if not match or b in used:
            continue
        codes = pipeline.scoped_alternative_codes(match, w.list_codes)
        if not codes or not all(c in known for c in codes):
            continue
        token = match["credits"].lower()
        credit = int(token) if token.isdigit() else w.list_quantity.words.get(token)
        if credit is None:
            continue
        ref = f"item:{p['section_id']}:thesis:{b}"
        indexed[ref] = {"kind": "rule", "text": text, "codes": codes, "blocks": [b], "pages": [_page_of(b)], "hours": ""}
        out.append({"key": f"thesis:{b}", "operator": "one_of", "rule": [ref], "members": [ref],
                    "credits_min": credit, "credits_max": credit, "scoped_overview_rule": True,
                    "overlay": {"conditional_requirement_rule_raw": text},
                    "overlay_sources": {"conditional_requirement_rule_raw": [ref]}, "condition_all": True})
    if not w.both_option_credit_rule:
        return out
    if not out:
        return out
    for b in p["blocks"]:
        text = block_text.get(b, "").strip()
        if b not in used and w.both_option_credit_rule.search(" ".join(text.split())):
            ref = f"item:{p['section_id']}:option-credits:{b}"
            indexed[ref] = {"kind": "rule", "text": text, "blocks": [b], "pages": [_page_of(b)]}
            out.append({"key": f"option-credits:{b}", "operator": "rule_only", "rule": [ref], "scoped_overview_rule": True})
    return out


def _apply_abm_conditions(program, groups, refs, indexed, block_text, policy, words):
    """Keep campus conditions with the local cap and the substitution note with its marked plan rows."""
    caps = [group for group in groups if group.get("source") == "shared_credit"]
    if policy and len(caps) == 1:
        cap = caps[0]
        progression, performance = [block_text[b].strip() for b in policy]
        local = "\n".join(indexed[ref]["text"] for ref in cap["rule"])
        cap["overlay"] = {**(cap.get("overlay") or {}), "double_counting_allowed_flag": 1,
                          "double_counting_rule_raw": f"{local}\n{performance}",
                          "requirement_condition_raw": f"{progression}\n{performance}",
                          "minimum_grade_raw": performance.split(".", 1)[0] + "."}
        cap["overlay_sources"] = {**(cap.get("overlay_sources") or {}),
                                  "double_counting_rule_raw": [*cap["rule"], policy[1]],
                                  "requirement_condition_raw": list(policy), "minimum_grade_raw": [policy[1]]}
    if not words.abm_marked_substitution:
        return
    notes = [b for b in program["blocks"] if words.abm_marked_substitution.fullmatch(" ".join(block_text.get(b, "").split()))]
    stages = [b for ref in refs if indexed[ref]["kind"] == "plan_heading" for b in indexed[ref]["blocks"]]
    if len(notes) != 1 or len(stages) != 1:
        return
    note, stage = notes[0], stages[0]
    text, marked = block_text[note].strip(), set()
    for ref in refs:
        item = indexed[ref]
        if (item["kind"] == "grid_item" and item.get("year_label", "").casefold() in {"junior", "senior"}
                and item["text"].lstrip().startswith("*") and item.get("blocks")
                and all(note < b < stage for b in item["blocks"])):
            indexed[ref] = {**item, "substitution_raw": text, "substitution_source": note}
            marked.add(ref)
    if marked:
        return note, text, marked


def _abm_substitution_group(groups, indexed, substitution):
    """Give one printed rule to the plan shared by all of its marked items."""
    note, text, marked = substitution
    if len({indexed[ref]["table"] for ref in marked}) != 1:
        return None
    normalized = " ".join(text.split())
    by_key = {g["key"]: g for g in groups}
    plans, scopes, placed = {}, set(), set()
    for group in groups:
        overlay = group.get("overlay") or {}
        rule = overlay.get("requirement_rule_raw") or "\n".join(
            indexed[ref]["text"] for ref in group.get("rule") or [] if ref in indexed)
        if any(normalized in " ".join(value.split()) for value in (rule, overlay.get("substitution_rule_raw") or "",
                                                                    overlay.get("conditional_requirement_rule_raw") or "")):
            return None
        key, parent = group["key"], group.get("parent")
        plans[key] = parent if group.get("source") == "term" else plans.get(parent)
        members = marked.intersection(group.get("members") or ())
        if members:
            placed.update(members)
            scopes.add(plans[key])
    if placed != marked or len(scopes) != 1 or not (parent := by_key.get(next(iter(scopes)))):
        return None
    key = f"{parent['key']}:abm-substitution:{note}"
    return {"key": key, "parent": parent["key"], "path": parent.get("path") or [], "operator": "rule_only",
            "export_anchor": (_page_of(note), note), "overlay": {"requirement_rule_raw": text},
            "overlay_sources": {"requirement_rule_raw": [note]}}


def _requirements(programs, items, groups, keys, courses_by_code, l4, school_id, year, cols, doc_id, labels, w=None,
                  block_text=None, plan=None, block_x=None, option_tracks=None, abm_policy=None):
    """One row per group membership. Core-menu items are counted and not copied onto every program. Evidence rows
    (row key requirement_group_year_id): each model rule column's cited blocks, and the block printing the group's
    heading: the program block nearest before the group's anchor that prints the heading as whole words."""
    by_id = _unit_ids(programs)
    by_prog = {}
    for g in groups:
        by_prog.setdefault(g["program_id"], []).append(g)
    # index within each program, matching the parsers: item:<program_id>:<index>
    refs_by_program, indexed = {}, {}
    for it in items:
        program_id = it.get("program_id")
        refs = refs_by_program.setdefault(program_id, [])
        ref = f"item:{program_id}:{len(refs)}"
        refs.append(ref)
        indexed[ref] = it
    rows, w, evidence, block_text = [], w or _words(), [], block_text or {}
    core = {"core_slot_lines": 0, "core_slot_lines_unresolved": 0, "core_menu_rows": 0, "footnote_option_slots": 0, "footnote_option_rows": 0}
    menus = core_menus(items, block_text or {}, w or _words())
    core_pages = {n for it in items if str(it.get("kind", "")).startswith("core_") for n in it.get("pages") or []}
    core_heads = [(b, {" ".join(t.split()) for t in [txt, *txt.splitlines()]}) for b, txt in sorted((block_text or {}).items())
                  if _page_of(b) in core_pages]
    sy = f"{school_id}:{year}"
    known = set(courses_by_code)
    for p in programs:
        degree = keys[p["section_id"]]
        gs = by_prog.get(p["section_id"], [])
        result = l4.get(by_id[p["section_id"]]) or {}
        gs = _with_l4(gs, result, p["section_id"], indexed)
        gs = _separate_degree_caps(gs, indexed, block_text, p["section_id"], w)
        # Do this after reading the frozen L4 results so their group references stay valid.
        refs = refs_by_program.get(p["section_id"], [])
        stage_tables = {indexed[ref]["table"] for ref in refs if indexed[ref]["kind"] == "plan_heading"}
        gs, grouped_notes = _paired_elective_groups(gs, refs, indexed, known, w)
        abm_substitution = None
        if stage_tables and any(g.get("source") == "replacement_table" for g in gs):
            abm_substitution = _apply_abm_conditions(p, gs, refs, indexed, block_text, abm_policy, w)
        gs = _attach_grid_choices(gs, refs, indexed, w)
        gs = _printed_table_choices(gs, indexed, block_x or {}, w.approved_credit_range)
        gs = _named_selection_members(gs, indexed, known, w.shorthand_credit_list)
        gs = _split_inline_grid_alternatives(gs, indexed, w, menus)
        gs = [*gs, *_printed_list_groups(p, gs, refs, indexed, block_text, w)]
        gs = [*gs, *_thesis_option_rules(p, gs, indexed, block_text, known, w)]
        gs = [*gs, *_required_award_courses(p, gs, indexed, block_text, known, w)]
        gs = list(_scoped_credit_quotas(gs, indexed, block_text, w))
        gs = list(_marked_table_rules(gs, indexed, w))
        gs = [*gs, *_wrapped_course_caps(gs, indexed, block_text, p["blocks"], known, w)]
        sequence = _sequence_substitutions(p["section_id"], refs, indexed, known, w)
        if sequence:
            gs = [*_detach_sequence_overlays(gs, sequence), *sequence]
        gs, printed_tracks = _thesis_table_tracks(p, gs, indexed, degree, block_text, w)
        if printed_tracks and option_tracks is not None:
            option_tracks[degree] = printed_tracks
        year_routes = _conditional_plan_years(p, block_text, w.conditional_plan_year)
        notes = {}
        if (w.course_if_missing or w.marked_credit_waiver or w.marked_residency_clearance or w.marked_outside_elective
                or w.marked_conditional_pool_course or w.marked_core_sequence):
            for ref in refs:
                note = indexed[ref]
                if note["kind"] == "footnote":
                    for key in dict.fromkeys(_table_note_keys(note)):
                        notes.setdefault(key, []).append(note)
        gs = _conditional_table_credits(gs, indexed, notes, w.marked_credit_waiver)
        gs = _outside_elective_slots(gs, indexed, notes, w.marked_outside_elective)
        gs = [*gs, *_marked_plan_rules(gs, refs, indexed, notes, known, w)]
        if abm_substitution and (group := _abm_substitution_group(gs, indexed, abm_substitution)):
            gs.append(group)
        gids, raw_heads = {}, {}
        heads = [(b, {" ".join(t.split()) for t in [block_text.get(b, ""), *block_text.get(b, "").splitlines()]})
                 for b in sorted(p["blocks"])]
        # 'Below is an example curriculum for a student in ...' (ABM pages, parity C3 owner adjudication 12-06): the grid
        # after it shows one student's plan, so its lines are recommended, not required of every student
        plan_at = next((k for k, b in enumerate(p["blocks"]) if w.example_plan and w.example_plan.search(block_text.get(b, ""))), None)
        order_of = {b: k for k, b in enumerate(p["blocks"])}
        for g in gs:
            page, block = g.get("export_anchor") or _anchor(g, indexed)
            if page == "":
                page, block = p["start_page"], (p["blocks"][0] if p["blocks"] else "")
            parent = gids.get(g.get("parent"), "")
            gids[g["key"]] = group_id(degree, doc_id, page, block, g["key"], parent)
            gkey = f"{degree}:{year}|{gids[g['key']]}"
            cited = {col: _src(refs, indexed)[1] for col, refs in (g.get("overlay_sources") or {}).items()
                     if col != "conditional_requirement_rule_raw"}
            if g.get("source") == "shared_credit" and "double_counting_rule_raw" not in cited:
                cited["double_counting_rule_raw"] = _src(g["rule"], indexed)[1]
            head = (g.get("path") or [g.get("name") or ""])[-1]
            member_heads = {indexed[ref].get("subgroup") or "" for ref in g.get("members") or [] if ref in indexed}
            subgroup = next(iter(member_heads)) if len(member_heads) == 1 else ""
            head, sources = _printed_requirement_heading(heads, head, block, g.get("source"), w.numbered_term_word, subgroup)
            raw_heads[g["key"]] = head
            cited["requirement_heading_raw"] = sources
            evidence += _evidence_04(gkey, cited, doc_id)
        emitted, governing = set(), {g.get("parent") for g in gs}
        for g in gs:
            overlay = g.get("overlay") or {}
            bounds = _group_bounds(g, overlay)
            rule_text = overlay.get("requirement_rule_raw") or "\n".join(
                indexed[r]["text"] for r in g.get("rule") or [] if r in indexed)
            rule_pages, rule_blocks = _src((g.get("overlay_sources") or {}).get("requirement_rule_raw") if overlay.get("requirement_rule_raw")
                                           else g.get("rule"), indexed)
            foot = "\n".join(indexed[r]["text"] for r in g.get("prose") or []
                             if r in indexed and indexed[r].get("kind") == "footnote")
            op = overlay.get("requirement_operator") or g.get("operator") or ""
            choice_credit = g.get("single_choice_credit")
            if op != "one_of" or any(bounds[key] != choice_credit for key in BOUNDS[:2]):
                choice_credit = None
            members = list(g.get("members") or [])
            if not members and not g.get("l4_items") and g.get("source") == "selection" and len(g.get("rule") or []) == 1:
                ref = g["rule"][0]
                item = indexed.get(ref)
                if item and item["kind"] == "grid_item" and not item.get("codes") and item["table"] in stage_tables:
                    # The printed slot is both the rule and the item in this term group.
                    members = [ref]
            if not members and g.get("l4_items"):
                members = list(range(len(g["l4_items"])))
            if not members or g.get("keep_rule_row"):
                members = [None, *members]
            prior_condition = overlay.get("conditional_requirement_rule_raw") or ""
            condition_blocks, marked_blocks, substitution_blocks, route_blocks, choice_credit_blocks = [], [], [], [], []
            clearance_blocks = []
            pool = []
            for ref in g.get("members") or []:
                pool.extend((indexed.get(ref) or {}).get("codes") or [])
            for li in g.get("l4_items") or []:   # a model group's members (review 12-06: 19 choice groups had empty pools)
                pool.extend(c for c in li.get("codes") or [] if c not in pool)
            for ref in members:
                it = indexed.get(ref) if isinstance(ref, str) else None
                if isinstance(ref, str):
                    emitted.add(ref)
                l4_item = g["l4_items"][ref] if g.get("l4_items") and isinstance(ref, int) else None
                codes = (it or {}).get("codes") or (l4_item or {}).get("codes") or [None]
                if not codes:
                    codes = [None]
                group_bundle = f"{gids[g['key']]}:bundle" if overlay.get("bundle_selection_rule_raw") else ""   # a group that states a bundle rule
                for code in codes:
                    linked = code if code in known else None
                    text = (it or l4_item or {}).get("text") or ""
                    if it:
                        pages, blocks = _src([ref], indexed)
                    elif l4_item:   # a model item cites its source: an L3 item key or a block id
                        pages, blocks = _src([l4_item.get("source")] if l4_item.get("source") else [], indexed)
                    else:   # a rule-only group: its rule is the requirement
                        pages, blocks = rule_pages, rule_blocks
                    path = g.get("path") or []
                    ikey = item_id(degree, pages[0] if pages else "", blocks[0] if blocks else "", text, path)
                    bundle = bundles(text, [c for c in codes if c], ikey, w).get(code)
                    if (it or {}).get("sequence_bundle"):
                        bundle = f"{gids[g['key']]}:b{it['sequence_bundle']}"
                    condition, cites, equivalents = _course_condition(it, linked, notes, block_text, w)
                    year_route = year_routes.get(((it or {}).get("year_label") or "").casefold(), ())
                    route_text = "\n".join(dict.fromkeys(value for value, _ in year_route))
                    if route_text:
                        condition = _merge_condition(condition, route_text)
                        node_sources = [b for _, b in year_route]
                        cites = list(dict.fromkeys([*cites, *node_sources]))
                        route_blocks.extend(b for b in node_sources if b not in route_blocks)
                    item_foot = foot
                    clearance = ""
                    for note in _item_notes(it, notes):
                        if note.get("text"):
                            item_foot = _merge_condition(item_foot, note["text"])
                            marked_blocks.extend(b for b in note.get("blocks") or [] if b not in marked_blocks)
                            if linked and w.marked_residency_clearance and (match := w.marked_residency_clearance.match(note["text"])):
                                title = r"\s+".join(map(re.escape, match["title"].split()))
                                raw = " ".join(match[0].split())
                                sources = [b for b in note["blocks"] if raw in " ".join(block_text.get(b, "").split())]
                                if len(sources) == 1 and re.fullmatch(rf"{_code_rx(linked)}\s+{title}", " ".join(text.split()), re.I):
                                    clearance = _merge_condition(clearance, match[0])
                                    clearance_blocks.extend(b for b in sources if b not in clearance_blocks)
                    condition_blocks.extend(b for b in cites if b not in condition_blocks)
                    relation = (["restricted_elective"] if g.get("source") == "paired_elective"
                                else _item_rel(op, it, text, codes, w, plan_at, order_of, courses_by_code))
                    fixed_track_slot = (g.get("printed_option") and w.fixed_course_credit_slot
                                        and w.fixed_course_credit_slot.fullmatch(" ".join(text.split())))
                    if linked and not condition and (fixed_track_slot or _required_in_marked_award(linked, item_foot, path, w)):
                        relation = ["individually_required"]
                    if linked and w.item_recommendation and w.item_recommendation.search(" ".join(text.split())):
                        relation = ["recommended_only"]
                    substitution = (it or {}).get("substitution_raw") or ""
                    substitution_source = (it or {}).get("substitution_source")
                    if it and g.get("source") == "replacement_table" and w.replacement_clause:
                        match = w.replacement_clause.search(text)
                        if match:
                            substitution, substitution_source = match.group().rstrip(), ref
                    if (equivalents or substitution) and relation == ["individually_required"]:
                        relation = ["option_in_required_group"]
                    item_hours = (it or {}).get("hours")
                    if choice_credit is not None and it and linked and not item_hours and not (bundle or group_bundle):
                        item_hours = choice_credit
                        choice_credit_blocks = _src(g["rule"], indexed)[1]
                    row = {
                        "link_row_type": "course_membership" if linked else "requirement_only",
                        "school_year_id": sy, "school_id": school_id, "catalog_year": year,
                        "degree_year_id": f"{degree}:{year}", "degree_id": degree,
                        "course_year_id": courses_by_code[linked]["course_year_id"] if linked else "",
                        "course_id": courses_by_code[linked]["course_id"] if linked else "",
                        "requirement_group_id": gids[g["key"]],
                        # an AND bundle's hours are its combined contribution, not each course's (review 12-06)
                        "group_course_credits_counted": "" if bundle else one_decimal(item_hours),
                        "group_relationship_types": relation,
                        "group_link_basis": _basis(it or l4_item or {}),
                        "group_link_resolution_status": ["conditional" if condition or g.get("condition_all") else "resolved"] if linked else [],
                        # rule-text references only (dictionary 17): a printed grid or list line is the requirement itself
                        "course_reference_pdf_pages": [] if it else pages,
                        "course_reference_source_block_ids": [] if it else blocks,
                        "concentration_track_applicability": [] if linked else "",
                        "requirement_pdf_pages": pages,
                        "requirement_source_block_ids": blocks,
                        "requirement_printed_page_labels": [labels.get(n, str(n)) for n in pages],
                        "requirement_group_name": overlay.get("requirement_group_name") or
                                                  (raw_heads[g["key"]] if g.get("source") == "table" else g.get("name") or ""),
                        "requirement_operator": op,
                        "parent_requirement_group_id": gids.get(g.get("parent"), ""),
                        **bounds,
                        "requirement_rule_raw": rule_text,
                        "requirement_footnote_raw": item_foot,
                        "eligible_course_codes": pool if op in ("one_of", "choose_courses", "choose_credits") else "",
                        "group_course_required_flag": "1" if relation == ["individually_required"] and linked and not condition else "",
                        "recommended_academic_year": (it or {}).get("year_number") or "",
                        "recommended_term_number": (it or {}).get("term_number") or "",
                        "recommended_term_label": (it or {}).get("term_label") or "",
                        "recommended_term_credits": g.get("credits_min") if g.get("source") == "term" else "",
                        "group_rule_pdf_pages": rule_pages,
                        "group_rule_source_block_ids": rule_blocks,
                        "group_rule_resolution_status": "resolved" if op else ("unresolved_rule" if rule_text else ""),
                        "noncourse_requirement_raw": "" if linked else text,
                        "requirement_heading_raw": raw_heads[g["key"]],
                        "requirement_item_raw": text,
                        "requirement_item_id": ikey,
                        "requirement_item_order": (it or {}).get("order") or "",
                        "requirement_group_path_raw": [*path[:-1], raw_heads[g["key"]]] if path else [],
                        "group_bundle_id": bundle or group_bundle,
                    }
                    if not row["requirement_item_raw"] and not row["requirement_rule_raw"] and not linked \
                            and g["key"] not in governing and not any(row[k] not in (None, "") for k in BOUNDS):
                        continue   # an empty group is kept when it governs a child or states a bound (review 12-06)
                    row["requirement_group_year_id"] = f"{row['degree_year_id']}|{row['requirement_group_id']}"
                    if linked and g.get("printed_option"):
                        row["_printed_option_track"] = g["printed_option"]
                        row["concentration_track_applicability"] = [g["printed_option"]]
                        if relation == ["individually_required"] and not condition:
                            row["required_in_any_track"] = "1"
                    if substitution:
                        row["substitution_rule_raw"] = substitution
                        substitution_blocks.extend(b for b in _src([substitution_source], indexed)[1]
                                                   if b not in substitution_blocks)
                        if it.get("sequence_bundle"):
                            row["group_link_basis"] = ["rule_derived"]
                    if g.get("scoped_overview_rule"):
                        row["_scoped_overview_rule"] = True
                    if g.get("source") == "shared_credit":
                        row["double_counting_rule_raw"] = overlay.get("double_counting_rule_raw") or "\n".join(indexed[r]["text"] for r in g["rule"])
                    if route_text:
                        row["alternative_path_rule_raw"] = route_text
                    if condition:
                        row["conditional_requirement_rule_raw"] = _merge_condition(prior_condition, condition)
                    if clearance:
                        row["requirement_condition_raw"] = _merge_condition(overlay.get("requirement_condition_raw") or "", clearance)
                    for k, v in overlay.items():
                        if k in cols and k not in row and v not in (None, "", [], {}):
                            row[k] = v
                    rows.append(row)
            if prior_condition:
                overlay_blocks = _src((g.get("overlay_sources") or {}).get("conditional_requirement_rule_raw"), indexed)[1]
                condition_blocks.extend(b for b in overlay_blocks if b not in condition_blocks)
            gkey = f"{degree}:{year}|{gids[g['key']]}"
            evidence += _evidence_04(gkey, {"conditional_requirement_rule_raw": condition_blocks,
                                            "requirement_footnote_raw": marked_blocks,
                                            "requirement_condition_raw": clearance_blocks,
                                            "group_course_credits_counted": choice_credit_blocks,
                                            "substitution_rule_raw": substitution_blocks,
                                            "alternative_path_rule_raw": route_blocks}, doc_id)
        # a curriculum line no group claimed still gets a row, under its own occurrence
        loose = [it for key, it in indexed.items() if key.startswith(f"item:{p['section_id']}:") and key not in emitted
                 and not str(it.get("kind", "")).startswith("core_")]
        for it in loose:
            if it.get("kind") in ("footnote", "total", "term_total", "plan_heading", "replacement_rule", "shared_credit_rule",
                                  "rule", "note", "credited_list_required", "credited_list_minimum"):
                continue
            page = it["pages"][0] if it.get("pages") else p["start_page"]
            block = it["blocks"][0] if it.get("blocks") else ""
            gid = group_id(degree, doc_id, page, block, f"loose:{it.get('order')}:{it.get('text', '')[:40]}", "")
            code = next((c for c in it.get("codes") or [] if c in known), None)
            text = it.get("text") or ""
            evidence += _evidence_04(f"{degree}:{year}|{gid}", {"requirement_heading_raw": _heading_block(heads, it.get("group") or "", block)}, doc_id)
            rows.append({
                "link_row_type": "course_membership" if code else "requirement_only",
                "school_year_id": sy, "school_id": school_id, "catalog_year": year,
                "degree_year_id": f"{degree}:{year}", "degree_id": degree,
                "course_year_id": courses_by_code[code]["course_year_id"] if code else "",
                "course_id": courses_by_code[code]["course_id"] if code else "",
                "requirement_group_year_id": f"{degree}:{year}|{gid}",
                "requirement_group_id": gid,
                "group_course_credits_counted": one_decimal(it.get("hours")),
                "group_link_basis": _basis(it),
                "group_link_resolution_status": ["resolved"] if code else [],
                "concentration_track_applicability": [] if code else "",
                "requirement_pdf_pages": it.get("pages") or [],
                "requirement_source_block_ids": it.get("blocks") or [],
                "requirement_group_name": it.get("group") or "",
                "requirement_item_raw": text,
                "requirement_item_id": item_id(degree, page, block, text, [it.get("group") or ""]),
                "requirement_item_order": it.get("order") or "",
                "requirement_heading_raw": it.get("group") or "",
                "noncourse_requirement_raw": "" if code else text,
                "group_rule_resolution_status": "unresolved_rule",
            })
        crows, cev = _core_rows(p, degree, year, indexed, menus, known, courses_by_code, w, doc_id, labels, core_heads, sy, school_id, core)
        rows += crows
        evidence += cev
        frows, fev = _footnote_rows(p, degree, year, indexed, known, courses_by_code, w, doc_id, labels, sy, school_id, core,
                                    [r for r in rows if r["degree_id"] == degree], heads, grouped_notes)
        rows += frows
        evidence += fev
    by_degree = {keys[p["section_id"]]: p for p in programs}
    certificate_routes = _certificate_coursework_routes(by_degree, block_text, w)
    rows, evidence = route_awards(rows, evidence, plan or {}, by_degree, block_text, w, year, certificate_routes)
    _pair_fields(rows, labels, option_tracks)
    # a pair in an option or track record applies to that option; a course every student of it takes is required in a
    # track (template convention; parity C3 owner adjudication 12-06: 'Wellness Option', 'HORT 3000 ... fixed in this track')
    track_of = {keys[p["section_id"]]: track_name(p["title"], w) for p in programs}
    for r in rows:
        name = track_of.get(r.get("degree_id"))
        if name and r.get("link_row_type") == "course_membership":
            r["concentration_track_applicability"] = [name]
            if r.get("required_for_all_students") == "1":
                r["required_in_any_track"] = "1"
    active_keys = {r["requirement_group_year_id"] for r in rows}
    attached = [e for e in evidence if e["row_key"] in active_keys]
    core["unemitted_group_evidence_rows"] = len(evidence) - len(attached)
    out = [{k: cell(r.get(k, "")) for k in cols} for r in rows]
    return out, core, attached


def _core_rows(p, degree, year, indexed, menus, known, courses_by_code, w, doc_id, labels, core_heads, sy, school_id, core):
    """rule_derived_core_menu rows for one program: its core slot lines ('Core History 1', 'Core Humanities (except
    COMM 1000)') grouped by the menus they name; one group per distinct menu set, one row per menu course (first
    listing only), option_in_required_group, conditional. Returns (rows, evidence)."""
    slots, own = {}, [(k, it) for k, it in indexed.items() if k.startswith(f"item:{p['section_id']}:")]
    notes = {m: it.get("text") or "" for _, it in own if it.get("kind") == "footnote" for m in it.get("footnotes") or []}
    note_blocks = {it.get("text") or "": it.get("blocks") or [] for _, it in own if it.get("kind") == "footnote"}
    for key, it in own:
        text = it.get("text") or ""
        if str(it.get("kind", "")).startswith("core_") or it.get("kind") in ("footnote", "total", "term_total", "note") \
                or not (w.core_slot and w.core_slot.search(text)):
            continue
        # a line naming a course may offer a core menu as its alternative: 'ENVD 2040 ... (or Core Fine Arts)'
        phrases = re.findall(r"(?i)\bor\s+([^()]*\bcore\b[^()]*)", text) if it.get("codes") else [text]
        if not phrases:
            continue
        core["core_slot_lines"] += 1
        its_notes = [notes[m] for m in it.get("footnotes") or [] if m in notes]
        found = False
        for ph in phrases:
            idx, excl = slot_menus(ph, menus, w, known, its_notes)
            if idx:
                found = True
                slots.setdefault((tuple(idx), tuple(excl)), []).append((it, its_notes))
        core["core_slot_lines_unresolved"] += not found
    rows, evidence = [], []
    for (idx, excl), pairs in slots.items():
        its = [it for it, _ in pairs]
        foot = "\n".join(dict.fromkeys(n for _, ns in pairs for n in ns))
        first = its[0]
        gid = group_id(degree, doc_id, first["pages"][0] if first.get("pages") else p["start_page"],
                       first["blocks"][0] if first.get("blocks") else "", "core:" + "|".join(menus[i][1] for i in idx) + ":" + ",".join(excl), "")
        gkey = f"{degree}:{year}|{gid}"
        spages = sorted({n for it in its for n in it.get("pages") or []})
        sblocks = list(dict.fromkeys(b for it in its for b in it.get("blocks") or []))
        listed = [(i, m, c) for i in idx for m in menus[i][2] if m.get("kind") in ("core_table_item", "core_alternative")
                  for c in m.get("codes") or [] if c in known and c not in excl]
        pool = list(dict.fromkeys(c for _, _, c in listed))
        seen, heads = set(), {}
        for i, m, code in listed:
            if code in seen:
                continue
            seen.add(code)
            area, head, _ = menus[i]
            heads.setdefault(i, _heading_block(core_heads, head, (m.get("blocks") or [""])[0]))
            path = [x for x in (area, head, m.get("subgroup") or "") if x]
            text, mp, mb = m.get("text") or "", m.get("pages") or [], m.get("blocks") or []
            ikey = item_id(degree, mp[0] if mp else "", mb[0] if mb else "", text, path)
            pages = sorted(set(spages) | set(mp))
            rows.append({
                "link_row_type": "course_membership", "school_year_id": sy, "school_id": school_id, "catalog_year": year,
                "degree_year_id": f"{degree}:{year}", "degree_id": degree,
                "course_year_id": courses_by_code[code]["course_year_id"], "course_id": courses_by_code[code]["course_id"],
                "requirement_group_year_id": gkey, "requirement_group_id": gid,
                "group_relationship_types": ["option_in_required_group"], "group_link_basis": ["rule_derived_core_menu"],
                "group_link_resolution_status": ["conditional"],
                "course_reference_pdf_pages": mp, "course_reference_source_block_ids": mb,
                "concentration_track_applicability": [],
                "requirement_pdf_pages": pages, "requirement_source_block_ids": sblocks + [b for b in mb if b not in sblocks],
                "requirement_printed_page_labels": [labels.get(n, str(n)) for n in pages],
                "requirement_group_name": first.get("text") or "",
                "eligible_course_codes": pool, "excluded_course_codes": list(excl),
                "requirement_inheritance_source": "university", "requirement_footnote_raw": foot,
                "requirement_heading_raw": head, "requirement_item_raw": text, "requirement_item_id": ikey,
                "requirement_item_order": m.get("order") or "", "requirement_group_path_raw": path,
                "group_bundle_id": bundles(text, m.get("codes") or [], ikey, w).get(code) or "",
            })
            core["core_menu_rows"] += 1
        evidence += _evidence_04(gkey, {"requirement_heading_raw": list(dict.fromkeys(b for bs in heads.values() for b in bs)),
                                        "requirement_group_name": [first["blocks"][0]] if first.get("blocks") else [],
                                        "requirement_footnote_raw": list(dict.fromkeys(b for _, ns in pairs for n in ns for b in note_blocks.get(n, [])))}, doc_id)
    return rows, evidence


def _code_rx(code):
    return r"(?<!\w)" + re.escape(code).replace(r"\ ", r"\s*") + r"(?!\d)"


def _printed(code, text):
    """The code is printed in text, whole or in a short form after a slash ('PHYS 1500/1510')."""
    subject, _, number = code.rpartition(" ")
    return bool(re.search(_code_rx(code), text) or (subject and re.search(rf"(?<!\w){re.escape(subject)}\b", text)
                                                    and re.search(rf"/\s*{re.escape(number)}(?!\d)", text)))


def _sentences(text):
    """(start, end) of each sentence: a period followed by a space, outside parentheses ('(Gene Express. Lab)')."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += ch == "("
        depth -= ch == ")" and depth > 0
        if ch == "." and depth == 0 and text[i + 1:i + 2].isspace():
            out.append((start, i + 1))
            start = i + 1
    return out + [(start, len(text))]


def footnote_options(text, mentions, known, w, slot=""):
    """(options, excluded) a slot's footnote lists: the printed course codes ('Directed Elective I (choose one of the
    following: ANSC 3700, ANSC 4000, ...)'), less the codes after a core_exclusion phrase up to the sentence end. A
    footnote of labelled segments ('(Group II-Plant Sciences): ...') gives a slot naming one label only its segment.
    Only codes that the footnote offers count: in a sentence that opens with a code list, or after an option cue
    (profile footnote_option_cue: 'Select from:', 'one of the following'); a code in advice or a condition ('complete
    HIST 3800 before ...', 'may be substituted for INSY 3600') stays out."""
    codes = [m[0] for m in mentions or [] if m and m[0] in known]
    segs = list(w.footnote_segment.finditer(text)) if w.footnote_segment else []
    mine = [m["id"] for m in w.footnote_segment.finditer(slot + ":")] if segs else []
    hit = [k for k, m in enumerate(segs) if len(mine) == 1 and m["id"] == mine[0]]
    if len(segs) > 1 and len(hit) == 1:
        part = text[segs[hit[0]].start():segs[hit[0] + 1].start() if hit[0] + 1 < len(segs) else len(text)]
        codes = [c for c in codes if _printed(c, part)]
    if w.footnote_cue:   # an option is offered by a list or after a cue; a code in advice is no option ('complete HIST 3800 before')
        spans = []
        for a, b in _sentences(text):
            sent = text[a:b]
            m = w.footnote_cue.search(sent)
            if any(re.match(r"[\W_]*" + _code_rx(c), sent) for c in codes):
                spans.append((a, b))
            elif m:
                spans.append((a + m.end(), b))
            k = w.footnote_counts.search(sent) if w.footnote_counts else None
            if k:   # 'Basic Soil Science (CSES 2040) may also be counted as a professional elective': the codes before it
                spans.append((a, a + k.start()))
        codes = [c for c in codes if any(_printed(c, text[a:b]) for a, b in spans)]
    excluded = []
    for m in (w.core_exclusion.finditer(text) if w.core_exclusion else []):
        tail = re.split(r"[.;)]", text[m.end():])[0]
        excluded += [c for c in codes if re.search(rf"(?<!\w){re.escape(c)}(?!\d)", tail)]
    return [c for c in dict.fromkeys(codes) if c not in excluded], list(dict.fromkeys(excluded))


def _paired_elective_groups(groups, refs, indexed, known, words):
    """A marked requirement chooses one course from each named menu, with no allocation to a specific term."""
    consumed, replacements, removed = set(), [], set()
    if not words.paired_elective_intro or not words.paired_elective_heading:
        return groups, consumed
    child_parents = {g.get("parent") for g in groups}
    for ref in refs:
        note = indexed[ref]
        if note["kind"] != "footnote":
            continue
        text = " ".join(note["text"].split())
        intro = words.paired_elective_intro.match(text)
        heads = list(words.paired_elective_heading.finditer(text))
        if (not intro or len(heads) != 2 or heads[0].start() != intro.end()
                or [h["id"] for h in heads] != [intro["first"], intro["second"]] or heads[0]["id"] == heads[1]["id"]):
            continue
        markers = set(_table_note_keys(note))
        slots = [indexed[key] for key in refs if indexed[key]["kind"] == "grid_item" and not indexed[key].get("codes")
                 and markers.intersection(_table_note_keys(indexed[key])) and re.search(r"\belective\b", indexed[key]["text"], re.I)]
        if (len(slots) != 2 or slots[0]["text"].casefold() != slots[1]["text"].casefold()
                or not slots[0].get("group") or slots[0]["group"] != slots[1].get("group")):
            continue
        menus = []
        for i, head in enumerate(heads):
            list_end = heads[i + 1].start() if i == 0 else len(text)
            body = text[head.end():list_end].strip()
            codes = words.list_codes.codes_in(body)
            tail = words.list_codes.code_list.sub("", body)
            if (len(codes) < 2 or not re.fullmatch(r"(?:\s|,|\bor\b)*", tail, re.I)
                    or any(not _printed(code, body) for code in codes)):
                break
            menus.append((head.group(), text[head.start():list_end].strip(), codes))
        if len(menus) != 2:
            continue
        members = [code for _, _, codes in menus for code in codes]
        if len(members) != len(set(members)) or not set(members) <= known:
            continue
        overlays = [g for g in groups if any(it.get("source") == ref for it in g.get("l4_items") or [])]
        if any(g["key"] in child_parents or len(g["l4_items"]) != 1 or set(g["l4_items"][0]["codes"]) != set(members)
               or set(g.get("overlay") or {}) - {"requirement_operator", "requirement_rule_raw"} for g in overlays):
            continue
        parent = f"paired-elective:{ref}"
        title = slots[0]["text"]
        plan_heading = slots[0]["group"]
        replacements.append({"key": parent, "name": title, "path": [plan_heading], "rule": [ref], "operator": "all"})
        for i, (heading, rule, codes) in enumerate(menus, 1):
            key = f"{parent}:{i}"
            rule_ref = f"{ref}:menu:{i}:rule"
            indexed[rule_ref] = {**note, "kind": "rule", "text": rule}
            item_refs = [f"{ref}:menu:{i}:{j}" for j in range(len(codes))]
            for item_ref, code in zip(item_refs, codes):
                indexed[item_ref] = {**note, "kind": "table_item", "text": code, "codes": [code], "footnotes": []}
            replacements.append({"key": key, "parent": parent, "path": [plan_heading, title, heading], "name": heading,
                                 "rule": [rule_ref], "members": item_refs, "source": "paired_elective",
                                 "operator": "one_of", "count_min": 1, "count_max": 1})
        consumed.add(ref)
        removed.update(g["key"] for g in overlays)
    return [*(g for g in groups if g["key"] not in removed), *replacements], consumed


def _footnote_rows(p, degree, year, indexed, known, courses_by_code, w, doc_id, labels, sy, school_id, core, prog_rows,
                   heads=(), grouped_notes=frozenset()):
    """Course options a slot's footnote prints (parity C3 12-06: 147 slots; neither L3 nor L4 linked them): a curriculum
    line without a course code ('Directed Electives I', marker 1) whose marker footnote lists course codes gets its own
    group under the line's group, one row per listed course, option_in_required_group, directly_listed (the codes
    are printed in the program's own text). Core slot lines are the core-menu expansion's. Returns (rows, evidence)."""
    own = [(k, it) for k, it in indexed.items() if k.startswith(f"item:{p['section_id']}:")]
    notes = {m: it for key, it in own if it.get("kind") == "footnote" and key not in grouped_notes for m in it.get("footnotes") or []}
    named = {}
    for key, note in own:
        if key in grouped_notes or not w.named_footnote_options or note.get("kind") != "footnote" or not note.get("footnotes"):
            continue
        match = w.named_footnote_options.match(note.get("text") or "")
        if match and note.get("table"):
            title = " ".join(match["slot"].casefold().split())
            named.setdefault((note["table"], title), []).append(note)
    rows, evidence = [], []
    for key, it in own:
        text = it.get("text") or ""
        if str(it.get("kind", "")).startswith("core_") or it.get("kind") in ("footnote", "total", "term_total", "note", "rule") \
                or it.get("codes") or (w.core_slot and w.core_slot.search(text)):
            continue
        fns = [notes[m] for m in it.get("footnotes") or [] if m in notes]
        if not it.get("footnotes"):
            matching = named.get((it.get("table"), " ".join(text.casefold().split())), [])
            fns = matching if len(matching) == 1 else []
        pool, excl = [], []
        for n in fns:
            got, ex = footnote_options(n.get("text") or "", n.get("mentions"), known, w, text)
            pool += [c for c in got if c not in pool]
            excl += [c for c in ex if c not in excl]
        if not pool:
            continue
        block = (it.get("blocks") or [""])[0]
        same = [r for r in prog_rows if r.get("requirement_item_raw") == text and block in (r.get("requirement_source_block_ids") or [])]
        # the slot's own occurrence: Fall and Spring cells can share text and block (p.208), the item order cannot
        parent = next((r["requirement_group_id"] for r in same if str(r.get("requirement_item_order")) == str(it.get("order"))),
                      same[0]["requirement_group_id"] if same else "")
        gid = group_id(degree, doc_id, (it.get("pages") or [p["start_page"]])[0], block, f"footnote:{key}", parent)
        gkey = f"{degree}:{year}|{gid}"
        fblocks = list(dict.fromkeys(b for n in fns for b in n.get("blocks") or []))
        fpages = sorted({n2 for n in fns for n2 in n.get("pages") or []})
        pages = sorted(set(it.get("pages") or []) | set(fpages))
        foot = "\n".join(dict.fromkeys(n.get("text") or "" for n in fns))
        path = [x for x in (it.get("group") or "", text) if x]
        for code in pool:
            rows.append({
                "link_row_type": "course_membership", "school_year_id": sy, "school_id": school_id, "catalog_year": year,
                "degree_year_id": f"{degree}:{year}", "degree_id": degree,
                "course_year_id": courses_by_code[code]["course_year_id"], "course_id": courses_by_code[code]["course_id"],
                "requirement_group_year_id": gkey, "requirement_group_id": gid, "parent_requirement_group_id": parent,
                "group_relationship_types": ["option_in_required_group"], "group_link_basis": ["directly_listed"],
                "group_link_resolution_status": ["resolved"],
                "course_reference_pdf_pages": fpages, "course_reference_source_block_ids": fblocks,
                "concentration_track_applicability": [],
                "requirement_pdf_pages": pages, "requirement_source_block_ids": (it.get("blocks") or []) + [b for b in fblocks if b not in (it.get("blocks") or [])],
                "requirement_printed_page_labels": [labels.get(n, str(n)) for n in pages],
                "requirement_group_name": text,   # operator not stated reliably ('POLI 1090 and POLI 3120/POLI 3090'): left blank
                "eligible_course_codes": pool, "excluded_course_codes": excl,
                "requirement_footnote_raw": foot, "requirement_heading_raw": it.get("group") or "",
                "requirement_item_raw": text, "requirement_item_id": item_id(degree, (it.get("pages") or [""])[0], block, text, path),
                "requirement_item_order": it.get("order") or "", "requirement_group_path_raw": path,
                "recommended_academic_year": it.get("year_number") or "", "recommended_term_number": it.get("term_number") or "",
                "recommended_term_label": it.get("term_label") or "",
            })
            core["footnote_option_rows"] = core.get("footnote_option_rows", 0) + 1
        core["footnote_option_slots"] = core.get("footnote_option_slots", 0) + 1
        evidence += _evidence_04(gkey, {"requirement_group_name": it.get("blocks") or [], "requirement_footnote_raw": fblocks,
                                        "requirement_heading_raw": _heading_block(heads, it.get("group") or "", block)}, doc_id)
    return rows, evidence


def _printed_requirement_heading(heads, head, anchor, source, term_word, subgroup=""):
    """Use a printed table subgroup or column heading instead of a carried or derived label."""
    if source == "table" and subgroup and (cited := _heading_block(heads, subgroup, anchor)):
        return subgroup, cited
    cited = _heading_block(heads, head, anchor)
    if not cited and source == "term" and term_word and re.fullmatch(rf"{re.escape(term_word)}\s+\d+", head):
        term_cites = _heading_block([(b, {term_word}) for b, lines in heads if term_word in lines], term_word, anchor)
        if term_cites:
            return term_word, term_cites
    return head, cited


def _heading_block(heads, head, anchor):
    """[block id] printing the heading: among (block id, normalized whole text and lines) in order, the block nearest
    before the anchor that prints it as whole words (a table header prints several headings on one line), else the
    first one; [] if none does."""
    head = " ".join((head or "").split())
    if not head:
        return []
    word = re.compile(rf"(?<!\w){re.escape(head)}(?!\w)")
    hits = [b for b, lines in heads if any(word.search(t) for t in lines)]
    if not hits:
        return []
    return [([b for b in hits if b <= anchor] or hits)[-1 if anchor else 0]]


def _evidence_04(row_key, cited, doc_id):
    return [{"table": "04", "row_key": row_key, "column": col, "source_document_id": doc_id, "pdf_page": _page_of(b),
             "source_block_id": b, "char_start": "", "char_end": "", "occurrence": i + 1, "selected": 1}
            for col, bids in cited.items() for i, b in enumerate(bids)]


def _segment_evidence(row_key, record, text, spans, doc_id):
    """03 evidence for an L4 course record's text fields: each cited segment of the description, cut at the spans'
    edges, as a source block with its own character offsets."""
    if not record or record.get("error") or not text:
        return []
    segs, out = segments(text), []
    for col, ids in (record.get("segments") or {}).items():
        if not (record.get("fields") or {}).get(col):
            continue
        k = 0
        for i in ids:
            if not 1 <= i <= len(segs):
                continue
            a, b = segs[i - 1]
            for s in spans:
                lo, hi = max(a, s["start"]), min(b, s["end"])
                if lo < hi and "source_start" in s:
                    k += 1
                    out.append({"table": "03", "row_key": row_key, "column": col, "source_document_id": doc_id,
                                "pdf_page": s.get("pdf_page", ""), "source_block_id": s["source_block_id"],
                                "char_start": s["source_start"] + lo - s["start"], "char_end": s["source_start"] + hi - s["start"],
                                "occurrence": k, "selected": 1})
    return out


def _required_program_experience(program_rows, requirement_rows, course_rows, block_text, pattern, doc_id,
                                 qualifier=None, requirement_evidence=()):
    """Recover the printed experiential item together with any matching, evidenced applicability."""
    if not pattern:
        return []
    courses = {r["course_id"]: r["course_code_raw"] for r in course_rows if pattern.search(r["course_title_raw"])}
    by_degree, condition_refs = {}, {}
    if qualifier:
        for e in requirement_evidence:
            if e["column"] == "conditional_requirement_rule_raw":
                condition_refs.setdefault(e["row_key"], []).append(e["source_block_id"])
    for r in requirement_rows:
        code = courses.get(r["course_id"])
        if not code:
            continue
        line = r["requirement_item_raw"]
        if not pattern.search(line) or not _printed(code, line):
            continue
        qualified = r.get("conditional_requirement_rule_raw", "")
        flat_condition = " ".join(qualified.split())
        if (qualifier and qualifier.fullmatch(flat_condition) and r.get("requirement_group_year_id") in condition_refs
                and "conditional" in json.loads(r.get("group_link_resolution_status") or "[]")):
            cites = blocks_naming(condition_refs[r["requirement_group_year_id"]], block_text, flat_condition)
        else:
            cites = []
        if not cites and (r["required_for_all_students"] != "1" or r["group_course_required_flag"] != "1"):
            continue
        for block in json.loads(r["requirement_source_block_ids"] or "[]"):
            printed = block_text.get(block, "").strip()
            full = " ".join(printed.split())
            start = " ".join(line.split())
            if not re.fullmatch(re.escape(start) + r"(?: \d+(?:\.\d+)?)?", full):
                continue
            sources = by_degree.setdefault(r["degree_id"], {})
            sources[block] = printed
            sources.update(dict.fromkeys(cites, qualified))
    evidence = []
    for row in program_rows:
        entries = by_degree.get(row["degree_id"]) or {}
        field = "stated_experiential_requirement_raw"
        if not entries or row[field]:
            continue
        selected = sorted(entries)
        row[field] = "\n".join(dict.fromkeys(entries[b] for b in selected))
        evidence += [{**e, "table": "02"} for e in _evidence_04(row["degree_year_id"], {field: selected}, doc_id)]
    return evidence


def _slot_note_override(group, sources, indexed, program_id):
    """Detect an operator override supported only by a numbered note for a different slot or a subset."""
    rules = [indexed.get(ref, {}) for ref in sources.get("requirement_rule_raw") or []]
    if not rules or any(note.get("kind") != "footnote" for note in rules):
        return False
    marked = {key for note in rules for key in _table_note_keys(note)}
    owners = {ref for ref, item in indexed.items() if ref.startswith(f"item:{program_id}:")
              and item.get("kind") != "footnote" and marked.intersection(_table_note_keys(item))}
    members = set((group.get("members") or []) + (group.get("rule") or []))
    return bool(owners and members and not members <= owners)


def _with_l4(groups, result, program_id, indexed):
    """Copy prose values onto the L3 group they name, and keep new prose groups. A failed unit keeps its L3 groups."""
    glist = ((result or {}).get("fields") or {}).get("groups") if not (result or {}).get("error") else None
    if not glist:
        return groups
    by = {g["key"]: g for g in groups}
    order = {g["key"]: i for i, g in enumerate(groups)}
    out = [dict(g) for g in groups]
    n = 0
    for g in glist:
        if g.get("l3") and g["l3"] in by:
            target = out[order[g["l3"]]]
            fields, sources = g.get("fields") or {}, g.get("sources") or {}
            if "requirement_operator" in (g.get("l3_values") or {}) and _slot_note_override(target, sources, indexed, program_id):
                scoped = {"requirement_operator", "requirement_rule_raw", *BOUNDS}
                fields = {k: v for k, v in fields.items() if k not in scoped}
                sources = {k: v for k, v in sources.items() if k not in scoped}
            target["overlay"] = fields
            target["overlay_sources"] = sources
        elif not g.get("l3"):
            n += 1
            out.append({"key": f"{program_id}:{g.get('key') or f'N{n}'}", "program_id": program_id, "source": "prose",
                        "overlay_sources": g.get("sources") or {},
                        "name": (g.get("fields") or {}).get("requirement_group_name") or "",
                        "path": g.get("path") or [], "parent": g.get("parent"), "operator": None,
                        "credits_min": None, "credits_max": None, "count_min": None, "count_max": None,
                        "rule": [], "members": [], "prose": [], "overlay": g.get("fields") or {},
                        "l4_items": g.get("items") or []})
    # parents of new groups are the model's keys: G<n> (the n-th L3 group) or N<n> (an earlier new group)
    gkeys = {f"G{i}": g["key"] for i, g in enumerate(groups, 1)}
    for g in out[len(groups):]:
        parent = g.get("parent")
        if isinstance(parent, str) and re.fullmatch(r"G\d+", parent):
            g["parent"] = gkeys.get(parent)
        elif isinstance(parent, str) and re.fullmatch(r"N\d+", parent):
            g["parent"] = f"{program_id}:{parent}"
    return out


def _pair_fields(rows, labels, option_tracks=None):
    """Fields the schema scopes to the program-course pair, filled after every membership of the pair is known."""
    groups = {}
    for r in rows:
        if r.get("link_row_type") != "course_membership" or not r.get("course_id"):
            r["group_membership_scope_status"] = ""
            continue
        groups.setdefault((r["degree_id"], r["course_id"]), []).append(r)
    for rs in groups.values():
        gids, rel, basis, status, pages, blocks, bund = [], [], [], [], [], [], []
        credits = []
        for r in rs:
            if r["requirement_group_id"] not in gids:
                gids.append(r["requirement_group_id"])
            for bucket, key in ((rel, "group_relationship_types"), (basis, "group_link_basis"), (status, "group_link_resolution_status")):
                for x in r.get(key) or []:
                    if x not in bucket:
                        bucket.append(x)
            if r.get("group_bundle_id") and r["group_bundle_id"] not in bund:
                bund.append(r["group_bundle_id"])
            for p in r.get("requirement_pdf_pages") or []:
                if p not in pages:
                    pages.append(p)
            for b in r.get("requirement_source_block_ids") or []:
                if b not in blocks:
                    blocks.append(b)
            if r.get("group_course_credits_counted"):
                credits.append({"requirement_group_id": r["requirement_group_id"], "credits": float(r["group_course_credits_counted"])})
        scope = "single_group_pair" if len(gids) == 1 else "multi_group_pair_unallocated"
        pages.sort()
        printed_pages = [labels.get(page, str(page)) for page in pages]
        unconditional = [r for r in rs if "individually_required" in (r.get("group_relationship_types") or [])
                         and "conditional" not in (r.get("group_link_resolution_status") or [])]
        required_tracks = {r.get("_printed_option_track") for r in unconditional}
        printed_tracks = {name for name, _ in (option_tracks or {}).get(rs[0]["degree_id"], ())}
        universal = None in required_tracks or bool(printed_tracks and printed_tracks <= required_tracks)
        everyone = "1" if universal else ("0" if rel or "conditional" in status else "")
        scoped = any(r.get("_printed_option_track") for r in rs)
        applicable = list(dict.fromkeys(track for r in rs for track in r.get("concentration_track_applicability") or []))
        required_track = "1" if any(r.get("required_in_any_track") == "1" for r in rs) else ""
        for r in rs:
            if scoped:
                r["concentration_track_applicability"] = applicable
                r["required_in_any_track"] = required_track
            r["source_pair_group_count"] = len(gids)
            r["group_membership_scope_status"] = scope
            r["requirement_group_ids"] = gids
            r["relationship_types"] = rel
            r["link_basis"] = basis
            r["link_resolution_status"] = status
            r["requirement_pdf_pages"] = pages
            r["requirement_printed_page_labels"] = printed_pages
            r["requirement_source_block_ids"] = blocks
            r["credits_counted_toward_requirements"] = credits
            r["requirement_bundle_ids"] = bund
            r["required_for_all_students"] = everyone


def _university(meta, l4, cols, doc_id, facts=None, fact_cfg=None, block_text=None):
    school, year = meta.get("school") or "", meta.get("year") or ""
    school_id = pipeline.slug(school) if school else ""
    fields = {
        "school_year_id": f"{school_id}:{year}" if school_id and year else "",
        "school_id": school_id, "catalog_year": year,
        "school_name_raw": school, "school_name_standardized": school,
        "school_id_origin": "deterministic_derived" if school_id else "",
        "source_document_id": doc_id,
    }
    if year and re.fullmatch(r"\d{4}-\d{4}", year):
        a, b = year.split("-")
        fields["catalog_start_year"] = int(a)
        fields["catalog_end_year"] = int(b)
    if l4:
        from .l4 import merge_university
        merged = merge_university(l4)
        for k, v in (merged.get("fields") or {}).items():
            if v not in (None, "", [], {}):
                fields[k] = v
        blocks = merged.get("blocks") or {}
    else:
        blocks = {}
    fact_cfg, block_text = fact_cfg or {}, block_text or {}
    for col, (value, refs) in (facts or {}).items():
        if col == "university_graduation_requirements_raw" and blocks.get(col):
            refs = sorted(set(refs) | set(blocks[col]))
            value = "\n".join(block_text[b].strip() for b in refs if b in block_text)
        fields[col], blocks[col] = value, refs
    if fact_cfg.get("document_alias") and isinstance(fields.get("institution_alternate_names"), list):
        aliases = fields["institution_alternate_names"]
        fields["institution_alternate_names"] = [a for a in aliases if not re.search(fact_cfg["document_alias"], a)]
        if not fields["institution_alternate_names"]:
            blocks.pop("institution_alternate_names", None)
    campus = fields.get("institution_campus_name")
    if campus and fact_cfg.get("campus_sentence") and re.search(fact_cfg["campus_sentence"], campus):
        fields.pop("institution_campus_name")
        blocks.pop("institution_campus_name", None)
    row = {k: cell(fields.get(k, "")) for k in cols}
    evidence = []
    for col, bids in blocks.items():
        for i, b in enumerate(bids or []):
            evidence.append({"table": "01", "row_key": fields.get("school_year_id", ""), "column": col,
                             "source_document_id": doc_id, "pdf_page": _page_of(b), "source_block_id": b,
                             "char_start": "", "char_end": "", "occurrence": i + 1, "selected": 1})
    return row, evidence


def document_id(meta):
    pdf = Path(meta.get("pdf") or "catalog")
    return pipeline.slug(pdf.stem)


def _department_program_title(text, w):
    parts = w.dash.split(" ".join(text.split()))
    name = " ".join(parts[:-1] or parts).lower()
    award = re.sub(r"\([^()]*\)", "", parts[-1]) if len(parts) > 1 else ""
    ids = {_award_id(term) for term in re.split(r"[,/]", award)} - {""}
    return name, {w.award_aliases.get(value, value) for value in ids}


def _department_list_blocks(program, parent_blocks, block_text, w, *, exact_only=False):
    """Find the shared record's program-list evidence for a nested program."""
    def name_words(name):
        return set(re.findall(r"[a-z]{5,}", name)) - w.unit_match_stopwords

    want, awards = _department_program_title(program["title"], w)
    wanted_words = name_words(want)
    exact, candidates = [], []
    for block in parent_blocks:
        for raw in block_text.get(block, "").split("•")[1:]:
            ref = w.page_ref.search(raw) if w.page_ref else None
            entry, listed_awards = _department_program_title(w.page_ref.sub("", raw) if ref else raw, w)
            same_page = bool(ref and int(ref["page"]) == program["start_page"])
            same_award = bool(listed_awards & awards)
            if listed_awards and awards and not same_award:
                continue
            if entry == want or entry.startswith(want + " ("):
                exact.append(((entry == want, same_page, same_award), block))
            elif not exact_only and same_page and (same_award or not listed_awards):
                shared = name_words(entry) & wanted_words
                if shared:
                    candidates.append((block, shared))
    if exact:
        return [max(exact, key=lambda match: match[0])[1]]
    if exact_only:
        return []
    best = max((len(shared) for _, shared in candidates), default=0)
    winners = [(block, shared) for block, shared in candidates if len(shared) == best]
    if len(winners) == 1:
        return [winners[0][0]]
    if len(winners) > 1 and re.search(r"\bor\b", want):
        # A combined program title can list alternatives that each appear as their own entry on the same page.
        counts = Counter(word for _, shared in winners for word in shared)
        alternatives = [name_words(part) for part in re.split(r",|\bor\b", want.rsplit(":", 1)[-1]) if part.strip()]
        matches = [[i for i, (_, shared) in enumerate(winners) if any(counts[word] == 1 for word in shared & terms)]
                   for terms in alternatives]
        if all(len(match) == 1 for match in matches) and len({match[0] for match in matches}) == len(matches) == len(winners):
            return list(dict.fromkeys(block for block, _ in winners))
    return []


def build(det_run, l4_run=None):
    """Return the tables, evidence and report. L4 directories are applied in their supplied order."""
    det = Path(det_run)
    l4_dirs = [Path(l4_run)] if isinstance(l4_run, (str, PathLike)) else [Path(d) for d in (l4_run or [])]
    meta = json.loads((det / "run.json").read_text(encoding="utf-8"))
    profile = pipeline.load_profile(meta.get("profile") or "default")
    w = _words(profile)
    doc = document_id(meta)
    courses = _jsonl(det / "courses.jsonl")
    programs = [_printed_awards(p, w) for p in _jsonl(det / "programs.jsonl")]
    items = _jsonl(det / "req_items.jsonl")
    groups = _jsonl(det / "groups.jsonl")
    by_code = {c["fields"]["course_code_raw"]: c["fields"] for c in courses if c["fields"].get("course_code_raw")}
    items_by = {}
    for it in items:
        items_by.setdefault(it.get("program_id"), []).append(it)
    l4_result, stale_units = _assembly_results(det, l4_dirs)
    l4_course, l4_program = l4_result["course"], l4_result["program"]
    l4_req, l4_uni = l4_result["requirements"], l4_result["university"]
    from .l4 import merge_overviews, overview_map
    has_secs = (det / "sections.json").exists()
    umap = overview_map(det, programs) if has_secs else {}
    sections = json.loads((det / "sections.json").read_text(encoding="utf-8")) if has_secs else []
    titles = {x["id"]: x["title"] for x in sections}
    # a program under a shared record ('Horticulture — MS' under 'Horticulture — MS, MAg, PhD') takes that record's
    # department when it matched the same college (owner adjudication 12-06: Horticulture, Curriculum and Teaching)
    # every college an outline unit is (a level-2 heading the profile's college word names: 'College of Veterinary Medicine')
    college_secs = [x["title"] for x in sections
                    if pipeline.unit_of(_Section(x.get("path") or [], x["title"]), profile)[0] == x["title"]
                    and not re.search(r"\s[—–-]\s", x["title"])
                    and not any(re.search(q, x["title"], re.I) for qs in (profile["programs"].get("levels") or {}).values() for q in qs)]
    uid_of = _unit_ids(programs)   # section id -> unit id; 'governing' is the shared record's section id
    block_rec = {b["id"]: b for b in _jsonl(det / "blocks.jsonl")}
    block_text = {b: r["text"] for b, r in block_rec.items()}
    prog_of = {uid_of[p["section_id"]]: p for p in programs}
    flat = lambda t: " ".join((t or "").split()).lower()

    def dept_of(u, m):
        """Return the program's department and the blocks proving a match from print."""
        if m.get("department") is not None:
            return m["department"], []
        g = umap.get(uid_of.get(m.get("governing")), {})
        gp = prog_of.get(uid_of.get(m.get("governing")))
        if g.get("department") is None or g.get("college") != m.get("college") or not gp:
            return None, []
        program = prog_of[u]
        name, _ = _department_program_title(program["title"], w)
        if name == flat(titles.get(g["department"], "")) and program["blocks"]:
            return g["department"], program["blocks"][:1]
        blocks = _department_list_blocks(program, gp["blocks"], block_text, w)
        return (g["department"], blocks) if blocks else (None, [])
    unit_names = {}
    for u, m in umap.items():
        if m.get("college") is not None and u in prog_of:
            d, blocks = dept_of(u, m)
            unit_names[u] = (titles.get(m["college"], ""), titles.get(d, "") if d is not None else "", blocks)
    overview = merge_overviews(umap, l4_result["overview"]) if l4_result["overview"] else {}
    pages = {n for p in programs for n in range(p["start_page"], p["end_page"] + 1)}
    pages |= {n for it in items for n in it.get("pages") or []}
    labels = _labels(meta.get("pdf"), pages)
    fact_cfg = profile.get("catalog_facts") or {}
    facts, policies = catalog_facts.facts(meta, block_rec, sections, fact_cfg)
    abm_policy = catalog_facts.accelerated_credit_policy(block_rec, sections, fact_cfg)
    abm_admission = catalog_facts.accelerated_admission_policy(block_rec, sections, fact_cfg, abm_policy)
    c03, e03 = _courses(courses, l4_course, columns("03"), doc, block_text, core_listing(items, block_text, w), w,
                       policies, fact_cfg)
    c02, e02, keys = _programs(programs, items_by, l4_program, overview, labels, pipeline.slug(meta["school"]),
                               meta["year"], profile, columns("02"), doc, block_rec, groups, l4_req, unit_names,
                               [titles[m["college"]] for m in umap.values() if m.get("college") is not None] + college_secs,
                               abm_policy=abm_policy, sections=sections, abm_admission=abm_admission)
    plan, kept = award_plan(c02, programs, keys, block_text, w)
    if kept:
        print(f"02 grain: {len(kept)} records with only some awards printed on their own left whole: {kept}")
    routes = {**_overview_award_routes(c02, w, block_text), **plan}
    option_tracks = {}
    c04, core, e04 = _requirements(programs, items, groups, keys, by_code, l4_req, pipeline.slug(meta["school"]),
                                   meta["year"], columns("04"), doc, labels, w, block_text, routes,
                                   {b: r["bbox"][0] for b, r in block_rec.items() if r.get("bbox")}, option_tracks, abm_policy=abm_policy)
    by_degree = {keys[p["section_id"]]: p for p in programs}
    c02, e02 = split_02(c02, e02, plan, by_degree, meta["year"], w, block_text, doc, items_by)
    for row in c02:
        degree = row["degree_id"]
        tracks = option_tracks.get(degree)
        if not tracks:
            continue
        names = json.loads(row["concentration_track_names"] or "[]")
        names = list(dict.fromkeys([*names, *(name for name, _ in tracks)]))
        row["concentration_track_names"] = cell(names)
        row["concentration_track_ids"] = cell([f"{degree}:track:{pipeline.slug(name)}" for name in names])
        for col in ("concentration_track_names", "concentration_track_ids"):
            e02.extend({**e, "table": "02"} for e in _evidence_04(row["degree_year_id"], {col: [b for _, b in tracks]}, doc))
    program_cfg = profile.get("programs") or {}
    table_scopes = _table_note_awards(items_by, programs, block_text, program_cfg, w)
    e02 = _scope_program_requirements(c02, e02, block_text, program_cfg, meta["school"], table_scopes)
    experience = program_cfg.get("required_experiential_course")
    e02.extend(_required_program_experience(c02, c04, c03, block_text, re.compile(experience) if experience else None, doc,
                                            w.marked_experience_applicability, e04))
    sources = {**by_degree, **{new: by_degree[old] for old, awards in plan.items() for _, new in awards}}
    e02.extend(_credential_parent_evidence(c02, sources, block_text, w, doc))
    c01, e01 = _university(meta, l4_uni, columns("01"), doc, facts, fact_cfg, block_text)
    evidence = e01 + e02 + e03 + e04
    report = {
        "courses": len(c03), "programs": len(c02), "requirements": len(c04),
        "course_errors": sum(1 for r in l4_course.values() if r.get("error")),
        "l4_incompatible_units": stale_units,
        "exact_span_course_recoveries": {key: sorted(record["fields"]) for key, record in sorted(l4_course.items())
                                          if record.get("recovered_exact_spans")},
        "l4_error_counts": {kind: sum(1 for r in records.values() if r.get("error")) for kind, records in l4_result.items()},
        "program_errors": sum(1 for r in l4_program.values() if r.get("error")),
        "requirements_l4": bool(l4_req), "overview_l4": bool(overview), "university_l4": bool(l4_uni),
        **core,
        "degree_ids_disambiguated": sum(1 for k in program_keys(programs, pipeline.slug(meta["school"]), profile).values()
                                        if re.fullmatch(r"s\d+", k.split(":")[-1])),
    }
    return {"01": [c01], "02": c02, "03": c03, "04": c04, "evidence": evidence, "report": report}


def _mixed_award_sections(program, block_text, w):
    """Find two distinct, printed certificate and degree headings inside the same umbrella."""
    title, awards = _printed_award_heading(program["title"], w)
    certs = awards & w.certificate_awards.keys()
    if program["record_type"] != "certificate" or len(awards) != 2 or len(certs) != 1:
        return {}
    heads = []
    for i, b in enumerate(program["blocks"]):
        name, tokens = _printed_award_heading(block_text.get(b, ""), w)
        if name == title and len(tokens) == 1 and tokens <= awards:
            heads.append((i, next(iter(tokens))))
    if len(heads) != 2 or {a for _, a in heads} != awards:
        return {}
    return {a: program["blocks"][start:stop] for (start, a), (stop, _) in zip(heads, [*heads[1:], (len(program["blocks"]), "")])}


def award_plan(c02, programs, keys, block_text=None, w=None):
    """Multi-award records to split (owner 12-06, 02 grain): old degree id -> [(award, new id)]. A record whose awards
    print their own records ('Aerospace Engineering — MS, PhD' over '— MS' and '— PhD') stays whole; one with only
    some (Finance — MS, PhD) stays whole and is reported."""
    by_degree = {keys[p["section_id"]]: p for p in programs}
    plan, kept, taken = {}, [], {r["degree_id"] for r in c02}
    for r in c02:
        p = by_degree.get(r["degree_id"])
        awards = [a.strip() for a in re.split(r"\s*[,/]\s*", r["award_abbreviation"] or "") if a.strip()]
        mixed = _mixed_award_sections(p, block_text or {}, w) if w and p else {}
        if mixed:
            old = r["degree_id"]
            stem = w.dash.split(p["title"])[0]
            other = next(a for a in mixed if a not in w.certificate_awards)
            cert = next(a for a in mixed if a in w.certificate_awards)
            new = f'{r["school_id"]}:{r["degree_level"]}:{pipeline.slug(stem)}:{pipeline.slug(w.award_labels[other])}'
            if new not in taken:
                plan[old] = [(w.award_labels[other], new), (w.certificate_awards[cert], old)]
                taken.add(new)
            continue
        if not p or p["level"] == "combined" or len(awards) < 2:
            continue
        parts = r["degree_id"].split(":")
        tail = f":{parts[-1]}" if re.fullmatch(r"s\d+", parts[-1]) else ""   # a repeated title keeps its disambiguation
        stem = ":".join(parts[:-2] if tail else parts[:-1])
        new = [(a, f"{stem}:{pipeline.slug(a)}{tail}") for a in awards]
        own = [n for _, n in new if n in taken]
        if own:
            if len(own) < len(new):
                kept.append(r["degree_id"])
            continue
        taken |= {n for _, n in new}
        plan[r["degree_id"]] = new
    return plan, kept


def _overview_award_routes(program_rows, w, block_text=None):
    """For an umbrella and distinct degree entries, use the already-exported degree IDs."""
    block_text = block_text or {}
    family = {}
    for row in program_rows:
        stem, *_ = w.dash.split(row["degree_title_raw"], maxsplit=1)
        award = _award_id(row["award_abbreviation"])
        if award in w.award_labels:
            key = (" ".join(stem.casefold().split()), award, row["degree_level"])
            family.setdefault(key, []).append(row)

    routes = {}
    for row in program_rows:
        title = w.dash.split(row["degree_title_raw"], maxsplit=1)
        if len(title) != 2 or row["program_record_type"] not in ("certificate", "degree"):
            continue
        awards = [_award_id(x) for x in re.split(r"[,/]", title[1])]
        certs = [a for a in awards if a in w.certificate_awards]
        degrees = [a for a in awards if a not in w.certificate_awards]
        if len(certs) > 1 or len(degrees) < 2 or any(a not in w.award_labels for a in degrees):
            continue
        pages = set(json.loads(row["degree_pdf_pages"]))
        stem = " ".join(title[0].casefold().split())
        linked = set()
        for b in json.loads(row.get("degree_source_block_ids") or "[]"):
            text = " ".join(block_text.get(b, "").split()).lstrip("• ")
            match = w.page_ref.search(text) if w.page_ref else None
            if match:
                linked.add((text[:match.start()].strip().casefold(), int(match["page"])))
        chosen = []
        for award in degrees:
            hits = []
            for candidate in family.get((stem, award, row["degree_level"]), []):
                candidate_pages = json.loads(candidate["degree_pdf_pages"])
                label = " ".join(candidate["degree_title_raw"].casefold().split())
                if pages.intersection(candidate_pages) or any((label, page) in linked for page in candidate_pages):
                    hits.append(candidate)
            if len(hits) != 1:
                break
            chosen.append((w.award_labels[award], hits[0]["degree_id"]))
        if len(chosen) == len(degrees):
            shared = w.certificate_awards[certs[0]] if certs else ""
            routes[row["degree_id"]] = [*chosen, (shared, row["degree_id"])]
    return routes


def _swap(value, rx, nid):
    """value with the old degree id replaced by nid wherever it is embedded (ids, lists, objects)."""
    if isinstance(value, str):
        return rx.sub(nid, value)
    if isinstance(value, list):
        return [_swap(v, rx, nid) for v in value]
    if isinstance(value, dict):
        return {k: _swap(v, rx, nid) for k, v in value.items()}
    return value


def _id_rx(old):
    return re.compile(rf"(?<![\w-]){re.escape(old)}(?![\w-]|:s\d+(?![\w-]))")


def blocks_naming(blocks, btext, name):
    """Every block a printed name overlaps in the blocks' joined text (it can run across two: 'College of Veterinary'
    / 'Medicine'; review of 644a478)."""
    segs, at = [], 0
    for b in blocks:
        t = " ".join(btext.get(b, "").split())
        segs.append((at, at + len(t), b))
        at += len(t) + 1
    m = re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", " ".join(" ".join(btext.get(b, "").split()) for b in blocks))
    return [b for lo, hi, b in segs if m and lo < m.end() and m.start() < hi]


def _award_forms(a, w):
    """Printed forms of one award: its abbreviation as a word ('MS', 'MS_MATH'), dotted ('Ph.D.', 'M.S.'), its
    profile names."""
    dotted = ".".join(re.findall(r"[A-Z][a-z]*", a)) + "."
    forms = [re.escape(a), re.escape(dotted)] + [re.escape(n) for n in w.award_names.get(_award_id(a), [])]
    return re.compile(rf"(?:(?<![A-Za-z0-9-])|(?<=[A-Za-z]-))(?:{'|'.join(forms)})(?![A-Za-z0-9]|-(?![A-Z]))")


def _certificate_coursework_routes(programs, block_text, w):
    """Map a named certificate's printed coursework heading in an overview to its own record."""
    if not w.certificate_coursework_heading:
        return {}

    def normalize(title):
        for rx, replacement in w.certificate_title_aliases:
            title = rx.sub(replacement, title)
        return " ".join(title.casefold().split())

    titles = {}
    for degree, program in programs.items():
        parts = w.dash.split(program.get("title") or "", maxsplit=1)
        if program.get("record_type") == "certificate" and len(parts) == 2 and _award_id(parts[1]) in w.certificate_awards:
            titles.setdefault(normalize(parts[0]), []).append(degree)
    routes = {}
    for degree, program in programs.items():
        named_at = None
        for k, b in enumerate(program["blocks"]):
            text = " ".join(block_text.get(b, "").split())
            matching = titles.get(normalize(text), [])
            if len(matching) == 1 and matching[0] != degree:
                named_at = (matching[0], k)
            elif named_at and k - named_at[1] <= 3 and w.certificate_coursework_heading.fullmatch(text):
                routes.setdefault(degree, {})[b] = named_at[0]
                named_at = None
    return routes


def route_awards(rows, evidence, plan, by_degree, block_text, w, year, certificate_routes=None):
    """04 rows of a split record go to their award (reviews of bc7ad65, e5af472): the awards named by the last printed
    heading before the row's own blocks ('Administration of Higher Education - PhD' p1523:b008 before HIED 8990, 'PhD
    in Clinical Psychology' p.1622, 'MS_MATH' p.1580; a parsed path can keep a stale heading). A heading is short,
    starts with a letter, ends without sentence punctuation and points at no page, so navigation bullets ('• Master of
    Science ... — MS (p. 1444)') and prose ('The MA requires at least 30 semester hours ...') are not; one naming every
    award (the record's title) names none. A row under no such heading goes to the awards its own text names
    ('Candidates for the MHS must earn ...' p.1630, 'The MBA is a 39-hour program.'), else to the path's first
    single-award heading, else to every award ('Both degrees require ...'). A parent group that did not land in the
    same award leaves the row top level there. Ids are rewritten; group evidence follows its rows. Runs before the
    pair fields, which are then computed per award."""
    certificate_routes = certificate_routes or {}
    if not (plan or certificate_routes):
        return rows, evidence
    forms = {a: _award_forms(a, w) for opts in plan.values() for a, _ in opts if a}
    out, moved = [], {}
    by_old = {}
    for r in rows:
        old = r.get("degree_id")
        (by_old.setdefault(old, []) if old in plan or old in certificate_routes else out).append(r)
    for old, rs in by_old.items():
        opts, p = plan.get(old, [("", old)]), by_degree[old]
        known_awards = [(a, n) for a, n in opts if a]
        overview = any(n == old for _, n in opts)
        preserve_shared_rows = overview and not any(a for a, n in opts if n == old)
        order = {b: k for k, b in enumerate(p["blocks"])}

        def award_parenthesis(match):
            text = match[1].strip()
            restriction = w.award_restriction.fullmatch(text) if w.award_restriction else None
            choices = re.split(r"\s*[,/]\s*", restriction["award"] if restriction else text)
            if all(any(forms[a].fullmatch(choice) for a, _ in known_awards) for choice in choices):
                return f"({restriction['award']})" if restriction else match[0]
            return " "

        heads = []   # (block order, awards) of each printed heading naming awards
        for k, b in enumerate(p["blocks"]):
            t = " ".join((block_text.get(b) or "").split())
            heading_text = re.sub(r"\(([^()]*)\)", award_parenthesis, t)
            hit = [a for a, _ in known_awards if forms[a].search(heading_text)]
            opening = w.award_overview_opening.match(t) if overview and w.award_overview_opening else None
            if opening:
                explicit = [a for a, _ in known_awards if re.search(forms[a].pattern, opening["award"], re.I)]
                if len(explicit) == 1:
                    heads.append((k, explicit))
                    continue
            heading = len(t.split()) <= 14 and t[:1].isalpha() and t[-1:] not in ".;:,!?" and not (w.page_ref and w.page_ref.search(t))
            if hit and heading:   # one naming every award (the record's own title) only ends the one before
                heads.append((k, hit if len(hit) < len(known_awards) else None))
        named = lambda t: [(a, n) for a, n in known_awards if forms[a].search(t)]
        per = {}   # new degree id -> its rows
        for r in rs:
            rule_blocks = r.get("group_rule_source_block_ids") or []
            cert_map = certificate_routes.get(old, {})
            certificates = {cert_map[b] for b in rule_blocks if b in cert_map}
            if preserve_shared_rows and not r.get("_scoped_overview_rule") and not certificates:
                per.setdefault(old, []).append(r)
                moved.setdefault((old, r["requirement_group_id"]), set()).add(old)
                continue
            own = (r.get("requirement_source_block_ids") or []) + rule_blocks
            pos = min((order[b] for b in own if b in order), default=None)
            before = [a for k, a in heads if pos is not None and k <= pos]
            go = [("", next(iter(certificates)))] if len(certificates) == 1 else [
                (a, n) for a, n in opts if before and before[-1] and a in before[-1]]
            if not go:   # text under no such heading goes to the awards it names ('Candidates for the MHS must earn ...')
                go = named(r.get("noncourse_requirement_raw") or r.get("requirement_rule_raw") or "")
            if not go:   # else the path's first single-award heading, else every award
                for head in r.get("requirement_group_path_raw") or []:
                    heading_text = re.sub(r"\(([^()]*)\)", award_parenthesis, head)
                    hit = [(a, n) for a, n in known_awards if forms[a].search(heading_text)]
                    if len(hit) == 1:
                        go = hit
                        break
            fallback = [(a, nid) for a, nid in opts if nid == old] or opts
            for a, nid in go or fallback:
                per.setdefault(nid, []).append(_swap(r, _id_rx(old), nid))
                moved.setdefault((old, r["requirement_group_id"]), set()).add(nid)
        for nid, nrs in per.items():   # a parent group printed under another award is not this award's: top level here
            have = {r["requirement_group_id"] for r in nrs}
            for r in nrs:
                if r.get("parent_requirement_group_id") and r["parent_requirement_group_id"] not in have:
                    r["parent_requirement_group_id"] = ""
            out += nrs
    ev = []
    for e in evidence:
        key = e.get("row_key") or ""
        owner, sep, gid = key.partition("|")
        suffix = f":{year}"
        old = owner.removesuffix(suffix)
        if not sep or not owner.endswith(suffix):
            ev.append(e)
            continue
        targets = moved.get((old, gid)) or [new for _, new in plan.get(old, ())]
        if not targets:
            ev.append(e)
            continue
        for nid in sorted(targets):
            ev.append({**e, "row_key": _swap(key, _id_rx(old), nid)})
    return out, ev


def _scoped_mixed_award(row, blocks, original_citations, items, w, btext):
    """Keep field values and their sources within one printed award of a mixed heading."""
    owned = set(blocks)
    shared = {"college_description_raw", "department_description_raw", "degree_college_names", "degree_college_ids",
              "degree_department_names"}
    allowed = {}
    for col, refs in original_citations.items():
        if col not in row or col in ("award_name", "description_scope", "description_source_heading_raw"):
            continue
        chosen = refs if col in shared else refs & owned
        if chosen != refs:
            if col in ("program_requirements_raw", "program_requirements_footnotes_raw") and chosen:
                row[col] = "\n".join(btext[b].strip() for b in sorted(chosen) if b in btext)
            else:
                row[col] = ""
        if row.get(col):
            allowed[col] = chosen
    heading = btext[blocks[0]].strip()
    row["degree_title_raw"] = heading
    row["program_name_standardized"] = w.dash.split(heading)[0]
    row["degree_source_block_ids"] = cell([*json.loads(row["degree_source_block_ids"])[:1], *blocks])
    row["description_scope"] = row["description_source_heading_raw"] = ""
    row["degree_description_observed"] = "1" if row.get("degree_description_raw") else "0"
    row["degree_learning_outcomes_available"] = "1" if row.get("program_learning_outcomes_raw") else "0"
    if row.get("degree_description_raw"):
        if len(blocks) > 1 and allowed.get("degree_description_raw") == {blocks[1]}:
            paragraph = btext[blocks[1]].strip()
            if " ".join(paragraph.split()).startswith(" ".join(row["degree_description_raw"].split())):
                row["degree_description_raw"] = paragraph
        row["description_scope"], row["description_source_heading_raw"] = "program", heading
        allowed["description_scope"] = allowed["description_source_heading_raw"] = {blocks[0]}
    totals = [it for it in items if it["kind"] == "total" and set(it.get("blocks") or []) <= owned]
    total_blocks = totals[0]["blocks"] if len(totals) == 1 else []
    lo, hi = _hours(totals[0]["hours"]) if total_blocks else (None, None)
    if not totals and w.stated_exact_program_total:
        hits = [(match["credits"], b) for b in blocks
                if (match := w.stated_exact_program_total.match(" ".join(btext.get(b, "").split())))]
        if len(hits) == 1:
            amount, total_block = hits[0]
            lo, hi = _hours(amount)
            total_blocks = [total_block]
    for col, val in zip(("total_required_credits_min", "total_required_credits_max"), (lo, hi)):
        row[col] = cell(val)
        if val is not None:
            allowed[col] = set(total_blocks)
    return allowed


def split_02(c02, evidence, plan, by_degree, year, w, btext, doc_id, items_by=None):
    """One 02 row per printed award of a split record: title verbatim, award, level detail and award name (with its
    evidence) per award; a child of a split record points to the award it prints, else the first."""
    if not plan:
        return c02, evidence
    out, mixed_rows, mixed_evidence = [], set(), []
    for r in c02:
        old = r["degree_id"]
        if old not in plan:
            out.append(r)
            continue
        p = by_degree[old]
        mixed = _mixed_award_sections(p, btext, w) if any(nid == old for _, nid in plan[old]) else {}
        original_citations = {}
        if mixed:
            for e in evidence:
                if e["table"] == "02" and e["row_key"] == r["degree_year_id"]:
                    original_citations.setdefault(e["column"], set()).add(e["source_block_id"])
        for a, nid in plan[old]:
            x = {k: _swap(v, _id_rx(old), nid) for k, v in r.items()}
            x["award_abbreviation"] = a
            award_blocks = mixed.get(_award_id(a)) if mixed else None
            if award_blocks:
                kind = "certificate" if _award_id(a) in w.certificate_awards else "degree"
                x["program_record_type"] = kind
                scoped = _scoped_mixed_award(x, award_blocks, original_citations, (items_by or {}).get(p["section_id"], []), w, btext)
                mixed_rows.add(old)
                mixed_evidence.extend({**e, "table": "02"} for e in _evidence_04(x["degree_year_id"],
                                                                                 {k: sorted(v) for k, v in scoped.items()}, doc_id))
            else:
                kind = p["record_type"]
            x["degree_level_detail"] = _detail(p["level"], a, kind, w)
            name, b = award_name(a, [award_blocks or p["blocks"]], btext, w)
            x.update({"award_name": name, "award_source_pdf_pages": cell([_page_of(b)]) if b else "", "award_source_block_ids": cell([b]) if b else ""})
            if r["program_family_id"] == old:
                x["program_family_id"] = nid
            out.append(x)
            if b:
                (mixed_evidence if award_blocks else evidence).append(
                    {"table": "02", "row_key": f"{nid}:{year}", "column": "award_name", "source_document_id": doc_id,
                     "pdf_page": _page_of(b), "source_block_id": b, "char_start": "", "char_end": "", "occurrence": 1, "selected": 1})
            if not x.get("credit_unit") and (award_scope := _award_forms(a, w)):
                scope = {**p, "blocks": award_blocks} if award_blocks else p
                unit, unit_blocks = _stated_program_credit_unit(scope, btext, w.stated_program_credit_unit, award_scope)
                if unit:
                    x["credit_unit"] = unit
                    (mixed_evidence if award_blocks else evidence).extend(
                        {**e, "table": "02"} for e in _evidence_04(f"{nid}:{year}", {"credit_unit": unit_blocks}, doc_id))
    for x in out:
        if x["parent_degree_id"] in plan:
            opts = plan[x["parent_degree_id"]]
            pick = next((n for a, n in opts if a == x["award_abbreviation"]), opts[0][1])
            if x["program_family_id"] == x["parent_degree_id"]:
                x["program_family_id"] = pick
            x["parent_degree_id"] = pick
    ev = []
    for e in evidence:
        key = e.get("row_key") or ""
        old = next((o for o in plan if key == f"{o}:{year}"), None) if e.get("table") == "02" else None
        if not old:
            ev.append(e)
            continue
        if old in mixed_rows:
            continue
        ev += [{**e, "row_key": f"{nid}:{year}"} for _, nid in plan[old] if not (e.get("column") == "award_name")]
    return out, [*ev, *mixed_evidence]


def _listed_credential_families(child, scope, block_text, w):
    """Read a family printed before the variant in a shared record's list entry."""
    name, awards = _department_program_title(child["title"], w)
    matched = {}
    for block in scope.get("blocks", []):
        for raw in block_text.get(block, "").split("•")[1:]:
            ref = w.page_ref.search(raw) if w.page_ref else None
            if ref and int(ref["page"]) != child["start_page"]:
                continue
            text = w.page_ref.sub("", raw) if ref else raw
            breaks = list(w.dash.finditer(text))
            if len(breaks) < 2:
                continue
            variant_name, listed_awards = _department_program_title(text[breaks[-2].end():], w)
            if variant_name == name and awards & listed_awards:
                family = text[:breaks[-2].start()].lower().strip()
                matched.setdefault(family, []).append(block)
    return matched


def _table_note_awards(items_by, programs, block_text, cfg, w):
    """A numbered note takes its table's award, even when its text refers to prior degrees."""
    headings = [(award, _award_forms(award, w)) for award in w.award_labels.values()
                if _award_id(award) in w.detail]
    clauses = [(name, re.compile(rx)) for name, rx in (cfg.get("program_award_scope") or {}).items()]
    generic = re.compile(cfg["generic_award_table_heading"]) if cfg.get("generic_award_table_heading") else None
    result = {}
    for program in programs:
        items = items_by.get(program["section_id"], [])
        tables = {}
        for item in items:
            if item.get("table") and item.get("blocks") and item["kind"] in ("table_item", "rule", "alternative"):
                tables.setdefault(item["table"], item["blocks"][0])
        for item in items:
            first = tables.get(item.get("table"))
            heading = item.get("group") or ""
            if item["kind"] != "footnote" or not first:
                continue
            tail = w.dash.split(heading, maxsplit=1)
            owner = {w.detail[_award_id(a)] for a, rx in headings if len(tail) == 2 and rx.search(tail[1])}
            if not owner and generic and generic.fullmatch(heading):
                for b in reversed(program["blocks"]):
                    if b >= first or _page_of(b) != _page_of(first):
                        continue
                    text = " ".join(block_text.get(b, "").split())
                    owner = {name for name, rx in clauses if rx.search(text)}
                    if owner:
                        break
            for b in item.get("blocks") or []:
                if owner:
                    result.setdefault(b, set()).update(owner)
    return result


def _scoped_program_passages(refs, block_text, scopes, table_scopes=None):
    """Keep a printed award scope across sentences and cross-page paragraph continuations."""
    pieces, offsets, position = [], [], 0
    for b in sorted(set(refs)):
        text = block_text.get(b, "").strip()
        if text:
            pieces.append((b, text))
            offsets.append(position)
            position += len(text) + 1
    joined = "\n".join(text for _, text in pieces)
    active, previous, passages = set(), None, []
    for start, end in segments(joined):
        left = bisect_right(offsets, start) - 1
        right = bisect_right(offsets, end - 1) - 1
        if previous is not None and left > previous and pieces[left][1][:1].isupper():
            active = set()
        text = " ".join(joined[start:end].split())
        owners = [((table_scopes or {}).get(b) or set()) for b, _ in pieces[left:right + 1]]
        explicit = set.union(*owners) if owners and all(owners) else {name for name, rx in scopes if rx.search(text)}
        if explicit:
            active = explicit
        passages.append((text, active, [b for b, _ in pieces[left:right + 1]]))
        previous = right
    return passages


def _scope_program_requirements(rows, evidence, block_text, cfg, school="", table_scopes=None):
    """Remove model text assigned to a different printed award or unsupported requirement field."""
    fields = set(cfg.get("program_scope_fields") or [])
    scopes = [(name, re.compile(rx)) for name, rx in (cfg.get("program_award_scope") or {}).items()]
    residence = re.compile(cfg["residency_evidence"]) if cfg.get("residency_evidence") else None
    credit_residence = None
    if school and cfg.get("residency_institution_credits"):
        name = re.sub(r"\s+(?:University|College|Institute)$", "", school, flags=re.I)
        institution = "|".join(map(re.escape, dict.fromkeys((school, name))))
        credit_residence = re.compile(cfg["residency_institution_credits"].replace("{institution}", f"(?:{institution})"))
    refs = {}
    for record in evidence:
        if record["column"] in fields:
            refs.setdefault((record["row_key"], record["column"]), []).append(record["source_block_id"])
    dropped = set()
    for row in rows:
        key, level = row["degree_year_id"], row.get("degree_level_detail")
        levels = {level, *(cfg.get("program_component_scopes") or {}).get(level, ())}
        for field in fields:
            value = row.get(field)
            if not value:
                continue
            if field == "residency_requirement_raw" and residence:
                flat = " ".join(value.split())
                if not (residence.search(flat) or (level and credit_residence and credit_residence.search(flat))):
                    row[field] = ""
                    dropped.update((key, field, b) for b in refs.get((key, field), []))
                    continue
            if not level:
                continue
            candidates = refs.get((key, field), [])
            if field == "program_requirements_footnotes_raw" and table_scopes:
                excluded = {b for b in candidates if table_scopes.get(b) and levels.isdisjoint(table_scopes[b])}
                if excluded:
                    kept = list(dict.fromkeys(b for b in candidates if b not in excluded))
                    row[field] = "\n".join(block_text[b].strip() for b in kept if block_text.get(b, "").strip())
                    dropped.update((key, field, b) for b in excluded)
                continue
            passages = _scoped_program_passages(candidates, block_text, scopes, table_scopes)
            if not any(scope and levels.isdisjoint(scope) for _, scope, _ in passages):
                continue
            kept, kept_blocks = [], set()
            for lo, hi in segments(value):
                part = value[lo:hi]
                txt = " ".join(part.split())
                matches = [(scope, bids) for text, scope, bids in passages if txt in text]
                applicable = [b for scope, bids in matches if not scope or not levels.isdisjoint(scope) for b in bids]
                if applicable or not matches:
                    kept.append(part)
                    kept_blocks.update(applicable or candidates)
            row[field] = "\n".join(kept)
            dropped.update((key, field, b) for b in candidates if b not in kept_blocks)
    return [r for r in evidence if (r["row_key"], r["column"], r["source_block_id"]) not in dropped]


def _credential_parent_evidence(rows, sources, block_text, w, doc_id):
    """Attach a printed variant to its own credential and clear shared certificate-heading parents."""
    parent_of = {r["degree_id"]: r["parent_degree_id"] for r in rows}
    known_awards = set(w.award_names) | set(w.detail)
    mixed_certificate_headers = set()
    plain, variants, standalone = {}, {}, set()
    def name_key(name):
        return " ".join(name.replace("&", " and ").split())

    for row in rows:
        degree, title = row["degree_id"], row["degree_title_raw"]
        name, awards = _department_program_title(title, w)
        if row["program_record_type"] == "certificate" and len(awards) > 1 and awards & known_awards:
            mixed_certificate_headers.add(degree)
        if row["program_record_type"] not in ("degree", "option") or len(awards) != 1:
            continue
        standalone.add(degree)
        award = next(iter(awards))
        qualifiers = re.findall(r"\(([^()]*)\)", title)
        if w.family_variant and any(w.family_variant.fullmatch(q) for q in qualifiers):
            suffix = re.search(r"\s+\(([^()]*)\)$", name)
            if suffix and w.family_variant.fullmatch(suffix[1]):
                name = name[:suffix.start()]
            variants[degree] = name_key(name), award
        else:
            plain.setdefault((name_key(name), award), []).append(degree)

    evidence = []
    for row in rows:
        degree = row["degree_id"]
        old_parent = parent_of[degree]
        title = row["degree_title_raw"]
        child = sources[degree]
        matches = {}
        if degree in variants:
            name, award = variants[degree]
            families = {name: []}
            for family, blocks in _listed_credential_families(child, sources.get(old_parent, {}), block_text, w).items():
                families.setdefault(name_key(family), []).extend(blocks)
            child_title = blocks_naming(child["blocks"], block_text, title)
            for family, entries in families.items():
                for candidate in plain.get((family, award), []):
                    if candidate == degree or sources[candidate] is child or parent_of[candidate] == degree:
                        continue
                    parent = sources[candidate]
                    listed = entries or _department_list_blocks(child, parent["blocks"], block_text, w, exact_only=True)
                    parent_title = blocks_naming(parent["blocks"], block_text, parent["title"])
                    if listed or (old_parent and old_parent == parent_of[candidate] and child_title and parent_title):
                        matches[candidate] = list(dict.fromkeys(parent_title + listed + child_title))
        if len(matches) == 1:
            parent, blocks = next(iter(matches.items()))
            row["parent_degree_id"] = row["program_family_id"] = parent
            for column in ("parent_degree_id", "program_family_id"):
                evidence.extend({"table": "02", "row_key": row["degree_year_id"], "column": column,
                                 "source_document_id": doc_id, "pdf_page": _page_of(block), "source_block_id": block,
                                 "char_start": "", "char_end": "", "occurrence": i, "selected": 1}
                                for i, block in enumerate(blocks, 1))
        elif degree in standalone and old_parent in mixed_certificate_headers:
            row["parent_degree_id"] = ""
            row["program_family_id"] = degree
    return evidence


def problems(built):
    """Format and join checks. Empty means the tables are internally consistent."""
    bad = []
    ids = {
        "02": {r["degree_year_id"] for r in built["02"]},
        "03": {r["course_year_id"] for r in built["03"]},
    }
    for table, rows in ((t, built[t]) for t in ("01", "02", "03", "04")):
        cols = columns(table)
        if rows and list(rows[0]) != cols:
            bad.append(f"{table} columns differ from the template")
        for i, r in enumerate(rows):
            if any(v == "None" for v in r.values()):
                bad.append(f"{table} row {i} contains the text None")
                break
    if len(ids["02"]) != len(built["02"]):
        bad.append("duplicate degree_year_id")
    if len({r["course_year_id"] for r in built["03"]}) != len(built["03"]):
        bad.append("duplicate course_year_id")
    for r in built["04"]:
        if r["degree_year_id"] not in ids["02"]:
            bad.append("04 degree_year_id missing from 02")
            break
        if r["course_year_id"] and r["course_year_id"] not in ids["03"]:
            bad.append("04 course_year_id missing from 03")
            break
        if r["link_row_type"] == "requirement_only" and r["course_year_id"]:
            bad.append("requirement_only row has a course id")
            break
        if r["link_row_type"] == "course_membership" and not r["course_year_id"]:
            bad.append("course_membership row has no course id")
            break
    return bad


def write(built, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for table, name in TABLES.items():
        cols = columns(table)
        with open(out / name, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(built[table])
    with open(out / "evidence.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=EVIDENCE_COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(built["evidence"])
    (out / "assemble_report.json").write_text(json.dumps(built["report"], indent=1) + "\n", encoding="utf-8")
    return out
