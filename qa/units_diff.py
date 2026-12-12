"""Offline check that two deterministic runs give the same L4 units (no API calls): for each request type, the dev (or
held_out, or all) units are rebuilt from both runs and compared field by field (id, header, text, segments, owners,
labels). Any difference means the L4 requests change: dev scores would need a rerun.
Usage: python qa/units_diff.py <old run dir> <new run dir> [dev|held_out|all]"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "qa")]

from l4_dev import units   # noqa: E402

TYPES = ["course", "program", "requirements", "university", "overview"]


def main(old, new, split="dev"):
    same = True
    for t in TYPES:
        ua, ub = units(Path(old), t, split), units(Path(new), t, split)
        a, b = {u[0]: u for u in ua}, {u[0]: u for u in ub}
        if len(a) != len(ua) or len(b) != len(ub):
            sys.exit(f"{t}: repeated unit ids, a comparison by id would hide units")
        diff = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        same &= not diff
        print(f"{t}: {len(a)} -> {len(b)} units; differing {len(diff)}{': ' + ', '.join(diff[:20]) if diff else ''}")
    print("identical" if same else "DIFFERENT")


if __name__ == "__main__":
    main(*sys.argv[1:4])
