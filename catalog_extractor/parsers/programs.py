"""L3 program units: candidates from two independent sources, reconciled (D21):
1. outline entries whose titles match the profile's program lexicon (Curriculum in ..., '— BS', Minor, Certificate, Option);
2. the catalog's own program lists (bullets 'Name (p. N)' in list sections such as Undergraduate Majors).
Each unit spans from its heading block to the block before the next program heading (or its section end)."""
import collections
import re
from dataclasses import dataclass, field

BULLET = re.compile(r"^[•\-•]\s*(?P<name>.+?)\s*\(p\.\s*(?P<page>\d+)\)\s*$")


@dataclass
class Program:
    title: str
    record_type: str
    award: str
    level: str
    start_page: int
    end_page: int
    section_id: int
    path: list
    blocks: list = field(default_factory=list)   # block ids of the unit, document order
    list_refs: list = field(default_factory=list)
    occurrences: list = field(default_factory=list)   # verbatim reprints of this record elsewhere (V3G2a-03); section_id is the program id


def norm(t):
    return re.sub(r"\bon line\b", "online", re.sub(r"[^a-z0-9]+", " ", t.lower())).strip()


def pattern(p, lex):
    """A profile pattern with '{abbr}' expanded to the profile's degree abbreviations, each with optional periods."""
    abbr = "|".join(r"\.?".join(re.escape(c) for c in a) + r"\.?" for a in sorted(lex.get("degree_abbreviations", []), key=len, reverse=True))
    return p.replace("{abbr}", abbr or "(?!)")


def classify(title, lex):
    """(record_type, award) from the title; record types are our vocabulary (dictionary 02.program_record_type)."""
    for kind, pats in lex["record_types"].items():
        if any(re.search(p, title, re.I) for p in pats):
            rtype = kind
            break
    else:
        rtype = "degree"
    m = next((m for p in lex["award_patterns"] if (m := re.search(pattern(p, lex), title))), None)
    award = m["award"].strip() if m else ""
    return rtype, award


def level_of(path, lex, award=""):
    """A level of the levels table anywhere in the path (a combined pathway first, then an exact level heading); else a
    level word in a path entry (nearest first); else the award ('BS' undergraduate, 'MA' graduate); else blank
    (V3G2a-10). The printed award wins over a level heading it contradicts (every award graduate: 'Counseling
    Psychology — MA, PhD' printed under the undergraduate part, p.529), never over a combined pathway."""
    parts = [x.strip() for x in re.split(r"[,/]", award or "") if x.strip()]
    by_award = {lvl for x in parts for lvl, pats in lex.get("award_levels", {}).items() if any(re.search(p, x) for p in pats)}
    by_award = next(iter(by_award)) if len(by_award) == 1 and all(
        any(re.search(p, x) for pats in lex.get("award_levels", {}).values() for p in pats) for x in parts) else ""
    for lvl, pats in lex["levels"].items():
        if any(re.search(p, t, re.I) for t in path for p in pats):
            return lvl if lvl == "combined" or not by_award else by_award
    for t in path[::-1]:
        for lvl, pats in lex.get("levels_anywhere", {}).items():
            if any(re.search(p, t, re.I) for p in pats):
                return by_award or lvl
    for lvl, pats in lex.get("award_levels", {}).items():   # no level in the path: the award, as before
        if award and any(re.search(p, award) for p in pats):
            return lvl
    return ""


def outline_candidates(secs, lex):
    """Outline entries with a program title form, plus every leaf entry directly under a list heading whose type the
    profile names ('Graduate Minors' > 'Ecology': a minor without the word, V3G2a-09). A typed heading's own children
    that are headings (with children) or sit under a link are never taken."""
    pats = [re.compile(pattern(p, lex), re.I) for p in lex["outline_patterns"]]
    generic = {t.lower() for t in lex["generic_titles"]}
    list_type = {k.lower(): v for k, v in lex["list_types"].items()}
    by_id = {s.id: s for s in secs}
    parents = {s.parent for s in secs}
    out = []
    for s in secs:
        head = by_id.get(s.parent)
        typed = (head is not None and head.kind != "link" and head.title.lower() in list_type and s.id not in parents and s.kind == "other")
        if s.kind in ("courses", "subject") or s.title.lower() in generic or not (typed or any(p.search(s.title) for p in pats)):
            continue
        rtype, award = classify(s.title, lex)
        if typed and rtype == "degree":   # the list's own type wins over a title without a type word
            rtype = list_type[head.title.lower()]
        out.append(Program(s.title, rtype, award, level_of(s.path + [s.title], lex, award), s.start, s.end, s.id, s.path,
                           list_refs=[] if s.kind != "link" else ["outline_cross_reference"]))
    return out


