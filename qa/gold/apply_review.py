"""Turn the owner-annotated qa/gold/REVIEW.md into qa/gold/gold.json (PLAN Phase 2 step 2).
Usage: python qa/gold/apply_review.py [--progress]
Verdict column: `ok` keeps the Codex value; `fix: <value>` replaces it (use ⏎ for a line break); `blank` means not stated.
Rows with an empty verdict are 'unreviewed' and are never treated as gold. `--progress` only counts verdicts."""
import json
import sys
from collections import Counter
from pathlib import Path

GOLD = Path(__file__).resolve().parent


def unescape(v):
    return v.replace(" ⏎ ", "\n").replace("⏎", "\n").replace("\\|", "|").strip()


def split_row(line):
    """Split a markdown table row on unescaped pipes."""
    cells, cur, i = [], "", 0
    body = line.strip()[1:-1] if line.strip().endswith("|") else line.strip()[1:]
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body) and body[i + 1] == "|":
            cur += "\\|"
            i += 2
            continue
        if body[i] == "|":
            cells.append(cur.strip())
            cur = ""
        else:
            cur += body[i]
        i += 1
    cells.append(cur.strip())
    return cells


def main(progress=False, sheet=GOLD / "REVIEW.md", out=GOLD / "gold.json"):
    rows = [split_row(l) for l in Path(sheet).read_text(encoding="utf-8").splitlines()
            if l.startswith("| ") and not l.startswith("| id ") and not l.startswith("|---")]
    tally = Counter()
    gold = {"courses": {}, "programs": {}, "university_01": {}, "unreviewed": []}
    bad_new = []
    for r in rows:
        rid, verdict = r[0], r[-1]
        v = verdict.lower()
        kind = "ok" if v == "ok" else "fix" if v.startswith("fix:") else "blank" if v == "blank" else "unreviewed"
        tally[kind] += 1
        if progress:
            continue
        if kind == "unreviewed":
            gold["unreviewed"].append(rid)
            continue
        if rid == "new" or rid.endswith(":new"):
            bad_new.append(r)   # a missing-value row must name its unit: c:CODE:field, p:Title:field, u:field, g:Title:newN
            continue
        # columns end with | Codex value | Pages | Verdict | in every table (university rows add a Split column before them)
        codex = unescape(r[-3]).split(" (note: ")[0] if len(r) >= 5 else ""
        value = unescape(verdict[4:]) if kind == "fix" else "" if kind == "blank" else ("" if codex == "(blank)" else codex)
        rec = {"value": value, "pages": r[-2], "verdict": kind}
        if rid.startswith("c:"):
            _, code, field = rid.split(":", 2)
            gold["courses"].setdefault(code, {})[field] = rec
        elif rid.startswith(("p:", "g:", "i:")):
            tag, rest = rid.split(":", 1)
            # titles may contain ':' (e.g. "Social Science Education: ..."): split from the right
            if tag == "i":
                title, grp, n = rest.rsplit(":", 2)
                key = f"{grp}:{n}"
            else:
                title, key = rest.rsplit(":", 1)
            gold["programs"].setdefault(title, {"fields": {}, "groups": {}, "items": {}})[{"p": "fields", "g": "groups", "i": "items"}[tag]][key] = rec
        elif rid.startswith("u:"):
            gold["university_01"][rid[2:]] = rec
    if bad_new:
        for r in bad_new:
            print("REFUSED row without a unit id (write c:CODE:field, p:Title:field, u:field, g:Title:newN or i:Title:G:newN):", " | ".join(r)[:160])
        sys.exit(1)
    done = tally["ok"] + tally["fix"] + tally["blank"]
    print(f"reviewed {done} of {sum(tally.values())} rows ({dict(tally)})")
    if not progress:
        Path(out).write_text(json.dumps(gold, indent=1, ensure_ascii=False), encoding="utf-8")
        print("wrote qa/gold/gold.json (unreviewed rows listed, never scored)")


if __name__ == "__main__":
    main(progress="--progress" in sys.argv)
