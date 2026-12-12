"""Deterministic pipeline (Phase 1): layout -> structure -> course entries -> merged courses, ledger and report.
Writes everything to runs/<run_id>/. No API calls. LLM stages are added in Phase 3."""
import collections
import csv
import dataclasses
import json
import re
import time
from pathlib import Path

import pymupdf
import yaml

from . import layout, structure
from .parsers.courses import CourseParser, NumberingPolicy, explicit_current_references
from .parsers import policies as policies_mod
from .parsers import programs as programs_mod
from .parsers.requirements import Item, RequirementParser

ROOT = Path(__file__).resolve().parents[1]


def _sink(out, name, mode, **kw):
    """A file under the run folder, or a throwaway buffer when the run writes nothing."""
    import io
    return open(out / name, mode, **kw) if out else io.StringIO()


def _write(out, name, text):
    if out:
        (out / name).write_text(text)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def load_profile(name="default"):
    return yaml.safe_load(open(ROOT / "config/profiles" / f"{name}.yaml"))


def detect_identity(pdf, pages, school=None, year=None):
    """School and catalog year: CLI/config first, else PDF title metadata and the first YYYY-YYYY on the first pages.
    Never from running headers (RECON F16)."""
    meta = pymupdf.open(pdf).metadata or {}
    school = school or (meta.get("title") or "").strip()
    if not year:
        for p in pages[:5]:
            m = re.search(r"\b(20\d\d)\s*[-–—]\s*(20\d\d)\b", " ".join(b.text for b in p.blocks if b.kind == "text"))
            if m:
                year = f"{m[1]}-{m[2]}"
                break
    return school, year


def unit_of(section, profile, own=True):
    """College = the outermost outline title with a unit word (College, School); department = the next non-generic
    title below it (template: 'College of Agriculture' / 'School of Fisheries, Aquaculture and Aquatic Sciences').
    own=False (a program record): only the ancestors count, so a program printed directly under its college has no
    department rather than its own title ('Curriculum in Nursing - Traditional')."""
    chain = section.path + ([section.title] if own else [])
    generic = {t.lower() for t in profile["unit_words"]["generic_titles"]}
    # for a program, a level heading is no college ('Graduate School': parity C3 owner adjudication 12-06)
    level = [p for pats in (profile["programs"].get("levels") or {}).values() for p in pats] if not own else []
    idx = next((i for i, t in enumerate(chain) if re.search(profile["unit_words"]["college"], t)
                and not any(re.search(p, t, re.I) for p in level)), None)
    if idx is None:
        return "", ""
    below = [t for t in chain[idx + 1:] if t.lower() not in generic]
    return chain[idx], below[0] if below else ""


def core_sections(secs, pats):
    """Sections titled by the first core title form found anywhere (a later form is a fallback, V3G2a-11)."""
    return next((c for pat in pats if (c := [s for s in secs if s.kind not in ("link", "courses", "subject") and re.search(pat, s.title, re.I)])), [])


