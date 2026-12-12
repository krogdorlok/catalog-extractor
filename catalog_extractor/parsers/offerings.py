"""Course offerings documents (D14): an offerings list (one entry per course and term or section) and a supplementary
list of courses not offered this year (bracketed). Entries are read line by line with their block ids and character
offsets, so every value keeps its provenance. Patterns come from the profile's 'offerings' section, never from code.
Merge: one 03 row per course code; the published course id links a supplementary-list code to its offerings code
(subject aliases learned from shared ids: LING 215 = Linguistics 215, CourseID 107809); one code under two ids is
kept as one row and flagged (Immunology 383); status: listed in the offerings document beats the supplementary list,
and a course in both is flagged."""
import collections
import re
from dataclasses import dataclass, field


@dataclass
class Line:
    page: int
    block: str
    start: int
    end: int
    text: str
    label: str = ""


@dataclass
class Entry:
    doc: str            # source document id
    kind: str           # 'listed' or 'supplementary'
    subject: str
    number: str
    title: str
    course_id: str      # the published id
    lines: list = field(default_factory=list)
    terms: list = field(default_factory=list)      # (term text, credits text, Line)
    sections: dict = field(default_factory=dict)   # label -> [Line]
    description: list = field(default_factory=list)
    attributes: list = field(default_factory=list)  # (key, value)
    attribute_lines: list = field(default_factory=list)  # (key Line, value Line)
    label_lines: dict = field(default_factory=dict)  # label -> its Line
    title_lines: list = field(default_factory=list)  # the lines printing the title
    department: str = ""
    section_subject: str = ""

    @property
    def code(self):
        return f"{self.subject} {self.number}"


def lines_of(pages, header):
    """Every text line outside running headers, with its block, character offsets and page label."""
    out = []
    for p in pages:
        for b in p.blocks:
            if b.kind != "text":
                continue
            pos = 0
            for raw in b.text.split("\n"):
                start, pos = pos, pos + len(raw) + 1
                t = raw.strip()
                if t and not any(h.search(t) for h in header):
                    out.append(Line(p.number, b.id, start + raw.index(t[0]), start + len(raw.rstrip()), t, p.label))
    return out


def _rx(cfg, key):
    return re.compile(cfg[key])


def table_of_contents(lines, cfg):
    """{subject heading: department} from the contents lines ('Linguistics....2160', 'Subject: Linguistics....2160')."""
    toc, dept = {}, ""
    rx, sub = _rx(cfg, "toc_line"), _rx(cfg, "subject_heading")
    for ln in lines:
        m = rx.match(ln.text)
        if not m:
            continue
        s = sub.match(m["name"])
        if s:
            toc[s["subject"].strip()] = dept
        else:
            dept = m["name"].strip()
    return toc


def parse_listed(lines, cfg, doc):
    """Entries of an offerings list: a head line ('Linguistics  215', '... 98 Section: 002') followed within a few
    lines by the title ending with the published id ('Phonological Theory II (107809)')."""
    head, title_id, term = _rx(cfg, "listed_head"), _rx(cfg, "listed_title_id"), _rx(cfg, "term_credits")
    sub, toc_rx = _rx(cfg, "subject_heading"), _rx(cfg, "toc_line")
    labels = cfg["labels"]
    value_lines = cfg.get("value_lines") or {}
    attr_start, attr_header = cfg["attributes_label"], cfg.get("attributes_header") or []
    toc = table_of_contents(lines, cfg)
    out, cur, subject_heading, i = [], None, "", 0
    while i < len(lines):
        ln = lines[i]
        s = sub.match(ln.text)
        if s and not toc_rx.match(ln.text):
            subject_heading = s["subject"].strip()
            cur = None
            i += 1
            continue
        m = head.match(ln.text)
        if m:
            k = next((j for j in range(i + 1, min(i + 4, len(lines))) if title_id.search(lines[j].text)), None)
            if k is not None and not any(head.match(lines[j].text) for j in range(i + 1, k)):   # the nearest head owns the id ('No FAINFO' attribute lines look like heads)
                t = title_id.search(lines[k].text)
                title = " ".join([x.text for x in lines[i + 1:k]] + [lines[k].text[:t.start()].strip()]).strip()
                cur = Entry(doc, "listed", " ".join(m["subject"].split()), m["number"], title, t["id"],
                            lines=lines[i:k + 1], department=toc.get(subject_heading, ""), section_subject=subject_heading,
                            title_lines=lines[i + 1:k + 1])
                cur.mode, cur.left = "people", 0
                out.append(cur)
                i = k + 1
                continue
        if cur is not None:
            cur.lines.append(ln)
            tm = term.match(ln.text)
            if tm:
                cur.terms.append((tm["term"], tm["credits"], ln))
                cur.mode = "after_term"
            elif ln.text in labels:
                cur.mode, cur.left = ln.text, value_lines.get(ln.text, 10 ** 6)
                cur.sections.setdefault(ln.text, [])
                cur.label_lines.setdefault(ln.text, ln)
            elif ln.text == attr_start:
                cur.mode = "attributes"
            elif cur.mode == "attributes":
                if ln.text not in attr_header:
                    cur.attributes.append(ln)
            elif cur.mode in labels and cur.left > 0:
                cur.sections[cur.mode].append(ln)
                cur.left -= 1
                if cur.left == 0:
                    cur.mode = "description"
            elif cur.mode in labels:
                cur.sections[cur.mode].append(ln)
            elif cur.mode == "description":
                cur.description.append(ln)
        i += 1
    for e in out:
        e.attribute_lines = list(zip(e.attributes[::2], e.attributes[1::2]))
        e.attributes = [(a.text, b.text) for a, b in e.attribute_lines]
    return out


