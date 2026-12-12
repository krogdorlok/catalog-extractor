"""Score the Auburn held-out gold against the exported tables, with Wilson intervals."""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from catalog_extractor.assemble import cell
from parity_c3 import TABLES, rows, same, val, wilson
from qa_report import dictionary
from score_04 import VALUES, gold, measure
from score_l4 import overlap, reference


def ratio(k, n):
    return f"{k:d}/{n:d} ({wilson(k, n)})"


def empty(value):
    return val(value) in ("", None, [], {})


def text_value(value):
    return " ".join(str(value).split())


def narrative(field, declared):
    return declared.startswith(("text", "verbatim text")) and field.endswith(("_raw", "_observed"))


def exact_value(expected, actual, declared):
    kind = declared.lower()
    if kind.startswith(("number", "integer", "observed integer", "observed decimal")):
        try:
            value = Decimal(expected)
            return value.is_finite() and value == Decimal(actual)
        except InvalidOperation:
            return False
    if kind.startswith("flag"):
        return expected == actual
    return same(expected, actual)


def check_fields(gold_rows, output_rows, types):
    tally, complete = defaultdict(Counter), set()
    for key, record in gold_rows.items():
        candidate = output_rows.get(key, {})
        whole = bool(candidate)
        for name, expected in record.items():
            if name not in types:
                continue
            actual = candidate.get(name, "")
            expected = cell(expected)
            is_text = narrative(name, types[name])
            g, o = not empty(expected), not empty(actual)
            exact = g and o and (text_value(expected) == text_value(actual) if is_text else exact_value(expected, actual, types[name]))
            supported = g and o and (overlap(expected, actual) if is_text else exact)
            whole &= (exact or (not g and not o))
            stats = tally[name]
            stats.update(positive=g, emitted=o, supported=supported, gold_blank=not g,
                         blank_agreement=not g and not o, exact=exact, compared=1)
        if whole:
            complete.add(key)
    return tally, complete


def lookup(records, key, selected):
    requested, found = set(selected), {}
    for row in records:
        identity = row[key]
        if identity not in requested:
            continue
        if identity in found:
            raise ValueError(f"held-out identity {identity!r} maps to multiple output rows")
        found[identity] = row
    return found


def assembled_groups(records, programs, course_codes):
    program_titles = {r["degree_year_id"]: title for title, r in programs.items()}
    result = {t: {"groups": [], "codes": set()} for t in programs}
    grouped = {}
    for row in records:
        title = program_titles.get(row["degree_year_id"])
        if title is None:
            continue
        code = course_codes.get(row["course_year_id"])
        derived_core = "rule_derived_core_menu" in row["group_link_basis"]
        if code and not derived_core:
            result[title]["codes"].add(code)
        group_key = row["requirement_group_year_id"]
        if group_key not in grouped:
            group = {"rule": row["requirement_rule_raw"], "name": row["requirement_group_name"],
                     "values": row, "codes": set(), "by_item": {}}
            grouped[group_key] = group
            result[title]["groups"].append(group)
        group = grouped[group_key]
        if code:
            group["codes"].add(code)
        item = row["requirement_item_raw"]
        # Derived menus expand a code-free slot. The slot's original occurrence is counted in its printed group.
        code_printed = code and re.search(rf"(?<!\w){re.escape(code)}(?!\w)", item)
        expanded_note = (row["requirement_footnote_raw"] and row["eligible_course_codes"]
                         and not row.get("requirement_operator") and code and not code_printed)
        if item and not expanded_note and not derived_core:
            title_and_codes = group["by_item"].setdefault(row["requirement_item_id"], (item, set()))
            if code:
                title_and_codes[1].add(code)
    for group in grouped.values():
        group["items"] = list(group.pop("by_item").values())
    return result


