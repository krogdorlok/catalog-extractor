"""L4 production run (PLAN Phase 3 steps 6-8): every unit of the five request types from one deterministic run, on the
production model from config (never switched here), under one spend allocation (owner 12-03): projected spend = billed
so far + this request's bound + first-call bounds of the units not yet sent; when it passes the allocation the run
pauses, writes what it finished and asks the owner. Rerunning the same command (with --allocation to raise it) restores
the charges of the earlier runs first, replays every finished request from the cache at $0 (D15) and continues."""
import json
import subprocess
import time
from pathlib import Path

from . import l4
from .cost import load_config
from .llm import Allocation, Client, PauseError, spend_lock, usage_rows

ROOT = Path(__file__).resolve().parents[1]


def revision():
    """HEAD's short id, marked '+dirty' when tracked files differ from it (G2bR-S04: a report names the code it ran)."""
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return git("rev-parse", "--short", "HEAD") + ("+dirty" if git("status", "--porcelain", "--untracked-files=no") else "")


def run(source, allocation=None, types=l4.PRODUCTION_TYPES, out_root=ROOT / "runs", dry_run=False, keep=None, tag="production"):
    """keep: {type: unit ids} runs only those units (the payload check, PLAN step 6: same path, a sample)."""
    source = Path(source)
    cfg = load_config()
    usd = cfg["production_allocation_usd"] if allocation is None else float(allocation)
    units = {t: l4.load_units(source, t) for t in types}
    if keep is not None:
        units = {t: [u for u in us if u[0] in keep.get(t, ())] for t, us in units.items()}
    plans = {t: l4.run(units[t], t, dry_run=True) for t in types}
    first = sum(p["bound_usd"] for p in plans.values())
    meta = {"source_run": str(source), "model": cfg["production_model"], "allocation_usd": usd, "first_call_bound_usd": round(first, 6),
            "worst_case_usd": round(sum(p["worst_case_usd"] for p in plans.values()), 6), "d9_envelope_usd": round(sum(p["d9_envelope_usd"] for p in plans.values()), 6), "spent_before_usd": Client.spent(),
            "plans": plans, "units": {t: len(us) for t, us in units.items()}, "commit": revision()}
    if dry_run:
        return meta, None
    spend_lock()   # first: takes the one-spender lock and writes any interrupted request's row into its run (G2bR6-02)
    # G2bR-01: every charge of earlier runs of this production (same tag and source: paid and assumed-billed rows of
    # their usage.jsonl) counts before any new paid request; replays then count $0, so nothing is counted twice
    prior = sum(r.get("usd") or 0.0 for d in out_root.glob(f"*_{tag}_{source.name}") for r in usage_rows(d / "usage.jsonl", strict=True))
    stamp = time.strftime('%Y%m%dT%H%M%S')
    out = next(d for n in range(1000) if not (d := out_root / f"{stamp}{f'-{n}' if n else ''}_{tag}_{source.name}").exists())   # a resume in the same second
    out.mkdir(parents=True)
    alloc = Allocation(usd, first, spent=prior, count_replays=False)
    meta["restored_usd"] = round(prior, 8)
    meta["types"] = {}
    try:
        for t in types:
            try:
                res = l4.run(units[t], t, run_dir=out, allocation=alloc)
            except PauseError as e:
                (out / f"results_{t}.json").write_text(json.dumps(e.results, indent=1, ensure_ascii=False), encoding="utf-8")
                meta["types"][t] = {"done": len(e.results), "of": len(units[t]), "paused": True}
                meta["paused"] = str(e)
                raise PauseError(f"{e}; finished results in {out}") from e
            (out / f"results_{t}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
            meta["types"][t] = {"done": len(res), "of": len(units[t]), "errors": sum(1 for r in res.values() if r["error"]),
                                "not_extracted": sorted(u for u, r in res.items() if (r["error"] or "").startswith("not extracted")),
                                "skipped": sum(1 for r in res.values() if r.get("skipped")), "escalated": sum(1 for r in res.values() if r.get("escalated"))}
    finally:
        meta["spent_usd"] = round(alloc.spent, 8)   # charges of earlier runs of this production plus this run's paid requests
        (out / "run.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return meta, out


def run_blocks(source, bases, allocation=None, out_root=ROOT / "runs", dry_run=False):
    """--fields-mode blocks: program narrative fields from passage labels (l4.run_blocks) for every program of a
    deterministic run. Value fields come from the base L4 dirs, merged as assembly merges them (source-checked, later
    dir wins). Output is one more L4 dir: pass it last to assemble --l4."""
    from .assemble import _assembly_results
    source = Path(source)
    cfg = load_config()
    usd = cfg["production_allocation_usd"] if allocation is None else float(allocation)
    est = l4.run_blocks(source, dry_run=True)
    meta = {"source_run": str(source), "model": cfg["production_model"], "fields_mode": "blocks", "base_runs": [str(b) for b in bases],
            "allocation_usd": usd, "first_call_bound_usd": est["bound_usd"], "worst_case_usd": est["worst_case_usd"],
            "d9_envelope_usd": est["d9_envelope_usd"], "passages": est["passages"], "programs": est["programs"],
            "spent_before_usd": Client.spent(), "commit": revision()}
    if dry_run:
        return meta, None
    base = _assembly_results(source, [Path(b) for b in bases])[0]["program"]
    spend_lock()
    out = out_root / f"{time.strftime('%Y%m%dT%H%M%S')}_program_blocks_{source.name}"
    out.mkdir(parents=True)
    alloc = Allocation(usd, est["bound_usd"])   # ponytail: a pause loses this run's results file; rerun replays at $0
    try:
        res, m = l4.run_blocks(source, None, base, run_dir=out, allocation=alloc)
        (out / "results_program.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
        meta.update(m, done=len(res))
    finally:
        meta["spent_usd"] = round(alloc.spent, 8)
        (out / "run.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return meta, out
