"""Score college_description_raw and department_description_raw per program of one split against the owner's gold.
The overview results (type 'overview': college, department and governing-parent units) are joined per program by
l4.merge_overviews through the deterministic mapping of the L3 run. Word recall (gold words found in ours) and word
precision (our words found in gold), with the mapping route per program.
Usage: python qa/score_overview.py <overview results.json[,more.json]> <L3 run dir> [dev|held_out]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "qa")]

from catalog_extractor import l4   # noqa: E402
from score_01 import words   # noqa: E402


def main(ov, run, split="dev"):
    run = Path(run)
    progs = [json.loads(x) for x in open(run / "programs.jsonl", encoding="utf-8")]
    titles = {p["title"] for p in json.load(open(ROOT / "qa/gold/sample.json"))["programs"][split]}
    mapping = {u: m for u, m in l4.overview_map(run, progs).items() if u.split("#")[0] in titles}
    res = {}
    for f in ov.split(","):   # several overview result files (college/department units, governing units)
        res |= json.load(open(f))
    rows = l4.merge_overviews(mapping, res)
    gold = json.load(open(ROOT / "qa/gold/gold.json"))["programs"]
    print(f"split {split}; overview {ov}; L3 run {run}")
    print("| program | route | field | gold words | recall | precision |\n|---|---|---|---|---|---|")
    tot = {}
    for uid in sorted(rows):
        g = gold.get(uid.split("#")[0], {})
        g = g.get("fields", g)
        for f in l4.OVERVIEW_FIELDS:
            gv = str((g.get(f) or {}).get("value") or "")
            if not gv:
                continue
            gw, ow = words(gv), words(rows[uid]["fields"][f])
            t = tot.setdefault(f, [0, 0, 0, 0])
            t[0] += len(gw & ow); t[1] += len(gw); t[2] += len(gw & ow); t[3] += len(ow)
            print(f"| {uid[:45]} | {rows[uid]['via']} | {f} | {len(gw)} | {len(gw & ow)}/{len(gw)} | {len(gw & ow)}/{len(ow)} |")
    for f, t in tot.items():
        print(f"total {f}: recall {t[0]}/{t[1]}, precision {t[2]}/{t[3]}")


if __name__ == "__main__":
    main(*sys.argv[1:])