def score(directory):
    data = {t: rows(directory / name) for t, name in TABLES.items()}
    dic = {t: {f: spec[1] for f, spec in fields.items()} for t, fields in dictionary().items()}
    _, gc = reference("held_out", "course")
    _, gp = reference("held_out", "program")
    raw_gold = json.loads((Path(__file__).parent / "gold" / "gold.json").read_text(encoding="utf-8"))
    split = json.loads((Path(__file__).parent / "gold" / "sample.json").read_text(encoding="utf-8"))
    gu = {f: raw_gold["university_01"][f]["value"] for f in split["university_01_fields"]["held_out"]}
    org = {"catalog": data["01"][0]}
    programs = lookup(data["02"], "degree_title_raw", gp)
    courses = lookup(data["03"], "course_code_raw", gc)
    course_codes = {r["course_year_id"]: r["course_code_raw"] for r in data["03"]}
    lines = [
        "# Auburn held-out gold on assembled tables", "",
        f"Export `{directory}`. Gold and split from `qa/gold/gold.json`, `qa/gold/sample.json` and `qa/gold/REVIEW.md`.",
        "All measured proportions carry Wilson 95% intervals. Cells cluster within courses and programs. Raw text",
        "uses the existing gold overlap rule for positive recall and precision, with whitespace-normalized",
        "exact boundaries shown separately. Numeric values and flags require equality. Blank agreement uses gold blanks as its denominator.", "",
        "## C4 field accuracy", "",
        "C4 remains failed under the frozen evaluation. The university sample covers the held-out annotated fields.",
        "The PDF review of all university fields is a separate check.", "",
        "| Table | Field | Positive recall | Overlap/value precision | Blank agreement | Exact on positives | Evidence |",
        "|---|---|---|---|---|---|---|",
    ]
    totals = []
    for table, target, actual in (("01", {"catalog": gu}, org), ("02", gp, programs), ("03", gc, courses)):
        stats, complete = check_fields(target, actual, dic[table])
        s = Counter()
        for t in stats.values():
            s.update({k: int(v) for k, v in t.items()})
        totals.append(f"| {table} | {ratio(s['supported'], s['positive'])} | {ratio(s['supported'], s['emitted'])} | "
                      f"{ratio(s['blank_agreement'], s['gold_blank'])} | {ratio(s['exact'], s['positive'])} | {len(complete)}/{len(target)} |")
        for name, t in sorted(stats.items()):
            evidence = "untested" if t["positive"] == 0 else "insufficient" if t["positive"] < 3 else "scored"
            lines.append(f"| {table} | `{name}` | {ratio(t['supported'], t['positive'])} | "
                         f"{ratio(t['supported'], t['emitted'])} | {ratio(t['blank_agreement'], t['gold_blank'])} | "
                         f"{ratio(t['exact'], t['positive'])} | {evidence} |")
        if table == "02":
            whole = ratio(len(complete), len(target))
    grouped = assembled_groups(data["04"], programs, course_codes)
    t, _ = measure(gold("held_out"), grouped)
    lines.extend(["", f"Whole-program agreement across all annotated cells was {whole}.", "",
                  "Table totals (every field of the table summed, including fields marked insufficient above):", "",
                  "| Table | Positive recall | Overlap/value precision | Blank agreement | Exact on positives | Records fully correct |",
                  "|---|---|---|---|---|---|", *totals, "",
                  "## C5 requirement structure", "",
                  "C5 remains failed. This score compares the assembled rows to the same signed gold.",
                  "Membership scoring follows the gold scope. The institutional core menu is scored as a slot.",
                  "Group and item precision here measures alignment to gold; an additional occurrence can",
                  "be a separately printed rule requiring PDF disposition.", "",
                  "| Measure | Score |", "|---|---|"])
    for label, numerator, denominator in (
        ("Distinct course membership recall", "mem_hit", "mem_gold"),
        ("Distinct course membership precision", "mem_ours_ok", "mem_ours"),
        ("Group recall", "grp_hit", "grp_gold"),
        ("Group precision", "grp_ours_ok", "grp_ours"),
        ("Item occurrence recall in matched group", "occ_scoped", "occ_gold"),
        ("Item occurrence recall anywhere in the program", "occ_anywhere", "occ_gold"),
        ("Item occurrence precision", "occ_ours_ok", "occ_ours"),
        ("Course-free item recall", "occ_nocode_anywhere", "occ_nocode_gold"),
        ("Rule text recall", "rule_hit", "rule_gold"),
        ("Rule text precision", "rule_hit", "rule_ours"),
        *((k.replace("_", " ").capitalize(), f"{k}_ok", f"{k}_gold") for k in VALUES),
    ):
        lines.append(f"| {label} | {ratio(t[numerator], t[denominator])} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(score(args.directory), end="")
