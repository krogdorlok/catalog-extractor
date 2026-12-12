"""Parity v0: deterministic 03 fields of the latest run vs the template (a prior extraction, not ground truth).
Usage: python qa/parity.py [runs/<run_id>]   -> qa/parity_report.md
Rows match on course_code_raw. Per column: agreement on matching rows where either side is filled, plus samples."""
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261129


def val(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return v
    return v


def same(a, b):
    a, b = val(a), val(b)
    if isinstance(a, list) and isinstance(b, list) and all(isinstance(x, (int, float)) for x in a + b):
        return len(a) == len(b) and all(abs(x - y) < 0.01 for x, y in zip(a, b))
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a == b


def main(run=None):
    run = Path(run) if run else max((p for p in (ROOT / "runs").glob("*_auburn-university") if (p / "courses.jsonl").exists()), key=lambda p: p.name)
    ours = {c["fields"]["course_code_raw"]: c["fields"] for c in map(json.loads, open(run / "courses.jsonl", encoding="utf-8"))}
    with open(ROOT / "data/raw/03_course_year.csv", encoding="utf-8-sig", newline="") as f:
        tmpl = {r["course_code_raw"]: r for r in csv.DictReader(f)}
    cols = [c for c in next(iter(tmpl.values())) if any(tmpl[k][c] for k in tmpl) and any(c in o for o in ours.values())]
    both = sorted(set(ours) & set(tmpl))
    rnd = random.Random(SEED)
    lines = [f"# Parity v0 (03, deterministic fields)\n", f"Run `{run.name}`. Template rows {len(tmpl)}, ours {len(ours)}, matched by code {len(both)}. "
             f"Template-only codes: {len(set(tmpl) - set(ours))}; ours-only codes: {len(set(ours) - set(tmpl))} (the template holds only linked courses). Seed {SEED}.\n",
             "The template is a prior automated extraction, not ground truth: every disagreement category is adjudicated against the PDF before any claim (C3).\n",
             "| Column | Compared | Agree | Agree % | Ours blank, template filled | Template blank, ours filled |", "|---|---|---|---|---|---|"]
    samples = []
    for c in cols:
        rows = [(k, ours[k].get(c, ""), tmpl[k][c]) for k in both if (ours[k].get(c) not in ("", [], None)) or tmpl[k][c] not in ("", "[]")]
        agree = [r for r in rows if same(r[1] if not isinstance(r[1], (list, dict)) else json.dumps(r[1]), r[2])]
        ob = sum(1 for r in rows if r[1] in ("", [], None) and r[2] not in ("", "[]"))
        tb = sum(1 for r in rows if r[2] in ("", "[]") and r[1] not in ("", [], None))
        pct = f"{100 * len(agree) / len(rows):.1f}" if rows else "n/a"
        lines.append(f"| `{c}` | {len(rows)} | {len(agree)} | {pct} | {ob} | {tb} |")
        bad = [r for r in rows if r not in agree]
        for k, o, t in rnd.sample(bad, min(3, len(bad))):
            samples.append(f"- `{c}` {k}: ours `{json.dumps(o, ensure_ascii=False)[:160]}` | template `{t[:160]}`")
    tonly = sorted(set(tmpl) - set(ours))
    lines += ["", "## Template-only codes", "", ", ".join(tonly[:60]) + (" ..." if len(tonly) > 60 else ""), "", "## Disagreement samples (3 per column, seeded)", "", *samples, ""]
    (ROOT / "qa/parity_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:4 + len(cols) + 2]))


if __name__ == "__main__":
    main(*sys.argv[1:2])
