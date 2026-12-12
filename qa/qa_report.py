"""L6 QA over the assembled tables (PLAN Phase 4 step 1), mechanical and repeatable. Checks come from the data
dictionary, never from the template values:
1. Columns: names and order equal the template header.
2. Formats per column from the dictionary's type: JSON arrays parse (and hold strings, integers or objects), flags
   are 0/1, integers and numbers parse, ISO dates match, vocabularies hold only their listed values.
3. Keys and joins: unique keys; 04 rows join to 02 and 03; link_row_type agrees with the course ids.
4. Provenance: a filled verbatim column cites at least one source block, from that column's own evidence rows, its
   own '<stem>_source' column, or the row's source-block columns (ROW_SOURCES); never another field's source.
5. Verbatim: each verbatim value (whitespace-normalized) is the cited blocks' text, in reading order, cut into runs of
   at least 3 whole words (covered()): slices of several passages pass; dropped words, partial words, reordering fail.
6. Coverage per column: filled and blank rows, written to qa/FIELD_COVERAGE.md with the dictionary's status and
   tier. Blank reasons (absent, not extracted, failed, unresolved, conflicting; D13) are not derived here.
Writes qa/QA_REPORT.md. Usage: python qa/qa_report.py <deterministic run dir> <output dir>"""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = {"01": "01_university_year.csv", "02": "02_program_year.csv", "03": "03_course_year.csv",
          "04": "04_program_course_requirement_year.csv"}
BLOCK = re.compile(r"p\d{4}:b\d{3}")
ROW_SOURCES = {"01": (), "02": ("degree_source_block_ids", "award_source_block_ids"),
               "03": ("course_source_block_ids", "course_description_spans"),
               "04": ("requirement_source_block_ids", "group_rule_source_block_ids", "course_reference_source_block_ids")}


def dictionary():
    """{table: {column: (status, type, tier)}} from docs/DATA_DICTIONARY.md."""
    out, table = {}, None
    for line in (ROOT / "docs/DATA_DICTIONARY.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"## (0[1-4])_", line)
        if m:
            table = m[1]
            out[table] = {}
            continue
        m = re.match(r"\| \d+ \| `([^`]+)` \| (\w+) \|[^|]*\| ([^|]*) \|(?:[^|]*\|){3} ([^|]*) \|", line)
        if table and m:
            out[table][m[1]] = (m[2], m[3].strip(), m[4].strip())
    return out


def check(value, typ):
    """None if the value fits the dictionary type, else the reason."""
    if value == "":
        return None
    t = typ.lower()
    if t.startswith("json array"):
        try:
            v = json.loads(value)
        except ValueError:
            return "not JSON"
        if not isinstance(v, list):
            return "not a JSON array"
        if "of strings" in t and not all(isinstance(x, str) for x in v):
            return "array item not a string"
        if "of integers" in t and not all(isinstance(x, int) for x in v):
            return "array item not an integer"
        if "of objects" in t and not all(isinstance(x, dict) for x in v):
            return "array item not an object"
        return None
    if t.startswith("flag"):
        return None if value in ("0", "1") else "flag not 0/1"
    if t.startswith("observed decimal"):
        return None if re.fullmatch(r"-?\d+\.\d", value) else "not a number with one decimal place"
    if t.startswith(("integer", "observed integer")):
        if "allowed: decimal" in t:
            return None if re.fullmatch(r"-?\d+(?:\.\d*[1-9])?", value) else "not a number as printed (no trailing zeros)"
        return None if re.fullmatch(r"-?\d+", value) else "not an integer"
    if t.startswith("number"):
        return None if re.fullmatch(r"-?\d+(?:\.\d+)?", value) else "not a number"
    if t.startswith("iso date"):
        return None if re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value) else "not an ISO date"
    m = re.match(r"text vocabulary: (.*)", typ)
    if m:
        allowed = {x.strip() for x in m[1].split(";")[0].split(",")}
        return None if value in allowed else f"not in vocabulary {sorted(allowed)}"
    return None


def norm(t):
    return " ".join(str(t).split())


MARKER = re.compile(r"[\d,]*\d(?!\w)")   # footnote reference digits printed against a word: 'Microeconomics5', 'Elective2,4'


def _find(hay, v, start, markers=False):
    """Index of v in hay at or after start, as whole words, else -1. With markers, the hay word may continue with
    footnote reference digits only ('Elective 1' in 'Elective 11', 'Elective' in 'Elective2,4')."""
    i = hay.find(v, start)
    while i >= 0:
        end = i + len(v)
        ok_end = end == len(hay) or not (hay[end].isalnum() and v[-1].isalnum()) or (markers and MARKER.match(hay, end))
        if (i == 0 or not (hay[i - 1].isalnum() and v[0].isalnum())) and ok_end:
            return i
        i = hay.find(v, i + 1)
    return -1


def reordered(value, hays):
    """True if every word of the value is in the cited blocks as a whole word, in any order: a table row whose cells
    L3 joined across columns ('BIOL 1000 Intro To Biology & BIOL 1001 and ...'). Reported, never counted as verbatim."""
    hay = " ".join(hays)
    return all(_find(hay, w, 0, True) >= 0 for w in norm(value).split())


