# VERSATILITY

Documents (in `data/external/`, see RECON F14-F16):

| Document | Role | Platform / producer | Source | Why |
|---|---|---|---|---|
| AUM 2022-2023 Undergraduate Catalog | Frozen holdout (D18) | Word via Acrobat PDFMaker | digitalarchives.aum.edu | Other platform; the catalog the schema README was written against |
| Harvard FAS Courses of Instruction 2022-2023 | Development document, offerings path | Oracle BI Publisher | registrar.fas.harvard.edu/links/archive/course-offerings | Offerings-only document type named in the project brief |
| Harvard FAS Bracketed Courses 2022-2023 | Development document, supplementary list | Oracle BI Publisher | same archive | Evidence for `course_status` |

## Holdout disclosure (AUM, D18)
Everything anyone has seen of the AUM file before its Phase 5 run:
- Claude app (before 11-28): identity checks for RECON F16: title page, printed pp.45 and 72.
- Claude Code Phase 0 recon (11-28, before the holdout rule arrived), via `qa/recon_check.py`: metadata, page count, empty-page count, token estimate; header lines (first 3 lines) of all pages to map printed to PDF page numbers and read the running-header year; keyword checks on PDF pp.47, 51, 74, 76, 159; first lines of about 15 pages (PDF 45-160) printed once while debugging.
- Design rule taken from it: catalog year never comes from running headers (AUM headers say 2021-2022 from p.98). The rule is generic.
- No code, prompt or config has been written from AUM content. No further looks before Phase 5.

## Results (copied from the owner-held review files; run ids are local run directories)

AUM 2022-2023 Undergraduate Catalog (frozen holdout, D18):

| Measure | Result | Run |
|---|---|---|
| First run on the frozen code | 0 courses, 0 requirement items, 52 program units: number-first course entries ("2000. Title (3).") were not recognised. Holdout failed. | 20261208T084735_auburn-university-at-montgomery |
| After the fix (generic number-first course pattern in the profile) | 1,417 courses (1,377 observed), 70 programs, 293 requirement items (85 core), 31 programs with items; Auburn tables unchanged | 20261208T120337_catalog |
| Dot-leader rows matched line by line (12-11 review) | 1,416 courses, 70 programs, 273 requirement items: 24 rows that merged a list with the next section heading removed, 4 rows added, every other item unchanged; the one course lost is FNDS 4800, a reference-only code that came only from a merged row | 20261211T211301_catalog |
| Course coverage after the fix | 1,388/1,400 printed course entries in the description chapter (pp.151-286) have a course row (99.1%). 12 real entries are missed (e.g. p.154 "2110. Cultural Anthropology (3).", p.179 "2630. Victimology."). | 20261208T120337_catalog |

The after-fix run was built after the AUM file had been seen, so AUM is no longer a clean holdout. AUM program recall and the spot check were not measured.

Harvard FAS Courses of Instruction 2022-2023 (development document, offerings path):

| Measure | Result | Run |
|---|---|---|
| Course coverage | 5,207/5,207 printed CourseIDs have a course row (100%); 5,213 course rows | 20261206T210230_harvard-university_offerings |
| Model course fields (C8), owner-signed 15-course sample | Exact on positives 17/61, precision 17/34, blank agreement 116/118. Fails the 90% bar. Missing categories: special designations 0/11, workload 0/9, assessment methods 1/5. Billed $0.00041422 for 14 requests. | same |
| Same sample, development replay after fixes (no calls) | 33/61, precision 33/51, blank agreement 117/118. Development only, below the bar. | same |
