"""Flash vs plus on identical gold units (PLAN Phase 3 step 3, D5): accuracy lines from the score files in
qa/comparison_<split>/ and cost per model from each run's usage.jsonl (first billed cost: a cache replay counts what
its request originally billed). It reports the trade-off only; the production model is fixed by the owner.
Usage: python qa/comparison.py <split> <run dir per type and model as type:model=dir ...>  (writes qa/comparison.md for dev,
qa/comparison_<split>.md otherwise, so the held-out comparison keeps the dev one)"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEAD = ("overall", "memberships", "groups", "  operator", "  credits", "total ")


def cost(d):
    rows = [json.loads(x) for x in open(Path(d) / "usage.jsonl", encoding="utf-8")]
    return sum(r.get("billed_originally", r["usd"]) if r.get("cached") else r["usd"] for r in rows), len({r["unit"] for r in rows})


def main(split, *pairs):
    runs = dict(p.split("=", 1) for p in pairs)
    out = [f"# Flash vs plus on {split} gold units", "", "Same units, prompts and validators; real-time; cost = first billed $ per run "
           "(usage.jsonl). Reports the trade-off only (D5): production stays on qwen3.7-flash.", ""]
    for t in dict.fromkeys(k.split(":")[0] for k in runs):
        out.append(f"## {t}")
        for m in ("flash", "plus"):
            d = runs[f"{t}:{m}"]
            usd, n = cost(d)
            lines = (ROOT / f"qa/comparison_{split}/{t}_{m}.txt").read_text(encoding="utf-8").splitlines()
            out.append(f"- {m}: ${usd:.6f} for {n} units ({d})")
            out += [f"  - {l.strip()}" for l in lines if l.startswith(HEAD)]
            out += [f"  - {c[1].strip()}: {c[-2].strip()}" for l in lines if t == "university" and l.startswith("| ")   # 01: field and score
                    and not l.startswith(("| field", "|---")) for c in [l.split("|")]]
        out.append("")
    (ROOT / ("qa/comparison.md" if split == "dev" else f"qa/comparison_{split}.md")).write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