def run(pdf, school=None, year=None, profile_name="default", out_root=ROOT / "runs", pages_subset=None, write=True):
    """write=False computes everything in memory (read-only sandboxes, tests) and writes no files (G2a-19)."""
    t0 = time.time()
    profile = load_profile(profile_name)
    pages = layout.load(pdf, pages=pages_subset)
    by_no = {p.number: p for p in pages}
    school, year = detect_identity(pdf, pages, school, year)
    school_id = slug(school)
    secs = structure.from_outline(pdf, max(by_no)) or structure.from_fonts(pages)
    cp = CourseParser(profile)
    heads = cp.find_heads(pages)
    head_pages = collections.Counter(p.number for p, _ in heads)
    structure.type_sections(secs, head_pages, profile)
    structure.locate(secs, by_no)
    policy = NumberingPolicy(pages, profile)
    entries = [cp.parse(e, policy) for e in cp.entries(pages)]

    # occurrences -> one course per code; canonical = the courses-section occurrence (template: course_pdf_pages)
    # subject headings located at block level: several subject sections can start on one page (AFRI and AGEC)
    # positions come from structure.locate (aliases and fuzzy matching), the same locator programs use
    heads_at = sorted(((sec.pos, sec) for sec in secs if sec.kind == "subject" and getattr(sec, "pos", None)), key=lambda x: x[0])
    groups = collections.defaultdict(list)
    for e in entries:
        sec = structure.innermost_at(secs, e.page, e.blocks[0].number)   # block position, not page (FISH 1110 p.247)
        e.section = sec
        if sec is not None and getattr(sec, "pos", (0, 0))[1] < 0:
            e.flags.append("section_heading_unresolved")   # attribution rests on a page boundary only: low confidence
        e.in_courses = bool(sec and sec.kind in ("courses", "subject"))
        if e.in_courses:
            pos = (e.page, e.blocks[0].number)
            e.subject_sec = next((sc for at, sc in reversed(heads_at) if at <= pos), None)
        groups[e.code].append(e)
    courses, canonical_entries = [], []
    for code, occ in groups.items():
        canon = next((e for e in occ if e.in_courses), occ[0])
        canonical_entries.append(canon)
        # an offering listing is a real entry (format or description printed), not a code/title/credits line in
        # requirement material (RSOC 7700 p1629:b020 is a reference, not a Graduate School offering: G2aR2-02)
        listings = [e for e in occ if not e.in_courses and e.section and (e.fields.get("course_format_raw") or e.fields.get("course_description_raw"))]
        listing = listings[0] if listings else None
        f = dict(canon.fields)
        norm = lambda e: " ".join(e.fields["course_entry_raw"].split())
        differ = sorted({e.page for e in occ if e is not canon and norm(e) != norm(canon)})
        f.update({
            "school_year_id": f"{school_id}:{year}", "school_id": school_id, "catalog_year": year,
            "course_id": f"{school_id}:{canon.subject}{canon.number}", "course_id_origin": "deterministic_derived",
            "course_namespace": school_id,
            "course_section_subject_raw": canon.subject_sec.title if canon.in_courses and getattr(canon, "subject_sec", None) else "",
            "course_printed_page_labels": [by_no[p].label for p in f["course_pdf_pages"]],
            "course_alternate_text_pdf_pages": differ,
            "extraction_method": "native_pymupdf_blocks", "ocr_used": "0",
            "ocr_review_required": "1" if any(by_no[b.page].diagnostics["needs_ocr"] for b in canon.blocks) else "0",
            "source_block_status": "observed", "equivalency_codes": [],   # cross_listing_codes come from the parser (G2a-11)
        })
        f["course_year_id"] = f"{f['course_id']}:{year}"
        for s in f["course_description_spans"]:
            s["printed_page_label"] = by_no[s["pdf_page"]].label
        if listing is not None:
            # every printed listing is provenance (parity C3 owner adjudication 12-06: ENTM 6360 is printed in the college
            # list p.185 and the department list p.241; both count), each with its own unit and outline bookmark
            units = [(e, *unit_of(e.section, profile)) for e in sorted(listings, key=lambda e: (e.page, e.blocks[0].number))]
            cols = list(dict.fromkeys(c for _, c, _ in units if c))
            # pages and blocks are those of the department listings used (data dictionary), a college-wide list only
            # when no department lists the course; the provenance objects keep every listing (template: AERO 2200)
            used = [e for e, _, d in units if d] or [e for e, _, _ in units]
            f.update({"course_offering_college_names": cols,
                      "course_offering_college_ids": [f"{school_id}:{slug(c)}" for c in cols],
                      "course_offering_department_names": list(dict.fromkeys(d for _, _, d in units if d)),
                      "course_offering_unit_pdf_pages": sorted({e.page for e in used}),
                      "course_offering_unit_source_block_ids": [e.blocks[0].id for e in used],
                      "course_offering_unit_source": [{"college": c or None, "department": d or None, "pdf_page": e.page,
                                                       "source_block_id": e.blocks[0].id, "section_bookmark_pdf_page": e.section.start,
                                                       "section_bookmark_top": getattr(e.section, "top", None)} for e, c, d in units],
                      "course_offering_unit_resolution": "matching_course_catalog_listing"})
        courses.append({"fields": f, "flags": sorted(set(canon.flags + (["listings_differ"] if differ else []))),
                        "occurrences": [{"page": e.page, "block": e.blocks[0].id, "in_courses_section": e.in_courses} for e in occ]})

    courses += reference_only(pages, cp, groups, school_id, year)

    # programs and requirement items (02 inventory, 04 items); reference-only courses from requirement lists
    units, prog_ledger = programs_mod.build_units(pages, secs, profile["programs"])
    by_id = {b.id: b for p in pages for b in p.blocks}
    rp = RequirementParser(profile)
    items = []
    entry_ids = {b.id for e in entries for b in e.blocks}   # a course entry printed inside a program page is not a requirement row
    for u in units:
        source = [bid for bid in u.blocks if bid not in entry_ids]
        parsed = rp.parse(u.title, source, by_id)
        if "linked_certificate" in u.list_refs and not parsed:
            parsed = rp.parse_credited_lists(u.title, source, by_id)
        used = {bid for it in parsed for bid in it.blocks}
        parsed += rp.dot_leader_rows(u.title, [bid for bid in source if bid not in used], by_id,
                                     max((it.order for it in parsed), default=0))
        items += [dataclasses.replace(it, program_id=u.section_id) for it in parsed]
    prog_ledger += requirement_text_uncovered(units, items, by_id, rp)
    adjudicated, adj_meta = load_adjudications(school_id, year, secs)
    lists = profile["unit_words"]["generic_titles"] + profile["programs"]["generic_titles"] + profile["programs"]["list_section_titles"]
    prog_ledger += programs_mod.outline_dispositions(secs, prog_ledger, profile["unit_words"]["college"], lists, adjudicated)
    # university core menus (Code/Title/Hours tables in the core curriculum section) parsed as a pseudo-unit
    core = core_sections(secs, profile["core_section_titles"])
    order = [b for p in pages for b in p.blocks if b.kind == "text"]
    for s in core[:1]:
        owned_ids = {bid for u in units for bid in u.blocks}
        blocks = [b.id for b in order if s.start <= b.page <= s.end and b.id not in entry_ids and b.id not in owned_ids]
        parsed = rp.parse("University Core: " + s.title, blocks, by_id)
        used = {bid for it in parsed for bid in it.blocks}
        parsed += rp.dot_leader_rows("University Core: " + s.title, [bid for bid in blocks if bid not in used], by_id,
                                     max((it.order for it in parsed), default=0))
        items += [dataclasses.replace(it, kind="core_" + it.kind, program_id=s.id) for it in parsed]
    known = {c["fields"]["course_code_raw"] for c in courses}
    items = bare_alternatives(items, courses, profile["requirements"]["alternative"], code_template(profile["requirements"].get("inline_alternative") or "", profile) or None,
                               code_template(profile["requirements"].get("inline_alternative_list") or "", profile) or None)
    items = [placeholder_codes(it, known, profile["course_code"]["placeholder_number"]) for it in items]
    subjects0 = {c["fields"]["subject_prefix"] for c in courses if c["fields"]["source_block_status"] == "observed"}
    lengths0 = {len(c["fields"]["course_number"]) for c in courses if c["fields"]["source_block_status"] == "observed"}
    item_rejects = []
    refs_from_items = [(it, c) for it in items for c in it.codes] + [(it, m[0]) for it in items for m in it.mentions if m[1] not in NOT_COURSES]
    thesis_pattern = profile["requirements"].get("scoped_thesis_choice")
    if thesis_pattern:
        thesis = re.compile(code_template(thesis_pattern, profile))
        for unit in units:
            for bid in unit.blocks:
                block = by_id.get(bid)
                if not block or block.kind != "text" or bid in entry_ids:
                    continue
                text = " ".join(block.text.split())
                match = thesis.search(text)
                pair = scoped_alternative_codes(match, rp) if match else []
                if pair and pair[0] in known and pair[1] not in known and len(pair[1].split()[-1]) == len(pair[0].split()[-1]):
                    reference = Item(unit.title, "note", text, blocks=[bid], pages=[block.page])
                    refs_from_items.append((reference, pair[1]))
    for it in items:   # replaced codes ('(Replaces CADC 5610 ...)') are history and placeholders are masks: logged, never a course
        item_rejects += [{"candidate": m[0], "page": it.pages[0], "block": it.blocks[0] if it.blocks else "", "disposition": "excluded",
                          "reason": NOT_COURSES[m[1]], "kept": ""} for m in it.mentions if m[1] in NOT_COURSES]
    for it, code in refs_from_items:   # members and mentions are both references, with the same learned subject/length check
        unfamiliar = code.split()[0] not in subjects0 or len(code.split()[1]) not in lengths0
        if code not in known:   # unfamiliar prefixes (GEEL 1000) are kept for review, never silently excluded (G2a re-check 2 CR P2)
            known.add(code)
            cid = f"{school_id}:{code.replace(' ', '')}"
            courses.append({"fields": {"school_year_id": f"{school_id}:{year}", "school_id": school_id, "catalog_year": year,
                                       "course_year_id": f"{cid}:{year}", "course_id": cid, "course_id_origin": "deterministic_derived",
                                       "course_code_raw": code, "subject_prefix": code.split()[0], "course_number": code.split()[1],
                                       "course_namespace": school_id, "description_observed": "0", "description_complete": "0",
                                       "missing_reason": "course_description_not_found_in_extracted_listing",
                                       "source_block_status": "reference_only", "review_status": "review_course_reference",
                                       "course_source_block_ids": [], "course_pdf_pages": []},
                            "flags": ["reference_only", "from_requirement_item"] + (["unfamiliar_prefix_review"] if unfamiliar else []),
                            "occurrences": [{"page": it.pages[0], "block": it.blocks[0] if it.blocks else "", "in_courses_section": False}],
                            "reference": {"item_text": it.text, "program": it.program}})

    # third candidate source (G1R-06): every code mentioned in text outside the courses section ('count as RSED 3023',
    # 'Replaces FOEN 5230'), limited to subject prefixes that have entries in this catalog (learned, so 'SAT 1200' in
    # admission text never becomes a course)
    subjects = {c["fields"]["subject_prefix"] for c in courses if c["fields"]["source_block_status"] == "observed"}
    known = {c["fields"]["course_code_raw"] for c in courses}
    listrx = re.compile(rf"\b{profile['course_code']['list']}\b")
    lengths = {len(c["fields"]["course_number"]) for c in courses if c["fields"]["source_block_status"] == "observed"}
    level_rule = re.compile(profile["requirements"]["level_range"], re.I)   # '7000-level', 'MILS 3000:4999', '7000 and above': eligibility
    # Broad code-like mentions create records only inside requirement text. Explicit course-entry relationships
    # have a separate, stricter check below so retired variants and unexplained aliases stay in the ledger.
    entry_blocks = {b.id for e in entries for b in e.blocks}
    scope = {bid for u in units for bid in u.blocks} | {b.id for s in core[:1] for p in pages if s.start <= p.number <= s.end for b in p.blocks}
    mentions_excluded = []
    for p in pages:
        for b in p.blocks:
            if b.kind != "text":
                continue
            for m in listrx.finditer(b.text):
                if level_rule.match(b.text[m.end():m.end() + 14]):
                    continue
                if b.id in entry_blocks or b.id not in scope:
                    for code in dict.fromkeys(f"{x} {n}" for n in m["numbers"].split("/") for x in m["subjects"].split("/")):
                        if code.split()[0] in subjects and code not in known:
                            mentions_excluded.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "excluded",
                                                      "reason": "mentioned only inside a course entry or outside requirement text; no listing", "kept": ""})
                    continue
                subs, nums = m["subjects"].split("/"), m["numbers"].split("/")
                for code in dict.fromkeys(f"{x} {n}" for n in nums for x in subs):
                    if code not in known and profile["course_code"]["placeholder_number"] in code.split()[1]:   # a mask, never a course (M1)
                        mentions_excluded.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "excluded",
                                                  "reason": NOT_COURSES["placeholder"], "kept": ""})
                        continue
                    if code not in known and (code.split()[0] not in subjects or len(code.split()[1]) not in lengths):
                        mentions_excluded.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "excluded",
                                                  "reason": "subject prefix or number length never seen in this catalog's entries (e.g. a replaced code)", "kept": ""})
                        continue
                    if code.split()[0] in subjects and len(code.split()[1]) in lengths and code not in known:
                        known.add(code)
                        cid = f"{school_id}:{code.replace(' ', '')}"
                        courses.append({"fields": {"school_year_id": f"{school_id}:{year}", "school_id": school_id, "catalog_year": year,
                                                   "course_year_id": f"{cid}:{year}", "course_id": cid, "course_id_origin": "deterministic_derived",
                                                   "course_code_raw": code, "subject_prefix": code.split()[0], "course_number": code.split()[1],
                                                   "course_namespace": school_id, "description_observed": "0", "description_complete": "0",
                                                   "missing_reason": "course_description_not_found_in_extracted_listing",
                                                   "source_block_status": "reference_only", "review_status": "review_course_reference",
                                                   "course_source_block_ids": [], "course_pdf_pages": []},
                                        "flags": ["reference_only", "from_text_mention"],
                                        "occurrences": [{"page": p.number, "block": b.id, "in_courses_section": False}],
                                        "reference": {"context": b.text[max(0, m.start() - 60):m.end() + 60]}})

    current_refs, relationship_rejects = entry_relationship_references(canonical_entries, cp, policy, known, school_id, year)
    courses += current_refs

    run_id = time.strftime("%Y%m%dT%H%M%S") + f"_{school_id or 'catalog'}"
    out = Path(out_root) / run_id if write else None
    if out:
        out.mkdir(parents=True)
    with _sink(out, "blocks.jsonl", "w", encoding="utf-8") as fh:
        for p in pages:
            for b in p.blocks:
                fh.write(json.dumps({"id": b.id, "page": b.page, "kind": b.kind, "bbox": [round(x, 2) for x in b.bbox], "text": b.text}) + "\n")
    _write(out, "sections.json", json.dumps([s.__dict__ for s in secs], indent=0))
    _write(out, "page_diagnostics.json", json.dumps({p.number: p.diagnostics for p in pages}))
    with _sink(out, "courses.jsonl", "w", encoding="utf-8") as fh:
        for c in courses:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    unit_blocks = {bid for u in units for bid in u.blocks}
    policies = policies_mod.find(pages, secs, profile, unit_blocks | entry_ids)
    with _sink(out, "policies.jsonl", "w", encoding="utf-8") as fh:
        for x in policies:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    with _sink(out, "programs.jsonl", "w", encoding="utf-8") as fh:
        for u in units:
            fh.write(json.dumps(u.__dict__, ensure_ascii=False) + "\n")
    with _sink(out, "req_items.jsonl", "w", encoding="utf-8") as fh:
        for it in items:
            fh.write(json.dumps(it.__dict__, ensure_ascii=False) + "\n")
    groups = program_groups(units, items, profile)
    with _sink(out, "groups.jsonl", "w", encoding="utf-8") as fh:   # L3 requirement groups (M3): one line per group
        for g in groups:
            fh.write(json.dumps(g, ensure_ascii=False) + "\n")
    with _sink(out, "ledger_programs.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["source", "candidate", "page", "block", "disposition", "unit", "unit_id", "reason", "section_id"])
        w.writeheader()
        w.writerows(prog_ledger)
    ledger = course_ledger(pages, cp, entries, courses, by_no)
    add_reference_rows(ledger, courses)
    all_codes = {c["fields"]["course_code_raw"] for c in courses}
    seen_ex = set()
    for r in item_rejects + mentions_excluded + relationship_rejects:  # one row per rejected code (D21)
        if r["candidate"] not in seen_ex and r["candidate"] not in all_codes:
            seen_ex.add(r["candidate"])
            ledger.append(r)
    with _sink(out, "ledger_courses.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["candidate", "page", "block", "disposition", "reason", "kept"])
        w.writeheader()
        w.writerows(ledger)
    meta = {"run_id": run_id, "pdf": str(pdf), "school": school, "year": year, "profile": profile_name,
            "pages": len(pages), "course_heads": len(heads), "entries": len(entries), "courses": len(courses),
            "programs": len(units), "requirement_items": len(items),
            "reference_only_courses": sum(1 for c in courses if c["fields"]["source_block_status"] == "reference_only"),
            "heads_bold_required": cp.require_bold, "head_form": cp.head_form,
            "route_to_l4": "no_course_heads_detected" if not heads else "", "numbering_policy_pages": policy.pages,
            "program_route_to_l4": "no_programs_detected" if not units else "",   # V3G2a-10: no title form matched
            "core_section": core[0].title if core else "no core section found",   # V3G2a-11
            "adjudications": adj_meta,
            "outline_unresolved": sum(1 for r in prog_ledger if r["source"] == "outline" and r["disposition"] == "unresolved"),
            "seconds": round(time.time() - t0, 1)}
    _write(out, "run.json", json.dumps(meta, indent=1))
    meta_extra = {"policies": policies, "program_ledger": prog_ledger}   # in memory only (tests); the file is ledger_programs.csv
    return out, meta | meta_extra, pages, secs, courses, ledger, units, items


def reference_course(code, school_id, year, flags, occurrences, reference):
    """An evidenced code with no standalone offering: its offering fields have no source."""
    subject, number = code.split()
    cid = f"{school_id}:{subject}{number}"
    return {"fields": {"school_year_id": f"{school_id}:{year}", "school_id": school_id, "catalog_year": year,
                       "course_year_id": f"{cid}:{year}", "course_id": cid, "course_id_origin": "deterministic_derived",
                       "course_code_raw": code, "subject_prefix": subject, "course_number": number,
                       "course_namespace": school_id, "description_observed": "0", "description_complete": "0",
                       "missing_reason": "course_description_not_found_in_extracted_listing",
                       "source_block_status": "reference_only", "review_status": "review_course_reference",
                       "course_source_block_ids": [], "course_pdf_pages": []},
            "flags": flags, "occurrences": occurrences, "reference": reference}


def entry_relationship_references(entries, parser, policy, known, school_id, year):
    """Add references only from exact relationship clauses in canonical course entries."""
    observed = {entry.code for entry in entries}
    forms = {(entry.subject, len(entry.number)) for entry in entries}
    mask = parser.p["course_code"]["placeholder_number"]
    retired = [re.compile(rule.replace("X", r"[0-9A-Z]")) for rule, text, _, _ in policy.rules
               if re.search(r"\b(?:discontinued|retired)\b", text, re.I)]
    variants = [re.compile(rule.replace("X", r"[0-9A-Z]")) for rule, text, _, _ in policy.rules
                if rule.startswith("X") and any(word in text for word in policy.honors_words)]
    confusables = str.maketrans({"O": "0", "I": "1"})
    found, rejected = {}, {}
    for entry in entries:
        for code, relationship, text in explicit_current_references(parser, entry, observed, variants):
            if code in known or code in found or code in rejected:
                continue
            clause = " ".join(text.split())
            block = next((b for b in entry.blocks if clause in " ".join(b.text.split())), None)
            if block is None:
                continue
            subject, number = code.split()
            normalized = number.translate(confusables)
            if any(rule.fullmatch(number) for rule in retired):
                reason = "course-number form discontinued by the printed numbering policy"
            elif mask in number:
                reason = NOT_COURSES["placeholder"]
            elif (subject, len(number)) not in forms:
                reason = "subject or number length not established by a standalone catalog listing"
            elif normalized != number and f"{subject} {normalized}" in observed:
                reason = "printed code confusable with an independently listed number"
            else:
                found[code] = reference_course(code, school_id, year, ["reference_only", "from_course_relationship"],
                                               [{"page": block.page, "block": block.id, "in_courses_section": entry.in_courses}],
                                               {"owner_course": entry.code, "owner_entry_block": entry.blocks[0].id,
                                                "relationship": relationship, "context": text})
                continue
            rejected[code] = {"candidate": code, "page": block.page, "block": block.id, "disposition": "excluded",
                              "reason": f"{relationship} in {entry.code}: {reason}", "kept": ""}
    return list(found.values()), list(rejected.values())


def reference_only(pages, cp, groups, school_id, year):
    """A course printed only as a reference (e.g. CIVL 6830 on p.1602: code, title, credits, no entry anywhere) becomes a
    reference-only 03 record with no invented text, as the template does (G1R-06). Course references inside requirement
    lists are added by the requirements parser."""
    out, seen = [], set(groups)
    for p in pages:
        for b in p.blocks:
            m = cp.head.match(b.text) if b.kind == "text" else None
            if not m:
                continue
            code = f"{m['subject']} {m['number']}"
            if code in seen:
                continue
            seen.add(code)
            out.append(reference_course(code, school_id, year, ["reference_only"],
                                        [{"page": p.number, "block": b.id, "in_courses_section": False}],
                                        {"title_printed": " ".join(m["title"].split()), "credits_printed": m["credits"]}))
    return out


def requirement_text_uncovered(units, items, by_id, rp):
    """PLAN 3a (owner 11-30): a ledger row per program whose text prints course codes that no L3 item captured at all,
    or more than half of them; its prose goes to the L4 requirements unit and the program counts in C5 recall."""
    got = {}
    for it in items:
        got.setdefault(it.program_id, set()).update(it.codes)
    rows = []
    for u in units:
        printed = {c for bid in u.blocks if bid in by_id and by_id[bid].kind == "text" for c in rp.codes_in(by_id[bid].text)}
        missing = printed - got.get(u.section_id, set())
        if printed and (len(missing) == len(printed) or len(missing) > len(printed) / 2):
            rows.append({"source": "requirements", "candidate": u.title, "page": u.start_page, "block": u.blocks[0] if u.blocks else "",
                         "disposition": "requirement_text_uncovered", "unit": u.title, "unit_id": u.section_id,
                         "reason": f"{len(missing)} of {len(printed)} printed codes in no L3 item; prose sent to the L4 requirements unit, measured in C5 recall"})
    return rows


NOT_COURSES = {"replaced": "replaced code named in requirement text ('Replaces ...')",
               "placeholder": "placeholder code (a mask such as 6XXX for any course at that level), not a course"}


def code_template(rx, profile):
    """A profile pattern with {code} (the profile's course code grammar, groups unnamed) and {number} (its number part)
    filled in, so a rule about codes accepts every code form the parser does ('CS-102', 'ACCT/FIN 302', '4AA0')."""
    pat = (profile.get("course_code") or {}).get("pattern") or r"[A-Z]{2,5}\s?\d{3,4}"
    num = re.search(r"\(\?P<number>(.*)\)$", pat)
    unnamed = re.sub(r"\(\?P<\w+>", "(?:", pat)
    return rx.replace("{code}", unnamed).replace("{number}", num[1] if num else r"\d{3,4}")


def scoped_alternative_codes(match, parser):
    """A parenthetical bare alternative shares the unambiguous printed subject prefix."""
    primary = parser.codes_in(match["course"])
    if len(primary) != 1:
        return []
    subject, _, _ = primary[0].rpartition(" ")
    return [primary[0], f"{subject} {match['alternate']}"]


def bare_alternatives(items, courses, alternative, inline=None, inline_list=None):
    """'or 3040 General Entomology' under 'ENTM 4020 ...' (M3): an alternative row that prints a course number without
    its subject names the printed course entry with that number whose title begins the row text: the base row's subject
    first, else the only such entry ('or 3100 Plant Biology' under 'HORT 3000' is BIOL 3100). No match, no code.
    The same alternative printed inline (profile inline_alternative) adds its code to the row: 'ANTH 2000 Ethnographic
    Methods or 3700 Methods of Social Research' is ANTH 2000 or SOCY 3700 (owner adjudication 12-06, p.1036)."""
    import difflib
    norm = lambda x: " ".join(re.sub(r"[^a-z0-9]+", " ", x.lower()).split())
    by_no = {}
    for c in courses:
        f = c["fields"]
        if f["course_source_block_ids"]:
            by_no.setdefault(f["course_number"], []).append((f["course_code_raw"], norm(f["course_title_raw"])))
    prog = {}
    for it in items:
        prog.setdefault(it.program_id, []).append(it)
    def resolve(number, rest, subj):
        text = norm(rest)
        fits = [code for code, title in by_no.get(number, []) if title and (text.startswith(title) or
                difflib.SequenceMatcher(None, text[:len(title)], title).ratio() >= 0.85)]
        own = [c for c in fits if c.rsplit(" ", 1)[0] in subj]
        return own[:1] or (fits if len(fits) == 1 else [])

    out = []
    for it in items:
        m = re.match(r"(\S+)\s+(.+)$", re.sub(alternative, "", it.text, flags=re.I)) if it.kind == "alternative" else None
        if m and not it.codes and it.alt_of is not None:
            pick = resolve(m[1], m[2], {c.rsplit(" ", 1)[0] for c in prog[it.program_id][it.alt_of].codes})
            if pick:
                it = dataclasses.replace(it, codes=pick, code=pick[0])
        elif inline and inline_list and it.codes and re.search(inline, it.text):
            # the line offers alternatives: every bare number in its list ('PLPA 3000 ..., 3040 General Entomology, or
            # 3120 ...') is one, each named only if a course entry's title begins the text after it
            subj = {c.rsplit(" ", 1)[0] for c in it.codes}
            for m in re.finditer(inline_list, it.text):
                pick = resolve(m["number"], it.text[m.end():], subj)
                if pick and pick[0] not in it.codes:
                    it = dataclasses.replace(it, codes=it.codes + pick)
        out.append(it)
    return out


def placeholder_codes(it, known, mask):
    """A member code whose number carries the mask letter and matches no course entry ('BIOL 6XXX/7XXX Eco/Evo/Devo
    elec.') is a placeholder: it leaves the item's members (no 03 record, no 04 link to a course that does not exist)
    and is kept as a mention with role 'placeholder'; the item text stays verbatim (M1 12-03)."""
    ph = [c for c in it.codes if c not in known and mask in c.split()[-1]]
    if not ph:
        return it
    return dataclasses.replace(it, codes=[c for c in it.codes if c not in ph], mentions=it.mentions + [[c, "placeholder"] for c in ph])


def program_groups(units, items, profile):
    """L3 requirement groups of every program record (parsers/groups.py), keyed like the L4 owners: member, rule and
    prose entries are 'item:<program_id>:<index among that program's items>'; parent is the parent group's key
    '<program_id>:<n>' (n = reading order within the program, from 1)."""
    from .parsers.groups import GroupBuilder
    gb, by = GroupBuilder(profile), {}
    for it in items:
        by.setdefault(it.program_id, []).append(it.__dict__)
    out = []
    for u in units:
        its = by.get(u.section_id, [])
        for n, g in enumerate(gb.build(its), 1):
            ref = lambda ks: [f"item:{u.section_id}:{k}" for k in ks]
            out.append({"key": f"{u.section_id}:{n}", "program_id": u.section_id, "program": u.title, **g,
                        "parent": f"{u.section_id}:{g['parent'] + 1}" if g["parent"] is not None else None,
                        "rule": ref(g["rule"]), "members": ref(g["members"]), "prose": ref(g["prose"])})
    return out


def load_adjudications(school_id, year, secs):
    """Owner-signed dispositions for outline entries the rules leave unresolved (D21 individual adjudication; owner
    12-03): config/adjudications/<school_id>_<year>.yaml, an input, never an output. Keyed by title and start page.
    Only 'excluded' is accepted: a missed program is fixed in code, never signed away. Entries matching no outline
    entry are reported (a stale file must not hide anything)."""
    import hashlib
    path = ROOT / "config" / "adjudications" / f"{school_id}_{year}.yaml"
    if not path.exists():
        return {}, {"file": None}
    raw = path.read_bytes()
    out = {}
    for e in yaml.safe_load(raw)["entries"]:
        if e.get("disposition") != "excluded" or not e.get("reason") or not e.get("signed"):
            raise ValueError(f"{path.name}: entry {e.get('title')!r} needs disposition 'excluded', a reason and a signature")
        out[(" ".join(e["title"].split()), int(e["page"]))] = e
    present = {(" ".join(s.title.split()), s.start) for s in secs}
    return out, {"file": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(raw).hexdigest(), "entries": len(out),
                 "unmatched": [f"{t} (p.{p})" for t, p in out if (t, p) not in present]}


def course_ledger(pages, cp, entries, courses, by_no):
    """D21: every course-head candidate (regex match with or without the learned head style) gets a disposition."""
    kept = {(c["fields"]["course_source_block_ids"][0], c["fields"]["course_code_raw"]) for c in courses if c["fields"]["course_source_block_ids"]}
    refs = {(c["occurrences"][0]["block"], c["fields"]["course_code_raw"]) for c in courses if not c["fields"]["course_source_block_ids"]}
    entry_heads = {(e.blocks[0].id, e.code): e for e in entries}
    by_code = {c["fields"]["course_code_raw"]: c["fields"]["course_source_block_ids"][0] for c in courses if c["fields"]["course_source_block_ids"]}
    rows = []
    for p in pages:
        for b in (part for blk in p.blocks for part in cp.split_heads(blk)):   # one row per virtual segment (G2a-17)
            if b.kind != "text":
                continue
            m = cp.head.match(b.text)
            if not m:
                continue
            code = f"{m['subject']} {m['number']}"
            if (b.id, code) in kept:
                rows.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "extracted", "reason": "", "kept": b.id})
            elif (b.id, code) in entry_heads:
                canon = next(c for c in courses if c["fields"]["course_code_raw"] == code)
                rows.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "duplicate",
                             "reason": "same code listed elsewhere; canonical occurrence kept", "kept": canon["fields"]["course_source_block_ids"][0]})
            elif (b.id, code) in refs:
                rows.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "reference_only",
                             "reason": "printed as a reference with title and credits; no entry anywhere", "kept": b.id})
            elif code in by_code:
                rows.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "excluded",
                             "reason": "reference in a list (not the document's head style); course kept", "kept": by_code[code]})
            else:
                rows.append({"candidate": code, "page": p.number, "block": b.id, "disposition": "unresolved",
                             "reason": "matches the head pattern but not the document's head style, and no entry exists", "kept": ""})
    return rows


def add_reference_rows(ledger, courses):
    """Every reference-only record gets its own ledger row (source, block, code), unless a head row already covers it."""
    have = {(r["block"], r["candidate"]) for r in ledger}
    for c in courses:
        f = c["fields"]
        if f["source_block_status"] != "reference_only":
            continue
        o = c["occurrences"][0]
        if (o["block"], f["course_code_raw"]) not in have:
            src = next((x for x in c["flags"] if x.startswith("from_")), "head_pattern")
            relation = c.get("reference") or {}
            reason = f"{src}: named in requirement text, no entry anywhere"
            if src == "from_course_relationship":
                reason = f"{src}: explicit {relation['relationship']} in {relation['owner_course']}, no standalone listing"
            ledger.append({"candidate": f["course_code_raw"], "page": o["page"], "block": o["block"], "disposition": "reference_only",
                           "reason": reason, "kept": o["block"]})
