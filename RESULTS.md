# Results

Pilot: fill the four template tables (292 columns) from a university catalog PDF, verbatim and with provenance. How to run it: `README.md`. Every score below is copied from the committed file named next to it. Cost figures come from run receipts under `runs/` (local, not in this repository), as `docs/COST.md` names them.

## Auburn 2022-2023: what was produced

`output/auburn-university-2022-2023` (not in this repository; rebuilt with the commands in `README.md`): 1 catalog row, 699 programs, 6,683 courses, 40,606 requirement rows, and `evidence.csv` with the source page and block of every filled value. Model: `qwen/qwen3.7-flash`.

## Held-out scores (Auburn, owner-signed gold)

Source: `qa/ASSEMBLED_SCORES.md` (per field and table totals; Wilson 95% intervals in brackets). The held-out split is 1 catalog row, 6 programs and 25 courses; the development split (4 programs, 15 courses) was used for tuning and is not scored here. Text matches when at least half the words of the shorter text agree; "exact" means identical text after whitespace normalisation.

| Table | Positive recall | Precision | Blank agreement | Exact on positives | Records fully correct |
|---|---|---|---|---|---|
| 01 university | 8/10 (80.0% [49.0, 94.3]) | 8/8 (100.0% [67.6, 100.0]) | 2/2 | 3/10 (30.0% [10.8, 60.3]) | 0/1 |
| 02 program | 39/103 (37.9% [29.1, 47.5]) | 39/47 (83.0% [69.9, 91.1]) | 5/7 | 26/103 (25.2% [17.8, 34.4]) | 0/6 |
| 03 course | 168/194 (86.6% [81.1, 90.7]) | 168/183 (91.8% [86.9, 95.0]) | 4/6 | 158/194 (81.4% [75.4, 86.3]) | 10/25 |

04 requirement structure (same file, C5 section):

| Measure | Score |
|---|---|
| Requirement item recall | 196/207 (94.7% [90.7, 97.0]) |
| Requirement item precision | 196/197 (99.5% [97.2, 99.9]) |
| Requirement rule recall | 11/25 (44.0% [26.7, 62.9]) |
| Requirement rule precision | 11/18 (61.1% [38.6, 79.7]) |
| Group recall | 37/49 (75.5% [61.9, 85.4]) |
| Group precision | 37/58 (63.8% [50.9, 74.9]) |

Program narrative fields come from a labelling pass (the model labels source passages by number and code copies their text). On development gold it raised recall from 17/38 and 15/38 (two runs of the earlier method) to 21/38 in both runs, at similar precision (`qa/l4_dev_program_scores_gold_blocks_1211.txt`). On held-out it did not help: 02 exact fell from 34/103 to 26/103 and overlap recall from 45/103 to 39/103 (`qa/ASSEMBLED_SCORES_BEFORE_BLOCKS.md`), mainly because it left `degree_description_raw` blank where the earlier method found 3 of 5. The method was fixed on development data before held-out was scored, and held-out is never used to choose a method; the earlier tables can be rebuilt at $0 by leaving the labelling run out of `assemble`.

An independent code review (12-11) found that the labelling pass kept the earlier `description_scope` next to a replaced description, and that a failed labelling request blanked its programs' fields. Both are fixed and the tables were rebuilt from cached answers at $0: in 02, 55 `description_scope` cells, 3 description headings and the narrative fields of 12 rows (the 9 programs of the failed request) changed; 01, 03 and 04 are byte-identical. The held-out scores above did not change.

## Cost

Source: `docs/COST.md`. Model calls only.

- Shipped Auburn tables: $0.51373803 (production pass $0.45133626, a two-program supplement $0.00059770, labelling pass $0.06180407). About $0.24 per 1,000 pages for this 2,165-page catalog.
- 20,000 catalogs (forecast, not measured): $9,026.73 at the earlier $0.45133626 per catalog; $10,262.81 at $0.51314033 (production plus labelling pass). Corpus mix, card fees, OCR, human review and cross-year cache savings are unmeasured.
- Quickstart on an 11-page sample: $0.00863496.

## Other catalogs

Source: `docs/VERSATILITY.md`.

- AUM 2022-2023 (frozen holdout): the first run found 0 courses (number-first entries such as "2000. Title (3)." were not recognised). After a generic profile pattern: 1,416 courses, 70 programs, 273 requirement items (12-11 fix: dot-leader rows are matched line by line, which removed 24 rows that had merged a list with the next section heading and added 4); 1,388/1,400 printed course entries found (99.1%). AUM was seen before the fix, so it is no longer a clean holdout; program recall was not measured.
- Harvard FAS 2022-2023 course listings: 5,207/5,207 printed CourseIDs found (100%). Model course fields on a 15-course signed sample: 17/61 exact, precision 17/34.

## Limits

- **G3 failed.** The project's quality gate is an internal target, not a submission criterion (`docs/DECISIONS.md` D24). Against it (the bars below, applied to the per-field rows of `qa/ASSEMBLED_SCORES.md`): 25 of 32 fields with at least 3 positives miss at least one bar (recall 90%, precision 95%, exact boundary 95% on raw text fields, numbers 98%); 0 of 6 held-out programs are fully correct (bar 4); requirement rule recall 11/25 and precision 11/18 (bar 95% and 98%); requirement item recall 94.7% (bar 95%).
- **Small gold.** 6 held-out programs, 25 courses and 1 catalog row. Most fields have 3 to 6 positives, so one miss moves a field by 15 to 30 points; the intervals above are wide.
- **Gold wording.** `course_credit_unit` scores 13/25 because the gold gives two wordings of the same p.124 sentence ("semester credit" on 13 courses, "hours of semester credit" on 12); the output gives "semester credit" for all 25.
- **Program fields.** Some gold text sits outside a program's own pages (for example the general accelerated-degree rules on p.153), which neither method reads. One of 259 labelling requests (25 of 13,230 passages, one record family of 9 programs) was cut off at its output cap on every attempt; those 9 programs keep the earlier method's field values.
- **Fallback and gold.** None of those 9 programs (all Special Education and Rehabilitation records) is in the held-out or development gold, so the held-out scores above measure the labelling pass alone (`qa/gold/sample.json`, `programs_kept_from_base` in the labelling run's `run.json`).
- **AUM** misses 12 printed course entries; **Harvard** model course fields are far below the bar.
- **Scope.** Text-layer PDFs only; scanned PDFs are untested. When a catalog and a separate course-listing bundle are processed together, links between them are not resolved.
