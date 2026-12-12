"""L2 structure: a section tree from the PDF outline (D2), with page ranges and ancestor paths.
Fallback for PDFs without an outline: font-rank headings (largest bold sizes) become sections."""
import collections
from dataclasses import dataclass, field

import pymupdf


@dataclass
class Section:
    id: int
    level: int
    title: str
    start: int            # first PDF page (1-based)
    end: int              # last PDF page, inclusive
    parent: int | None
    path: list = field(default_factory=list)   # ancestor titles, outermost first, excluding self
    kind: str = ""        # courses | other (programs are typed later)
    top: float | None = None   # the outline destination's y coordinate (section_bookmark_top), when the outline gives one


def from_outline(pdf_path, page_count):
    toc = pymupdf.open(pdf_path).get_toc(simple=False)
    if not toc:
        return []
    secs, stack = [], []
    for i, (lvl, title, page, *dest) in enumerate(toc):
        while stack and stack[-1].level >= lvl:
            stack.pop()
        s = Section(i, lvl, title.strip(), page, page, stack[-1].id if stack else None, [x.title for x in stack])
        to = (dest[0] or {}).get("to") if dest and isinstance(dest[0], dict) else None
        s.top = round(float(to.y), 2) if to is not None else None
        secs.append(s)
        stack.append(s)
    # An entry pointing back before pages already reached is a cross-reference (e.g. a graduate listing linking to a
    # program printed in the undergraduate part, or a second copy of the majors list): kind "link", kept as a program
    # candidate but never a containing section.
    reached = 0
    for s in secs:
        if s.start < reached:
            s.kind = "link"
        reached = max(reached, s.start)
    real = [s for s in secs if s.kind != "link"]
    # end = page before the next real entry at the same or a higher level, clamped to the document
    for i, s in enumerate(real):
        nxt = next((t.start for t in real[i + 1:] if t.level <= s.level), page_count + 1)
        s.end = max(s.start, nxt - 1)
    return secs


def from_fonts(pages, top_sizes=2):
    """No outline: bold lines in the largest `top_sizes` font sizes become level-1/2 sections."""
    body = collections.Counter(round(sp.size, 1) for p in pages for b in p.blocks for l in b.lines for sp in l.spans).most_common(1)
    body = body[0][0] if body else 0
    # heading sizes: bold sizes larger than the body text, however rare (a lone heading still counts, G2a-16); if no bold
    # line is larger than the body, bold body-size lines are headings (layouts that mark headings by weight only)
    ranks = sorted({round(sp.size, 1) for p in pages for b in p.blocks for l in b.lines for sp in l.spans if sp.bold and round(sp.size, 1) > body},
                   reverse=True)[:top_sizes] or [body]
    secs = []
    for p in pages:
        for b in p.blocks:
            if b.kind != "text" or not b.lines:
                continue
            sp = b.lines[0].spans[0]
            if sp.bold and round(sp.size, 1) in ranks and all(x.bold for x in b.lines[0].spans) and len(b.text.split()) <= 12:
                lvl = ranks.index(round(sp.size, 1)) + 1
                parent = next((s.id for s in reversed(secs) if s.level < lvl), None)
                path = [s.title for s in secs if s.id == parent] if parent is not None else []
                secs.append(Section(len(secs), lvl, b.text.strip().split("\n")[0], p.number, p.number, parent, path))
    for i, s in enumerate(secs):
        nxt = next((t.start for t in secs[i + 1:] if t.level <= s.level), pages[-1].number + 1)
        s.end = max(s.start, nxt - 1)
    return secs


def type_sections(secs, head_pages, profile):
    """A top-level section is 'courses' if its title is in the lexicon or most of its pages are dense with course heads."""
    titles = {t.lower() for t in profile["courses_section_titles"]}
    named = any(s.level == 1 and s.kind != "link" and s.title.lower() in titles for s in secs)
    for s in secs:
        if s.kind == "link":
            continue
        pages = range(s.start, s.end + 1)
        dense = sum(1 for p in pages if head_pages.get(p, 0) >= profile["min_heads_for_courses_section"])
        # a title from the lexicon wins; density is only the fallback when no top-level title matches (department
        # sections that also list courses must not become course sections)
        hit = s.title.lower() in titles if named else dense >= 0.6 * len(pages)
        s.kind = "courses" if s.level == 1 and hit else "other"
    # children of a courses section are subject sections
    by_id = {s.id: s for s in secs}
    for s in secs:
        if s.kind != "link" and s.parent is not None and by_id[s.parent].kind in ("courses", "subject"):
            s.kind = "subject"
    return secs