def list_link_target(page, block, line, target_page):
    """Get one unambiguous PDF GoTo position attributed to this printed bullet."""
    source = [row for row in block.lines if " ".join(row.text.split()) == " ".join(line.split())]
    if len(source) != 1:
        return None
    x0, y0, x1, y1 = source[0].bbox
    destinations = {link.target_y for link in page.local_links if link.target_page == target_page
                    and x0 < link.bbox[2] and link.bbox[0] < x1
                    and y0 < link.bbox[3] and link.bbox[1] < y1}
    return next(iter(destinations)) if len(destinations) == 1 else None


def list_candidates(pages, secs, lex):
    """Bullets with page links inside list sections (titles from the profile). Bullets that link back into the list
    itself (college index lines) are dropped."""
    titles = {t.lower() for t in lex["list_section_titles"]}
    lists = [s for s in secs if s.title.lower() in titles and s.kind != "link"]
    out = []
    for p in pages:
        sec = next((s for s in lists if s.start <= p.number <= s.end), None)
        if not sec:
            continue
        for b in p.blocks:
            for line in b.text.split("\n"):
                m = BULLET.match(line.strip())
                if m and not (sec.start <= int(m["page"]) <= sec.end):
                    target_page = int(m["page"])
                    out.append({"name": " ".join(m["name"].split()), "page": target_page, "block": b.id, "list": sec.title,
                                "target_y": list_link_target(p, b, line, target_page)})
    return out


from ..structure import heading_block  # noqa: E402  (shared with section location)


def printed_heading(page, name, min_overlap=0.5):
    """Best heading-sized text block on a page whose words overlap the name (for programs without an outline entry,
    e.g. 'Bachelor of Computer Science (On-line)' on p.640)."""
    best = None
    for b in page.blocks:
        if b.kind != "text" or not b.lines or not b.lines[0].spans or len(norm(b.text).split()) > 12:
            continue
        if not b.lines[0].spans[0].bold:
            continue
        o = overlap(name, b.text)
        if o >= min_overlap and (best is None or o > best[0]):
            best = (o, b)
    return best[1] if best else None


def heading_candidates(page, title, min_overlap=0.6):
    """Every block on the page that could print this program's heading, best first: larger type first (a 16 pt heading
    beats a 9 pt table caption with a closer spelling, 'Movement Skill Analysis - GCRT' p.1574, V3G2a-01), then an
    exact or contained title match, then spelling similarity."""
    import difflib
    hb = heading_block(page, title)
    out = []
    for b in page.blocks:
        if b.kind != "text" or not b.lines or not b.lines[0].spans:
            continue
        short_bold = len(norm(b.text).split()) <= 12 and b.lines[0].spans[0].bold
        if b is not hb and not (short_bold and overlap(title, b.text) >= min_overlap):
            continue
        sim = difflib.SequenceMatcher(None, norm(title), norm(b.text)).ratio()
        out.append(((round(b.lines[0].spans[0].size, 1), 1 if b is hb else 0, round(sim, 3)), b))
    out.sort(key=lambda x: (x[0], -x[1].number), reverse=True)
    # only the largest type found for this title can be its heading: when that block is taken, a smaller table caption
    # ('Business - Management Concentration (PhD)', 9 pt, p.1449) is never a fallback
    return [x for x in out if x[0][0] == out[0][0][0]] if out else []