def parse_supplementary(lines, cfg, doc, departments=()):
    """Entries of a supplementary list: 'LING  215 Phonological Theory II' then 'CourseID: 107809' within a few
    lines (a long title wraps), then labelled lines and the description. A line equal to a known department name
    (from the offerings list's contents) is a department heading, not description."""
    departments = set(departments)
    head, cid = _rx(cfg, "supplementary_head"), _rx(cfg, "supplementary_id")
    not_heading = re.compile(cfg["supplementary_heading_not"]) if cfg.get("supplementary_heading_not") else None
    labels = cfg.get("supplementary_labels") or []
    per_block = collections.Counter(ln.block for ln in lines)

    def entry_at(i):   # the CourseID line this head owns, else None (the nearest head owns the id)
        if i >= len(lines) or not head.match(lines[i].text):
            return None
        k = next((j for j in range(i + 1, min(i + 4, len(lines))) if cid.match(lines[j].text)), None)
        return k if k is not None and not any(head.match(lines[j].text) for j in range(i + 1, k)) else None

    def heading(i):   # a department heading: known from the offerings list, or by layout (review of d437bd4: 'Summer School')
        ln = lines[i]
        return ln.text in departments or (not_heading is not None and (i == 0 or lines[i - 1].page != ln.page)
                                          and per_block[ln.block] == 1 and not not_heading.search(ln.text) and entry_at(i + 1) is not None)
    out, cur, i, dept = [], None, 0, ""
    while i < len(lines):
        ln = lines[i]
        m = head.match(ln.text)
        k = entry_at(i)
        if k is not None:
            title = " ".join([m["title"].strip()] + [x.text for x in lines[i + 1:k]]).strip()
            cur = Entry(doc, "supplementary", m["subject"], m["number"], title, cid.match(lines[k].text)["id"],
                        lines=lines[i:k + 1], department=dept, title_lines=lines[i:k])
            cur.mode = None
            out.append(cur)
            i = k + 1
            continue
        if heading(i):
            dept, cur = ln.text, None
            i += 1
            continue
        if cur is not None:
            cur.lines.append(ln)
            lab = next((x for x in labels if ln.text.startswith(x)), None)
            if lab:
                cur.sections[lab] = [ln]
                cur.mode = lab
            else:
                cur.description.append(ln)
        elif not any(ln.text.startswith(x) for x in labels):
            dept = ln.text
        i += 1
    return out


def aliases(listed, supplementary):
    """{supplementary subject: listed subject}, learned from published ids printed in both documents (majority)."""
    by_id = {e.course_id: e for e in listed}
    votes = collections.defaultdict(collections.Counter)
    for e in supplementary:
        if e.course_id in by_id and e.number == by_id[e.course_id].number:
            votes[e.subject][by_id[e.course_id].subject] += 1
    return {s: c.most_common(1)[0][0] for s, c in votes.items()}


def _text(lines):
    return "\n".join(x.text for x in lines)


def _spans(lines):
    """description spans: offsets into the joined text and into each source block (one object per block)."""
    spans, pos = [], 0
    for ln in lines:
        n = len(ln.text)
        if spans and spans[-1]["source_block_id"] == ln.block and spans[-1]["source_end"] + 1 == ln.start:   # one line break apart:
            # the block slice equals the text slice (trailing or leading spaces in the source start a new span)
            s = spans[-1]
            s["end"], s["source_end"] = pos + n, ln.end
        else:
            spans.append({"start": pos, "end": pos + n, "source_start": ln.start, "source_end": ln.end,
                          "pdf_page": ln.page, "printed_page_label": ln.label, "source_block_id": ln.block})
        pos += n + 1
    return spans


