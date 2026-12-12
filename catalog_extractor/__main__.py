"""CLI (D20): python -m catalog_extractor run <pdf or folder> [--school NAME] [--year YYYY-YYYY] [--profile NAME] [--dry-run | --call [--allocation USD]]
              one command, end to end: L0 typing of every document, the deterministic path per type (a catalog, or an
              offerings bundle: offerings list plus supplementary list), the L4 quote (units, tokens, $), then the
              tables. --dry-run stops after the quote; L4 is called only with --call (paid, within the $ cap and
              the allocation); without it the tables carry the deterministic values and L4 columns stay blank.
            python -m catalog_extractor l4 <deterministic run dir> [--allocation USD] [--dry-run]
            python -m catalog_extractor assemble <deterministic run dir> [--l4 DIR] [--out DIR]"""
import argparse
import json
import sys
from pathlib import Path

from . import pipeline


def main():
    ap = argparse.ArgumentParser(prog="catalog_extractor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="deterministic extraction (no API calls in Phase 1)")
    r.add_argument("source", help="a PDF or a folder of PDFs")
    r.add_argument("--school")
    r.add_argument("--year")
    r.add_argument("--profile", default="default")
    mode = r.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="type, parse and quote; no API call, no tables")
    mode.add_argument("--call", action="store_true", help="run L4 after the quote (paid)")
    r.add_argument("--allocation", type=float, help="USD for the L4 run")
    r.add_argument("--out", help="output directory root (default output/)")
    r.add_argument("--fields-mode", choices=["fields", "blocks"], default="fields",
                   help="with --call, blocks: program narrative fields from passage labels (one more L4 pass)")
    p = sub.add_parser("l4", help="L4 production run on a deterministic run dir (paid; --dry-run first)")
    p.add_argument("source", help="a deterministic run dir (runs/<ts>_<school>)")
    p.add_argument("--allocation", type=float, help="USD for this run (default: production_allocation_usd in config)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--fields-mode", choices=["fields", "blocks"], default="fields",
                   help="blocks: program narrative fields from passage labels, written as one more L4 dir")
    p.add_argument("--base", action="append", default=[], help="with blocks: L4 dirs that supply the other program fields")
    s = sub.add_parser("assemble", help="write the four tables and evidence.csv (no API calls)")
    s.add_argument("source", help="a deterministic run dir")
    s.add_argument("--l4", action="append", help="production result directory, repeat to combine compatible runs")
    s.add_argument("--out", help="output directory (default output/<school>-<year>)")
    a = ap.parse_args()
    if a.cmd == "assemble":
        from .assemble import build
        built = build(a.source, a.l4)
        meta = json.loads(Path(a.source, "run.json").read_text(encoding="utf-8"))
        from .pipeline import slug
        dest = Path(a.out) if a.out else Path(__file__).resolve().parents[1] / "output" / f"{slug(meta['school'])}-{meta['year']}"
        if not write_export(built, dest):
            sys.exit(1)
        return
    if a.cmd == "l4":
        from . import production
        from .llm import PauseError
        try:
            if a.fields_mode == "blocks":
                meta, out = production.run_blocks(a.source, a.base, a.allocation, dry_run=a.dry_run)
            else:
                meta, out = production.run(a.source, a.allocation, dry_run=a.dry_run)
        except PauseError as e:
            sys.exit(f"paused: {e}")
        print(json.dumps({k: v for k, v in meta.items() if k != "plans"}, indent=1), out or "")
        return
    if not run_all(a):
        sys.exit(1)


def write_export(built, dest):
    """Report validation failures before any output is overwritten."""
    from .assemble import problems, write

    bad = problems(built)
    report = json.dumps({"out": str(dest), **built["report"], "problems": bad}, indent=1)
    if bad:
        print(report, file=sys.stderr)
        return False
    write(built, dest)
    print(report)
    return True


def run_all(a):
    from . import bundle, production
    from .assemble import build
    src = Path(a.source)
    if src.is_dir():
        pdfs = sorted(p for p in src.iterdir() if p.is_file() and p.suffix.casefold() == ".pdf")
        if not pdfs:
            raise SystemExit(f"no PDF files found in {src}")
    elif src.is_file():
        pdfs = [src]
    else:
        raise SystemExit(f"PDF or directory does not exist: {src}")
    profile = pipeline.load_profile(a.profile)
    typed = [(pdf, *bundle.classify(pdf, profile)) for pdf in pdfs]
    print(json.dumps({"typing": [{"document": p.name, "type": k, "signals": s} for p, k, s in typed]}, indent=1))
    runs = []   # (deterministic run dir, L4 request types)
    for pdf, kind, _ in typed:
        if kind == "catalog":
            out, meta, *_ = pipeline.run(pdf, a.school, a.year, a.profile)
            runs.append((Path(out), production.l4.PRODUCTION_TYPES))
    listed = [p for p, k, _ in typed if k == "offerings"]
    supplementary = [p for p, k, _ in typed if k == "supplementary"]
    if (listed or supplementary) and runs:   # D14 cross-document resolution (04 links to offerings-only courses) is not built
        print("warning: a catalog and an offerings bundle are processed as separate runs and outputs; links between "
              "them are not resolved (owner decision pending, review of d437bd4)", file=sys.stderr)
    if listed or supplementary:
        out, meta = bundle.run_offerings(listed, supplementary, a.school, a.year, a.profile)
        print(json.dumps({"offerings_run": str(out), **meta["report"]}, indent=1))
        runs.append((out, ["course"]))   # 01 and 02/04 units need a catalog's sections and programs
    written, success = set(), True
    for run, types in runs:
        quote, _ = production.run(run, a.allocation, types=types, dry_run=True)
        print(json.dumps({"run": str(run), "units": quote["units"], "first_call_bound_usd": quote["first_call_bound_usd"],
                          "worst_case_usd": quote["worst_case_usd"], "d9_envelope_usd": quote["d9_envelope_usd"],
                          "spent_before_usd": quote["spent_before_usd"],
                          "prompt_tokens_est": {t: p.get("prompt_tokens_est") for t, p in quote["plans"].items()}}, indent=1))
        if a.fields_mode == "blocks" and "program" in types:
            bq, _ = production.run_blocks(run, [], a.allocation, dry_run=True)
            print(json.dumps({"blocks_pass": {k: bq[k] for k in ("passages", "first_call_bound_usd", "worst_case_usd")}}, indent=1))
        if a.dry_run:
            continue
        l4dir = None
        if a.call:
            from .llm import PauseError
            try:
                _, l4dir = production.run(run, a.allocation, types=types)
                if a.fields_mode == "blocks" and "program" in types:
                    _, blocks = production.run_blocks(run, [l4dir], a.allocation)
                    l4dir = [l4dir, blocks]
            except PauseError as e:
                sys.exit(f"paused: {e}")
        built = build(run, l4dir)
        meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
        dest = Path(a.out or Path(__file__).resolve().parents[1] / "output") / f"{pipeline.slug(meta['school'])}-{meta['year']}"
        if dest in written:   # a catalog and an offerings bundle of the same school and year: keep both
            dest = dest.with_name(f"{dest.name}-{meta.get('bundle', run.name)}")
        written.add(dest)
        if not write_export(built, dest):
            success = False
    return success


if __name__ == "__main__":
    main()
