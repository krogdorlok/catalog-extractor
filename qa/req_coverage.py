"""Requirement-text coverage (V3G2a-04): which programs print course codes or credit rules that no L3 item captured,
and the bounded cost of the 'program requirement text' unit (PLAN Phase 3 step 3a). No API calls.
Rules: a printed code is any '<2-4 capitals> <4 digits>' in the program's text blocks (prose mentions included, so the
counts are broader than member codes); a block is uncovered when no requirement item uses it; a unit is the program's
uncovered blocks that hold a code or a credit expression. Prompt tokens = chars/4 + a fixed 900-token prompt allowance.
Cost scope: one first call per unit on the production model at the stated output caps; D16 retries and escalations are
NOT included (measured after the dev runs).
Usage: python qa/req_coverage.py <run dir> [--list]"""
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CODE = re.compile(r"\b[A-Z]{2,4} ?\d{4}\b")
CREDIT = re.compile(r"(?i)\b\d+(\.\d+)?\s*(credit|semester)?\s*(hours|credits|hrs)\b")
PROMPT_ALLOWANCE = 900
OUTPUT_CAPS = (400, 800)


def main(run, *flags):
    from catalog_extractor.cost import bounded_cost, load_config
    from catalog_extractor.llm import estimate_tokens
    run = Path(run)
    progs = [json.loads(l) for l in open(run / "programs.jsonl", encoding="utf-8")]
    blocks = {b["id"]: b for b in map(json.loads, open(run / "blocks.jsonl", encoding="utf-8"))}
    items = [json.loads(l) for l in open(run / "req_items.jsonl", encoding="utf-8")]
    used = {b for i in items for b in i["blocks"]}
    got = collections.defaultdict(set)
    for i in items:
        got[i["program"]] |= set(i.get("codes", []))
    zero, low, units = [], [], []
    for p in progs:
        printed, unc = set(), []
        for bid in p["blocks"]:
            b = blocks.get(bid)
            if not b or b["kind"] != "text":
                continue
            cs = set(CODE.findall(b["text"]))
            printed |= cs
            if bid not in used and (cs or CREDIT.search(b["text"])):
                unc.append(b["text"])
        g = got.get(p["title"], set())
        if printed and not g:
            zero.append((p["title"], p["start_page"], len(printed)))
        elif printed and len(printed - g) > len(printed) / 2:
            low.append((p["title"], p["start_page"], len(printed - g), len(printed)))
        if unc:
            units.append((p["title"], estimate_tokens("\n".join(unc)) + PROMPT_ALLOWANCE))
    cfg = load_config()
    print(f"run {run}; programs {len(progs)}")
    print(f"zero items but printed codes: {len(zero)} (3+ codes: {sum(1 for z in zero if z[2] >= 3)})")
    print(f"items miss over half of printed codes: {len(low)}")
    print(f"units (programs with uncovered code or credit blocks): {len(units)}; prompt tokens est {sum(t for _, t in units)}; max {max((t for _, t in units), default=0)}")
    for cap in OUTPUT_CAPS:
        usd = sum(bounded_cost(cfg, cfg["production_model"], t, cap) for _, t in units)
        print(f"bound, first calls only, output cap {cap}: ${usd:.4f} ({cfg['production_model']}; retries and escalations not included)")
    if "--list" in flags:
        for t, pg, n in sorted(zero, key=lambda x: -x[2]):
            print(f"  zero  p.{pg} {t} ({n} codes)")
        for t, pg, m, n in sorted(low, key=lambda x: -x[2]):
            print(f"  low   p.{pg} {t} ({m} of {n} missing)")


if __name__ == "__main__":
    main(*sys.argv[1:])
