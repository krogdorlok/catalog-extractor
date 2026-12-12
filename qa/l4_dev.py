"""Build L4 units from a deterministic run and dry-run or call them: gold dev units for prompt work, or every unit
for the production estimate (dry run only; production goes through the frozen path, PLAN Phase 3 step 6).
Default is a dry run (no spend). --call sends the dev units and writes runs/<ts>_dev_<prompt>_<model>/results.json.
Held-out units are sent only with --final: the one final scoring after the prompt freeze (owner go 12-04), written to
runs/<ts>_held_out_<prompt>_<model>/.
Usage: python qa/l4_dev.py <run dir> course|program|requirements|university|overview [dev|held_out|all] [--call] [--final] [--model M] [--tag T] [--fresh]
--fresh (dev only, owner 12-04): cached answers are not read, so a repeated run is a new sample of the model."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog_extractor import l4   # noqa: E402


def units(run, rtype, split):
    """The split's gold units, built by the production builder (l4.load_units)."""
    if split == "all" or rtype == "university":   # 01 is one catalog-level row: every chunk (its gold fields are split instead)
        return l4.load_units(run, rtype)
    sample = json.load(open(ROOT / "qa/gold/sample.json"))
    keep = {c["code"] for c in sample["courses"][split]} if rtype == "course" else {p["title"] for p in sample["programs"][split]}
    return l4.load_units(run, rtype, keep)


def main(run, rtype, *args):
    run, split = Path(run), next((a for a in args if a in ("dev", "held_out", "all")), "dev")
    model = args[args.index("--model") + 1] if "--model" in args else None
    if "--fields-mode" in args and args[args.index("--fields-mode") + 1] == "blocks":   # owner 12-11: program narrative fields by passage labels
        return blocks_mode(run, split, model, args)
    us = units(run, rtype, split)
    est = l4.run(us, rtype, model, dry_run=True)
    print(json.dumps({"run": str(run), "type": rtype, "split": split, **est}, indent=1))
    if "--call" not in args:
        return
    if split != "dev" and not (split == "held_out" and "--final" in args):
        sys.exit("--call is for dev units; held-out needs --final (scored once, after the freeze); production uses the frozen path")
    if "--fresh" in args and split != "dev":
        sys.exit("--fresh is for dev units only")
    tag = args[args.index("--tag") + 1] if "--tag" in args else ""
    name = est["prompt"].split()[0] + "_" + est["prompt"].split()[1] if " " in est["prompt"] else est["prompt"]
    out = ROOT / "runs" / f"{time.strftime('%Y%m%dT%H%M%S')}_{split}_{name}_{est['model'].split('/')[-1]}{'_' + tag if tag else ''}"
    res = l4.run(us, rtype, model, run_dir=out, replay="--fresh" not in args)
    (out / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out}/results.json; billed ${sum(r['usd'] or 0 for r in res.values()):.6f}; errors {sum(1 for r in res.values() if r['error'])}")


def blocks_mode(run, split, model, args):
    """--fields-mode blocks [--base results.json]: narrative fields from passage labels; value fields from the base
    results (the current method's dev results), so a dev comparison differs only in the narrative fields."""
    keep = {p["title"] for p in json.load(open(ROOT / "qa/gold/sample.json"))["programs"][split]} if split != "all" else None
    base = json.load(open(args[args.index("--base") + 1])) if "--base" in args else {}
    est = l4.run_blocks(run, keep, dry_run=True, model=model)
    print(json.dumps({"run": str(run), "mode": "blocks", "split": split, **est}, indent=1))
    if "--call" not in args:
        return
    if split != "dev" and not (split == "held_out" and "--final" in args):
        sys.exit("--call is for dev units; held-out needs --final")
    tag = args[args.index("--tag") + 1] if "--tag" in args else ""
    out = ROOT / "runs" / f"{time.strftime('%Y%m%dT%H%M%S')}_{split}_program_blocks_v2{'_' + tag if tag else ''}"
    res, meta = l4.run_blocks(run, keep, base, model, run_dir=out, replay="--fresh" not in args)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out}/results.json; {json.dumps(meta)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