def lines_composed(value, hays):
    """True if every line of the value is printed whole, as is, in the cited text, each after the previous one: a value
    the extractor composed from several printed lines (terms of several sections: '2023 Spring' and '2022 Fall')."""
    hay, pos = " ".join(hays), 0
    for line in value.splitlines():
        v = norm(line)
        if v:
            at = _find(hay, v, pos)
            if at < 0:
                return False
            pos = at + len(v)
    return "\n" in value.strip()


def covered(value, hays, min_run=3, markers=False):
    """True if the value is the cited blocks' text, in reading order, cut into runs of whole words: each run of at
    least min_run words (or the value's last words), found after the previous one in the cited text joined in order.
    A value sliced from several passages passes; a dropped word inside a run, a partial word or a reordering fails
    (review 12-06: a word-by-word cover passed altered text)."""
    words = norm(value).split()
    hay = " ".join(hays)
    i = pos = 0
    while i < len(words):
        best = None
        j = min(len(words), i + min_run)
        at = _find(hay, " ".join(words[i:j]), pos, markers)
        if at < 0:
            return False
        best = (j, at)
        while j < len(words) and (k := _find(hay, " ".join(words[i:j + 1]), pos, markers)) >= 0:
            j += 1
            best = (j, k)
        i, pos = best[0], best[1] + len(" ".join(words[i:best[0]]))
    return True