def curriculum_units(by_no, secs, lex, owned):
    """A leaf outline entry that is no program and holds none ('James Harrison College of Pharmacy') but prints a
    curriculum heading followed by a term grid ('Doctor of Pharmacy Curriculum', p.1100): the heading starts a program
    unit, titled as printed; the award comes from the name in the heading. The unit stops at the next list heading
    ('Graduate Programs') or the end of the entry. Patterns: profile curriculum_heading and term_grid."""
    heads = [re.compile(p) for p in lex.get("curriculum_heading") or []]
    row_heads = [re.compile(p) for p in lex.get("curriculum_heading_row_only") or []]
    grid = re.compile(lex["term_grid"]) if lex.get("term_grid") else None
    row = re.compile(lex["curriculum_row"]) if lex.get("curriculum_row") else None
    mark = re.compile(lex["curriculum_mark"]) if lex.get("curriculum_mark") else None
    if (not heads and not row_heads) or (grid is None and row is None and mark is None):
        return []
    parents = {s.parent for s in secs}
    by_sec = {s.id: s for s in secs}
    lists = {t.lower() for t in lex.get("list_section_titles") or []}
    flat = lambda b: " ".join(b.text.split())
    claimed = set()
    out = []

    def under_claimed(sec):
        seen = set()
        cur = sec
        while cur is not None and cur.id not in seen:
            if cur.id in claimed:
                return True
            seen.add(cur.id)
            cur = by_sec.get(cur.parent)
        return False

    for s in secs:
        if s.kind in ("link", "courses") or s.id in parents or s.id in owned or under_claimed(s) or not getattr(s, "pos", None):
            continue
        end = getattr(s, "end_pos", (10 ** 9, 0))
        blocks = [b for n in range(s.start, min(s.end, max(by_no)) + 1) if n in by_no for b in by_no[n].blocks
                  if b.kind == "text" and s.pos <= (b.page, b.number) < end]
        for k, b in enumerate(blocks):
            raw = flat(b)
            strict = next((h.match(raw) for h in heads if h.match(raw)), None)
            loose = None if strict else next((h.match(raw) for h in row_heads if h.match(raw)), None)
            later = [flat(x) for x in blocks[k + 1:k + 4]]
            same_mark = bool(mark and mark.search(raw))
            if strict is not None and (same_mark or any(f.search(t) for t in later for f in (grid, row) if f)):
                m = strict
                names = sorted((s.title, *getattr(s, "path", [])), key=len, reverse=True)
                title = next((n for n in names if same_mark and n and raw.startswith(n)), raw if not same_mark else m["name"].strip())
            elif loose is not None and row and any(row.search(t) for t in [raw, *later]):
                m = loose
                title = m["name"].strip()
            else:
                continue
            rtype, award = classify(m["name"], lex)
            pr = Program(title, rtype, award, level_of(s.path + [s.title], lex, award), b.page, b.page, s.id,
                         s.path + [s.title], list_refs=["printed_heading", "curriculum_heading"])
            pr.start_block = b.number
            pr.stop_at = next(((x.page, x.number) for x in blocks[k + 1:] if flat(x).lower() in lists), end)
            out.append(pr)
            claimed.add(s.id)
            break   # one curriculum per entry; a second one would need its own boundary
    return out


def linked_certificate_units(pages, secs, lex, programs, list_refs):
    """Recover a printed, front-labelled certificate supported by an exact directory pointer."""
    from ..structure import innermost_at

    if not lex.get("linked_certificate_heading") or not lex.get("linked_certificate_pointer"):
        return [], []
    heading = re.compile(lex["linked_certificate_heading"])
    pointer = re.compile(lex["linked_certificate_pointer"])
    headings = {}
    page_by_number = {page.number: page for page in pages}
    for page in pages:
        text_blocks = [b for b in page.blocks if b.kind == "text" and b.lines and b.lines[0].spans]
        for index, block in enumerate(text_blocks):
            span = block.lines[0].spans[0]
            marked = heading.fullmatch(" ".join(block.text.split()))
            if not (marked and span.bold and len(block.lines) == 1):
                continue
            stop = next(((b.page, b.number) for b in text_blocks[index + 1:]
                         if b.lines[0].spans[0].bold and b.lines[0].spans[0].size >= span.size), None)
            key = (page.number, norm(marked["name"]))
            headings.setdefault(key, []).append((block, marked, stop))
    pointers = collections.defaultdict(list)
    already = {(r["block"], r["page"], norm(r["name"])) for r in list_refs}
    for page in pages:
        for block in page.blocks:
            if block.kind != "text":
                continue
            for line in block.text.splitlines():
                bullet = BULLET.fullmatch(line.strip())
                named = pointer.fullmatch(bullet["name"].strip()) if bullet else None
                if not named:
                    continue
                target = int(bullet["page"])
                key = (target, norm(named["name"]))
                seen = (block.id, target, norm(bullet["name"]))
                if target != page.number and key in headings and seen not in already:
                    pointers[key].append({"name": bullet["name"].strip(), "page": target,
                                          "block": block.id, "list": "certificates"})
                    already.add(seen)
    recovered, refs = [], []
    section_id = max((s.id for s in secs), default=0)
    generic = {s.lower() for s in lex["generic_titles"]}
    for (page, name), matches in headings.items():
        matched_refs = pointers.get((page, name), [])
        if not matched_refs or len(matches) != 1:
            continue
        block, marked, stop = matches[0]
        if any(pr.start_page == page and
               (norm(pr.title) == norm(marked[0]) or
                (pr.record_type == "certificate" and printed_heading(page_by_number[page], pr.title) is block))
               for pr in programs):
            continue
        sec = innermost_at(secs, page, block.number)
        path = sec.path + ([sec.title] if sec.title.lower() not in generic else []) if sec else []
        section_id += 1
        pr = Program(marked[0], "certificate", marked["award"], level_of(path, lex, marked["award"]),
                     page, page, section_id, path, list_refs=["printed_heading", "linked_certificate"])
        pr.start_block = block.number
        if stop:
            pr.stop_at = stop
        recovered.append(pr)
        refs.extend(matched_refs)
    return recovered, refs


