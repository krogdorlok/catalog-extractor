"""Regression guard: compare two runs before any gate (the builder's own check, after fix rounds kept regressing).
Usage: python qa/run_diff.py <old run dir> <new run dir>
Reports programs added or removed, program fields that changed (record type, award, level, pages, block count),
program-ledger rows added, removed or changed (by source, candidate, page), programs whose items dropped (to zero or by
a third) or whose item count changed, lost member codes, and courses whose description, prerequisites or repeatability
changed. Every change must be intended; anything else is a regression.
Limits (logged): items are grouped by program title, only the 8 course FIELDS are compared, and item role, credit and
attribution changes are not printed; review those by hand when a fix touches them."""
import csv
import collections
import json
import sys
from pathlib import Path

PROGRAM_FIELDS = ["record_type", "award", "level", "start_page", "end_page"]
FIELDS = ["course_description_raw", "prerequisites_raw", "restrictions_raw", "repeatability_raw", "offering_frequency_raw",
          "course_credit_relationships_raw", "description_observed", "description_complete"]


def load(run):
    run = Path(run)
    recs = [json.loads(l) for l in open(run / "programs.jsonl", encoding="utf-8")]
    progs = collections.Counter(r["title"] for r in recs)   # records, not unique titles (G2aT2-08)
    items = [json.loads(l) for l in open(run / "req_items.jsonl", encoding="utf-8")]
    courses = {c["fields"]["course_code_raw"]: c["fields"] for c in map(json.loads, open(run / "courses.jsonl", encoding="utf-8"))}
    per = collections.Counter(i["program"] for i in items if i["kind"] in ("grid_item", "table_item", "alternative", "rule", "note"))
    codes = collections.defaultdict(set)
    for i in items:
        codes[i["program"]] |= set(i.get("codes", []))
    return progs, per, codes, courses


def programs_and_ledger(run):
    run = Path(run)
    recs = {(r["title"], r["section_id"]): r for r in map(json.loads, open(run / "programs.jsonl", encoding="utf-8"))}
    led = collections.Counter((r["source"], r["candidate"], r["page"], r["disposition"], r["unit"], r["reason"])
                              for r in csv.DictReader(open(run / "ledger_programs.csv", encoding="utf-8")))
    return recs, led


def main(old, new):
    p0, n0, c0, k0 = load(old)
    p1, n1, c1, k1 = load(new)
    r0, l0 = programs_and_ledger(old)
    r1, l1 = programs_and_ledger(new)
    print(f"program records: {sum(p0.values())} -> {sum(p1.values())}; titles removed {sorted(set(p0) - set(p1))}; added {sorted(set(p1) - set(p0))}")
    by_title0 = {t: r for (t, _), r in r0.items()}
    for (t, sid), r in sorted(r1.items(), key=lambda x: x[0][0]):
        o = by_title0.get(t)
        if o is None or p0[t] != 1 or p1[t] != 1:
            continue
        ch = [f"{f} {o.get(f)!r} -> {r.get(f)!r}" for f in PROGRAM_FIELDS if o.get(f) != r.get(f)]
        if len(o["blocks"]) != len(r["blocks"]):
            ch.append(f"blocks {len(o['blocks'])} -> {len(r['blocks'])}")
        if ch:
            print(f"  program field change: {t[:60]}: {'; '.join(ch)}")
    gone, new_rows = l0 - l1, l1 - l0
    print(f"program ledger rows: {sum(l0.values())} -> {sum(l1.values())}; removed {sum(gone.values())}; added {sum(new_rows.values())}")
    for r in sorted(gone):
        print(f"  ledger removed: {r[0]} | {r[1][:60]} | p.{r[2]} | {r[3]} | {r[4][:40]} | {r[5][:70]}")
    print(f"  ledger added by (source, disposition): {dict(collections.Counter((r[0], r[3]) for r in new_rows.elements()))}")
    itemchg = [(t, n0[t], n1[t]) for t in set(p0) & set(p1) if n0[t] != n1[t]]
    print(f"programs whose item count changed: {len(itemchg)}")
    for t, a, b in sorted(itemchg):
        print(f"  {t[:70]}: {a} -> {b}")
    drops = [(t, n0[t], n1.get(t, 0)) for t in set(p0) & set(p1) if n0[t] and (n1.get(t, 0) == 0 or n1.get(t, 0) < 0.67 * n0[t])]
    print(f"programs whose items dropped (to 0 or by a third): {len(drops)}")
    for t, a, b in sorted(drops, key=lambda x: x[2]):
        print(f"  {t[:70]}: {a} -> {b}")
    lost = [(t, sorted(c0[t] - c1[t])) for t in sorted(set(p0) & set(p1)) if c0[t] - c1[t]]
    print(f"programs that lost member codes: {len(lost)}")
    for t, cs in lost:
        print(f"  {t[:60]}: {cs}")
    changed = collections.Counter()
    examples = collections.defaultdict(list)
    print(f"courses: {len(k0)} -> {len(k1)}; removed {sorted(k0.keys() - k1.keys())}; added {sorted(k1.keys() - k0.keys())}")
    for code in sorted(k0.keys() & k1.keys()):
        for f in FIELDS:
            if k0[code].get(f, "") != k1[code].get(f, ""):
                changed[f] += 1
                examples[f].append(code)
    print(f"course field changes: {dict(changed)}")
    for f, codes in examples.items():   # every changed course, sorted, so the list is complete and deterministic
        print(f"  {f}: {', '.join(codes)}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
