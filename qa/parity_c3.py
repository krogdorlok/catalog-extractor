"""Parity C3 (PLAN section 3, PR-05): the assembled tables against the template, a prior automated extraction of the
same PDF (a reference, never ground truth: every disagreement category is adjudicated against the PDF before a claim).
Usage: python qa/parity_c3.py <our tables dir> [out dir] [--redact-terms-file FILE]

Matching: 01 by school_year_id; 02 by degree_id; 03 by course_id; 04 memberships by (degree_id, course_id), then each
template group hash to our groups through shared requirement blocks: unique = one of our groups (or several, but the
hash's credits match exactly one) and no other hash of the pair takes it; uncertain = several left or hashes that
cannot be told apart; unmatched = none. Only unique maps count as parity. Field agreement per column on rows where
both sides are filled (positive values), with one-side blanks counted apart. Seeded samples of disagreements (per
column, stratified) and of agreeing cells are written for the owner's adjudication against the PDF."""
import argparse
import collections
import csv
import json
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261129
TABLES = {"01": "01_university_year.csv", "02": "02_program_year.csv", "03": "03_course_year.csv",
          "04": "04_program_course_requirement_year.csv"}
KEYS = {"01": ("school_year_id",), "02": ("degree_id",), "03": ("course_id",)}
PAGES = {"01": "source_pdf_pages", "02": "degree_pdf_pages", "03": "course_pdf_pages", "04": "requirement_pdf_pages"}
PER_COLUMN = 5     # disagreement examples per column and kind
AGREEING = 50      # agreeing cells audited against the PDF (V1 G1-08)


def rows(path):
    csv.field_size_limit(sys.maxsize)
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def val(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def same(a, b):
    a, b = val(a), val(b)
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) < 0.005
    if isinstance(a, list) and isinstance(b, list) and all(isinstance(x, (int, float)) for x in a + b):
        return len(a) == len(b) and all(abs(x - y) < 0.005 for x, y in zip(a, b))
    return a == b


def blank(v):
    return v in ("", "[]", "{}", None)


def wilson(k, n, z=1.96):
    if not n:
        return "n/a"
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f"{100 * p:.1f}% [{100 * (c - h):.1f}, {100 * (c + h):.1f}]"


def compare(t, pairs, cols, stats, dis, agree):
    """Per column over matched (template row, our row) pairs: both filled agree / disagree, one side blank."""
    for key, tr, our in pairs:
        for c in cols:
            a, b = tr.get(c, ""), our.get(c, "")
            s = stats[(t, c)]
            if blank(a) and blank(b):
                continue
            if blank(b):
                s["ours blank"] += 1
                dis[(t, c, "ours blank")].append((key, a, b, tr, our))
            elif blank(a):
                s["template blank"] += 1
                dis[(t, c, "template blank")].append((key, a, b, tr, our))
            elif same(a, b):
                s["agree"] += 1
                agree.append((t, c, key, a, our))
            else:
                s["disagree"] += 1
                dis[(t, c, "disagree")].append((key, a, b, tr, our))


def family(title):
    return " ".join(title.split(" — ")[0].split()).lower()


def bare(title):
    t = " ".join(title.split()).lower()
    return re.sub(r"^curriculum in\s+|\s+curriculum$", "", t)


