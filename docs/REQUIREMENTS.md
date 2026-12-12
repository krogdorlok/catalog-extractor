# Requirements traceability (evidence filled during build; checked at G1, G1R, G4b)

Sources: B = project brief (kept private); R = schema README (`data/raw/README.md`, shipped with the data).

| ID | Src | Requirement | Satisfied by | Evidence |
|---|---|---|---|---|
| R1 | B | Fill the 4 tables; templates show variables, not perfect answers | assemble.py, output/ | |
| R2 | B | Completeness: "extract all the necessary information" | C1, C2, FIELD_COVERAGE | |
| R3 | B | Versatility to other universities' formats | Phase 5, D3 fallback | |
| R4 | B | Most cost-efficient, for 20,000+ files; the brief names a batch job as an example of a cost-efficient tool | D3, D4 (production real-time on qwen3.7-flash; batch where a model offers it, at its measured discount, e.g. 28.1% for qwen3.7-plus; provider set by config), D5, COST.md | |
| R5 | B | Skilled prompting for PDF extraction | prompts/, PROMPT_LOG.md | |
| R6 | B | Hardworking manual validation of prompts | qa/gold/, adjudication logs, PROMPT_LOG.md | |
| R7 | B | Each catalog year | catalog_year, school_year_id on every row | |
| R8 | B | Results, 2-3 page slides, Zoom request | Phase 6 | |
| R9 | B | Independent; email only major questions | CLAUDE.md rule 6, D10 | |
| R10 | R | Preserve raw text verbatim; never overwrite with an LLM summary | D4 span slicing, verbatim-substring check | |
| R11 | R | Blank = not documented, never zero; no inference of unstated information | D13, prompts allow null | |
| R12 | R | Description scope: don't treat department or college text as major-specific; record scope and governing heading | description_scope, description_source_heading_raw | |
| R13 | R | Keys: school_year_id, degree_year_id, course_year_id; link key degree_year_id + course_year_id + requirement_group_id; keep separate memberships | assemble.py, integrity checks | |
| R14 | R | requirement_only rows with blank course ids for rules without named courses; requirement_item_id for repeated items | 04 assembly | |
| R15 | R | Source-pair-scoped vs group-scoped fields; group rules deduplicated before aggregating | 04 assembly, tests | |
| R16 | R | Preserve credit and count bounds, parent groups, eligibility, exclusions, bundles, conditions, substitutions, footnotes; recommended vs mandatory sequencing | L3 grids and lists, L4 group semantics | |
| R17 | R | Capture every program and every course, even without a link | D7, C1, C2 | Non-credential programs are ledgered, not exported to 02 (D7 exception, owner 11-30) |
| R18 | R | Page and block provenance for every text attribution | L1 ids, span columns | |
| R19 | R | UTF-8 with BOM; ids and course codes as text; removed fields excluded | D6, C6 tests | |
| R20 | R | Verify the flagged Computer Science / Software Engineering description; don't guess | QA_REPORT section | |
| R21 | R | README's AUM statement conflicts with the PDF | RECON F2, D10 | |
| R22 | B | Look for both course catalogs (degree-course mapping) and course offerings (course descriptions), which some universities archive separately (Harvard) | D14 typed source bundle and merge; Phase 5 Harvard test | |
