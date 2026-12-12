"""Re-verify every RECON fact (F1-F16) from the files. Writes qa/recon_check.md.

Usage: python qa/recon_check.py
Each row has a kind: assert (exact claim tested), estimate (approximate figure, tested at its stated rounding),
observe (reported, not asserted: INFO) or manual (not checkable by this script: MANUAL, with who checked it and how).
Nothing is asserted from memory.
"""
import collections
import csv
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data/raw/Auburn Catalog 2022-2023.pdf"
EXT = ROOT / "data/external"
OUT = ROOT / "qa/recon_check.md"
REF = ROOT / "data/derived/auburn_2022-2023_reference.txt"
# Course entry head in Courses of Instruction: CODE NUMBER TITLE (credits)
# Number: a digit then 3 digits or letters (alphanumeric placeholders like 4AA0, 8XX0), optional 2-char suffix (V1 G1-10)
CODE = r"([A-Z]{2,5}) (\d[0-9A-Z]{3}[A-Z0-9]{0,2})"
COURSE_HEAD = re.compile(rf"^{CODE}\s+(.+?)\s*\(([^)]*)\)", re.S)
# Second, independent detector over the pypdf reference text: line start, all-caps title (may wrap), then "(credits)"
COURSE_LINE = re.compile(rf"^\s*{CODE} +([A-Z0-9][^a-z()]*?)\(([^)]*)\)", re.M)

lines, results = [], collections.Counter()


def check(fid, claim, measured, ok, kind="assert"):
    status = {"observe": "INFO", "manual": "MANUAL"}.get(kind) or ("PASS" if ok else "DIFF")
    results[status] += 1
    lines.append(f"| {fid} | {kind} | {claim} | {measured} | {status} |")


def near(measured, claim, places):  # estimate check: equal at the claim's stated rounding (places given explicitly)
    return round(measured, places) == round(claim, places)


