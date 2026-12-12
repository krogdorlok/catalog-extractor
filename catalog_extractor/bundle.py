"""L0 (D14): type each document of a school-year bundle, then run the matching path. A catalog goes through the
deterministic catalog pipeline; course offerings and supplementary lists of one school-year are parsed and merged into
one deterministic run whose 03 rows the assembler writes (02 and 04 empty by design). Typing reads structure signals
on sampled pages (entry heads per page, a not-offered statement); no LLM call."""
import json
import re
import time
from pathlib import Path

import pymupdf

from . import layout, pipeline
from .parsers import offerings

ROOT = Path(__file__).resolve().parents[1]


def classify(pdf, profile):
    """('offerings' | 'supplementary' | 'catalog', signals) from up to typing_sample_pages pages spread evenly."""
    cfg = profile["offerings"]
    doc = pymupdf.open(pdf)
    n = doc.page_count
    k = min(n, int(cfg.get("typing_sample_pages", 40)))
    idx = sorted({round(i * (n - 1) / max(k - 1, 1)) for i in range(k)})
    listed = re.compile(cfg["listed_title_id"], re.M)
    sup = re.compile(cfg["supplementary_id"], re.M)
    texts = [doc[i].get_text() for i in idx]
    per = lambda rx: sum(len(rx.findall(t)) for t in texts) / max(len(texts), 1)
    signals = {"pages": n, "sampled": len(texts), "listed_heads_per_page": round(per(listed), 2),
               "supplementary_heads_per_page": round(per(sup), 2),
               "not_offered_statement": bool(re.search(cfg["supplementary_statement"], doc[0].get_text()))}
    floor = float(cfg.get("typing_min_per_page", 0.5))
    if signals["supplementary_heads_per_page"] >= floor and signals["not_offered_statement"]:
        kind = "supplementary"
    elif signals["listed_heads_per_page"] >= floor:
        kind = "offerings"
    else:
        kind = "catalog"
    return kind, signals


def detect_school_year(pdfs, profile, school=None, year=None):
    """School from the first running-header line ('HARVARD UNIVERSITY' -> 'Harvard University'); year from a printed
    'YYYY-YYYY' or from the term lines' years ('2022 Fall' and '2023 Spring' -> 2022-2023). Overrides win."""
    cfg = profile["offerings"]
    term = re.compile(cfg["term_credits"], re.M)
    for pdf in pdfs:
        t = pymupdf.open(pdf)[0].get_text()
        if not school:
            m = re.search(r"^([A-Z][A-Z .&-]+ UNIVERSITY)$", t, re.M)
            school = m[1].title() if m else school
        if not year:
            m = re.search(r"\b(20\d\d)-(20\d\d)\b", t)
            year = f"{m[1]}-{m[2]}" if m else year
    if not year:
        doc = pymupdf.open(pdfs[0])
        yrs = sorted({int(m["term"][:4]) for i in range(min(doc.page_count, 60)) for m in term.finditer(doc[i].get_text())})
        year = f"{yrs[0]}-{yrs[0] + 1}" if yrs else None
    return school, year


def run_offerings(listed_pdfs, supplementary_pdfs, school=None, year=None, profile_name="default", out_root=ROOT / "runs"):
    """Parse and merge the offerings bundle; write a deterministic run dir the assembler reads."""
    t0 = time.time()
    profile = pipeline.load_profile(profile_name)
    cfg = profile["offerings"]
    school, year = detect_school_year(list(listed_pdfs) + list(supplementary_pdfs), profile, school, year)
    if not school or not year:
        raise SystemExit("school or year not detected: pass --school and --year")
    school_id = pipeline.slug(school)
    header = [re.compile(h) for h in cfg.get("page_header") or []]
    listed, supplementary, blocks, docs, depts = [], [], [], [], set()
    for kind, pdf in [("listed", p) for p in listed_pdfs] + [("supplementary", p) for p in supplementary_pdfs]:
        doc_id = pipeline.slug(Path(pdf).stem)
        pages = layout.load(pdf)
        lines = offerings.lines_of(pages, header)
        if kind == "listed":
            got = offerings.parse_listed(lines, cfg, doc_id)
            depts |= {e.department for e in got if e.department}
            listed += got
        else:
            supplementary += offerings.parse_supplementary(lines, cfg, doc_id, depts)
        docs.append({"document_id": doc_id, "pdf": str(pdf), "type": "offerings" if kind == "listed" else "supplementary", "pages": len(pages)})
        blocks += [{"id": b.id, "doc": doc_id, "page": b.page, "kind": b.kind, "text": b.text} for p in pages for b in p.blocks if b.kind != "image"]
    courses, report, alias = offerings.merge(listed, supplementary, cfg, school_id, year)
    out = out_root / f"{time.strftime('%Y%m%dT%H%M%S')}_{school_id}_offerings"
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("courses.jsonl", courses), ("programs.jsonl", []), ("req_items.jsonl", []), ("groups.jsonl", []), ("blocks.jsonl", blocks)):
        with open(out / name, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"school": school, "year": year, "profile": profile_name, "pdf": str(listed_pdfs[0] if listed_pdfs else supplementary_pdfs[0]),
            "document_id": docs[0]["document_id"], "documents": docs, "bundle": "offerings", "report": report,
            "subject_aliases": alias, "seconds": round(time.time() - t0, 1)}
    (out / "run.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return out, meta