def crosswalk(t02, o02):
    """{template degree_id: (our degree_id, how)}: the same id; else the same printed title (one of ours); else, among
    ours printing the same family name (before ' — '), the one sharing pages. Several template ids may map to one of
    ours: the template splits a record printing several awards ('— MA, PhD') into one program per award."""
    ours = {r["degree_id"]: r for r in o02}
    by_title, by_family = collections.defaultdict(list), collections.defaultdict(list)
    for r in o02:
        by_title[" ".join(r["degree_title_raw"].split()).lower()].append(r)
        by_family[family(r["degree_title_raw"])].append(r)
    pages = lambda r: set(val(r.get("degree_pdf_pages", "")) or [])
    out = {}
    for r in t02:
        if r["degree_id"] in ours:
            out[r["degree_id"]] = (r["degree_id"], "same id")
            continue
        m = by_title.get(" ".join(r["degree_title_raw"].split()).lower(), [])
        m = m if len(m) == 1 else [x for x in m if pages(x) & pages(r)]
        how = "same printed title"
        if len(m) != 1:
            m, how = [x for x in by_family.get(family(r["degree_title_raw"]), []) if pages(x) & pages(r)], "same family name and pages"
        if len(m) != 1:   # 'Doctor of Pharmacy' (template) and the printed heading 'Doctor of Pharmacy Curriculum'
            m, how = [x for x in o02 if bare(x["degree_title_raw"]) == bare(r["degree_title_raw"]) and pages(x) & pages(r)], "same title without 'Curriculum', and pages"
        if len(m) == 1:
            out[r["degree_id"]] = (m[0]["degree_id"], how)
    return out


def group_maps(t04, o04):
    """{template row index: ('unique', our group id) | ('uncertain', n) | ('unmatched', reason)} over membership rows."""
    ours = collections.defaultdict(list)
    for r in o04:
        if r.get("link_row_type") == "course_membership" and r.get("course_id"):
            ours[(r["degree_id"], r["course_id"])].append(r)
    by_pair = collections.defaultdict(list)
    for i, r in enumerate(t04):
        by_pair[(r["degree_id"], r["course_id"])].append(i)
    out, allc = {}, {}   # allc: every row's candidate groups on its cited blocks, before any narrowing
    for pair, idx in by_pair.items():
        cand = ours.get(pair, [])
        if not cand:
            for i in idx:
                out[i] = ("unmatched", "pair not linked by us")
            continue
        picks = {}
        for i in idx:
            blocks = set(val(t04[i]["requirement_source_block_ids"]) or [])
            hit = {r["requirement_group_id"]: r for r in cand if blocks & set(val(r.get("requirement_source_block_ids", "")) or [])}
            allc[i] = set(hit)
            if len(hit) > 1 and not blank(t04[i]["group_course_credits_counted"]):
                hit = {g: r for g, r in hit.items() if same(r.get("group_course_credits_counted", ""), t04[i]["group_course_credits_counted"])} or hit
            picks[i] = hit
        taken = collections.Counter(next(iter(h)) for h in picks.values() if len(h) == 1)
        for i, hit in picks.items():
            if not hit:
                out[i] = ("unmatched", "pair linked, no group on the cited blocks")
            elif len(hit) > 1:
                out[i] = ("uncertain", f"{len(hit)} of our groups on the cited blocks")
            elif taken[next(iter(hit))] > 1:
                out[i] = ("uncertain", "several template hashes map to one of our groups")
            else:
                out[i] = ("unique", next(iter(hit)), hit[next(iter(hit))])
    # a template group maps as a whole: its unique rows must agree on one of our groups, and every member that has
    # candidates (an ambiguous one too) must have that group among them; else the group is uncertain on every row
    to, cands = collections.defaultdict(set), collections.defaultdict(list)
    for i, m in out.items():
        g = (t04[i]["degree_id"], t04[i]["requirement_group_id"])
        if m[0] == "unique":
            to[g].add(m[1])
        if allc.get(i):
            cands[g].append(allc[i])
    split = {g for g, us in to.items() if len(us) > 1 or any(next(iter(us)) not in c for c in cands[g])}
    for i, m in list(out.items()):
        if m[0] == "unique" and (t04[i]["degree_id"], t04[i]["requirement_group_id"]) in split:
            out[i] = ("uncertain", "template group split across several of our groups")
    return out