def innermost(secs, page, kinds=None):
    """Deepest section covering `page` (optionally restricted to kinds)."""
    cands = [s for s in secs if s.kind != "link" and s.start <= page <= s.end and (kinds is None or s.kind in kinds)]
    return max(cands, key=lambda s: (s.level, s.start), default=None)


def _norm(t):
    import re
    return re.sub(r"[^a-z0-9]+", " ", t.lower().replace("&", " and ")).strip()   # 'Communication & Journalism' = '... and ...'


def _similar(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def heading_block(page, title):
    """The block printing an outline title: exact match first, else a heading-sized block containing the title
    ('Department of Biosystems Engineering' for the outline entry 'Biosystems Engineering')."""
    import re
    # a bulleted list entry is never the heading: a list naming its programs prints before them ('• Agricultural
    # Economics (GMAE)' p1663:b010, heading at b026)
    blocks = [b for b in page.blocks if b.kind == "text" and not re.match(r"\s*[•●▪◦·]", b.text)]
    # the printed heading may drop a parenthetical ('Systems and Technology (Business Analytics ...)' prints as
    # 'Department of Systems and Technology', p.389)
    for t in dict.fromkeys([_norm(title), _norm(re.sub(r"\([^)]*\)", " ", title))]):
        hit = next((b for b in blocks if _norm(b.text) == t), None) or \
            next((b for b in blocks if len(_norm(b.text).split()) <= len(t.split()) + 4 and f" {t} " in f" {_norm(b.text)} "), None)
        if hit:
            return hit
    t = _norm(title)
    # fuzzy last resort for small printed differences ('Entomolgy Minor', abbreviations): heading-sized blocks only
    near = [(round(_similar(t, _norm(b.text)), 3), b) for b in blocks if 0 < len(_norm(b.text).split()) <= len(t.split()) + 4]
    best = max(near, key=lambda x: x[0], default=(0, None))
    return best[1] if best[0] >= 0.85 else None


def locate(secs, by_no):
    """Block-level start and end positions for every real section: pos = (page, heading block number), -1 when the
    heading is not printed on its start page; end = the next real section at the same or a higher level (G2a-09)."""
    # an outline entry pointing back to an earlier page is usually a cross-reference; but if its heading is printed
    # between its outline neighbours, the program is physically repeated there and that is a real boundary
    # (Counseling Psychology at p1643:b017, bookmark to p.529: G2aR2-01)
    for k, s in enumerate(secs):
        if s.kind != "link" or s.level < 3:
            continue   # list headings ('Undergraduate Majors') and other top-level copies are never physical sections
        prev = next((t for t in reversed(secs[:k]) if t.kind != "link"), None)
        nxt = next((t for t in secs[k + 1:] if t.kind != "link"), None)
        lo, hi = (prev.start if prev else 1), (nxt.start if nxt else max(by_no))
        for pg in range(lo, hi + 1):
            hb = heading_block(by_no[pg], s.title) if pg in by_no else None
            if hb is not None and _norm(hb.text) and _similar(_norm(hb.text), _norm(s.title)) >= 0.85:
                s.kind, s.start, s.end, s.physical_copy = "", pg, pg, True
                break
    real = [s for s in secs if s.kind != "link"]
    for s in real:
        hb = heading_block(by_no[s.start], s.title) if s.start in by_no else None
        s.pos = (s.start, hb.number if hb else -1)
    real.sort(key=lambda s: s.pos)
    for i, s in enumerate(real):
        s.end_pos = next((t.pos for t in real[i + 1:] if t.level <= s.level and t.pos > s.pos), (10 ** 9, 0))
        if getattr(s, "physical_copy", False):
            s.end = max(s.start, s.end_pos[0] if s.end_pos[0] < 10 ** 9 else s.start)
    return secs


def innermost_at(secs, page, block, kinds=None):
    """Deepest real section whose block range contains (page, block); falls back to page ranges if positions are absent."""
    pos = (page, block)
    cands = [s for s in secs if s.kind != "link" and getattr(s, "pos", None) and s.pos <= pos < s.end_pos and (kinds is None or s.kind in kinds)]
    return max(cands, key=lambda s: (s.level, s.pos), default=None) or innermost(secs, page, kinds)
