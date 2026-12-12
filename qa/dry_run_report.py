"""Writes qa/l4_dry_run_report.txt from the production dry run (no spend): per type, units, D17 skips, estimated prompt
tokens, output caps, first-call bound, D16 worst case (retry priced with the validator's message) and the D9 envelope
(each of those requests also hitting every transport retry, assumed billed). Usage: python qa/dry_run_report.py <L3 run dir>"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog_extractor import production   # noqa: E402


def main(run):
    m, _ = production.run(run, dry_run=True)
    lines = [f"L4 dry-run report on {m['source_run']} at commit {m['commit']} (qa/dry_run_report.py; production.run dry run, model {m['model']}).",
             "First-call bound: each unit once at its output cap. Worst case (D16): every unit fails, is retried with the validator's message "
             "and escalated to the escalation model. D9 envelope: each of those requests also exhausts its transport retries, each assumed billed. "
             "Prompt tokens are llm.estimate_tokens counts. Allocation in config: " + f"${m['allocation_usd']:.2f}.", ""]
    for t, p in m["plans"].items():
        lines.append(f"{t:13} prompt {p['prompt']:48} units {p['units']:5} skipped {p['skipped']:4} prompt tokens {p['prompt_tokens_est']:>10,} "
                     f"max {p['max_prompt_tokens_est']:>6,} output cap total {p['max_output_tokens']:>10,} first-call ${p['bound_usd']:.4f} "
                     f"worst ${p['worst_case_usd']:.4f} D9 envelope ${p['d9_envelope_usd']:.4f}")
    lines.append(f"total         first-call ${m['first_call_bound_usd']:.4f} worst ${m['worst_case_usd']:.4f} D9 envelope ${m['d9_envelope_usd']:.4f}")
    (ROOT / "qa/l4_dry_run_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:])
