"""Structure report (PLAN Phase 1 step 1) from a run's outputs.
Usage: python qa/structure_report.py [runs/<run_id>]  -> qa/structure_report.md (counts only, every number read from the run files)."""
import collections
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(run=None):
    run = Path(run) if run else max((ROOT / "runs").glob("*_auburn-university"), key=lambda p: p.name)
    meta = json.load(open(run / "run.json"))
    secs = json.load(open(run / "sections.json"))
    diag = json.load(open(run / "page_diagnostics.json"))
    courses = [json.loads(l) for l in open(run / "courses.jsonl", encoding="utf-8")]
    progs = [json.loads(l) for l in open(run / "programs.jsonl", encoding="utf-8")]
    items = [json.loads(l) for l in open(run / "req_items.jsonl", encoding="utf-8")]
    lc = list(csv.DictReader(open(run / "ledger_courses.csv", encoding="utf-8")))
    lp = list(csv.DictReader(open(run / "ledger_programs.csv", encoding="utf-8")))
    c = collections.Counter
    grids = {(i["program"], i["table"]) for i in items if i["kind"] == "grid_item"}
    tables = {(i["program"], i["table"]) for i in items if i["kind"] in ("table_item", "rule", "alternative")}
    no_items = [p["title"] for p in progs if not any(i["program"] == p["title"] for i in items)]
    L = [f"# Structure report\n", f"Run `{meta['run_id']}` on `{Path(meta['pdf']).name}` ({meta['pages']} pages, {meta['seconds']} s, profile `{meta['profile']}`, no API calls).\n",
         "## Sections (outline)", "", f"{len(secs)} outline entries; by kind: {dict(c(s['kind'] or 'other' for s in secs))}. Entries pointing back to earlier pages are typed `link` (cross-references, not containing sections).", "",
         "## Course entries", "", f"- Course heads found: {meta['course_heads']} (heads bold in this document: {meta['heads_bold_required']}); merged courses: {meta['courses']}.",
         f"- Source status: {dict(c(x['fields']['source_block_status'] for x in courses))}.",
         f"- Flags (routed to review or L4): {dict(c(f for x in courses for f in x['flags']))}.",
         f"- Numbering policy learned from pages {meta['numbering_policy_pages']}.",
         f"- Course ledger dispositions: {dict(c(r['disposition'] for r in lc))}.", "",
         "## Program units", "", f"- Units: {len(progs)}; by record type: {dict(c(p['record_type'] for p in progs))}; by level: {dict(c(p['level'] or 'unstated' for p in progs))}.",
         f"- Program ledger (outline vs program lists): {dict(c((r['source'], r['disposition']) for r in lp))}.",
         f"- Units with no parsed requirement items: {len(no_items)} (first 10: {'; '.join(no_items[:10])}).", "",
         "## Requirement items", "", f"- Items: {len(items)}; by kind: {dict(c(i['kind'] for i in items))}.",
         f"- Plan-of-study grids: {len(grids)}; Code/Title/Hours tables: {len(tables)}; university core menus: {len({i['table'] for i in items if i['kind'].startswith('core_')})} tables.",
         f"- Items naming a course: {sum(1 for i in items if i['codes'])}; non-course items (e.g. 'Core History', electives): {sum(1 for i in items if i['kind'] in ('grid_item', 'table_item') and not i['codes'])}.", "",
         "## Page diagnostics (D1)", "", f"- Pages flagged for OCR: {sum(1 for d in diag.values() if d['needs_ocr'])} of {len(diag)} (scans are untested in the pilot: D23 R1).", ""]
    (ROOT / "qa/structure_report.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(*sys.argv[1:2])
