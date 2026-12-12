"""Group-mapping proof (G1R2-04): can each template requirement-group hash be mapped to one of our requirement groups?
Usage: python qa/mapping_proof.py [runs/<run_id>]  -> qa/mapping_proof.md
Template group ids carry no heading or page, only pair-scoped block references. For a template membership row we take our
items naming the same course inside the cited blocks; each distinct (program, table, heading) is a candidate group.
unique = one candidate, or several but this hash's listed credits match exactly one; uncertain = several left; unmatched = none.
Only unique maps may count as parity (PLAN C3)."""
import collections
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261129


def main(run=None):
    run = Path(run) if run else max((ROOT / "runs").glob("*_auburn-university"), key=lambda p: p.name)
    items = [json.loads(l) for l in open(run / "req_items.jsonl", encoding="utf-8")]
    by_block = collections.defaultdict(list)
    for it in items:
        for b in it["blocks"]:
            by_block[b].append(it)
    with open(ROOT / "data/raw/04_program_course_requirement_year.csv", encoding="utf-8-sig", newline="") as f:
        t04 = list(csv.DictReader(f))
    with open(ROOT / "data/raw/03_course_year.csv", encoding="utf-8-sig", newline="") as f:
        code_of = {r["course_id"]: r["course_code_raw"] for r in csv.DictReader(f)}
    multi = [r for r in t04 if r["group_membership_scope_status"] == "multi_group_pair_unallocated"]
    pairs = sorted({(r["degree_id"], r["course_id"]) for r in multi})
    pick = random.Random(SEED).sample(pairs, 10)
    agec = ("auburn-university:combined:agricultural-economics-and-rural-sociology:award-unstated", "auburn-university:AGEC5010")
    pick = [agec] + [p for p in pick if p != agec]
    lines = ["# Group-mapping proof (G1R2-04)\n", f"Run `{run.name}`; seed {SEED}; AGEC 5010 (combined Agricultural Economics) plus 10 seeded multi-group template pairs.\n",
             "| Template program | Course | Old group hash | Listed credits | Our candidate groups | Map | Why |", "|---|---|---|---|---|---|---|"]
    tally = collections.Counter()
    for deg, cid in pick:
        code = code_of.get(cid, cid.split(":")[-1])
        rows = [r for r in t04 if r["degree_id"] == deg and r["course_id"] == cid]
        cands, mention = {}, False
        for r in rows:
            for b in json.loads(r["requirement_source_block_ids"] or "[]"):
                for it in by_block.get(b, []):
                    if code in it["codes"]:
                        cands[(it["program"], it["table"], it["group"])] = it
                    elif code in it["text"]:
                        cands[(it["program"], it["table"], it["group"])] = it   # named only inside the item text
                        mention = True
        # a pair's old hashes are distinguishable only if each gets its own candidate group
        used = collections.Counter()
        for r in rows:
            credits = r["group_course_credits_counted"]
            if not cands:
                m, why = "unmatched", "no item naming the course in the cited blocks"
            elif len(rows) > len(cands):
                m, why = "uncertain", f"{len(rows)} old hashes but {len(cands)} candidate group(s): hashes cannot be told apart"
            elif len(cands) == 1:
                m, why = "unique", "one hash, one candidate group"
            else:
                hit = [k for k, it in cands.items() if credits and it["hours"] and float(it["hours"].split("-")[0]) == float(credits) and not used[k]]
                m, why = ("unique", f"credits {credits} match one candidate") if len(hit) == 1 else ("uncertain", f"{len(cands)} candidates; old hash has no heading or page")
                if len(hit) == 1:
                    used[hit[0]] += 1
            if mention and m != "unmatched":
                why += "; course appears only inside item text (e.g. 'Replaces ...')"
            tally[m] += 1
            cg = "; ".join(f"{k[0][:30]} / table {k[1]} / {k[2][:25] or '-'} ({it['hours'] or '-'} h)" for k, it in cands.items())
            lines.append(f"| {deg.split(':', 1)[1][:45]} | {code} | {r['requirement_group_id'][-16:]} | {credits or '-'} | {cg or '-'} | {m} | {why} |")
    lines += ["", f"Result: {dict(tally)} over {sum(tally.values())} template group rows. Uncertain and unmatched rows are reported separately and never counted as parity.", ""]
    (ROOT / "qa/mapping_proof.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:2])