def build_units(pages, secs, lex):
    """Program units with their blocks, plus the reconciliation ledger between the two candidate sources.
    Candidates are reconciled per entity (name and page), never per page (G2a-04)."""
    from ..structure import innermost_at
    by_no = {p.number: p for p in pages}
    progs = [p for p in outline_candidates(secs, lex) if "outline_cross_reference" not in p.list_refs]
    refs = list_candidates(pages, secs, lex)
    list_type = {k.lower(): v for k, v in lex["list_types"].items()}
    for r in refs:
        if re.search(lex["index_link"], r["name"]):
            continue
        if any(pr.start_page == r["page"] and overlap(r["name"], pr.title) >= 0.5 for pr in progs):
            continue
        rtype_list = list_type.get(r["list"].lower(), "")
        s = max((s for s in secs if s.kind not in ("link", "courses", "subject") and s.start == r["page"]),
                key=lambda s: overlap(r["name"], s.title), default=None)
        if s is not None and overlap(r["name"], s.title) >= 0.5:
            rtype, award = classify(s.title, lex)
            pr = Program(s.title, rtype if rtype != "degree" or not rtype_list else rtype_list, award, level_of(s.path + [s.title], lex, award),
                         s.start, s.end, s.id, s.path, list_refs=["from_list"])
            progs.append(pr)
            continue
        hb = printed_heading(by_no[r["page"]], r["name"]) if r["page"] in by_no else None
        if hb is not None:   # no outline entry: the printed heading starts the unit
            sec = innermost_at(secs, hb.page, hb.number)
            title = " ".join(hb.text.split())
            rtype, award = classify(title, lex)
            pr = Program(title, rtype if rtype != "degree" or not rtype_list else rtype_list, award,
                         level_of((sec.path + [sec.title]) if sec else [], lex, award), hb.page, hb.page, sec.id if sec else -1,
                         (sec.path + [sec.title]) if sec else [], list_refs=["from_list", "printed_heading"])
            pr.start_block = hb.number
            progs.append(pr)
    progs += curriculum_units(by_no, secs, lex, {pr.section_id for pr in progs})
    certificates, certificate_refs = linked_certificate_units(pages, secs, lex, progs, refs)
    progs += certificates
    refs += certificate_refs
    # unit start positions: the printed heading; never a shared or guessed position (G2a CR P1-a). The headings of a page
    # are assigned jointly, best match first, so a parent's fuzzy match cannot take its child's exact heading
    # ('Chemistry and Biochemistry — MS, PhD' vs 'Chemistry — MS', p.1452, V3G2a-02)
    starts, flagged, aliases = [], [], []
    taken = {}
    for pr in progs:
        if getattr(pr, "start_block", None) is not None:
            taken[(pr.start_page, pr.start_block)] = pr
            starts.append(((pr.start_page, pr.start_block), pr))
    pending = [pr for pr in progs if getattr(pr, "start_block", None) is None]
    cands = {id(pr): (heading_candidates(by_no[pr.start_page], pr.title) if pr.start_page in by_no else []) for pr in pending}
    order = sorted(((sc, -b.number, k, b) for k, pr in enumerate(pending) for sc, b in cands[id(pr)]), key=lambda x: (x[0], x[1], -x[2]), reverse=True)
    done = set()
    for sc, _, k, b in order:
        pr = pending[k]
        at = (pr.start_page, b.number)
        if k in done or at in taken:
            continue
        taken[at] = pr
        done.add(k)
        starts.append((at, pr))
    # headings follow outline order on a page: a parent overview prints before its child even when both print the
    # same heading ('Business (Management Concentration) — PhD' at b001 and b009, p.1449); reorder when every block
    # stays a candidate of its new program
    by_page = {}
    for i, (at, pr) in enumerate(starts):
        if pr in pending:
            by_page.setdefault(at[0], []).append(i)
    for pg, idx in by_page.items():
        progs_sorted = sorted((starts[i][1] for i in idx), key=lambda pr: pr.section_id)
        ats = sorted(starts[i][0] for i in idx)
        ok = all(any(b.number == at[1] for _, b in cands[id(pr)]) for pr, at in zip(progs_sorted, ats))
        if ok and [starts[i][1] for i in sorted(idx, key=lambda i: starts[i][0])] != progs_sorted:
            for i, pr, at in zip(sorted(idx), progs_sorted, ats):
                starts[i] = (at, pr)
                taken[at] = pr
    for k, pr in enumerate(pending):
        if k in done:
            continue
        top = cands[id(pr)][0][1] if cands[id(pr)] else None
        owner = taken.get((pr.start_page, top.number)) if top is not None else None
        if owner is not None and overlap(pr.title, owner.title) >= 0.8:
            aliases.append((pr, owner))   # two outline entries name one printed program (p.1449)
        else:
            flagged.append(pr)        # heading not found: no blocks rather than another program's text
    starts.sort(key=lambda x: x[0])
    order = [b for p in pages for b in p.blocks if b.kind == "text"]
    pos = {b.id: (b.page, b.number) for b in order}
    page_of = {b.id: b.page for b in order}
    # every real section is a boundary (dropping unresolved ones let Aviation Hospitality Management absorb the next
    # school's pages, G2a re-check CR P1-a). A program section takes its unit's start; any other section whose heading
    # was not found is placed at the next unit start on its page, and at the page top only when none starts there
    # (a page-top boundary orphaned the previous program's continuation rows, V3G2a-01)
    start_of = {pr.section_id: at for at, pr in starts if "curriculum_heading" not in pr.list_refs}
    floor, last = {}, None   # an unlocated section follows the located one printed before it on its page ('Certificates'
    for s in secs:           # after 'Minors', p.1260: the page top cut the Pre-Veterinary senior year off its program)
        if s.kind == "link" or not getattr(s, "pos", None):
            continue
        if s.pos[1] >= 0:
            last = start_of.get(s.id, s.pos)
        elif last is not None and last[0] == s.pos[0]:
            floor[s.id] = last
    def boundary(s):
        if s.id in start_of:   # a program's own section starts where its unit starts (p.1574 caption vs heading)
            return start_of[s.id]
        if s.pos[1] >= 0:
            return s.pos
        low = floor.get(s.id, s.pos)
        return min((at for at, _ in starts if at[0] == s.pos[0] and at >= low), default=low)
    sec_at = [(boundary(s), s.level) for s in secs if s.kind != "link" and getattr(s, "pos", None)]
    level = {s.id: s.level for s in secs}
    for k, (at, pr) in enumerate(starts):
        nxt = starts[k + 1][0] if k + 1 < len(starts) else (10 ** 9, 0)
        lv = level.get(pr.section_id, 99)
        sec_next = min((p for p, l in sec_at if p > at and l <= lv), default=(10 ** 9, 0))
        stop = min(nxt, sec_next, getattr(pr, "stop_at", (10 ** 9, 0)))
        pr.blocks = [b.id for b in order if at <= pos[b.id] < stop]
        if pr.blocks:   # pages from the final block selection (G2a-08)
            pr.start_page, pr.end_page = page_of[pr.blocks[0]], page_of[pr.blocks[-1]]
    # verbatim reprints (same title, same text, e.g. Counseling pp.528-536 and 1643-1646) are one program with an
    # occurrences list, parsed once; a same-title record whose text differs stays separate and is flagged (V3G2a-03).
    # Never merged on identical items alone (Anthropology and English minors share items but are different programs)
    text_of = {b.id: b.text for b in order}
    body = lambda pr: " ".join(" ".join(text_of[x] for x in pr.blocks).split())
    first, kept, reprints = {}, [], []
    for at, pr in starts:
        key = (norm(pr.title), body(pr))
        if pr.blocks and key in first:
            orig = first[key]
            orig.occurrences.append({"section_id": pr.section_id, "start_page": pr.start_page, "end_page": pr.end_page, "blocks": pr.blocks})
            reprints.append((pr, orig))
            continue
        if pr.blocks:
            first[key] = pr
        elif "curriculum_heading" in pr.list_refs:
            continue
        kept.append((at, pr))
    starts = kept
    same_title = collections.Counter(norm(pr.title) for _, pr in starts)
    # The same page can hold a major, a minor and the end of the preceding award.
    # An exact GoTo/bookmark coordinate identifies the printed heading among them.
    sections_by_id = {s.id: s for s in secs}
    exact_targets = collections.defaultdict(dict)
    for at, pr in starts:
        anchors = [(at, pr.section_id)]
        anchors += [(pos[o["blocks"][0]], o["section_id"]) for o in pr.occurrences if o["blocks"]]
        for anchor, sid in anchors:
            section = sections_by_id.get(sid)
            if section and section.top is not None and section.pos == anchor:
                exact_targets[section.start, section.top][pr.section_id] = pr
    ledger = []
    for r in refs:
        cands = [pr for _, pr in starts if pr.start_page == r["page"] or r["page"] in range(pr.start_page, pr.end_page + 1)
                 or any(o["start_page"] <= r["page"] <= o["end_page"] for o in pr.occurrences)]
        targets = exact_targets.get((r["page"], r.get("target_y")), {})
        exact = next(iter(targets.values())) if len(targets) == 1 and not re.search(lex["index_link"], r["name"]) else None
        best = exact or max(cands, key=lambda pr: overlap(r["name"], pr.title), default=None)
        if best is not None and (exact or overlap(r["name"], best.title) >= 0.5):
            best.list_refs.append(r["block"])
            reason = "PDF link matches the kept program bookmark" if exact else ""
            ledger.append({"source": "list", "candidate": r["name"], "page": r["page"], "block": r["block"], "disposition": "matched", "unit": best.title, "unit_id": best.section_id, "reason": reason, "section_id": ""})
        elif re.search(lex["index_link"], r["name"]):
            ledger.append({"source": "list", "candidate": r["name"], "page": r["page"], "block": r["block"], "disposition": "excluded", "unit": "", "reason": "index link to a college or school, not a program", "section_id": ""})
        elif cands:
            ledger.append({"source": "list", "candidate": r["name"], "page": r["page"], "block": r["block"], "disposition": "matched_inside",
                           "unit": cands[-1].title, "unit_id": cands[-1].section_id, "reason": "link lands inside a unit (option or sub-heading)", "section_id": ""})
        else:
            ledger.append({"source": "list", "candidate": r["name"], "page": r["page"], "block": r["block"], "disposition": "unresolved", "unit": "",
                           "reason": "no program unit or printed heading found for the linked page", "section_id": ""})
    for _, pr in starts:
        ledger.append({"source": "outline" if "printed_heading" not in pr.list_refs else "printed_heading", "candidate": pr.title, "page": pr.start_page,
                       "block": pr.blocks[0] if pr.blocks else "", "disposition": "extracted", "unit": pr.title, "unit_id": pr.section_id,
                       "reason": "; ".join(x for x in ["" if pr.list_refs else "not in a program list",
                                                       "printed curriculum heading inside an outline entry that is not a program; not in a program list"
                                                       if "curriculum_heading" in pr.list_refs else "",
                                                       "same title as another record, text differs: adjudicate" if same_title[norm(pr.title)] > 1 else ""] if x),
                       "section_id": pr.section_id if "printed_heading" not in pr.list_refs else ""})
    for pr, orig in reprints:
        ledger.append({"source": "outline", "candidate": pr.title, "page": pr.start_page, "block": pr.blocks[0], "disposition": "reprint_of",
                       "unit": orig.title, "unit_id": orig.section_id, "reason": f"verbatim reprint of the record at p.{orig.start_page}; kept as an occurrence",
                       "section_id": pr.section_id})
    for pr in flagged:
        ledger.append({"source": "outline", "candidate": pr.title, "page": pr.start_page, "block": "", "disposition": "unresolved", "unit": "",
                       "reason": "printed heading not found on its start page: no blocks assigned", "section_id": pr.section_id})
    for pr, owner in aliases:
        ledger.append({"source": "outline", "candidate": pr.title, "page": pr.start_page, "block": owner.blocks[0] if owner.blocks else "",
                       "disposition": "same_as", "unit": owner.title, "unit_id": owner.section_id, "reason": "a second outline entry names the same printed program (alternate name)",
                       "section_id": pr.section_id})
    return [pr for _, pr in starts], ledger


