# RECON: verified facts about the pilot data (2026-11-26; re-verified 2026-11-28 and 2026-11-29, see qa/recon_check.md)

`qa/recon_check.md` labels each check: assert (exact), estimate (tested at its stated rounding), observe (not asserted) or manual (not checkable by the script; F13).

Every fact below was checked directly on the files. Phase 0 re-verifies them; Codex checks them at G1.

## The PDF
- **F1 Identity.** `Auburn Catalog 2022-2023.pdf` is the Auburn University main-campus 2022-2023 Bulletin.
  - Evidence: PDF metadata (Title "Auburn University", Creator CourseLeaf, created 2022-06-06, 2,165 pages, letter size, text layer present).
  - Evidence: page 104 contains "Auburn University, AL 36849", the page the template cites in `institution_location_pdf_pages`.
- **F2 README error.** The zip's README says the attached catalog is Auburn University at Montgomery (AUM). For this PDF that is wrong. The README's printed-page examples do not match this PDF:
  - p.45 is part of the Undergraduate Minors list, pp.40-45 (corrected 2026-11-29: was "the majors list"; the majors list is pp.29-39).
  - p.49 is the Board of Trustees.
  - p.72 is enrollment statistics.
  - p.157 is the grade-change policy.

  Confirmed 2026-11-28: the README's examples match the AUM 2022-23 Undergraduate Catalog (printed p.45 is the catalog in force at first registration; printed p.72 the BSBA minimum hours; see F16).

  The README was written against the AUM catalog. This PDF is the "correct main-campus catalog" the README asks for. The PDF does mention AUM in places (transfer and residency rules), so AUM text must never be attributed to Auburn.
- **F3 Structure.** The PDF has 1,013 outline bookmarks across 5 levels, and printed page labels equal PDF page numbers. Sections:

  | Section | Pages |
  |---|---|
  | Front matter and policies | 28-169 |
  | Undergraduate (colleges, departments, programs) | 170-1386 |
  | Graduate School | 1387-1688 |
  | Experiment Station, Extension, Emeriti | 1689-1742 |
  | Courses of Instruction | 1743-2139 |
  | Index | 2141 onward |
- **F4 Course entries.** One PyMuPDF block per course, in this order:
  - `CODE TITLE-IN-CAPS (credits) FORMAT.`, e.g. `LEC. 3. LAB. 3.`
  - Optional `Pr. ...`, `Coreq. ...`, `SU.`, `Departmental approval.`
  - Description.
  - Repeatability or credit-exclusion sentences.

  Example: `AERO 2200 AEROSPACE FUNDAMENTALS (2) LEC. 1. LAB. 3. Pr. ...`. To verify in Phase 1: the text layer of p.1751 reads "C or better in PHYS 16000 Introduction" (both PyMuPDF and the recon script see it). Whether this is a glued footnote, a merge glitch or the printed text is not yet verified against the rendered page. It becomes a test case either way.
- **F5 Courses appear twice.** Once in department sections (e.g. the AERO list on pp.592-596) and again in Courses of Instruction (e.g. p.1751). The template takes descriptions from Courses of Instruction (`course_pdf_pages`) and the college/department from the department section (`course_offering_unit_pdf_pages`).
- **F6 Plan-of-study grids** (e.g. pp.596-597):
  - Freshman to Senior, each split into Fall and Spring columns, with Hours.
  - A single PyMuPDF block holds both the Fall and the Spring item, so column assignment needs word x-positions.
  - Footnote superscripts are glued to text ("Core Social Science1"); detect them by font: 7.2 pt vs 9 pt body, with PyMuPDF's superscript flag set.
  - Non-credit placeholder items appear, e.g. "AERO 4AA0 Program Assessment 0" and "UNIV 4AA0 Creed to Succeed 0".
  - "Total Hours: 125" closes the grid, and footnote paragraphs follow it.
- **F7 Size.** About 2.0M tokens in total (chars/4 estimate). Courses of Instruction about 0.43M, Undergraduate about 1.10M, front matter about 0.11M. (Corrected 2026-11-29: front matter was stated as 0.15M; measured 0.106M, V1 G1-13.)

## Other source types (project brief: separate course-offerings documents)
- **F13 Harvard FAS archive** (checked by hand 2026-11-26 at registrar.fas.harvard.edu/links/archive/course-offerings, and by Codex at G1; a web page, so `qa/recon_check.py` lists it as manual):
  - One "FAS Course Offerings" document per academic year (2019-2020 to 2025-2026 visible), plus "Bracketed Courses" documents for 2019-2020 to 2023-2024.
  - Links go to hu.sharepoint.com files; the page does not state the file format, and only 12 of 36 entries are on page 1.
  - Implication: one school-year can have several documents of different types (catalog vs course offerings vs supplementary lists), so the input must be a typed bundle, not a single PDF.