def table(name):
    with open(ROOT / f"data/raw/{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def tokens(text):
    return len(text) / 4 / 1e6  # chars/4 estimate, in millions


def main():
    doc = pymupdf.open(PDF)
    text = [p.get_text() for p in doc]
    m = doc.metadata

    # F1 identity
    check("F1", "Title 'Auburn University', creator CourseLeaf", f"title={m['title']!r}, creator={m['creator']!r}, author={m['author']!r}",
          m["title"] == "Auburn University" and m["creator"] == "CourseLeaf")
    check("F1", "Created 2022-06-06", m["creationDate"], m["creationDate"].startswith("D:20220606"))
    check("F1", "2,165 pages, letter size", f"{doc.page_count} pages, {doc[0].rect.width:.0f}x{doc[0].rect.height:.0f} pt",
          doc.page_count == 2165 and round(doc[0].rect.width) == 612 and round(doc[0].rect.height) == 792)
    empty = [i + 1 for i, t in enumerate(text) if not t.strip()]
    check("F1", "Text layer on every page (0 pages without text)", f"{len(empty)} pages without text: {empty[:10]}", not empty)
    check("F1", "p.104 contains 'Auburn University, AL 36849'", "found" if "Auburn University, AL 36849" in text[103] else "not found",
          "Auburn University, AL 36849" in text[103])
    t01 = table("01_university_year")[0]
    check("F1", "Template institution_location_pdf_pages = [104]", t01["institution_location_pdf_pages"], t01["institution_location_pdf_pages"] == "[104]")
    aum_hits = [i + 1 for i, t in enumerate(text) if "Montgomery" in t]
    check("F2", "PDF mentions AUM/Montgomery in places", f"{len(aum_hits)} pages mention 'Montgomery', e.g. {aum_hits[:8]}", len(aum_hits) > 0)

    # F2 README page examples do not match this PDF
    toc = doc.get_toc()
    minors = next(p for lvl, t, p in toc if lvl == 1 and t == "Undergraduate Minors")
    after = min(p for lvl, t, p in toc if lvl == 1 and p > minors)
    check("F2", "p.45 is in the Undergraduate Minors list (pp.40-45), a bulleted list, not a catalog-rights page (corrected 11-29: was 'majors list')",
          f"Undergraduate Minors pp.{minors}-{after - 1}; p.45 bullets: {text[44].count('•')}", minors <= 45 < after and text[44].count("•") > 5)
    probes = {49: ("Board of Trustees", "Board of Trustees"),
              72: ("enrollment statistics", "Enrollment Statistics"), 157: ("grade-change policy", "grade change")}
    for p, (what, needle) in probes.items():
        hit = needle.lower() in text[p - 1].lower()
        check("F2", f"p.{p} is the {what}", f"'{needle}' {'found' if hit else 'not found'}", hit)

    # F3 structure
    levels = collections.Counter(lvl for lvl, _, _ in toc)
    check("F3", "1,013 outline entries across 5 levels", f"{len(toc)} entries, levels {dict(sorted(levels.items()))}", len(toc) == 1013 and len(levels) == 5)
    same = sum(doc[i].get_label() == str(i + 1) for i in range(doc.page_count))
    check("F3", "Printed page labels equal PDF page numbers", f"{same}/{doc.page_count} equal", same == doc.page_count)
    top = {t: p for lvl, t, p in toc if lvl == 1}
    expect = {"Catalog Home": 28, "Undergraduate": 170, "Graduate School": 1387, "Alabama Agricultural Experiment Station": 1689,
              "Courses of Instruction": 1743, "Index": 2141}
    got = {k: top.get(k) for k in expect}
    check("F3", "Section starts 28 / 170 / 1387 / 1689 / 1743 / 2141", str(got), got == expect)
    last_ci = max(p for lvl, t, p in toc if lvl == 1 and p < 2141 and t != "Courses of Instruction" and p > 1743)
    check("F3", "Courses of Instruction ends at 2139", f"next top-level entry at p.{last_ci}", last_ci == 2140)

    # F4 course entry grammar, F5 double appearance
    blocks1751 = doc[1750].get_text("blocks")
    aero = [b for b in blocks1751 if b[4].startswith("AERO 4140")]
    check("F4/F8", "AERO 4140 is p1751:b012", f"block_no={aero[0][5] if aero else None}", bool(aero) and aero[0][5] == 12)
    aero2200 = next((b[4] for p in range(1743, 2140) for b in doc[p - 1].get_text("blocks") if b[4].startswith("AERO 2200")), "")
    check("F4", "Entry form 'AERO 2200 AEROSPACE FUNDAMENTALS (2) LEC. 1. LAB. 3. Pr. ...'", aero2200[:80].replace("\n", " "),
          aero2200.replace("\n", " ").startswith("AERO 2200 AEROSPACE FUNDAMENTALS (2) LEC. 1. LAB. 3. Pr."))
    phys = [b[4] for b in blocks1751 if "PHYS 16000" in b[4]]
    snip = phys[0][phys[0].index("PHYS 16000") - 20:][:50] if phys else "not found"
    check("F4", "p.1751 shows the 'PHYS 16000' glue artifact", repr(snip), bool(phys))
    dept_aero = [p for p in range(592, 597) if re.search(r"^AERO \d{4}", text[p - 1], re.M)]
    check("F5", "AERO course entries also in the department section, pp.593-596", f"pages with AERO entries: {dept_aero}", dept_aero == [593, 594, 595, 596])

    # F6 plan-of-study grid pp.596-597
    grid = text[595] + text[596]
    for needle in ["Freshman", "Fall", "Spring", "Total Hours: 125", "AERO 4AA0", "UNIV 4AA0"]:
        check("F6", f"pp.596-597 contain '{needle}'", "found" if needle in grid else "not found", needle in grid)
    sup = [(s["size"], s["flags"]) for p in (595, 596) for b in doc[p].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]
           if s["text"].strip().isdigit() and s["flags"] & 1]  # PyMuPDF span flag bit 0 = superscript
    sizes = sorted({round(x[0], 1) for x in sup})
    check("F6", "Footnote superscripts detectable by font: 7.2 pt with the superscript flag", f"{len(sup)} superscript digit spans on pp.596-597, sizes {sizes}", len(sup) > 0 and sizes == [7.2])

    # F7 size
    secs = {"total": (1, doc.page_count, "2.0"), "front matter pp.28-169": (28, 169, "0.11"),
            "Undergraduate pp.170-1386": (170, 1386, "1.10"), "Courses of Instruction pp.1743-2139": (1743, 2139, "0.43")}
    for k, (a, b, claim) in secs.items():  # V1 G1-13: each figure tested; front matter corrected from 0.15M
        v = tokens("".join(text[a - 1:b]))
        check("F7", f"{k} ~{claim}M tokens (chars/4)", f"{v:.4f}M", near(v, float(claim), len(claim.partition(".")[2])), "estimate")

    # F8-F12 templates
    t02, t03, t04 = table("02_program_year"), table("03_course_year"), table("04_program_course_requirement_year")
    em = collections.Counter(r["extraction_method"] for r in t03)
    blank_em = {r["course_code_raw"] for r in t03 if not r["extraction_method"]}
    ref_only = {r["course_code_raw"] for r in t03 if r["source_block_status"] == "reference_only"}
    check("F8", "extraction_method = native_pymupdf_blocks on 3,250 rows; blank only on the 37 reference_only rows", str(dict(em)),
          em == {"native_pymupdf_blocks": 3250, "": 37} and blank_em == ref_only)
    check("F8", "degree_review_status = automated", str(collections.Counter(r["degree_review_status"] for r in t02)), {r["degree_review_status"] for r in t02} == {"automated"})
    t_aero = next(r for r in t03 if r["course_code_raw"] == "AERO 4140")
    check("F8", "Template AERO 4140 block = p1751:b012", t_aero["course_source_block_ids"], t_aero["course_source_block_ids"] == '["p1751:b012"]')
    shape = {n: (len(t), len(t[0])) for n, t in [("01", [t01]), ("02", t02), ("03", t03), ("04", t04)]}
    check("F9", "Rows x cols 01 1x37, 02 395x85, 03 3287x91, 04 28299x79", str(shape),
          shape == {"01": (1, 37), "02": (395, 85), "03": (3287, 91), "04": (28299, 79)})
    with open(ROOT / "docs/COLUMN_PROFILE.csv", encoding="utf-8") as f:
        st = collections.Counter(r["status"] for r in csv.DictReader(f))
    check("F9", "292 = 144 populated + 48 new + 100 placeholders", str(dict(st)), st == {"populated": 144, "new_final_revision": 48, "retained_placeholder": 100})
    with open(ROOT / "data/raw/01_university_year.csv", "rb") as f:
        bom = f.read(3) == b"\xef\xbb\xbf"
    check("F9", "Templates are UTF-8 with BOM", f"01 BOM={bom}", bom)

    # F10 census: course entry heads in Courses of Instruction
    census = {}
    for p in range(1743, 2140):
        for b in doc[p - 1].get_text("blocks"):
            mm = COURSE_HEAD.match(b[4])
            if mm:
                census.setdefault(f"{mm[1]} {mm[2]}", f"p{p:04d}:b{b[5]:03d}")
    alnum = sorted(c for c in census if not re.fullmatch(r"[A-Z]+ \d{4}[A-Z0-9]{0,2}", c))
    tcodes = {r["course_code_raw"] for r in t03}
    check("F10", "6,520 distinct codes in Courses of Instruction (PyMuPDF block heads): 6,502 numeric + 18 alphanumeric",
          f"{len(census)} codes, {len(census) - len(alnum)} numeric, {len(alnum)} alphanumeric: {alnum}",
          (len(census), len(alnum)) == (6520, 18))
    ref = re.split(r"=== PDF PAGE (\d+) \(label [^)]*\) ===\n", REF.read_text(encoding="utf-8"))
    census_b = {f"{mm[1]} {mm[2]}" for i in range(1, len(ref), 2) if 1743 <= int(ref[i]) <= 2139 for mm in COURSE_LINE.finditer(ref[i + 1])}
    check("F10", "Independent detector (line regex over pypdf reference text) finds the same 6,520 codes",
          f"{len(census_b)} codes; only PyMuPDF {len(census.keys() - census_b)}, only pypdf {len(census_b - census.keys())}",
          census_b == census.keys())
    hit = tcodes & census.keys()
    check("F10", "Template 3,287 courses; 3,250 match the census (3,242 numeric + 8 alphanumeric); the 37 that do not are exactly the reference_only rows",
          f"{len(t03)} template, {len(hit)} match, unmatched == reference_only: {tcodes - census.keys() == ref_only}",
          (len(t03), len(hit)) == (3287, 3250) and tcodes - census.keys() == ref_only)
    lvl = collections.Counter(r["degree_level_detail"] for r in t02)
    check("F10", "395 programs: 192 BA/BS, 102 MS, 67 PhD, 26 combined, 6 EdS, 2 professional doctorate", str(dict(lvl)),
          lvl == {"bachelors": 192, "masters": 102, "doctorate": 67, "bachelors_masters_pathway": 26, "education_specialist": 6, "professional_doctorate": 2})
    minors = sum("minor" in t.lower() for _, t, _ in toc)
    certs = sum("certificate" in t.lower() for _, t, _ in toc)
    check("F10", "Outline has 121 minor and 94 certificate entries", f"{minors} minor, {certs} certificate (title contains word)", (minors, certs) == (121, 94))
    bullets = sum(t.count("•") for t in text[28:39])
    linked = sum(t.count("(p. ") for t in text[28:39])
    check("F10", "Majors list pp.29-39 has 435 bullets (corrected from 412)", f"{bullets} bullets", bullets == 435)
    check("F10", "421 of them carry a '(p. N)' page link", f"{linked} '(p. N)' links", linked == 421)

    core = sum(json.loads(r["link_basis"]) == ["rule_derived_core_menu"] for r in t04)
    core_any = sum("rule_derived_core_menu" in json.loads(r["link_basis"]) for r in t04)
    multi = sum(r["group_membership_scope_status"] == "multi_group_pair_unallocated" for r in t04)
    check("F11", "16,771 rows have link_basis only rule_derived_core_menu; 17,148 contain it", f"{core} only, {core_any} contain", (core, core_any) == (16771, 17148))
    check("F11", "12,183 rows multi_group_pair_unallocated", f"{multi}", multi == 12183)
    group_cols = ["requirement_group_name", "requirement_operator", "parent_requirement_group_id", "requirement_group_credits_min",
                  "requirement_group_credits_max", "requirement_group_course_count_min", "requirement_group_course_count_max",
                  "requirement_rule_raw", "requirement_footnote_raw", "recommended_academic_year", "recommended_term_number",
                  "recommended_term_label", "sequence_mandatory_flag", "recommended_term_credits"]
    nonblank = {c: sum(bool(r[c]) for r in t04) for c in group_cols}
    check("F11", "Group-level fields all blank", str(nonblank), not any(nonblank.values()))

    alloc = sum(1 for r in t04 if r["group_membership_scope_status"] == "multi_group_pair_unallocated" and r["group_course_credits_counted"])
    check("F11", "1,398 multi_group_pair_unallocated rows still carry group_course_credits_counted (kept, not blanked: G1R2-01)", f"{alloc}", alloc == 1398)
    ag = sorted((r["requirement_group_id"][-16:], r["group_course_credits_counted"], r["requirement_source_block_ids"]) for r in t04
                if r["course_id"] == "auburn-university:AGEC5010" and ":combined:agricultural-economics-and-rural-sociology:" in r["degree_id"])
    check("F11", "AGEC 5010 in the combined Agricultural Economics program: two group hashes, same blocks p1356:b004/b016, one 3.0 and one blank (old-to-new mapping is ambiguous: G1R2-04)",
          str(ag), len(ag) == 2 and ag[0][2] == ag[1][2] == '["p1356:b004","p1356:b016"]' and {x[1] for x in ag} == {"", "3.0"})
    fmt = {r["course_code_raw"]: r["course_format_raw"] for r in t03}
    want = {"RDEV 7120": "LEC. 1-3.", "NURS 3840": "DSL/LEC. 5.", "SLHS 8920": "INT."}
    check("F4", "Contact-hour edge cases (G1R2-08): RDEV 7120 'LEC. 1-3.', NURS 3840 'DSL/LEC. 5.', SLHS 8920 'INT.' with 'up to 20 hours per week' p.2089",
          str({k: fmt.get(k) for k in want}), all(fmt.get(k) == v for k, v in want.items()) and "up to 20 hours per week" in " ".join(text[2088].split()))
    odd = sum(1 for r in t03 if re.search(r"\d-\d|/", r["course_format_raw"]))
    check("F4", "Template course_format_raw with a range or a slash: 164 rows", f"{odd}", odd == 164)
    ref = sum(r["source_block_status"] == "reference_only" for r in t03)
    check("F12", "37 courses reference_only", f"{ref}", ref == 37)
    wild = sorted(c for c in tcodes if re.search(r"\d[A-Z]{2}\d", c))
    check("F12", "Wildcard codes exist (AERO 4AA0)", f"{len(wild)} e.g. {wild[:5]}", "AERO 4AA0" in tcodes)
    spans = collections.Counter("blank" if not r["course_description_spans"] else "[]" if r["course_description_spans"] == "[]" else "objects" for r in t03)
    empty_ok = all(not r["course_description_raw"] and r["course_source_block_ids"] not in ("", "[]") for r in t03 if r["course_description_spans"] == "[]")
    blank_ok = {r["course_code_raw"] for r in t03 if not r["course_description_spans"]} == ref_only
    check("F12", "course_description_spans: 3,160 span objects; 90 `[]` (block-backed, no description); 37 blank (exactly the reference_only rows)",
          f"{dict(spans)}; [] rows all block-backed without description: {empty_ok}; blank == reference_only: {blank_ok}",
          spans == {"objects": 3160, "[]": 90, "blank": 37} and empty_ok and blank_ok)
    nso = sum(r["degree_missing_reason"] == "no_separate_overview_recovered" for r in t02)
    check("F12", "57 programs no_separate_overview_recovered", f"{nso}", nso == 57)
    cs = next(r for r in t02 if r["degree_id"] == "auburn-university:undergraduate:computer-science:bs")
    check("F12", "Computer Science (BS) description discusses Software Engineering", repr(cs["degree_description_raw"][:90]),
          "software engineering" in cs["degree_description_raw"].lower())

    # F13 is a web page, not a file
    check("F13", "Harvard archive: one Course Offerings document per year 2019-20 to 2025-26, Bracketed 2019-20 to 2023-24, 12 of 36 entries on page 1",
          "not checked by this script; checked by hand 2026-11-26 and by Codex at G1 (web)", None, "manual")

    # F14-F16 versatility documents
    for fid, name, pages, producer, creator, empty, tok, extra in [
            ("F14", "harvard_fas_courses_of_instruction_2022-2023.pdf", 4103, "Oracle BI Publisher 12.2.1.4.0", "", 0, "2.06", "terms"),
            ("F15", "harvard_fas_bracketed_courses_2022-2023.pdf", 413, "Oracle BI Publisher 12.2.1.4.0", "", 0, "0.22", "courseid"),
            ("F16", "aum_undergraduate_catalog_2022-2023.pdf", 300, "Adobe PDF Library 22.1.201", "Acrobat PDFMaker 22 for Word", 3, "0.3", None)]:
        d = pymupdf.open(EXT / name)
        t = [p.get_text() for p in d]
        allt = "\n".join(t)
        n_empty = sum(1 for x in t if not x.strip())
        got = (d.page_count, d.metadata.get("producer"), d.metadata.get("creator"), n_empty)
        check(fid, f"{name}: {pages} pages, producer {producer!r}, creator {creator!r}, {empty} empty pages (text layer)", str(got),
              got == (pages, producer, creator, empty))
        check(fid, f"{name}: ~{tok}M tokens (chars/4)", f"{tokens(allt):.4f}M", near(tokens(allt), float(tok), len(tok.partition(".")[2])), "estimate")
        if extra == "terms":
            terms = len(re.findall(r"\d{4} (?:Fall|Spring|Summer|Winter|January)\s*\(\d+(?:\.\d+)? Credits?\)", allt))
            ids = len(set(re.findall(r"\b\d{6}\b", allt)))
            check(fid, "8,955 term lines, 4,224 distinct 6-digit numbers (rough grep, not an entity census)", f"{terms} term lines, {ids} distinct 6-digit numbers",
                  (terms, ids) == (8955, 4224))
            check(fid, "Title page 'Faculty of Arts and Sciences', 'Course Catalog Preview'", repr(t[0][:120]),
                  "Course Catalog Preview" in t[0] and "Faculty of Arts and Sciences" in t[0])
            check(fid, "Organized by department and subject; per-course fields (instructor, schedule, permissions, cap, notes, attribute table); no programs",
                  "not asserted by this script; read by hand in Phase 0 recon (RECON F14) and checked by Codex at G1", None, "manual")
        if extra == "courseid":
            n = allt.count("CourseID:")
            check(fid, "1,220 'CourseID:' entries", f"{n} entries", n == 1220)
            stmt = "not offered during the 2022-2023 academic year"
            check(fid, f"p.1 states the courses were '{stmt}'", repr(t[0][:160]), stmt in " ".join(t[0].split()))
        if fid == "F16":
            def printed_page(x):  # running header holds the printed number in its first 3 lines
                return next((int(v.strip()) for v in x.split("\n")[:3] if v.strip().isdigit()), None)
            pmap = {printed_page(x): i + 1 for i, x in enumerate(t)}
            for printed, needle in [(45, "catalog"), (49, "literature"), (72, "core requirements"), (74, "specialization"), (157, "pr.")]:
                pdfp = pmap.get(printed)
                hit = pdfp is not None and needle in t[pdfp - 1].lower()
                check(fid, f"README AUM printed p.{printed} matches ('{needle}')", f"printed {printed} = PDF p.{pdfp}; '{needle}' {'found' if hit else 'not found'}", hit)
            new = [i + 1 for i, x in enumerate(t) if "UNDERGRAD CATALOG 2022" in x[:80]]
            old = [i + 1 for i, x in enumerate(t) if "UNDERGRAD CATALOG 2021" in x[:80]]
            check(fid, "Running header says 2022-2023 on exactly pp.3-97", f"{len(new)} pages, pp.{new[0]}-{new[-1]}", new == list(range(3, 98)))
            check(fid, "Running header says 2021-2022 on exactly pp.98-298 (header year is unreliable); pp.299-300 have no header",
                  f"{len(old)} pages, pp.{old[0]}-{old[-1]}", old == list(range(98, 299)))

    OUT.write_text("# RECON re-verification\n\nGenerated by `qa/recon_check.py` from the files (PyMuPDF "
                   f"{pymupdf.VersionBind}). Kinds: assert = exact claim tested; estimate = approximate figure tested at its stated rounding; "
                   "observe = reported, not asserted (INFO); manual = not checkable here (MANUAL). PASS = matches RECON; DIFF = differs.\n\n"
                   f"Result: {results['PASS']} PASS, {results['DIFF']} DIFF, {results['INFO']} INFO, {results['MANUAL']} MANUAL.\n\n"
                   "| Fact | Kind | RECON claim | Measured | Status |\n|---|---|---|---|---|\n" + "\n".join(lines) + "\n", encoding="utf-8")
    print(OUT.read_text())


if __name__ == "__main__":
    main()