# outline dispositions (D21, V3G2a-09, owner 12-03): one ledger row per outline entry. Fixed reasons, so the Phase 4
# release check and the seeded exclusion audit (D21) can count and stratify them.
EXCLUDED_REASONS = {"course_section": "course section (course entries, not a program)",
                    "cross_reference": "outline cross-reference to an earlier entry",
                    "list_heading": "list heading (groups programs, not a program)",
                    "organizational_unit": "organizational unit or heading above programs (college, school, department, level)",
                    "program_component": "component inside an extracted program",
                    "information_section": "information section in an outline part that holds no program"}


def outline_dispositions(secs, ledger, unit_word, list_titles, adjudicated=None):
    """Rows for the outline entries that no program row covers yet. Order: an owner-signed adjudication (keyed by title
    and start page, D21 individual adjudication) wins; then course section, cross-reference, component of an extracted
    program, list heading, organizational unit (an ancestor of a program, or a title with a unit word), information
    section (only where the top-level part holds no program); anything else is 'unresolved', listed for adjudication,
    never guessed (a catch-all would hide missed programs: the graduate minors were found this way)."""
    by_id = {s.id: s for s in secs}
    covered = {r["section_id"] for r in ledger if r.get("section_id") not in ("", None)}
    progs = {r["section_id"] for r in ledger if r.get("section_id") not in ("", None) and r["disposition"] in ("extracted", "reprint_of", "same_as")}
    def chain(s):   # ancestors, nearest first
        out, x = [], by_id.get(s.parent)
        while x is not None:
            out.append(x)
            x = by_id.get(x.parent)
        return out
    ancestors = {a.id for sid in progs if sid in by_id for a in chain(by_id[sid])}
    tops = {(chain(by_id[sid]) or [by_id[sid]])[-1].id for sid in progs if sid in by_id}
    lists = {t.lower() for t in list_titles}
    adjudicated = adjudicated or {}
    rows = []
    for s in secs:
        if s.id in covered:
            continue
        up = chain(s)
        owner = next((a for a in up if a.id in progs), None)
        key = (" ".join(s.title.split()), s.start)
        disp, unit, unit_id = "excluded", "", ""
        if key in adjudicated:
            disp, reason = adjudicated[key]["disposition"], adjudicated[key]["reason"] + " (owner adjudication)"
        elif s.kind in ("courses", "subject"):
            reason = EXCLUDED_REASONS["course_section"]
        elif s.kind == "link":
            reason = EXCLUDED_REASONS["cross_reference"]
        elif owner is not None:
            reason, unit, unit_id = EXCLUDED_REASONS["program_component"], owner.title, owner.id
        elif s.title.strip().lower() in lists:
            reason = EXCLUDED_REASONS["list_heading"]
        elif s.id in ancestors or re.search(unit_word, s.title):
            reason = EXCLUDED_REASONS["organizational_unit"]
        elif (up[-1] if up else s).id not in tops:
            reason = EXCLUDED_REASONS["information_section"]
        else:
            disp, reason = "unresolved", "not a program title form, inside an outline part that holds programs: adjudicate"
        rows.append({"source": "outline", "candidate": s.title, "page": s.start, "block": "", "disposition": disp, "unit": unit,
                     "unit_id": unit_id, "reason": reason, "section_id": s.id})
    return rows


def overlap(a, b):
    """Word overlap of two names (ignoring filler words), with near-identical words counted as shared ('Entomolgy')."""
    import difflib
    stop = {"in", "of", "and", "the", "curriculum"}
    x, y = set(norm(a).split()) - stop, set(norm(b).split()) - stop
    shared = sum(1 for w in x if w in y or any(difflib.SequenceMatcher(None, w, v).ratio() >= 0.85 for v in y))
    return shared / max(1, min(len(x), len(y)))


def _overlap_exact(a, b):
    x, y = set(norm(a).split()) - {"in", "of", "and", "the", "curriculum"}, set(norm(b).split()) - {"in", "of", "and", "the", "curriculum"}
    return len(x & y) / max(1, min(len(x), len(y)))