## The templates (prior extraction of this same PDF)
- **F8 Not empty: they are a prior automated extraction.** Evidence:
  - `extraction_method=native_pymupdf_blocks` and `degree_review_status=automated`.
  - Block ids `p####:b###` are PyMuPDF `get_text("blocks")` indices. Verified: AERO 4140 is `p1751:b012` in both the template and PyMuPDF.
- **F9 Shape.** Matches the README. 292 columns = 144 populated + 48 new (all blank) + 100 retained blank placeholders. Per-column detail is in `docs/COLUMN_PROFILE.csv`.

  | Table | Rows | Columns |
  |---|---|---|
  | 01 | 1 | 37 |
  | 02 | 395 | 85 |
  | 03 | 3,287 | 91 |
  | 04 | 28,299 | 79 |
- **F10 Coverage gap (biggest completeness opportunity).**
  - Census: 6,520 distinct course codes in Courses of Instruction: 6,502 numeric plus 18 alphanumeric placeholders (e.g. AERO 4AA0 p.1752, GRAD 8XX0, POLI 7AA1 p.2056). Two independent detectors (PyMuPDF block heads; line regex over the pypdf reference text) find the same 6,520. (Corrected 2026-11-29 from 6,502: the first regex required four digits, V1 G1-10.)
  - The template has 3,287 courses; 3,250 match the census (3,242 numeric + 8 alphanumeric), and the 37 that do not are exactly its `reference_only` rows (README: "The existing pilot only contains linked records").
  - Template has 395 programs (192 bachelors, 102 masters, 67 doctorate, 26 combined, 6 EdS, 2 professional doctorate) and no minors or certificates.
  - The outline lists 121 minor and 94 certificate entries; the majors list on pp.29-39 has 435 bullets (options included), 421 of them with a "(p. N)" link. (Corrected 2026-11-28 from 412 by `qa/recon_check.py`; PyMuPDF and pypdf both count 435.)
- **F11 Link semantics.**
  - Of the 28,299 rows in 04, 16,771 have `link_basis` exactly `["rule_derived_core_menu"]` (University Core menus expanded to member courses); 17,148 contain it alongside other bases.
  - 12,183 rows are `multi_group_pair_unallocated`.
  - Every group-level field (name, operator, credits, counts, rules, sequence) is blank.
- **F12 Template quirks.**
  - 37 courses are `reference_only` (cited in requirements, no course block found).
  - Wildcard and placeholder codes exist (`AERO 4AA0`).
  - 57 programs have `no_separate_overview_recovered`.
  - The README flags a Computer Science description that discusses Software Engineering: verify it, don't guess.

## Versatility documents (checked 2026-11-28, in data/external/)
- **F14 Harvard FAS Courses of Instruction 2022-2023** (`harvard_fas_courses_of_instruction_2022-2023.pdf`, from the archive's "2022-2023 FAS Course Offerings" link).
  - 4,103 pages, Oracle BI Publisher, text layer, about 2.06M tokens (chars/4).
  - Title page "Faculty of Arts and Sciences, Course Catalog Preview"; organized by department and subject.
  - Each course has: code (e.g. "Swahili 101AR"), title with a 6-digit course ID, instructor, term line with credits ("2022 Fall (4 Credits)"), schedule, permissions, enrollment cap, description, Course Notes, Recommended Prep, and an attribute table (e.g. Final Assessment Category, Course Level).
  - Rough grep (not an entity census): 8,955 term lines and 4,224 distinct 6-digit numbers. A course offered in several terms appears several times, so it must merge into one course-year row.
  - No programs: an offerings-only document.
- **F15 Harvard Bracketed Courses 2022-2023** (`harvard_fas_bracketed_courses_2022-2023.pdf`): 413 pages, about 0.22M tokens, 1,220 "CourseID:" entries. Page 1 states these courses were not offered in 2022-2023 but were displayed as expected to be offered. This is direct evidence for `course_status`.
- **F16 AUM 2022-2023 Undergraduate Catalog** (`aum_undergraduate_catalog_2022-2023.pdf`, from digitalarchives.aum.edu): 300 pages, Word-generated (Acrobat PDFMaker, July 2022), text layer, about 0.3M tokens, 3 empty pages.
  - No PDF page labels; printed page = PDF page - 2. The README's printed-page examples match this file: printed 45 = PDF 47 (course numbering, catalog rights), 49 = PDF 51 (literature/history sequence), 72-74 = PDF 74-76 (BSBA core, specialization residency), 157 = PDF 159 (course entries with Pr.). This confirms F2.
  - Running header says "UNDERGRAD CATALOG 2022—2023" on PDF pp.3-97 but "2021—2022" on pp.98-298 (course descriptions); pp.299-300 have none. Catalog year must come from the title page or config, never from running headers.