def _credits(terms):
    vals = [float(x) for _, c, *_ in terms for x in re.split(r"\s*-\s*", c) if x]
    fmt = lambda v: str(int(v)) if v == int(v) else str(v)
    return (fmt(min(vals)), fmt(max(vals))) if vals else ("", "")


def merge(listed, supplementary, cfg, school_id, year):
    """One record per course code (fields as in courses.jsonl), canonical occurrence first: the first listed entry,
    else the supplementary one. Returns (courses, report)."""
    alias = aliases(listed, supplementary)
    level = cfg.get("level_attribute")
    by_code = collections.defaultdict(list)
    for e in listed:
        by_code[e.code].append(e)
    listed_ids = {e.course_id: e.code for e in listed}
    for e in supplementary:
        code = listed_ids.get(e.course_id) or f"{alias.get(e.subject, e.subject)} {e.number}"
        by_code[code].append(e)
    courses, report = [], collections.Counter()
    for code, occ in by_code.items():
        lst = [e for e in occ if e.kind == "listed"]
        sup = [e for e in occ if e.kind == "supplementary"]
        canon = lst[0] if lst else sup[0]
        ids = sorted({e.course_id for e in occ})
        flags = []
        if len(ids) > 1:
            flags.append("one_code_several_published_ids")
            report["one code, several published ids"] += 1
        if lst and sup:
            flags.append("listed_and_supplementary")
            report["listed and supplementary (listed wins)"] += 1
        if sup and any(e.subject != canon.subject for e in sup):
            report["merged through a subject alias"] += 1
        subject, number = canon.subject, canon.number   # as printed; the key (course_id) uses the aliased code
        # D14: listed beats supplementary; listed entries that differ among themselves are a conflict no precedence
        # settles: the field stays blank, the row is flagged and every occurrence goes to evidence (selected=0)
        flat = lambda t: " ".join(t.split())   # D14: listings are the same when their normalized text is (line wraps differ)
        desc_conflict = len({flat(_text(e.description)) for e in lst}) > 1
        title_conflict = len({flat(e.title) for e in lst}) > 1
        if desc_conflict or title_conflict:
            flags.append("listed_entries_differ")
            report["listed entries differ (description or title left blank)"] += 1
        desc = [] if desc_conflict else canon.description
        terms = [(t, c, ln, e.doc) for e in lst for t, c, ln in e.terms]
        lo, hi = _credits(terms)
        cite = [("course_code_raw", canon.doc, canon.lines[0])]   # (column, document, Line): the printed line each value
        cite += [("course_title_raw", canon.doc, ln) for ln in canon.title_lines if not title_conflict]   # comes from, in whichever entry
        first = {}
        for t, c, ln, d in terms:
            first.setdefault(t, (d, ln))   # the line that first prints each term, in value order
        cite += [("offering_frequency_raw", d, ln) for d, ln in first.values()]
        for col, v, side in (("credits_min", lo, 0), ("credits_max", hi, 1)):
            cite += [(col, d, ln) for t, c, ln, d in terms if v and _credits([(t, c)])[side] == v][:1]
        lv = next(((e.doc, a, b) for e in lst for a, b in e.attribute_lines if a.text == level), None)
        lvl = lv[2].text if lv else ""
        cite += [("course_level_raw", lv[0], lv[2])] if lv else []
        seen = set()
        for e in lst:
            for a, b in e.attribute_lines:
                if a.text != level and (a.text, b.text) not in seen:
                    seen.add((a.text, b.text))
                    cite += [("attributes_raw", e.doc, a), ("attributes_raw", e.doc, b)]
        empty = cfg.get("empty_values") or []
        def section(label):   # the first listed entry printing a non-empty section under this label: (lines, label line, document)
            e = next((e for e in lst if e.sections.get(label) and _text(e.sections[label]) not in empty), None)
            return (e.sections[label], e.label_lines.get(label), e.doc) if e else ([], None, "")
        req, req_label, req_doc = section(cfg.get("prerequisite_label"))
        std = next((v for rx, v in cfg.get("level_standardized") or [] if lvl and re.search(rx, lvl)), "")
        perm, perm_label, perm_doc = section(cfg.get("restriction_label"))
        perm_text = _text(perm)
        cite += [("prerequisites_raw", req_doc, ln) for ln in [req_label, *req] if req and ln]
        cite += [("restrictions_raw", perm_doc, ln) for ln in [perm_label, *perm] if perm_text and ln]
        cid = f"{school_id}:{code.replace(' ', '')}"
        differ = sorted({e.lines[0].page for e in occ if e is not canon and flat(_text(e.description)) != flat(_text(canon.description))})
        pages = sorted({x.page for x in canon.lines})
        f = {
            "school_year_id": f"{school_id}:{year}", "school_id": school_id, "catalog_year": year,
            "course_year_id": f"{cid}:{year}", "course_id": cid, "course_id_origin": "deterministic_derived",
            "course_code_raw": canon.code, "subject_prefix": subject, "course_number": number,
            "course_title_raw": "" if title_conflict else canon.title, "course_section_subject_raw": canon.section_subject,
            "course_namespace": school_id, "source_document_id": canon.doc,
            "course_offering_department_names": [canon.department] if canon.department else [],
            "course_offering_unit_pdf_pages": [canon.lines[0].page], "course_offering_unit_source_block_ids": [canon.lines[0].block],
            "course_offering_unit_resolution": "matching_course_catalog_listing" if canon.department else "no_scoped_listing_found",
            "credits_min": lo, "credits_max": hi, "course_level_raw": lvl, "course_level_standardized": std,
            "prerequisites_raw": f"{cfg.get('prerequisite_label')}\n{_text(req)}" if req else "",
            "restrictions_raw": f"{cfg.get('restriction_label')}\n{perm_text}" if perm_text else "",
            "offering_frequency_raw": "\n".join(dict.fromkeys(t for t, *_ in terms)),
            "attributes_raw": "\n".join(dict.fromkeys(f"{k}: {v}" for e in lst for k, v in e.attributes if k != level)),
            "course_pdf_pages": pages, "course_printed_page_labels": [next(x.label for x in canon.lines if x.page == p) for p in pages],
            "course_source_block_ids": list(dict.fromkeys(x.block for x in canon.lines)),
            "course_description_raw": _text(desc), "course_description_spans": _spans(desc),
            "description_observed": "1" if desc or desc_conflict else "0", "description_complete": "1" if desc else "0",
            "description_word_count": len(_text(desc).split()) if desc else "",
            "missing_reason": "" if desc else "conflicting_occurrences" if desc_conflict else "instructional_description_absent_in_course_block",
            "course_entry_raw": _text(canon.lines),
            "course_status": "listed" if lst else "bracketed_not_offered",
            "course_alternate_text_pdf_pages": differ,
            "extraction_method": "native_pymupdf_blocks", "ocr_used": "0", "ocr_review_required": "0",
            "source_block_status": "observed",
            "review_status": "review_course_reference" if {"one_code_several_published_ids", "listed_entries_differ"} & set(flags)
                             else "metadata_boundaries_automated",
            "cross_listing_codes": [], "equivalency_codes": [],
        }
        # the other occurrences (terms, sections, the other document, an alias code) stay as evidence, selected=0
        alt = [{"table": "03", "row_key": f["course_year_id"], "column": "course_code_raw", "source_document_id": e.doc,
                "pdf_page": e.lines[0].page, "source_block_id": e.lines[0].block, "char_start": e.lines[0].start,
                "char_end": e.lines[0].end, "occurrence": n + 2, "selected": 0, "published_id": e.course_id, "printed_code": e.code}
               for n, e in enumerate(x for x in occ if x is not canon)]
        other = [e for e in occ if e is not canon or desc_conflict or title_conflict]   # every occurrence when no value was chosen
        for col, lines_of_e, chosen in (("course_description_raw", lambda e: e.description, _text(desc) if desc else None),
                                        ("course_title_raw", lambda e: e.title_lines, None if title_conflict else canon.title)):
            for e in other:
                txt = _text(lines_of_e(e)) if col == "course_description_raw" else e.title
                if lines_of_e(e) and (chosen is None or flat(txt) != flat(chosen)):
                    alt += [{"table": "03", "row_key": f["course_year_id"], "column": col, "source_document_id": e.doc,
                             "pdf_page": sp["pdf_page"], "source_block_id": sp["source_block_id"], "char_start": sp["source_start"],
                             "char_end": sp["source_end"], "occurrence": len(alt) + 2, "selected": 0, "published_id": e.course_id,
                             "printed_code": e.code} for sp in _spans(lines_of_e(e))]
        alt += [{"table": "03", "row_key": f["course_year_id"], "column": col, "source_document_id": d, "pdf_page": ln.page,
                 "source_block_id": ln.block, "char_start": ln.start, "char_end": ln.end, "occurrence": n + 1, "selected": 1}
                for n, (col, d, ln) in enumerate(cite)]
        courses.append({"fields": f, "flags": flags, "published_ids": ids, "evidence_extra": alt,
                        "occurrences": [{"page": e.lines[0].page, "block": e.lines[0].block, "document": e.doc} for e in occ]})
    report["courses"] = len(courses)
    report["listed entries"] = len(listed)
    report["supplementary entries"] = len(supplementary)
    report["subject aliases learned"] = len(alias)
    return courses, dict(report), alias
