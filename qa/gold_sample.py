"""Phase 2 gold sample: a seeded, stratified draw, split into dev and held-out BEFORE any annotation or prompt work.
Usage: python qa/gold_sample.py [runs/<run_id>]  -> qa/gold/sample.json, qa/gold/sample.md
Split by source passage and program family (G1R-03): a program family or a shared description text never sits on both
sides. 01 has one row, so its 24 blank-in-template fields are split by field (seeded half each)."""
import collections
import csv
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261130
N_COURSES, N_PROGRAMS, DEV_COURSES, DEV_PROGRAMS = 40, 10, 15, 4


def family(title):
    """Program family: the title without award, option or 'Curriculum in' wording."""
    t = re.sub(r"^(?:[A-Z]{2,4} )?Curriculum in ", "", title)
    t = re.split(r"\s[—–]\s|:|\(", t)[0]
    return re.sub(r"\b(Minor|Certificate|Graduate|Undergraduate|Option|Track|Concentration)\b", "", t).strip().lower()


def main(run=None, force=False):
    if (ROOT / "qa/gold/sample.json").exists() and not force:
        raise SystemExit("qa/gold/sample.json exists: the gold sample is frozen once drawn (pass --force only with the owner's approval)")
    run = Path(run) if run else max((ROOT / "runs").glob("*_auburn-university"), key=lambda p: p.name)
    rnd = random.Random(SEED)
    courses = [c for c in map(json.loads, open(run / "courses.jsonl", encoding="utf-8")) if c["fields"]["source_block_status"] == "observed"]
    progs = [json.loads(l) for l in open(run / "programs.jsonl", encoding="utf-8")]
    # courses: strata from the plan (levels and subjects, variable credit, repeatable, cross-listed, no description)
    f = lambda c: c["fields"]
    strata = {"variable_credit": [c for c in courses if f(c)["credits_min"] != f(c)["credits_max"]],
              "repeatable": [c for c in courses if f(c).get("repeatable_flag") == "1"],
              "cross_or_exclusion": [c for c in courses if f(c).get("course_credit_relationships_raw")],
              "no_description": [c for c in courses if f(c).get("description_observed") == "0"]}
    pick, seen = [], set()
    for name, pool in strata.items():
        for c in rnd.sample(pool, min(4, len(pool))):
            if f(c)["course_code_raw"] not in seen:
                pick.append((c, name)); seen.add(f(c)["course_code_raw"])
    by_band = collections.defaultdict(list)
    for c in courses:
        by_band[f(c)["course_number"][0]].append(c)
    bands = sorted(by_band)
    while len(pick) < N_COURSES:
        band = bands[len(pick) % len(bands)]
        c = rnd.choice(by_band[band])
        if f(c)["course_code_raw"] not in seen and f(c)["subject_prefix"] not in {f(x)["subject_prefix"] for x, _ in pick[-6:]}:
            pick.append((c, f"level_{band}XXX")); seen.add(f(c)["course_code_raw"])
    # split courses within each stratum (about 3/8 to dev), so dev has examples of every stratum; an identical
    # description text never sits on both sides
    rnd.shuffle(pick)
    dev, held = [], []
    groups = collections.defaultdict(list)
    for c, why in pick:
        groups["level" if why.startswith("level_") else why].append((c, why))
    for g in groups.values():
        k = round(len(g) * DEV_COURSES / N_COURSES)
        dev += g[:k]
        held += g[k:]
    text = lambda c: " ".join(f(c).get("course_description_raw", "").split())
    dev_texts = {text(c) for c, _ in dev if text(c)}
    moved = [x for x in held if text(x[0]) and text(x[0]) in dev_texts]
    held = [x for x in held if x not in moved]
    dev += moved
    while len(dev) > DEV_COURSES:   # keep the plan's 15/25: return level-stratum courses (never a shared text) to held-out
        x = next(x for x in reversed(dev) if x[1].startswith("level_") and text(x[0]) not in {text(c) for c, _ in held})
        dev.remove(x)
        held.append(x)
    # programs: plan composition, then families kept on one side
    want = [("degree", "undergraduate", "bachelor with options"), ("minor", None, "minor"), ("certificate", None, "certificate"),
            ("degree", "graduate", "MS"), ("degree", "graduate", "PhD"), ("degree", None, "combined degree"),
            ("degree", "undergraduate", "heavy choose-N or footnotes"), ("degree", "graduate", "heavy choose-N or footnotes"),
            ("option", None, "option"), ("degree", "undergraduate", "plan-of-study grid")]
    items = collections.Counter(json.loads(l)["program"] for l in open(run / "req_items.jsonl", encoding="utf-8"))
    chosen, fams = [], set()
    for rtype, level, why in want:
        pool = [p for p in progs if p["record_type"] == rtype and (level is None or p["level"] == level) and family(p["title"]) not in fams and items[p["title"]] > 0]
        if why == "MS":
            pool = [p for p in pool if re.search(r"\bMS\b|Master", p["title"])] or pool
        if why == "PhD":
            pool = [p for p in pool if re.search(r"PhD|Doctor", p["title"])] or pool
        if why == "combined degree":
            pool = [p for p in pool if re.search(r"\bABM\b|Combined|Accelerated|Bachelor.?s/Master", p["title"], re.I)]   # a slash alone is not evidence
            if not pool:
                raise SystemExit("no documented combined-degree program found: ask the owner")
        if why.startswith("heavy"):
            pool = sorted(pool, key=lambda p: -items[p["title"]])[:40]
        p = rnd.choice(pool)
        chosen.append((p, why)); fams.add(family(p["title"]))
    rnd.shuffle(chosen)
    pdev, pheld = chosen[:DEV_PROGRAMS], chosen[DEV_PROGRAMS:]
    # 01: blank-in-template fields split by field
    column_rows = list(csv.DictReader(open(ROOT / "docs/COLUMN_PROFILE.csv", encoding="utf-8")))
    f01 = [r["column"] for r in column_rows if r["table"].startswith("01") and r["status"] != "populated"]
    rnd.shuffle(f01)
    out = {"seed": SEED, "run": run.name,
           "courses": {"dev": [{"code": f(c)["course_code_raw"], "stratum": w, "pages": f(c)["course_pdf_pages"], "blocks": f(c)["course_source_block_ids"]} for c, w in dev],
                       "held_out": [{"code": f(c)["course_code_raw"], "stratum": w, "pages": f(c)["course_pdf_pages"], "blocks": f(c)["course_source_block_ids"]} for c, w in held]},
           "programs": {"dev": [{"title": p["title"], "why": w, "family": family(p["title"]), "record_type": p["record_type"], "level": p["level"], "start_page": p["start_page"]} for p, w in pdev],
                        "held_out": [{"title": p["title"], "why": w, "family": family(p["title"]), "record_type": p["record_type"], "level": p["level"], "start_page": p["start_page"]} for p, w in pheld]},
           "university_01_fields": {"dev": sorted(f01[: len(f01) // 2]), "held_out": sorted(f01[len(f01) // 2:])}}
    assert not {x["family"] for x in out["programs"]["dev"]} & {x["family"] for x in out["programs"]["held_out"]}
    (ROOT / "qa/gold").mkdir(parents=True, exist_ok=True)
    (ROOT / "qa/gold/sample.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    md = [f"# Gold sample (seed {SEED}, run `{run.name}`)\n", "Drawn and split before any annotation or prompt work. Held-out units are touched only for final C4/C5 scores.\n"]
    for k in ("dev", "held_out"):
        md += [f"## Courses: {k} ({len(out['courses'][k])})", ""] + [f"- {x['code']} ({x['stratum']}; p.{x['pages'][0]})" for x in out["courses"][k]] + [""]
        md += [f"## Programs: {k} ({len(out['programs'][k])})", ""] + [f"- {x['title']} ({x['why']}; {x['record_type']}, {x['level'] or 'level unstated'}; p.{x['start_page']})" for x in out["programs"][k]] + [""]
        md += [f"## 01 fields: {k}", "", ", ".join(out["university_01_fields"][k]), ""]
    (ROOT / "qa/gold/sample.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(*args[:1], force="--force" in sys.argv)
