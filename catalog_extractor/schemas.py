"""Strict L4 field schemas, read from docs/DATA_DICTIONARY.md (generated; the single source of column specs).
Each L4 column gets a kind that decides how the model answers and how the answer is validated:
  text   -> segment numbers; code slices the unit text verbatim
  number -> {"value": n, "segment": k}; n must be printed in segment k
  date   -> {"value": "YYYY[-MM[-DD]]", "segment": k}; the year must be printed in segment k
  vocab  -> {"value": one of the stated words, "segment": k}
  flag   -> {"value": 0 or 1, "segment": k} (only when stated)
  list   -> {"value": [strings], "segment": k}; each string must be printed in segment k"""
import re
from functools import lru_cache
from pathlib import Path

DICT = Path(__file__).resolve().parents[1] / "docs" / "DATA_DICTIONARY.md"


def kind_of(fmt):
    f = fmt.lower()
    if "vocabulary" in f:
        return "vocab"
    if f.startswith("flag"):
        return "flag"
    if f.startswith("json array"):
        return "list"
    if f.startswith("number") or f.startswith("integer") or f.startswith("decimal"):
        return "number"
    if "iso date" in f:
        return "date"
    return "text"


@lru_cache(maxsize=None)
def l4_fields(table):
    """{column: {"meaning", "format", "kind", "tier", "vocab"}} for the L4 columns of table '01'..'04', in column order."""
    out, cur = {}, None
    for line in DICT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d\d)_", line)
        if m:
            cur = m.group(1)
            continue
        if cur != table or not line.startswith("| ") or "`" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        # | # | Column | Status | Meaning | Type / format | Null rule | Source | Method | Tier |
        name, meaning, fmt, method, tier = cells[1].strip("`"), cells[3], cells[4], cells[7], cells[8]
        if method != "L4":
            continue
        vm = re.search(r"vocabulary:\s*([^;]+)", fmt)
        out[name] = {"meaning": meaning, "format": fmt, "kind": kind_of(fmt), "tier": tier,
                     "vocab": [w.strip() for w in vm.group(1).split(",")] if vm else []}
    if not out:
        raise ValueError(f"no L4 columns found for table {table} in {DICT.name}")
    return out
