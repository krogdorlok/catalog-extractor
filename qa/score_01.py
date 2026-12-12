"""Score the merged 01 university row (l4.merge_university over a results.json of the university type) against the
owner's gold for one split of the 01 fields (qa/gold/sample.json university_01_fields). Only fields the L4 unit fills
are scored; the others belong to other layers.
Text fields: word recall (gold words found in ours) and word precision (our words found in gold), so a long merged
answer cannot pass on overlap alone. Lists and sources: set agreement. Values: exact (case-insensitive).
Usage: python qa/score_01.py <results.json> [dev|held_out]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog_extractor import l4   # noqa: E402


def words(t):
    return set(" ".join(str(t).split()).lower().split())


def as_set(v):
    v = json.loads(v) if isinstance(v, str) and v.strip().startswith("[") else v
    v = v if isinstance(v, list) else [v] if v else []
    return {json.dumps(x, sort_keys=True) if isinstance(x, dict) else str(x).strip().lower() for x in v}


def main(results, split="dev"):
    row = l4.merge_university(json.load(open(results)))
    gold = json.load(open(ROOT / "qa/gold/gold.json"))["university_01"]
    ours_fields = set(l4.fields_of("university")) | set(l4.UNIVERSITY_EXCLUDE)
    kinds = {k: v["kind"] for k, v in l4.l4_fields("01").items()}
    names = [f for f in json.load(open(ROOT / "qa/gold/sample.json"))["university_01_fields"][split] if f in ours_fields]
    print(f"split {split}; results {results}; conflicts {len(row['conflicts'])}")
    print("| field | gold | ours | score |\n|---|---|---|---|")
    for f in names:
        g, o = gold[f]["value"], row["fields"].get(f, "")
        if f.endswith("_source") or kinds.get(f) == "list":
            gs, os_ = as_set(g), as_set(o)
            score = f"set: {len(gs & os_)}/{len(gs)} gold found, {len(gs & os_)}/{len(os_)} ours in gold"
        elif kinds.get(f) == "text":
            gw, ow = words(g), words(o)
            score = f"words: recall {len(gw & ow)}/{len(gw)}, precision {len(gw & ow)}/{len(ow)}"
        else:
            score = "match" if str(g).strip().lower() == str(o).strip().lower() else "differs"
        print(f"| {f} | {str(g)[:40]!r} | {str(o)[:40]!r} | {score} |")
    for c in row["conflicts"]:
        print(f"conflict {c['field']}: kept {str(c['kept'])[:60]!r}, other {str(c['other'])[:60]!r} ({c['unit']})")


if __name__ == "__main__":
    main(*sys.argv[1:])
