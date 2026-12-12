"""L3 policy passages: blocks outside course and program units that state residency, graduation or degree rules, each
tagged with the award levels its own text or outline path names, so a bachelor's rule (p.111) is never attached to a
master's program (p.1406) (G1R2-06). Attaching them to programs as requirement_only rows is done at assembly."""
import re


def find(pages, secs, profile, skip_blocks):
    from ..structure import innermost_at
    lex = profile["policies"]
    words = re.compile("|".join(lex["words"]), re.I)
    levels = {k: re.compile("|".join(v), re.I) for k, v in lex["award_levels"].items()}
    out = []
    for p in pages:
        for b in p.blocks:
            if b.kind != "text" or b.id in skip_blocks or not words.search(b.text):
                continue
            sec = innermost_at(secs, p.number, b.number)
            if sec is not None and sec.kind in ("courses", "subject"):
                continue
            path = (sec.path + [sec.title]) if sec else []
            # scope from the governing headings first; the passage's own words only when the headings name no award level
            # (a passage that merely mentions another award does not govern it: G2a re-check 2 CR P2)
            head_lv = [k for k, rx in levels.items() if rx.search(" ".join(path[-2:]))]
            text_lv = [k for k, rx in levels.items() if rx.search(b.text[:200])]
            out.append({"block": b.id, "page": p.number, "path": path, "award_levels": head_lv or text_lv,
                        "text": b.text.strip()})
    return out