def main(run, out, report_dir=None, *, stdout=False):
    run, out = Path(run), Path(out)
    report_dir = Path(report_dir) if report_dir else ROOT / "qa"   # one report per bundle; qa/ holds the main run's
    dic = dictionary()
    recs = list(map(json.loads, open(run / "blocks.jsonl", encoding="utf-8")))
    multi = any("doc" in b for b in recs)   # a bundle: block ids repeat across documents, so a block is (document, id)
    blocks, docs_of = {}, {}
    for b in recs:
        d = b.get("doc") if multi else None
        blocks[(d, b["id"])] = b["text"]
        docs_of.setdefault(b["id"], set()).add(d)
    progs = {p["title"]: p for p in map(json.loads, open(run / "programs.jsonl", encoding="utf-8"))}
    tables, heads = {}, {}
    for t, f in TABLES.items():
        rd = csv.DictReader(open(out / f, encoding="utf-8-sig", newline=""))
        tables[t], heads[t] = list(rd), rd.fieldnames or []
    ev, row_docs = {}, {}   # (table, row key, column) -> (document, block) cited in evidence.csv; (table, row key) -> documents
    for e in csv.DictReader(open(out / "evidence.csv", encoding="utf-8-sig", newline="")):
        if e.get("selected", "1") == "0":
            continue   # other occurrences (alias codes, other documents) are recorded, not the selected value's source
        d = e["source_document_id"] if multi else None
        ev.setdefault((e["table"], e["row_key"], e["column"]), set()).add((d, e["source_block_id"]))
        row_docs.setdefault((e["table"], e["row_key"]), set()).add(d)
    rkey = {"01": "school_year_id", "02": "degree_year_id", "03": "course_year_id", "04": "requirement_group_year_id"}
    lines, issues, cov = ["# QA report", "", f"Deterministic run `{run.name}`, tables in `{out}`. Generated by qa/qa_report.py.", ""], Counter(), []
    # 1. columns
    for t, f in TABLES.items():
        head = next(csv.reader(open(ROOT / "data/raw" / f, encoding="utf-8-sig")))
        got = heads[t]   # a header-only table (Harvard 02 and 04 by design) still has its columns
        ok = got == head
        lines.append(f"- {t} columns equal the template header: {'yes' if ok else 'NO'}")
        issues["columns"] += not ok
    # 2. formats
    issues["format"] = 0
    lines += ["", "## Formats (dictionary types)", "", "| table | column | type | bad rows | example |", "|---|---|---|---|---|"]
    for t, rows in tables.items():
        for col, (status, typ, tier) in dic.get(t, {}).items():
            bad = [(i, r[col], why) for i, r in enumerate(rows) if col in r and (why := check(r[col], typ))]
            if bad:
                issues["format"] += len(bad)
                lines.append(f"| {t} | {col} | {typ[:40]} | {len(bad)} | {bad[0][1][:50]!r}: {bad[0][2][:60]} |")
    if not issues["format"]:
        lines.append("| all | all | | 0 | |")
    # 3. keys and joins
    k01 = Counter(r["school_year_id"] for r in tables["01"])
    dup01 = sum(v > 1 for v in k01.values())
    fk01 = sum(r["school_year_id"] not in k01 for t in ("02", "03", "04") for r in tables[t])
    k02 = Counter(r["degree_year_id"] for r in tables["02"])
    k03 = Counter(r["course_year_id"] for r in tables["03"])
    dup02, dup03 = sum(v > 1 for v in k02.values()), sum(v > 1 for v in k03.values())
    j02 = sum(r["degree_year_id"] not in k02 for r in tables["04"])
    j03 = sum(bool(r["course_year_id"]) and r["course_year_id"] not in k03 for r in tables["04"])
    lrt = sum((r["link_row_type"] == "course_membership") != bool(r["course_year_id"]) for r in tables["04"])
    k04 = Counter((r["degree_year_id"], r["requirement_group_id"], r["requirement_item_id"], r["course_year_id"], r["link_row_type"]) for r in tables["04"])
    dup04 = sum(v - 1 for v in k04.values() if v > 1)
    for name, n in (("duplicate 01 keys", dup01), ("02-04 rows not joining 01", fk01), ("duplicate 02 keys", dup02), ("duplicate 03 keys", dup03), ("04 rows not joining 02", j02),
                    ("04 rows not joining 03", j03), ("04 link_row_type disagreeing with course ids", lrt),
                    ("duplicate 04 full keys (dictionary grain)", dup04)):
        issues["joins"] += n
    lines += ["", "## Keys and joins", "", f"- duplicate 01 keys {dup01}; 02-04 rows not joining 01: {fk01}; duplicate 02 keys {dup02}; duplicate 03 keys {dup03}; 04 rows not joining 02: {j02}; not joining 03: {j03}; "
              f"link_row_type disagreeing with course ids: {lrt}; duplicate 04 full keys (dictionary grain): {dup04}"]
    # 4-5. provenance and verbatim
    lines += ["", "## Provenance and verbatim", "", "'markers only': differs from the cited text only by footnote reference digits printed against a word, which L3 records as footnote references ('Microeconomics5' -> 'Microeconomics'). 'lines composed': each line of the value is printed whole in the cited blocks, in order (a value built from several printed lines, such as the terms of several sections). 'cells joined': every word is in the cited blocks but not in reading order (table cells L3 joined across columns). 'not found' is the rest.", "",
              "| table | column | values | without a cited block | not found | markers only | lines composed | cells joined | example not found |", "|---|---|---|---|---|---|---|---|---|"]
    for t, rows in tables.items():
        vcols = [c for c, (s, typ, tier) in dic.get(t, {}).items() if typ.lower().startswith(("verbatim", "text (verbatim"))]
        for col in vcols:
            n = noprov = miss = marked = composed = joined = 0
            ex = ""
            for r in rows:
                v = r.get(col, "")
                if not v:
                    continue
                n += 1
                own = [c for c in ROW_SOURCES.get(t, ()) if c in r] + ([col[:-4] + "_source"] if col.endswith("_raw") and col[:-4] + "_source" in r else [])
                key = (t, r.get(rkey.get(t, ""), ""))
                cited = {(d, b) for b in BLOCK.findall(" ".join(r[c] for c in own))   # row columns cite ids only: in a bundle,
                         for d in (docs_of.get(b, set()) & row_docs.get(key, set()) if multi else {None})} | ev.get(key + (col,), set())   # the row's own documents
                if not cited:
                    noprov += 1
                    continue
                hays = [norm(blocks.get(b, "")) for b in sorted(cited, key=lambda x: (str(x[0]), x[1]))]
                if not covered(v, hays):
                    if covered(v, hays, markers=True):
                        marked += 1
                        continue
                    if lines_composed(v, hays):
                        composed += 1
                        continue
                    if reordered(v, hays):
                        joined += 1
                        continue
                    miss += 1
                    ex = ex or v[:60]
            if n:
                issues["provenance"] += noprov
                issues["verbatim"] += miss
                issues["verbatim markers only"] += marked
                issues["verbatim lines composed"] += composed
                issues["verbatim cells joined"] += joined
                lines.append(f"| {t} | {col} | {n} | {noprov} | {miss} | {marked} | {composed} | {joined} | {ex!r} |")
    # 6. coverage
    for t, rows in tables.items():
        for col, (status, typ, tier) in dic.get(t, {}).items():
            filled = sum(1 for r in rows if r.get(col, "") not in ("", "[]"))
            cov.append((t, col, status, tier, filled, len(rows) - filled, len(rows)))
    lines += ["", "## Summary", "", *(f"- {k}: {v}" for k, v in issues.items())]
    if stdout:
        print("\n".join(lines))
        return
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    fc = ["# Field coverage", "", f"From `{out}` (qa/qa_report.py). Status and tier from docs/DATA_DICTIONARY.md. 'filled' = rows with a value.",
          "Blank reasons (absent, not extracted, failed, unresolved, conflicting; D13) are not derived by this script.", "",
          "| table | column | status | tier | filled | blank | rows |", "|---|---|---|---|---|---|---|"]
    fc += [f"| {t} | {c} | {s} | {tier} | {f} | {b} | {n} |" for t, c, s, tier, f, b, n in cov]
    (report_dir / "FIELD_COVERAGE.md").write_text("\n".join(fc) + "\n", encoding="utf-8")
    print("\n".join(lines[-len(issues) - 1:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("out")
    parser.add_argument("report_dir", nargs="?")
    parser.add_argument("--stdout", action="store_true", help="print the QA report without writing files")
    args = parser.parse_args()
    main(args.run, args.out, args.report_dir, stdout=args.stdout)
