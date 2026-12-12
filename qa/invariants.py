"""QA invariants over a saved run (V3G2a-12): two cheap checks that catch a fix trading one failure for its opposite.
1. Block ownership: no text block is owned by two program records, and no text block inside a program's outline section
   (its pos to end_pos) is left unowned (orphans: V3G2a-01). Blocks owned by course entries have a disposition.
2. Hours reconciliation: each printed grid term total and each printed table total equals the hours of its items
   (doubles from merged records: V3G2a-03; unread 'N or M' hours and absorbed totals: V3G2a-05). Ranges ('3-4', '4 or 3')
   count as min..max; a total passes if it lies in that interval. Verified source errors are allowlisted with evidence.
Usage: python qa/invariants.py <run dir> [--list]"""
import collections
import json
import re
import sys
from pathlib import Path

ALLOW = Path(__file__).with_name("invariants_allowlist.json")


def rng(h):
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", h or "")]
    return (min(nums), max(nums)) if nums else None


def load(run):
    run = Path(run)
    rd = lambda n: [json.loads(l) for l in open(run / n, encoding="utf-8")]
    course_blocks = set(re.findall(r"p\d{4}:b\d{3}", (run / "courses.jsonl").read_text(encoding="utf-8")))
    return ({s["id"]: s for s in json.load(open(run / "sections.json"))}, rd("programs.jsonl"), rd("blocks.jsonl"),
            rd("req_items.jsonl"), course_blocks)


def ownership(secs, progs, blocks, course_blocks=frozenset()):
    text = [b for b in blocks if b["kind"] == "text"]
    pos = {b["id"]: (b["page"], int(b["id"].split(":b")[1])) for b in text}
    owners = collections.defaultdict(list)
    for p in progs:   # a verbatim reprint's blocks belong to its record (occurrences)
        for x in p["blocks"] + [y for o in p.get("occurrences", []) for y in o["blocks"]]:
            owners[x].append(p["title"])
    overlaps = {x: t for x, t in owners.items() if len(t) > 1}
    regions = [(tuple(s["pos"]), tuple(s["end_pos"]), p["title"]) for p in progs if "printed_heading" not in p.get("list_refs", [])
               for s in [secs.get(p["section_id"])] if s and s.get("pos") and s.get("end_pos")]
    # a unit started by a printed heading inside another outline entry ('Doctor of Pharmacy Curriculum' in its college's
    # entry) owns the span its detection gives: from its heading to its stop (or its section's end), independent of
    # the blocks assigned, so a truncated or empty unit shows as orphans
    for p in progs:
        s = secs.get(p["section_id"]) or {}
        if "printed_heading" in p.get("list_refs", []) and p.get("start_block") is not None and s.get("end_pos"):
            stop = min(tuple(p.get("stop_at") or s["end_pos"]), tuple(s["end_pos"]))
            regions.append(((p["start_page"], int(p["start_block"])), stop, p["title"]))
    orphans = []
    for b in text:
        if b["id"] in owners or b["id"] in course_blocks:
            continue
        hit = [r for r in regions if r[0] <= pos[b["id"]] < r[1]]
        if hit:
            orphans.append((b["id"], max(hit)[2], " ".join(b["text"].split())[:60]))
    return overlaps, orphans


def hours(items, allow):
    terms, tables = collections.defaultdict(lambda: [0.0, 0.0]), collections.defaultdict(lambda: [0.0, 0.0])
    printed_term, printed_table, has_rows, grids = {}, collections.defaultdict(list), set(), set()
    for i in items:
        k = (i["program"], i.get("program_id", -1), i["table"])   # keyed by record id: titles are not unique (V3G2a-03)
        r = rng(i["hours"])
        if i["kind"] == "term_total":
            printed_term[k + (i["year_number"], i["term_number"])] = (i["hours"], i["pages"])
        elif i["kind"] == "total":
            printed_table[k].append((i["hours"], i["pages"]))
        elif i["kind"] == "grid_item":
            grids.add(k)
            if not r:
                continue
            t = terms[k + (i["year_number"], i["term_number"])]
            t[0] += r[0]; t[1] += r[1]
        elif i["kind"] in ("table_item", "rule", "alternative"):
            has_rows.add(k)
            t = tables[k]
            if r:
                t[0] += r[0]; t[1] += r[1]

    def bad(printed, summed):
        p = rng(printed)
        return p is not None and not (summed[0] - 1e-9 <= p[0] and p[1] <= summed[1] + 1e-9)

    allowed = {(a["program"], a["page"], a.get("year_number"), a.get("term_number"), a["printed"]) for a in allow}
    out = {"term": [], "table": []}
    n = {"term": 0, "table": 0}
    for k, (h, pages) in printed_term.items():
        n["term"] += 1
        if bad(h, terms[k]) and (k[0], pages[0], k[3], k[4], h) not in allowed:
            out["term"].append((k, h, tuple(terms[k]), pages))
    for k, lst in printed_table.items():
        if k not in has_rows or k in grids:   # a grid's program total ('Total Hours: 120') is not a table total
            continue
        for h, pages in lst[-1:]:   # the last printed total of a table is its overall total
            n["table"] += 1
            if bad(h, tables[k]) and (k[0], pages[0], None, None, h) not in allowed:
                out["table"].append((k, h, tuple(tables[k]), pages))
    return n, out


def main(run, *flags):
    secs, progs, blocks, items, course_blocks = load(run)
    allow = json.load(open(ALLOW))["source_errors"]
    overlaps, orphans = ownership(secs, progs, blocks, course_blocks)
    n, bad = hours(items, allow)
    print(f"run {run}")
    print(f"1. block ownership: overlaps {len(overlaps)}; orphans inside program sections {len(orphans)} blocks on "
          f"{len({o[0].split(':')[0] for o in orphans})} pages")
    print(f"2. hours: grid terms {n['term'] - len(bad['term'])}/{n['term']} reconcile; tables {n['table'] - len(bad['table'])}/{n['table']} "
          f"reconcile; allowlisted source errors {len(allow)}")
    if "--list" in flags:
        for o in orphans:
            print("  orphan", *o)
        for x, t in overlaps.items():
            print("  overlap", x, t)
        for kind in ("term", "table"):
            for k, h, s, pages in bad[kind]:
                print(f"  {kind} {k[0][:50]} #{k[1]} t{k[2]} {k[3:] if kind == 'term' else ''} p.{pages[0]} printed {h} items {s[0]:g}-{s[1]:g}")
    return 1 if overlaps or orphans or bad["term"] or bad["table"] else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