def translate(value, gmap):
    """A group-id-bearing value in our group ids, entries sorted: a list of ids, or of {requirement_group_id, credits};
    an id without a unique map stays as 'unmapped:<id>' (so it disagrees, never agrees by accident). gmap None: ids kept."""
    v = val(value)
    if not isinstance(v, list):
        return value
    g = (lambda x: x) if gmap is None else (lambda x: gmap.get(x, f"unmapped:{x}"))
    if all(isinstance(x, dict) for x in v):
        out = sorted(({**x, "requirement_group_id": g(x.get("requirement_group_id"))} for x in v), key=lambda x: str(x["requirement_group_id"]))
    else:
        out = sorted(g(x) for x in v)
    return json.dumps(out, sort_keys=True)


def review_redactions(path):
    terms = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, terms)) + r")(?!\w)", re.I) if terms else None


def main(ours_dir, out_dir=None, redact_terms_file=None):
    ours_dir = Path(ours_dir)
    out_dir = Path(out_dir) if out_dir else ROOT / "qa/parity_c3"
    out_dir.mkdir(parents=True, exist_ok=True)
    T = {t: rows(ROOT / "data/raw" / f) for t, f in TABLES.items()}
    O = {t: rows(ours_dir / f) for t, f in TABLES.items()}
    rnd = random.Random(SEED)
    stats, dis, agree = collections.defaultdict(collections.Counter), collections.defaultdict(list), []
    md = ["# Parity C3: assembled tables against the template", "",
          f"Ours: `{ours_dir}`; template: `data/raw` (a prior automated extraction of the same PDF, not ground truth). "
          f"Seed {SEED}. Generated by qa/parity_c3.py. Percentages carry Wilson 95% intervals (D22).", ""]
    # 01-03: row matching and anti-joins
    md += ["## Rows", "", "| table | key | template rows | ours | matched | template only | ours only |", "|---|---|---|---|---|---|---|"]
    anti = []
    xw = crosswalk(T["02"], O["02"])
    for t in ("01", "02", "03"):
        k = KEYS[t][0]
        tk, ok = {r[k]: r for r in T[t]}, {r[k]: r for r in O[t]}
        link = {x: (xw[x][0] if t == "02" and x in xw else x) for x in tk}
        both = sorted(x for x in tk if link[x] in ok)
        hit = {link[x] for x in both}
        md.append(f"| {t} | {k} | {len(tk)} | {len(ok)} | {len(both)} | {len(tk) - len(both)} | {len(set(ok) - hit)} |")
        anti += [(t, "template only", x, tk[x].get(PAGES[t], "")) for x in sorted(set(tk) - set(both))]
        anti += [(t, "ours only", x, ok[x].get(PAGES[t], "")) for x in sorted(set(ok) - hit)]
        cols = [c for c in T[t][0] if c in O[t][0] and any(not blank(r[c]) for r in T[t])
                and not (t == "02" and c in ("degree_id", "degree_year_id"))]   # 02 keys: compared through the crosswalk below
        compare(t, [(x, tk[x], ok[link[x]]) for x in both], cols, stats, dis, agree)
    how = collections.Counter(h for _, h in xw.values())
    to_one = collections.Counter(o for o, _ in xw.values())
    shared = [n for n in to_one.values() if n > 1]
    md += ["", f"02 programs matched {len(xw)} of {len(T['02'])}: " + ", ".join(f"{h} {n}" for h, n in how.most_common())
           + f". The crosswalk maps {sum(shared)} template programs to {len(shared)} shared output rows. "
           "Ids differ where the template derives an award our record does not print in its title ('Curriculum in Accountancy': template bsba, ours award-unstated)."]
    # 04: memberships
    def through(r):   # template programs through the crosswalk, the year-qualified id too
        new = xw.get(r["degree_id"], (r["degree_id"],))[0]
        dy = r.get("degree_year_id", "")
        return {**r, "degree_id": new, "degree_year_id": new + dy[len(r["degree_id"]):] if dy.startswith(r["degree_id"]) else dy}
    t04 = [through(r) for r in T["04"]]
    o04 = [r for r in O["04"] if r.get("link_row_type") == "course_membership"]
    tp = {(r["degree_id"], r["course_id"]) for r in t04}
    op = {(r["degree_id"], r["course_id"]) for r in o04 if r.get("course_id")}
    maps = group_maps(t04, O["04"])
    kinds = collections.Counter(m[0] for m in maps.values())
    o02, o03 = {r["degree_id"] for r in O["02"]}, {r["course_id"] for r in O["03"]}   # template ids already crosswalked
    disp = []
    for i, r in enumerate(t04):
        m = maps[i]
        if m[0] == "unique":
            continue
        pair = (r["degree_id"], r["course_id"])
        why = m[1] if m[0] == "uncertain" else ("program not in our 02" if r["degree_id"] not in o02 else
                                                "course not in our 03" if r["course_id"] not in o03 else m[1])
        disp.append((m[0], why, r["degree_id"], r["course_id"], r["requirement_group_id"], r["group_membership_scope_status"],
                     r["link_basis"], r["requirement_pdf_pages"], "linked by us" if pair in op else "not linked by us"))
    n = len(t04)
    md += ["", "## 04 memberships", "",
           f"- template membership rows {n}; pairs (program, course) {len(tp)}; ours {len(o04)} rows, {len(op)} pairs.",
           f"- pair recall (template pairs we link): {len(tp & op)} / {len(tp)} = {wilson(len(tp & op), len(tp))}; pairs only we link: {len(op - tp)}.",
           f"- group maps over template rows: unique {kinds['unique']} ({wilson(kinds['unique'], n)}), uncertain {kinds['uncertain']}, "
           f"unmatched {kinds['unmatched']}. Only unique maps count as parity; retained-membership recall (unique and confirmed "
           "against the PDF) is the adjudicated share of the unique maps.",
           "- every template row not uniquely mapped has a disposition in `unmapped_template_rows.csv` (reason, pair linked or not, pages):", ""]
    md += ["| map | reason | rows |", "|---|---|---|"]
    md += [f"| {a} | {b} | {c} |" for (a, b), c in sorted(collections.Counter((d[0], d[1]) for d in disp).items(), key=lambda x: -x[1])]
    mult_t = collections.Counter(collections.Counter((r["degree_id"], r["course_id"]) for r in t04).values())
    mult_o = collections.Counter(collections.Counter((r["degree_id"], r["course_id"]) for r in o04 if r.get("course_id")).values())
    md += ["", f"- membership multiplicity (rows per pair: number of pairs): template {dict(sorted(mult_t.items()))}; ours {dict(sorted(mult_o.items()))}."]
    cols04 = [c for c in t04[0] if c in (O["04"][0] if O["04"] else {}) and any(not blank(r[c]) for r in t04)
              and c not in ("requirement_group_id", "requirement_group_year_id")]   # equal by construction on a unique map
    gmap = {(t04[i]["degree_id"], t04[i]["requirement_group_id"]): m[1] for i, m in maps.items() if m[0] == "unique"}
    by_degree = collections.defaultdict(dict)
    for (d, tg), og in gmap.items():
        by_degree[d][tg] = og
    GROUPED = ("requirement_group_ids", "credits_counted_toward_requirements")
    pairs04, unmapped_ids = [], collections.Counter()
    for i, m in maps.items():
        if m[0] != "unique":
            continue
        tr, our, gm = dict(t04[i]), dict(m[2]), by_degree[t04[i]["degree_id"]]
        for c in GROUPED:
            if c in tr:
                tr[c] = translate(tr[c], gm)
                unmapped_ids[c] += tr[c].count("unmapped:") if isinstance(tr[c], str) else 0
                our[c] = translate(our.get(c, ""), None)   # ours sorted the same way
        pairs04.append((f"{t04[i]['degree_id']}|{t04[i]['course_id']}|{t04[i]['requirement_group_id']}", tr, our))
    compare("04", pairs04, cols04, stats, dis, agree)
    md += ["", "- group-id arrays (" + ", ".join(GROUPED) + ") are compared in our group ids through the unique maps; template ids "
           "without a unique map, left as 'unmapped:<id>': " + ", ".join(f"{c} {unmapped_ids[c]}" for c in GROUPED) + "."]
    # field agreement
    md += ["", "## Field agreement (positive values; 04 on unique group maps only)", "",
           "| table | column | both filled | agree | agree % [95% CI] | disagree | ours blank, template filled | template blank, ours filled |",
           "|---|---|---|---|---|---|---|---|"]
    for (t, c), s in sorted(stats.items()):
        both = s["agree"] + s["disagree"]
        md.append(f"| {t} | {c} | {both} | {s['agree']} | {wilson(s['agree'], both)} | {s['disagree']} | {s['ours blank']} | {s['template blank']} |")
    # samples for adjudication
    sample = []
    for (t, c, kind), lst in sorted(dis.items()):
        for key, a, b, tr, our in rnd.sample(lst, min(PER_COLUMN, len(lst))):
            sample.append((t, c, kind, len(lst), key, a, b, our.get(PAGES[t], "") or tr.get(PAGES[t], ""), "", ""))   # whole values
    agree_sample = [(t, c, key, a, our.get(PAGES[t], ""), "", "") for t, c, key, a, our in rnd.sample(agree, min(AGREEING, len(agree)))]
    redactions = review_redactions(redact_terms_file) if redact_terms_file else None
    masked = 0

    def w(name, head, data):
        nonlocal masked
        with (out_dir / name).open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(head)
            for row in data:
                if redactions:
                    replacements = [redactions.subn("[redacted]", value) if isinstance(value, str) else (value, 0) for value in row]
                    writer.writerow([value for value, _ in replacements])
                    masked += sum(count for _, count in replacements)
                else:
                    writer.writerow(row)
    w("disagreement_sample.csv", ["table", "column", "kind", "category_size", "row_key", "template", "ours", "pdf_pages", "verdict", "note"], sample)
    w("agreeing_sample.csv", ["table", "column", "row_key", "value", "pdf_pages", "verdict", "note"], agree_sample)
    w("unmapped_template_rows.csv", ["map", "reason", "degree_id", "course_id", "template_group_id", "scope_status", "link_basis",
                                     "requirement_pdf_pages", "pair"], disp)
    w("anti_joins.csv", ["table", "side", "key", "pdf_pages"], anti)
    md += ["", "## Adjudication packets", "",
           f"- `qa/parity_c3/disagreement_sample.csv`: {len(sample)} rows, up to {PER_COLUMN} per column and kind (seeded), with the category size for weighting.",
           f"- `qa/parity_c3/agreeing_sample.csv`: {len(agree_sample)} agreeing cells (seeded), to catch errors shared with the template.",
           f"- `qa/parity_c3/unmapped_template_rows.csv`: {len(disp)} template rows without a unique map, each with a reason.",
           f"- `qa/parity_c3/anti_joins.csv`: {len(anti)} rows on one side only.",
           "- C3 bar: we are right in >= 95% of adjudicated disagreements (weighted by category size); 100% of prior memberships matched or dispositioned."]
    if masked:
        noun = "redaction" if masked == 1 else "redactions"
        md.append(f"- The exported review CSVs contain {masked} {noun}. Scores and source tables use the full values.")
    (ROOT / "qa/PARITY_C3.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:12]))
    print(f"04: unique {kinds['unique']} uncertain {kinds['uncertain']} unmatched {kinds['unmatched']}; pair recall {len(tp & op)}/{len(tp)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ours_dir")
    parser.add_argument("out_dir", nargs="?")
    parser.add_argument("--redact-terms-file", type=Path)
    args = parser.parse_args()
    main(args.ours_dir, args.out_dir, args.redact_terms_file)
