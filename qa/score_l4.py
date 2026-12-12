"""Score L4 field results against a reference: the owner's gold (qa/gold/gold.json) when annotated, else the Codex
pre-extraction labelled PROVISIONAL. Per field: positive recall (reference non-blank -> ours overlaps) and precision
(ours non-blank -> reference overlaps). Overlap = 50% of the shorter text's words shared (verbatim slices differ in edges).
Value fields (numbers, vocabulary) match when equal. Programs are keyed by title (unique within the gold sample).
Usage: python qa/score_l4.py <results.json> [dev|held_out] [course|program]"""
import glob
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def words(t):
    return set(" ".join(t.split()).lower().split())


def overlap(a, b):
    wa, wb = words(a), words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.5


TYPES = {"course": ("courses", "code", "codex_courses_*.json", "03", []),
         "program": ("programs", "title", "codex_programs_*.json", "02", ["college_description_raw", "department_description_raw"])}


def reference(split, rtype="course"):
    key, idf, pattern, _, _ = TYPES[rtype]
    sample = json.load(open(ROOT / "qa/gold/sample.json"))
    ids = {x[idf] for x in sample[key][split]}
    gold = ROOT / "qa/gold/gold.json"
    if gold.exists():
        g = json.load(open(gold))[key]
        flat = lambda u: u.get("fields", u)   # program gold nests fields beside groups and items
        return "owner gold", {c: {f: v["value"] for f, v in flat(g.get(c, {})).items()} for c in ids}
    ref = {}
    for f in sorted(glob.glob(str(ROOT / "qa/gold" / pattern))):   # later files (fix batches) override earlier ones
        for c in json.load(open(f))[key]:
            if c[idf] in ids:
                ref[c[idf]] = {k: (v.get("value", "") if isinstance(v, dict) else v) for k, v in c["fields"].items()}
    return "PROVISIONAL (Codex pre-extraction, not owner-adjudicated)", ref


def same(f, g, o, kinds):
    if kinds[f] in ("number", "vocab", "flag", "date"):
        try:
            return float(g) == float(o)
        except ValueError:
            return str(g).strip().lower() == str(o).strip().lower()
    return overlap(g, o)


def main(results, split="dev", rtype="course"):
    res = json.load(open(results))
    label, ref = reference(split, rtype)
    from catalog_extractor.schemas import l4_fields
    schema = {k: v for k, v in l4_fields(TYPES[rtype][3]).items() if k not in TYPES[rtype][4]}
    kinds = {k: v["kind"] for k, v in schema.items()}
    COURSE_FIELDS = list(schema)
    tp, fn, fp = Counter(), Counter(), Counter()
    for code in ref:   # every reference unit: a unit missing from the results (skipped or failed) scores as blank
        r = res.get(code, {"fields": {}})
        for f in COURSE_FIELDS:
            g, o = str(ref[code].get(f) or "").strip(), str(r["fields"].get(f) or "").strip()
            hit = bool(g and o and same(f, g, o, kinds))
            if hit:
                tp[f] += 1
            elif g:
                fn[f] += 1
            if o and not hit:
                fp[f] += 1
    print(f"reference: {label}; units {len(ref)} (sent {sum(1 for c in ref if res.get(c, {}).get('attempts'))}, skipped {sum(1 for c in ref if res.get(c, {}).get('skipped'))}, missing {sum(1 for c in ref if c not in res)})")
    print("| field | ref positives | recall | ours non-blank | precision |\n|---|---|---|---|---|")
    for f in COURSE_FIELDS:
        pos, ours = tp[f] + fn[f], tp[f] + fp[f]
        if pos or ours:
            print(f"| {f} | {pos} | {tp[f]}/{pos} | {ours} | {tp[f]}/{ours} |")
    allpos, allours = sum(tp.values()) + sum(fn.values()), sum(tp.values()) + sum(fp.values())
    print(f"overall recall {sum(tp.values())}/{allpos}, precision {sum(tp.values())}/{allours}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
