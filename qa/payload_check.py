"""Final payload check (PLAN Phase 3 step 6): a seeded random sample of real units, no gold unit (dev or held-out), sent
through the exact production path (production.run: flash, D16, cache, allocation) after the prompt freeze. It
validates the payload end to end and measures billed $ over the first-call bound per type, which sets the production
allocation (owner 12-03: expected cost + 25%, at most $1.80). University chunks are left out: all 12 are dev units,
already measured. Default sample 20 units: course 6, program 5, requirements 7, overview 2 (requirements weighted: most
of the expected cost).
Report: per type, billed $ (first-billed for cache replays) over the sample's first-call bound; expected production =
whole-catalog first-call bound x that ratio (university at its bound, ratio 1, conservative); allocation = expected
+ 25%, at most $1.80 (owner 12-03). Written to qa/payload_check_report.txt.
Usage: python qa/payload_check.py <L3 run dir> [--call] [--seed N] [--allocation USD] | --report <payload_check run dir> [more runs of the same sample]"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "qa"))

from catalog_extractor import l4, production   # noqa: E402
from l4_dev import units as gold_units   # noqa: E402

SAMPLE = {"course": 6, "program": 5, "requirements": 7, "overview": 2}


def pick(run, seed=1):
    keep = {}
    for t, n in SAMPLE.items():
        gold = {u[0] for s in ("dev", "held_out") for u in gold_units(Path(run), t, s)}
        ids = sorted(u[0] for u in l4.load_units(run, t) if u[0] not in gold)
        keep[t] = set(random.Random(f"{seed}:{t}").sample(ids, n))
    return keep


def _measure(d):
    """Per sampled type of one payload-check run: (results, billed $ first-billed, sample first-call bound)."""
    m = json.load(open(d / "run.json"))
    use = [json.loads(x) for x in open(d / "usage.jsonl", encoding="utf-8")]
    out = {}
    for t in m["plans"]:
        res = json.load(open(d / f"results_{t}.json"))
        out[t] = (res, sum(u["billed_originally"] if u.get("cached") else u["usd"] for u in use if u["unit"] in res), m["plans"][t]["bound_usd"])
    return m, out


def report(*dirs):
    """One table per run; with several runs of the same sample (same seed, owner 12-04: answers vary run to run), the
    allocation comes from the pooled ratio per type: all runs' billed $ over all runs' sample bounds."""
    runs = [(Path(d), *_measure(Path(d))) for d in dirs]
    full, _ = production.run(runs[0][1]["source_run"], dry_run=True)
    lines, pooled = [], {}
    for d, m, meas in runs:
        lines += [f"Payload check {d.name} (commit {m['commit']}, model {m['model']}), spent ${m['spent_usd']}", "",
                  "| type | units | errors | retried | escalated | billed | sample bound | ratio | catalog bound | expected |", "|---|---|---|---|---|---|---|---|---|---|"]
        total = 0.0
        for t in l4.PRODUCTION_TYPES:
            cat = full["plans"][t]["bound_usd"]
            if t not in meas:
                total += cat
                lines.append(f"| {t} | not sampled (all units are dev units) | | | | | | 1 (conservative) | ${cat:.4f} | ${cat:.4f} |")
                continue
            res, billed, b = meas[t]
            pooled[t] = (pooled.get(t, (0.0, 0.0))[0] + billed, pooled.get(t, (0.0, 0.0))[1] + b)
            total += cat * billed / b
            lines.append(f"| {t} | {len(res)} | {sum(1 for r in res.values() if r['error'])} | {sum(1 for r in res.values() if int(r.get('attempts') or 1) > 1)} | "
                         f"{sum(1 for r in res.values() if r.get('escalated'))} | ${billed:.6f} | ${b:.6f} | {billed / b:.2f} | ${cat:.4f} | ${cat * billed / b:.4f} |")
        lines += ["", f"expected production (extrapolated from this run): ${total:.4f}; allocation by the rule on this run alone: ${min(total * 1.25, 1.80):.2f}", ""]
    total = sum(full["plans"][t]["bound_usd"] * (pooled[t][0] / pooled[t][1] if t in pooled else 1) for t in l4.PRODUCTION_TYPES)
    lines += [f"Pooled over {len(runs)} run(s) of the same sample: " + ", ".join(f"{t} {pooled[t][0] / pooled[t][1]:.2f}" for t in pooled)
              + " (billed / bound); university at its bound (ratio 1, conservative).",
              f"expected production (extrapolated, pooled): ${total:.4f}; allocation (expected + 25%, at most $1.80, owner 12-03; pooled, owner 12-04): ${min(total * 1.25, 1.80):.2f}",
              "Sample sizes are small (7 requirement units) and answers vary run to run: the pause rule still guards the run."]
    (ROOT / "qa/payload_check_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def main(run, *args):
    if run == "--report":
        return report(*args)
    seed = int(args[args.index("--seed") + 1]) if "--seed" in args else 1
    alloc = float(args[args.index("--allocation") + 1]) if "--allocation" in args else None
    keep = pick(run, seed)
    meta, out = production.run(run, alloc, types=list(SAMPLE), dry_run="--call" not in args, keep=keep, tag="payload_check")
    print(json.dumps({**{k: v for k, v in meta.items() if k != "plans"}, "sample": {t: sorted(v) for t, v in keep.items()},
                      "bounds": {t: p["bound_usd"] for t, p in meta["plans"].items()},
                      "worst": {t: p["worst_case_usd"] for t, p in meta["plans"].items()}}, indent=1, ensure_ascii=False), out or "")
    if out:
        report(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
