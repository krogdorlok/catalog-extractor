"""Cost ladder (PLAN Phase 3 step 2, section 3a): each lever with a measured before/after from committed files, or
'not measured' and why. Inputs: the dev comparison runs (usage.jsonl, results.json), qa/comparison.md, the
requirements score files, and dry runs on the deterministic run for both models (whole catalog, no spend).
Catalog figures marked 'extrapolated' scale a dry-run bound by a dev ratio; they are not measured.
Usage: python qa/cost_ladder.py <L3 run dir> <flash cmp run dir per type as type=dir ...>  (writes qa/cost_ladder.md)"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "qa"))

from catalog_extractor import l4   # noqa: E402
from comparison import cost   # noqa: E402

FLASH, PLUS = "qwen/qwen3.7-flash", "qwen/qwen3.7-plus"
TYPES = ("course", "program", "requirements", "university", "overview")


def grep(path, *starts):
    return [l.strip() for l in (ROOT / path).read_text(encoding="utf-8").splitlines() if l.startswith(starts)]


def main(run, *pairs):
    dev = dict(p.split("=", 1) for p in pairs)
    meta = json.load(open(Path(run) / "run.json"))
    out = ["# Cost ladder (dev gold units; catalog dry runs on " + Path(run).name + ")", "",
           "Measured = from usage.jsonl of real dev calls or from a dry run (bounds, no spend). Extrapolated = a dry-run bound "
           "times a dev ratio, labelled. Accuracy lines are copied from the score files named.", ""]
    # catalog bounds per type and model, and the dev actual/bound ratio of the production mode (flash with D16)
    rows, est = [], {}
    for t in TYPES:
        us = l4.load_units(run, t)
        f, p = l4.run(us, t, FLASH, dry_run=True), l4.run(us, t, PLUS, dry_run=True)
        actual, n = cost(dev[t])
        db = l4.run(_dev_units(run, t), t, FLASH, dry_run=True)["bound_usd"]
        ratio = actual / db if db else 0
        est[t] = (f, p, ratio)
        rows.append(f"| {t} | {f['units']} | {f['skipped']} | ${f['bound_usd']:.4f} | ${p['bound_usd']:.4f} | ${actual:.6f} / ${db:.6f} = {ratio:.2f} | ${f['bound_usd'] * ratio:.4f} |")
    tot = lambda i: sum(est[t][0]["bound_usd"] if i == 0 else est[t][1]["bound_usd"] if i == 1 else est[t][0]["bound_usd"] * est[t][2] for t in TYPES)
    out += ["## Catalog cost by type (Auburn, one catalog)", "",
            "| type | units sent | skipped (D17) | flash first-call bound | plus first-call bound | dev: flash actual / bound | flash expected (extrapolated) |",
            "|---|---|---|---|---|---|---|", *rows,
            f"| total | | | ${tot(0):.4f} | ${tot(1):.4f} | | ${tot(2):.4f} |", "",
            "Dev ratio = billed $ in the production mode (flash, D16 retry and plus escalation) over the first-call bound of the same units. "
            "Dev units are few and chosen for rich content; the 20-unit payload check measures the ratio on a random sample.", ""]
    # retries and escalations on dev (lever 8, 9)
    lines = []
    for t in TYPES:
        res = json.load(open(Path(dev[t]) / "results.json"))
        sent = [r for r in res.values() if not r.get("skipped")]
        retried = sum(1 for r in sent if int(r.get("attempts") or 1) > 1)
        esc = sum(1 for r in sent if r.get("escalated"))
        lines.append(f"| {t} | {len(sent)} | {retried} | {esc} |")
    use = [json.loads(x) for t in TYPES for x in open(Path(dev[t]) / "usage.jsonl", encoding="utf-8")]
    course_unit = est["course"][0]["bound_usd"] / max(est["course"][0]["units"], 1)
    out += ["## Levers", "",
            "| # | lever | before | after | source |", "|---|---|---|---|---|",
            f"| 1 | deterministic first (D3) | requirements v6 one merged call: {'; '.join(grep('qa/l3_groups_scores_gold.txt', 'groups:')[-1:])} | "
            f"L3 groups plus hybrid v9: {'; '.join(grep('qa/comparison_dev/requirements_flash.txt', 'groups:'))} | qa/l3_groups_scores_gold.txt, qa/comparison.md; $0 cell share: Phase 4 (qa/cost_report.json) |",
            f"| 2 | send only what needs meaning (D17) | {meta['course_heads']:,} course entries printed | {meta['courses']:,} course records after dedupe, {est['course'][0]['units']:,} sent, {est['course'][0]['skipped']} skipped; "
            f"about ${(meta['course_heads'] - est['course'][0]['units']) * course_unit:.4f} first-call bound avoided (extrapolated: mean course bound ${course_unit:.7f} per unit) | qa/l4_dry_run_report.txt, run.json |",
            "| 3 | span pointers vs copied text (D4) | not measured (owner 12-03: needs a copied-text prompt variant; schedule) | | |",
            f"| 4 | cheapest model, thinking off (D5) | plus catalog first-call bound ${tot(1):.4f} | flash ${tot(0):.4f}; reasoning tokens on dev {sum(u.get('reasoning_tokens') or 0 for u in use)}; accuracy trade-off in qa/comparison.md | dry runs; qa/comparison.md |",
            "| 5 | batch API | not measured: flash has no batch variant; plus batch saving measured by the 3-request test batch | | PLAN 3a |",
            f"| 6 | static prompt prefix, cached tokens | not measured: this client did not record cached tokens before 12-03 (G2b-10; recorded since); "
            f"{sum(1 for u in use if u.get('cached_tokens') is not None)} of {len(use)} usage rows here carry a value; production records it | | usage.jsonl |",
            "| 7 | pack several units per request | not measured (owner 12-03: schedule) | | |",
            "| 8, 9 | JSON mode plus validation; cascade (D16) | retries and escalations per type on dev (table below) | | results.json |",
            f"| 10 | exact-request cache (D15) | dev comparison replays: {sum(1 for u in use if u.get('cached'))} of {len(use)} requests replayed at $0 | production rate: measured in production (one catalog, first run: expected near 0) | usage.jsonl |",
            "", "| type | dev units sent | retried | escalated to plus |", "|---|---|---|---|", *lines, ""]
    (ROOT / "qa/cost_ladder.md").write_text("\n".join(out), encoding="utf-8")


def _dev_units(run, t):
    from l4_dev import units
    return units(Path(run), t, "dev")


if __name__ == "__main__":
    main(*sys.argv[1:])
