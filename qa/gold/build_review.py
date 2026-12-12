"""Owner review sheet from the Codex gold pre-extraction (PLAN Phase 2 step 2).
Usage: python qa/gold/build_review.py  -> qa/gold/REVIEW.md
Each row has an id; the owner fills only the Verdict column: `ok`, `fix: <correct value as printed>`, or `blank` (the PDF does
not state it). Fields Codex left blank are listed per unit; the owner adds a row only if the PDF states one.
qa/gold/apply_review.py turns the edited sheet into qa/gold/gold.json."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "qa/gold"


def cell(v):
    v = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return v.replace("|", "\\|").replace("\n", " ⏎ ") or "(blank)"


def main():
    sheet = GOLD / "REVIEW.md"
    if sheet.exists():   # never overwrite the owner's annotations
        filled = [l for l in sheet.read_text(encoding="utf-8").splitlines()
                  if l.startswith("| ") and not l.startswith("| id ") and not l.rstrip().endswith("|  |") and not l.startswith("|---")]
        if filled:
            raise SystemExit(f"qa/gold/REVIEW.md already has {len(filled)} filled rows: not overwriting (move it aside first)")
    sample = json.load(open(GOLD / "sample.json"))
    replaced = {r["old"] for r in sample.get("replacements", [])}
    split = {x["code"]: k for k in ("dev", "held_out") for x in sample["courses"][k]}
    psplit = {x["title"]: k for k in ("dev", "held_out") for x in sample["programs"][k]}
    courses, programs, uni = [], [], {}
    for f in sorted(GOLD.glob("codex_*.json")):
        d = json.load(open(f))
        courses += d.get("courses", [])
        programs += [p for p in d.get("programs", []) if p["title"] not in replaced]
        uni.update((d.get("university_01") or {}).get("fields", {}))
    L = ["# Gold review sheet (owner)", "",
         "How to annotate: open the PDF at the page shown. For each row fill the last column only: `ok`, `fix: <value exactly as printed>`, "
         "or `blank` (not stated). Under 'Codex left blank', add a row `| new | <field> | | | fix: <value> |` only if the PDF states it. "
         "Field boundaries follow docs/DATA_DICTIONARY.md: a description excludes the metadata sentences that have their own fields (prerequisites, repeatability, credit relationships, frequency); Codex sometimes included them (SOCY 6970, GLOB 0900, RSOC 4960, FOUN 7900): mark `fix:` when so. Dev units come first; held-out units are scored once at the end, so annotate them with the same care. Line breaks are shown as ⏎.",
         "", f"Units: {len(courses)} courses, {len(programs)} programs, {len(uni)} university fields. Source: Codex pre-extraction (qa/gold/codex_*.json), independent of the pipeline.", ""]
    order = sorted(courses, key=lambda c: (split.get(c["code"], "z") != "dev", c["code"]))
    for c in order:
        L += [f"## Course {c['code']} ({split.get(c['code'], '?')}; PDF p.{', '.join(map(str, c.get('pdf_pages', [])))})", "",
              f"Entry as printed: {cell(c.get('course_entry_raw', ''))}", "", "| id | Field | Codex value | Pages | Verdict |", "|---|---|---|---|---|"]
        blanks = []
        for k, v in c.get("fields", {}).items():
            val = v.get("value", "") if isinstance(v, dict) else v
            if val in ("", None, []):
                blanks.append(k)
                continue
            note = f" (note: {v.get('note')})" if isinstance(v, dict) and v.get("note") else ""
            L.append(f"| c:{c['code']}:{k} | `{k}` | {cell(val)}{cell(note) if note else ''} | {', '.join(map(str, v.get('pages', []))) if isinstance(v, dict) else ''} |  |")
        L += ["", f"Codex left blank: {', '.join(f'`{b}`' for b in blanks) or 'none'}", ""]
    for p in sorted(programs, key=lambda p: (psplit.get(p["title"], "z") != "dev", p["title"])):
        L += [f"## Program {p['title']} ({psplit.get(p['title'], '?')}; PDF p.{', '.join(map(str, p.get('pdf_pages', [])))})", "",
              "| id | Field | Codex value | Pages | Verdict |", "|---|---|---|---|---|"]
        blanks = []
        for k, v in p.get("fields", {}).items():
            val = v.get("value", "") if isinstance(v, dict) else v
            if val in ("", None, []):
                blanks.append(k)
                continue
            L.append(f"| p:{p['title']}:{k} | `{k}` | {cell(val)} | {', '.join(map(str, v.get('pages', []))) if isinstance(v, dict) else ''} |  |")
        L += ["", f"Codex left blank: {', '.join(f'`{b}`' for b in blanks) or 'none'}", "", "Requirement groups and items:", "",
              "| id | Group / item | Codex value | Pages | Verdict |", "|---|---|---|---|---|"]
        for gi, g in enumerate(p.get("requirement_groups", []), 1):
            meta = {k: g.get(k) for k in ("operator", "credits_min", "credits_max", "course_count_min", "course_count_max") if g.get(k) not in ("", None)}
            L.append(f"| g:{p['title']}:{gi} | **group** {cell(g.get('name_raw', ''))} | path {cell(g.get('path_raw', []))}; {cell(meta)}; rule {cell(g.get('rule_raw', ''))} | "
                     f"{', '.join(map(str, g.get('pages', [])))} |  |")
            for it in g.get("items", []):
                det = {k: it.get(k) for k in ("course_codes", "hours", "recommended_year", "recommended_term", "footnote_markers") if it.get(k) not in ("", None, [], False)}
                L.append(f"| i:{p['title']}:{gi}:{it.get('order', '')} | item {it.get('order', '')}: {cell(it.get('item_raw', ''))} | {cell(det)} | "
                         f"{', '.join(map(str, it.get('pages', [])))} |  |")
        L.append("")
    L += ["## University (01)", "", "| id | Field | Split | Codex value | Pages | Verdict |", "|---|---|---|---|---|---|"]
    usplit = {f: k for k in ("dev", "held_out") for f in sample["university_01_fields"][k]}
    for k, v in sorted(uni.items(), key=lambda kv: (usplit.get(kv[0], "z") != "dev", kv[0])):
        val = v.get("value", "") if isinstance(v, dict) else v
        L.append(f"| u:{k} | `{k}` | {usplit.get(k, '?')} | {cell(val)[:1500]} | {', '.join(map(str, v.get('pages', []))) if isinstance(v, dict) else ''} |  |")
    (GOLD / "REVIEW.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"{len(L)} lines; rows to judge: {sum(1 for l in L if l.startswith('| ') and l.rstrip().endswith('|  |'))}")


if __name__ == "__main__":
    main()
