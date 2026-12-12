"""Build docs/DATA_DICTIONARY.md from docs/COLUMN_PROFILE.csv, the template CSVs and the hand spec below.

Usage: python qa/build_data_dictionary.py
Type, format and observed fill come from template values (auto). Meaning, source, method, tier and open questions come from SPEC.
Meaning falls back to the README definition when SPEC leaves it empty.
Method: L3 = deterministic parser/structure; L4 = LLM selects spans or small values, code slices verbatim; D = derived (keys, constants, config, computed from other columns).
Tier: A = PLAN 4 Tier A (or returned by the same Tier A call at no extra cost), including every raw rule-text column and every directly stated structured rule value; B = multi-group allocation and year-over-year reuse (no column is Tier B); C = no expected evidence in Auburn, still extracted wherever stated.
"""
import collections
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAIN = {
    "01_university_year": "one row per school-year (institution x catalog year); PK school_year_id",
    "02_program_year": "one row per program record per catalog year (degree, option/track, minor, certificate, combined pathway; typed by program_record_type); PK degree_year_id",
    "03_course_year": "one row per course per catalog year, merged across all documents of the school-year; PK course_year_id",
    "04_program_course_requirement_year": "one row per program-year x requirement group x requirement item x course (course_membership rows carry a course; requirement_only rows have blank course ids). Template key degree_year_id + course_year_id + requirement_group_id; our key adds requirement_item_id and link_row_type, so the full key is degree_year_id + requirement_group_id + requirement_item_id + course_year_id (blank allowed) + link_row_type. Tracks and bundles live in their own columns; one item listing one course in two tracks is one row with both tracks in concentration_track_applicability",
}
# SPEC: key = "table_prefix.column" or "*.column" (shared). Fields: meaning | source (Auburn example) | method | tier | type for blank columns | open question | null-rule override (both optional)
SPEC_TEXT = r"""
*.school_year_id | Local school-year key `<school_id>:<catalog_year>` | derived from school_id + catalog_year | D | A | |
*.school_id | Local institution key, slug of standardized name | school_name_standardized | D | A | |
*.catalog_year | Academic year the catalog governs, `YYYY-YYYY` | title page / cover; config override. Never running headers (AUM headers say 2021-2022 on pp.98-300, RECON F16) | L3 | A | |
01.school_name_raw | Institution name as printed | p.28 "Auburn University Bulletin"; PDF metadata title | L3 | A | |
01.school_name_standardized | Canonical name used for school_id | school_name_raw; config override | D | A | |
01.school_id_origin | How school_id was produced | constant `deterministic_derived` | D | A | |
01.institution_city | City of the institution as printed in its address | p.104 "Auburn University, AL 36849" | L3 | A | |
01.institution_state | State, spelled out as in template ("Alabama") | p.104 address (AL), expanded via state table | L3 | A | | template expands "AL" to "Alabama": a lookup, not text in the catalog. Keep.
01.institution_country | Country, only if printed | address block; blank if the catalog never prints the country | L3 | C | text | Not printed in Auburn; inferring "United States" from a US state is inference. Proposed: leave blank.
01.institution_location_pdf_pages | PDF pages that evidence city/state | page of the address used | L3 | A | |
01.catalog_start_year | First year of catalog_year | catalog_year | D | A | |
01.catalog_end_year | Second year of catalog_year | catalog_year | D | A | |
01.catalog_edition_verified | 1 when the catalog year is confirmed from document text (not only filename) | title page / calendar p.52 | L3 | A | |
01.source_document_id | Local id of the source document; for multi-document bundles a JSON-free `;`-joined list is NOT allowed, so 01 cites the primary catalog document | config bundle manifest | D | A | | For bundles (Harvard: offerings + bracketed), which id goes here? Proposed: the primary document; others are cited in 03 provenance.
01.institution_alternate_names | Other names the catalog uses for the institution | front matter, accreditation statement | L4 | C | JSON array of strings | Auburn prints none besides "Auburn"; likely blank.
01.institution_campus_name | Campus the catalog covers, as printed | front matter; program pages list "Auburn", "Mobile" | L4 | C | text | Auburn never names a "main campus"; blank unless stated.
01.institution_zip | ZIP/postal code as printed | p.104 "AL 36849" | L3 | A | text |
01.institution_website_url | Institution URL as printed | front matter or contact lines (e.g. auburn.edu) | L3 | C | text |
01.catalog_title_raw | Catalog title as printed on the title page | p.28 "Auburn University Bulletin — Volume 118 May 2023" | L3 | A | text |
01.catalog_publication_date | Publication date as stated | p.28 "May 2023" vs PDF metadata 2022-06-06 | L3 | A | text (as printed) | Conflict: printed "May 2023" vs creation 2022-06-06. Proposed: printed text only, PDF metadata never used.
01.catalog_effective_start_date | Date the catalog takes effect, only if stated | catalog rights / calendar text | L4 | C | ISO date YYYY-MM-DD | Auburn states none explicitly; the calendar p.52 is term dates, not catalog effect. Proposed: blank.
01.catalog_effective_end_date | Date the catalog stops governing, only if stated | catalog rights text | L4 | C | ISO date YYYY-MM-DD | Same as start date.
01.academic_calendar_system | Term system (semester, quarter, trimester), as stated | p.124 credit-hour / course numbering text; calendar p.52 | L4 | A | text vocabulary: semester, quarter, trimester, other |
01.catalog_credit_unit | Unit of credit used by the catalog | p.124; course entries "(3)" | L4 | A | text, e.g. "semester hours" |
01.catalog_rights_policy_raw | Policy on which catalog governs a student (catalog of entry, exceptions) | Policies section; p.136 readmission text ("catalog in effect at the time of re-entry") is the only keyword hit so far | L4 | A | verbatim text | Main catalog-of-entry rule not yet located in Auburn (keyword search pp.28-169); may be absent. Find in Phase 1 or report as verified absent.
01.catalog_rights_policy_source | Provenance of catalog_rights_policy_raw | pages and block ids of the passage | L4 | A | JSON array of objects {pdf_page, source_block_id} | Format not shown in template; proposed to mirror core_curriculum_source objects.
01.credit_hour_policy_raw | | p.124 b015 ("figures in parentheses denote the number of hours of semester credit ... contact hours, the estimate of the actual hours per week") | L4 | A | verbatim text |
01.course_numbering_policy_raw | | pp.124-125 Course Numbering | L3 | A | verbatim text |
01.university_core_requirements_raw | | pp.115-124 Core Curriculum and General Education Outcomes | L3 | A | verbatim text | Long (about 9 pages). Proposed: full section text, tables flattened line by line.
01.university_description_raw | | p.47 General Information / p.105 Instruction, Research, and Outreach | L4 | A | verbatim text |
01.university_mission_raw | | p.46 Vision and Mission | L4 | A | verbatim text |
01.university_educational_objectives_raw | | p.46 goals; p.147 Statement on the Importance of Writing | L4 | A | verbatim text | Overlaps mission/goals; LLM decides scope, gold adjudicates.
01.university_learning_outcomes_raw | | pp.115-122 general education outcomes (SL codes) | L4 | A | verbatim text | Overlaps general_education_objectives_raw; README separates "graduate competencies" from "gen-ed objectives".
01.general_education_objectives_raw | | p.115 Core Curriculum intro | L4 | A | verbatim text |
01.university_experiential_education_raw | | pp.140-147 Special Academic Opportunities | L4 | A | verbatim text |
01.catalog_scope_raw | | p.28 / p.1743 "undergraduate and graduate courses" | L4 | A | verbatim text |
01.university_graduation_requirements_raw | | found structurally, not by fixed pages: bachelor's requirements (p.111 residency, p.113 Bachelor's Degree Requirements), front-matter Graduate Policies (outline pp.151-164) and Graduate School requirements (p.1392 registration and graduation, p.1406 master's minimum credits and thesis); each passage keeps its award-level scope in evidence.csv (V1 G1R2-06) | L4 | A | verbatim text |
02.degree_year_id | Program-year key `<degree_id>:<catalog_year>` | derived | D | A | |
02.degree_id | Local program key `<school_id>:<level>:<program-slug>:<award-slug or award-unstated>` | derived from degree_level, program name, award | D | A | | Template slug rules (e.g. `-distance`, `-on-line`) must be reproduced; checked by ID parity.
02.program_family_id | Groups records of one program family (options share the parent family) | derived from degree_id | D | A | |
02.parent_degree_id | degree_id of the parent program for options/tracks/combined | structure tree | L3 | A | |
02.official_program_code | Program code only when printed | program page | L3 | C | | Only 2 in template.
02.degree_id_origin | constant `local_deterministic` | constant | D | A | |
02.degree_title_raw | Program heading as printed | program heading block (e.g. p.1355 "Aerospace Engineering — ABM") | L3 | A | |
02.program_name_standardized | Program name without award/suffixes | degree_title_raw cleaned | D | A | |
02.award_abbreviation | Award abbreviation as printed (BS, MS, PhD) | heading or award line | L3 | A | |
02.award_name | Award name as printed ("Master of Accountancy") | award line | L3 | A | |
02.award_source_pdf_pages | Pages evidencing the award | award line page | L3 | A | |
02.award_source_block_ids | Blocks evidencing the award | award line block | L3 | A | |
02.combined_component_award_names | Awards that make up a combined program, lower-case as printed in template | ABM pages (p.1355) | L3 | A | | Template lower-cases; we preserve its convention.
02.degree_level | undergraduate, graduate, combined, professional | section of the catalog + award | D | A | |
02.combined_degree_flag | 1 for combined/ABM programs | degree_level_detail | D | A | |
02.concentration_track_names | Options/tracks/concentrations named under the program | headings under program (e.g. "Thesis option") | L3 | A | |
02.concentration_track_ids | Local ids `<degree_id>:track:<slug>` | derived | D | A | |
02.campus | Campuses where offered, only if stated | program text | L3 | C | | 1 row in template.
02.modality | Modality only if stated ("online") | program heading/text | L3 | C | |
02.degree_college_names | Administering college(s), from the structure tree | outline level above program | L3 | A | |
02.degree_college_ids | Local college ids `<school_id>:unit:<slug>` | derived | D | A | | Template uses `:unit:` here but `auburn-university:<slug>` (no `unit`) in 03 course_offering_college_ids. Reproduce both as is.
02.degree_department_names | Administering department(s) | outline level above program | L3 | A | | Template values are truncated outline titles ("... — Graduate Certificates, Minor,"); we take full heading text, so parity will differ.
02.total_required_credits_min | Minimum total credits stated (exact total, minimum, or lower end of a range) | "Total Hours: 125", "minimum of 30 hours" | L3 | A | decimal as printed (`3`, `1.5`), no trailing zeros
02.total_required_credits_max | Maximum total credits. Exact total ("Total Hours: 125") fills min and max; a minimum-only statement ("a minimum of 33 semester hours", Child Life MS p.1453) fills min and leaves max blank; a range fills both | same | L3 | A | decimal as printed (`3`, `1.5`), no trailing zeros |  | blank unless an exact total, a maximum, or a range is stated (amended V1 G1-03)
02.credit_unit | Credit unit as printed for the program | program text / catalog unit | D | A | | Template mixes "semester hours" and "semester credit hours".
02.stated_duration_raw | Stated program duration, verbatim | program text ("four-year") | L4 | A | |
02.stated_experiential_requirement_raw | Stated internship/practicum/field requirement text | program requirements | L4 | A | | Template values are footnote/table dumps; parity will be low by design.
02.degree_description_raw | Overview text governing the program, verbatim (scope in description_scope) | heading-bounded text under the program | L4 | A | | Must fix the CS/SE contamination on p.632 (README flag, G0).
02.degree_pdf_pages | Pages of the program unit | structure tree | L3 | A | |
02.degree_printed_page_labels | Printed labels of those pages | page labels | L3 | A | |
02.degree_source_block_ids | Blocks of the program description | structure tree | L3 | A | |
02.degree_review_status | Review state, `automated` | constant per run; `gold_reviewed` for gold rows | D | A | |
02.degree_missing_reason | Why degree_description_raw is blank | pipeline | D | A | |
02.degree_level_detail | bachelors, masters, doctorate, bachelors_masters_pathway, education_specialist, professional_doctorate (+ minor, certificate for new types) | award + section | D | A | | New values for minors and certificates must be agreed (see program_record_type).
02.degree_description_observed | 1 if degree_description_raw nonblank | derived | D | A | |
02.degree_learning_outcomes_available | 1 if program_learning_outcomes_raw nonblank | derived | D | A | | Template is 0 for all; ours will be 1 where outcomes exist.
02.major_name_raw | Major name as printed | program heading | L3 | A | text |
02.concentration_name_raw | Concentration/option name as printed, for option rows | option heading | L3 | A | text |
02.concentration_id | Local id of the concentration row | derived `<degree_id>:track:<slug>` | D | A | text |
02.program_record_type | Record type (D7) | structure + heading lexicon | L3 | A | text vocabulary: degree, option, minor, certificate, combined_pathway | Vocabulary is ours (template blank). Confirm.
02.program_learning_outcomes_raw | Program learning outcomes, verbatim | "Student Learning Outcomes" headings | L4 | A | verbatim text |
02.program_requirements_raw | Full requirements section of the program, verbatim | curriculum tables and lists | L3 | A | verbatim text |
02.program_requirements_footnotes_raw | Footnotes under the requirements, verbatim | footnote paragraphs after "Total Hours" | L3 | A | verbatim text |
02.program_admission_requirements_raw | Admission requirements, verbatim | "Admission" headings (grad programs) | L4 | A | verbatim text |
02.program_graduation_requirements_raw | Program-specific graduation requirements | program text | L4 | A | verbatim text |
02.program_catalog_rights_policy_raw | Program-specific catalog rights text | program text | L4 | C | verbatim text |
02.program_effective_start_date | Only if stated | program text | L4 | C | ISO date |
02.program_effective_end_date | Only if stated | program text | L4 | C | ISO date |
02.program_duration_years_min | Stated minimum duration in years | stated_duration_raw | L4 | A | number |
02.program_duration_years_max | Stated maximum duration in years | stated_duration_raw | L4 | A | number |
02.general_education_credits_required | Explicit gen-ed/core credits for this program | curriculum (e.g. "Core Curriculum 41") | L4 | A | number | Only when stated for the program; never summed from grids.
02.college_core_credits_required | Explicit college core credits | curriculum | L4 | A | number | Same rule.
02.major_core_credits_required | Explicit major core credits | curriculum | L4 | A | number | Same rule.
02.major_elective_credits_required | Explicit major elective credits | curriculum | L4 | A | number | Same rule.
02.concentration_credits_required | Explicit concentration credits | curriculum | L4 | A | number | Same rule.
02.supporting_course_credits_required | Explicit supporting/related course credits | curriculum | L4 | A | number | Same rule.
02.free_elective_credits_required | Explicit free elective credits | curriculum | L4 | A | number | Same rule.
02.internship_credits_required | Explicit internship credits | curriculum | L4 | A | number |
02.internship_hours_required | Explicit internship clock hours | program text | L4 | A | number |
02.capstone_requirement_raw | Capstone requirement, verbatim | program text | L4 | A | verbatim text |
02.noncredit_requirements_raw | Non-credit requirements (e.g. UNIV 4AA0 Creed to Succeed, exams) | curriculum, footnotes | L4 | A | verbatim text |
02.program_accreditation_raw | Accreditation statement for the program | program text | L4 | A | verbatim text |
02.college_description_raw | | college overview pages (e.g. Engineering p.537) | L4 | A | verbatim text |
02.department_description_raw | | department overview (e.g. AERO p.592) | L4 | A | verbatim text |
02.major_description_raw | | program text | L4 | A | verbatim text |
02.concentration_description_raw | | option text | L4 | A | verbatim text |
02.program_mission_raw | | program text | L4 | A | verbatim text |
02.program_educational_objectives_raw | | "Program Educational Objectives" (engineering) | L4 | A | verbatim text |
02.program_career_outcomes_raw | | program text | L4 | A | verbatim text |
02.program_pedagogy_raw | | program text | L4 | A | verbatim text |
02.program_experiential_learning_raw | | program text | L4 | A | verbatim text |
02.description_scope | | heading level that governs degree_description_raw | L4 | A | text vocabulary: college, department, program, major, concentration, shared, mixed |
02.description_source_heading_raw | | heading block above the description | L3 | A | verbatim text |
02.program_curriculum_structure_raw | | program text | L4 | A | verbatim text |
02.thesis_requirement_raw | | grad program text | L4 | A | verbatim text |
02.research_project_requirement_raw | | program text | L4 | A | verbatim text |
02.clinical_requirement_raw | | nursing, pharmacy, vet med | L4 | A | verbatim text |
02.portfolio_requirement_raw | | design, education | L4 | A | verbatim text |
02.professional_certification_raw | | education, engineering (licensure) | L4 | A | verbatim text |
02.minimum_upper_division_credits | | program text | L4 | A | number |
02.residency_requirement_raw | | program text; a university or award-level rule (bachelor's residency p.111, master's rules p.1406) is attached to the programs it governs as a requirement_only 04 row with requirement_inheritance_source, not copied into 02 text | L4 | A | verbatim text | Program-specific text only in 02 so description scope stays honest; inherited rules are represented in 04 with their source scope (V1 G1R2-06; corrected rationale: description scope R12 does not forbid inheritance).
02.program_delivery_format_raw | | program text ("online") | L4 | A | verbatim text |
03.course_year_id | Course-year key `<school_id>:<CODE no space>:<catalog_year>` | derived | D | A | |
03.course_id | Course key `<school_id>:<CODE no space>` | derived | D | A | | Codes with slashes or spaces (`ACCT/FIN 301`) need a documented normalization.
03.course_id_origin | constant `deterministic_derived` | constant | D | A | |
03.course_code_raw | Course code as printed (`AERO 4140`) | entry head | L3 | A | |
03.subject_prefix | Subject part of the code | course_code_raw | L3 | A | |
03.course_number | Number part of the code (text; may hold letters `4AA0`) | course_code_raw | L3 | A | |
03.course_title_raw | Title as printed (caps kept) | entry head | L3 | A | |
03.course_section_subject_raw | Subject heading of the Courses of Instruction section (`Aerospace Engineering - AERO`) | section heading | L3 | A | |
03.course_namespace | Namespace of the code, = school_id | derived | D | A | |
03.course_offering_college_ids | Ids of colleges whose sections list the course | department/college listings (F5) | L3 | A | | Uses `<school_id>:<slug>` without `unit` (differs from 02).
03.course_offering_college_names | Names of those colleges | outline | L3 | A | |
03.course_offering_department_names | Names of listing departments | outline | L3 | A | |
03.course_offering_unit_pdf_pages | Pages of the department listing used | department section (e.g. p.593) | L3 | A | |
03.course_offering_unit_source_block_ids | Blocks of that listing | department section | L3 | A | |
03.credits_min | Minimum credits from "(3)" / "(1-3)" / "(1.5)" | entry head | L3 | A | decimal as printed (`3`, `1.5`), no trailing zeros | Template shows integers only; we allow decimals as printed (1.5), serialized without trailing zeros.
03.credits_max | Maximum credits | entry head | L3 | A | decimal as printed (`3`, `1.5`), no trailing zeros | Same decimal rule as credits_min.
03.course_level_raw | Level text from the numbering policy for this number band | pp.124-125 numbering table | L3 | A | |
03.course_level_standardized | undergraduate, graduate, undergraduate_or_professional, professional_practice_doctoral | numbering policy | D | A | |
03.course_numbering_source_pages | Page of the numbering rule used | pp.124-125 | L3 | A | |
03.course_number_band_derived | First digit band `4XXX` | course_number | D | A | | Bands for 3-digit or letter codes on other catalogs need a rule.
03.course_campus | Campus only if stated for the course | entry text | L3 | C | text | Auburn entries do not state campus.
03.course_modality | Modality only if stated | entry text / code suffix policy p.125 | L3 | C | text | p.125 says modality suffixes are discontinued; likely blank.
03.course_modality_context_raw | Verbatim text that states modality | entry text | L3 | C | verbatim text |
03.course_format_raw | Format codes as printed (`LEC. 3. LAB. 3.`, `AAB.`) | entry head after credits | L3 | A | |
03.grading_basis_raw | Grading basis as printed (`SU.`) | entry | L3 | A | |
03.repeatable_flag | 1 when the entry says it may be repeated, else blank | repeat sentence | L3 | A | |
03.repeatability_raw | Repeat sentence verbatim | entry | L3 | A | |
03.maximum_repeat_credits | Max credits when repeat limit stated | repeat sentence (UNIV 4900, p.2103) | L3 | A | decimal as printed (`3`, `13.34`), no trailing zeros |
03.honors_flag | 1 for honors courses (code suffix or title), 0 otherwise | code `H` suffix / "HONORS" | L3 | A | |
03.cross_listing_codes | Codes stated as cross-listed | entry text | L3 | A | |
03.equivalency_codes | Codes stated as equivalent | entry text | L3 | A | | All `[]` in template.
03.credit_exclusion_codes | Codes in "Credit will not be given for both" / "May count either" | entry text | L3 | A | |
03.course_credit_relationships_raw | Those sentences verbatim | entry | L3 | A | |
03.prerequisites_raw | Prerequisite text verbatim incl. `Pr.` label | entry | L3 | A | |
03.corequisites_raw | Corequisite text verbatim incl. `Coreq.` | entry | L3 | A | |
03.restrictions_raw | Restrictions (`Departmental approval.`, standing) | entry | L3 | A | | Template shows a duplicated value "Junior standing.. Junior standing or greater." to check against PDF.
03.offering_frequency_raw | Stated frequency (`Spring.`) | entry | L3 | A | |
03.attributes_raw | Stated attributes (`English Composition Core.`) | entry | L3 | A | |
03.course_pdf_pages | Pages of the course entry used for description | Courses of Instruction | L3 | A | |
03.course_printed_page_labels | Printed labels of those pages | labels | L3 | A | |
03.course_source_block_ids | Block ids of the entry | layout | L3 | A | |
03.course_source_box | Bounding box [x0,y0,x1,y1] of the entry block, PyMuPDF floats | layout | L3 | A | |
03.course_description_raw | Description sentences verbatim (after head, Pr., Coreq.) | entry | L3 | A | |
03.course_learning_outcomes_raw | Course learning outcomes if stated | entry | L4 | A | verbatim text | Auburn entries rarely state them.
03.course_description_spans | Offsets mapping description to block text; one object per contributing block (a description crossing a page or column has several) | layout | L3 | A |  |  | three states: span objects when a description is recovered (one per contributing block); `[]` when the entry has source blocks but no description (90 template rows, e.g. UNIV 4AA0, AGEC 7990); blank only on reference_only rows (37) (V1 G1-04 re-check)
03.description_observed | 1 if a description was found | derived | D | A | |
03.description_complete | 1 if the description is complete (not cut by page/column) | layout | D | A | |
03.description_word_count | Word count of course_description_raw | derived | D | A | | Tokenizer rule must match template (whitespace split?); checked by parity.
03.learning_outcomes_available | 1 if course_learning_outcomes_raw nonblank | derived | D | A | |
03.missing_reason | Why description is blank | pipeline | D | A | |
03.extraction_method | `native_pymupdf_blocks` or `ocr_<engine>` | pipeline | D | A | |
03.ocr_used | 1 if OCR produced the text | pipeline | D | A | |
03.ocr_review_required | 1 if OCR confidence low | pipeline | D | A | |
03.source_block_status | observed / reference_only | pipeline | D | A | |
03.review_status | metadata_boundaries_automated / review_course_reference / gold_reviewed | pipeline | D | A | |
03.general_education_outcome_codes | Gen-ed outcome codes mapped to the course (`SL-G`) | pp.119-122 outcome tables | L3 | A | |
03.general_education_outcomes_raw | Labels of those outcomes verbatim | pp.119-122 | L3 | A | |
03.general_education_outcome_source | Provenance objects {code,label_raw,label_pdf_page,label_source_block_id,pdf_page,source_block_id,course_code_reference_raw} | pp.119-122 | L3 | A | |
03.core_curriculum_listed | 1 if listed in a University Core menu | pp.115-118 | L3 | A | |
03.core_curriculum_source | Provenance objects {pdf_page,source_block_id,course_code_reference_raw} | pp.115-118 | L3 | A | |
03.course_offering_unit_source | Provenance objects {college,department,pdf_page,source_block_id,section_bookmark_pdf_page,section_bookmark_top} | outline + listings | L3 | A | |
03.course_alternate_text_pdf_pages | Pages of other entries of the same course with different text | layout | L3 | A | | All `[]` in template; our dedupe will fill it when texts differ.
03.course_offering_unit_resolution | matching_course_catalog_listing / multiple_department_listings / no_scoped_listing_found | pipeline | D | A | |
03.course_credit_unit | Credit unit for the course | catalog_credit_unit unless entry states otherwise | D | A | text | Derived from 01 (policy p.124), not re-stated per entry. Acceptable?
03.lecture_contact_hours | Lecture hours from `LEC. n.` | course_format_raw | L3 | A | number | p.124 b015: "If none are listed, the course will meet each week the number of hours that equals the number of course credit hours." Apply this stated default (to which column?) or leave blank? Proposed: leave blank, cite the rule in FIELD_COVERAGE. | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.lab_contact_hours | Lab hours from `LAB. n.` | course_format_raw | L3 | A | number |  | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.seminar_contact_hours | Seminar hours from `SEM. n.` | course_format_raw | L3 | A | number |  | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.studio_contact_hours | Studio hours from `STU./DSL.` codes | course_format_raw | L3 | A | number | Code lexicon (DSL, MST, AAB) needs the p.124-125 legend; AAB = "arranged" so blank hours. | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.clinical_contact_hours | Clinical hours from `CLN. n.` | course_format_raw | L3 | A | number |  | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.fieldwork_contact_hours | Field hours from `FLD. n.` | course_format_raw | L3 | A | number |  | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.other_contact_hours | Hours from other codes | course_format_raw | L3 | A | number |  | a scalar only when the format uniquely gives it (`LEC. 3.` -> 3); blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.contact_hours_period | Basis of the hours (e.g. per week) | entry-specific basis first ("per week" in the entry), else the catalog-wide rule p.124 b015 "actual hours per week" | L3 | A | text, e.g. "week" | Precedence: entry text, then catalog rule; cite the source block either way (V1 G1R2-08). | filled only on rows with at least one scalar contact-hour value
03.course_instructional_methods_raw | Instructional methods stated in the entry | entry text | L4 | A | verbatim text |
03.course_assessment_methods_raw | Assessment methods stated in the entry | entry text | L4 | A | verbatim text |
03.course_effective_start_date | Only if stated for the course | entry text | L4 | C | ISO date | Not inherited from 01.
03.course_effective_end_date | Only if stated | entry text | L4 | C | ISO date |
03.course_status | Listing status of the course in this school-year | document type: listed in catalog/offerings vs supplementary not-offered list (Harvard bracketed, F15) | D | A | text vocabulary: listed, bracketed_not_offered | Vocabulary is ours. Confirm.
03.course_entry_raw | | the full entry block(s), verbatim, de-hyphenation none | L3 | A | verbatim text |
03.course_objectives_raw | | description sentences | L4 | A | verbatim text |
03.course_topics_raw | | description sentences | L4 | A | verbatim text |
03.course_student_activities_raw | | description sentences | L4 | A | verbatim text |
03.course_required_deliverables_raw | | description sentences | L4 | A | verbatim text |
03.course_special_designations_raw | | entry (e.g. "Writing intensive", "Service learning") | L4 | A | verbatim text |
03.practicum_contact_hours |  | format codes / entry | L3 | A | number |  | a scalar only when the entry states an exact number on a stated basis; blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.internship_contact_hours |  | entry | L3 | A | number |  | a scalar only when the entry states an exact number on a stated basis; blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.independent_study_hours |  | entry | L3 | A | number |  | a scalar only when the entry states an exact number on a stated basis; blank when the code gives a range (`LEC. 1-3.`, RDEV 7120 p.2068), is shared across codes (`DSL/LEC. 5.`, NURS 3840 p.2022: never copied to both), is an upper bound ("up to 20 hours per week", SLHS 8920 p.2089) or is arranged (`AAB.`); the format stays verbatim in course_format_raw and the blank reason goes to FIELD_COVERAGE (V1 G1R2-08)
03.course_workload_raw | | entry | L4 | A | verbatim text |
03.course_credit_increment_raw | | variable-credit entries "(1-3)" with stated increments | L4 | A | verbatim text |
04.link_row_type | course_membership or requirement_only | pipeline | D | A | |
04.degree_year_id | FK to 02 | derived | D | A | |
04.degree_id | FK to 02 | derived | D | A | |
04.course_year_id | FK to 03 | derived | D | A | | | filled on course_membership rows; blank on requirement_only rows (README key semantics)
04.course_id | FK to 03 | derived | D | A | | | filled on course_membership rows; blank on requirement_only rows
04.requirement_group_year_id | degree_year_id and requirement_group_id joined by a pipe character | derived | D | A | |
04.requirement_group_id | `<degree_id>:rg:<16 hex>`, documented hash of the group's source occurrence (document id, page, block, structural position, parent group id), not of the heading path, so identically headed groups stay distinct (Music Minor p.994; G1R-01) | derived | D | A | | Template hash input unknown; ours is documented, so ids will not match the template (D6).
04.source_pair_group_count | Number of groups the program-course pair belongs to | derived | D | A | | | course_membership rows only; blank on requirement_only rows
04.group_course_credits_counted | Credits listed for the course in this group | item hours or exact credit cell of a single-course selection | L3 | A | one decimal place (`3.0`, `1.5`) | Template serializes one decimal (`3.0`); we keep that and allow `1.5`. | the printed allocation for that group and course, including an exact shared credit cell when each printed choice consists of one course (Auburn p.1037); keep the group allocation on multi_group_pair_unallocated rows when stated; leave blank when unresolved (V1 G1R2-01)
04.group_relationship_types | Relationship within this group (individually_required, option_in_required_group, restricted_elective, recommended_only) | group semantics | L3 | A | |
04.group_link_basis | directly_listed, rule_derived, rule_derived_core_menu, within this group | pipeline | D | A | |
04.group_link_resolution_status | resolved, conditional, eligible_pool_incomplete, within this group | pipeline | D | A | |
04.group_membership_scope_status | single_group_pair / multi_group_pair_unallocated (Tier B allocates) | derived | D | A | |
04.course_reference_pdf_pages | Pages where the course is referenced in rule text | rule text | L3 | A | |
04.course_reference_source_block_ids | Blocks of those references | rule text | L3 | A | |
04.relationship_types | Source-pair-scoped union of relationships | derived | D | A | | | filled on course_membership rows; blank on requirement_only rows (no pair)
04.requirement_group_ids | Source-pair-scoped list of groups | derived | D | A | | | course_membership rows only; blank on requirement_only rows
04.concentration_track_applicability | Tracks the pair applies to (source-pair-scoped) | option headings | L3 | A | | | course_membership rows only (`[]` when no track); blank on requirement_only rows
04.link_basis | Source-pair-scoped union of bases | derived | D | A | | | course_membership rows only; blank on requirement_only rows
04.link_resolution_status | Source-pair-scoped union of statuses | derived | D | A | | | course_membership rows only; blank on requirement_only rows
04.required_for_all_students | 1 if required in every track, 0 if not, blank if unknown | derived | D | A | |
04.required_in_any_track | 1 if required in at least one track | derived | D | A | |
04.requirement_pdf_pages | Pages of the requirement items for the pair | layout | L3 | A | |
04.requirement_source_block_ids | Blocks of those items | layout | L3 | A | |
04.credits_counted_toward_requirements | Objects {requirement_group_id, credits} per group | derived | D | A | | | course_membership rows only; blank on requirement_only rows
04.requirement_bundle_ids | Bundle group ids the pair belongs to | group semantics | L3 | A |  |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.requirement_printed_page_labels | Printed labels of requirement_pdf_pages | labels | L3 | A | |
04.requirement_group_name | Group heading text | curriculum heading | L3 | A | text |
04.requirement_category | Category of the group | heading lexicon + L4 | L4 | A | text vocabulary: general_education, college_core, major_core, major_elective, concentration, supporting, free_elective, other | Vocabulary is ours, aligned with 02 credit columns. Confirm.
04.requirement_operator | How the group is satisfied | list structure + rule text; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | text vocabulary: all, choose_courses, choose_credits, one_of, rule_only |
04.parent_requirement_group_id | Parent group id | heading hierarchy | L3 | A | text id |
04.requirement_group_credits_min | Group minimum credits | rule text / hours column; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | number |
04.requirement_group_credits_max | Group maximum credits | rule text; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | number |
04.requirement_group_course_count_min | Minimum courses to choose | "Select two of"; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | integer |
04.requirement_group_course_count_max | Maximum courses | rule text; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | integer |
04.requirement_group_credit_unit | Unit of group credits | catalog unit | D | A | text |
04.requirement_rule_raw | Group rule sentence verbatim | rule text; tables and plans: L3 groups (groups.jsonl), prose: L4 | L4 | A | verbatim text |
04.requirement_footnote_raw | Footnote text attached to the item/group | footnotes after table (superscripts, F6) | L3 | A | verbatim text |
04.eligible_course_rule_raw | Verbatim eligibility rule ("any 3000-level ACCT") | rule text | L4 | A | verbatim text |
04.eligible_subject_prefixes | Prefixes allowed by the rule | rule text | L4 | A | JSON array of strings |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.eligible_course_level_min | Minimum course level allowed | rule text | L4 | A | integer |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.eligible_course_level_max | Maximum course level allowed | rule text | L4 | A | integer |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.eligible_course_codes | Codes named as eligible | rule text | L3 | A | JSON array of strings |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.excluded_course_codes | Codes excluded | rule text | L4 | A | JSON array of strings |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.eligible_pool_complete_flag | 1 if the listed pool is complete, 0 if open ("or approved elective"), blank if unknown | rule text | L4 | A | flag 0/1 |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.group_track_ids | Tracks the group applies to | option headings | L3 | A | JSON array of strings |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.group_track_rule_raw | Verbatim track applicability | rule text | L4 | A | verbatim text |
04.group_bundle_id | Bundle id (AND sets like lecture+lab) | generated at assembly (Phase 4): one id per AND bundle that an L3 row or an L4 group states (G2b-09) | D | A | text id |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.bundle_selection_rule_raw | Verbatim bundle rule | rule text | L4 | A | verbatim text |
04.group_course_required_flag | 1 if this course is required within the group (operator all) | operator | D | A | flag 0/1 |
04.double_counting_allowed_flag | 1/0 only when stated | rule text | L4 | A | flag 0/1 |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.double_counting_rule_raw | Verbatim double-counting rule | rule text | L4 | A | verbatim text |
04.substitution_rule_raw | Verbatim substitution rule | rule text / footnote | L4 | A | verbatim text |
04.requirement_condition_raw | Verbatim general condition (README: existing field; conditional_requirement_rule_raw for path applicability) | rule text | L4 | A | verbatim text |
04.recommended_academic_year | Year in the plan of study (1-4/5) | grid (F6) | L3 | A | integer |
04.recommended_term_number | Term order within the plan (1..n) | grid | L3 | A | integer |
04.recommended_term_label | Term label as printed ("Fall", "Spring", "Summer") | grid | L3 | A | text |
04.sequence_mandatory_flag | 1 only when stated mandatory, 0 when stated recommended, blank otherwise | grid heading text | L4 | A | flag 0/1 | Auburn grids are headed "Curriculum"/plan; no explicit "recommended" word on many. Blank is the safe default.
04.recommended_term_credits | Total hours printed for that term | grid term total | L3 | A | number |
04.group_rule_pdf_pages | Pages of the group rule | layout | L3 | A | JSON array of integers |
04.group_rule_source_block_ids | Blocks of the group rule | layout | L3 | A | JSON array of strings |
04.group_rule_resolution_status | resolved / unresolved_rule / llm_resolved / conflict | pipeline | D | A | text vocabulary | Vocabulary is ours.
04.noncourse_requirement_raw | Verbatim non-course item (exam, thesis, "Creed to Succeed") | grid/list item | L3 | A | verbatim text |
04.noncourse_requirement_type | Type of non-course item | L4 | L4 | A | text vocabulary: exam, thesis, project, internship, placeholder_course, credit_block, other | Vocabulary is ours. Wildcards like AERO 4AA0 are kept as courses (template keeps them).
04.minimum_grade_raw | | rule text ("C or better") | L4 | A | verbatim text |
04.group_subject_minimum_rule_raw | | rule text | L4 | A | verbatim text |
04.requirement_heading_raw | | heading above the item | L3 | A | verbatim text |
04.requirement_item_raw | | the item line verbatim (`AERO 4140 Aerodynamics III 3`) | L3 | A | verbatim text |
04.requirement_item_id | | `<degree_id>:ri:<hash of page, block, line, group path>` | D | A | text id |
04.requirement_item_order | Position of the item, 1-based, within its requirement table or list in reading order. Plan-of-study grids: by academic year, then term column left to right (Fall, Spring, Summer), then rows top to bottom (p.597) | position within the table/list | L3 | A | integer | |
04.requirement_group_path_raw | | heading stack | L3 | A | JSON array of strings |
04.requirement_inheritance_source |  | rule text (university core, college core) | L4 | A | text vocabulary: university, college, program, major, concentration |  | filled whenever the text states the value directly; blank only for documented ambiguity or extraction failure (group_rule_resolution_status = unresolved_rule, listed), with the verbatim rule in its raw column (V1 G1-02, G1R-05)
04.alternative_path_rule_raw | | rule text ("Option I or Option II") | L4 | A | verbatim text |
04.conditional_requirement_rule_raw | | rule text | L4 | A | verbatim text |
04.course_requirement_credits_min | | item hours ("1-3") | L3 | A | number (decimals allowed) | |
04.course_requirement_credits_max | | item hours | L3 | A | number (decimals allowed) | |
"""


def parse_spec():
    spec = {}
    for line in SPEC_TEXT.strip().splitlines():
        parts = [p.strip() for p in line.split("|")]
        parts += [""] * (8 - len(parts))
        spec[parts[0]] = dict(zip(["meaning", "source", "method", "tier", "type", "open", "null"], parts[1:8]))
    return spec


def infer(values):
    """Type and format from observed template values."""
    if not values:
        return "", ""
    if all(v in ("0", "1") for v in values):
        return "flag", "0/1" if len(set(values)) > 1 else f"only `{values[0]}` observed"
    if all(re.fullmatch(r"-?\d+", v) for v in values):
        return "integer", "digits"
    if all(re.fullmatch(r"-?\d+\.\d+|-?\d+", v) for v in values):
        return "decimal", "one decimal place (`3.0`)" if all(re.fullmatch(r"-?\d+\.\d", v) for v in values) else "decimal"
    if all(v.startswith("[") for v in values):
        items = [x for v in values[:500] for x in json.loads(v)]
        compact = all(", " not in v and '": ' not in v for v in values[:500])
        style = "compact JSON" if compact else "JSON"
        if not items:
            return "JSON array", f"{style}, only `[]` observed"
        if all(isinstance(x, int) for x in items):
            return "JSON array of integers", style
        if all(isinstance(x, str) for x in items):
            return "JSON array of strings", style
        if all(isinstance(x, dict) for x in items):
            keys = list(dict.fromkeys(k for x in items for k in x))
            return "JSON array of objects", f"{style}; keys {','.join(keys)}"
        if all(isinstance(x, (int, float)) for x in items):
            return "JSON array of numbers", style
    if all(":" in v and " " not in v for v in values):
        return "text id", "e.g. `" + values[0][:70] + "`"
    if any("\n" in v for v in values):
        return "text (verbatim, multi-line)", "line breaks kept"
    return "text", ""


def null_rule(values, nrows, typ, spec_type):
    filled = len(values)
    if filled == 0:
        if "flag" in spec_type:
            return "blank unless stated; 0 only when the catalog states the negative"
        return "blank = not stated in the source (or not extracted; FIELD_COVERAGE says which)"
    if filled == nrows:
        return "always filled"
    if typ == "flag" and set(values) == {"1"}:
        return "1 when stated, else blank (never 0)"
    return f"blank when not stated or not applicable ({filled}/{nrows} filled in template)"


def main():
    spec = parse_spec()
    with open(ROOT / "docs/COLUMN_PROFILE.csv", encoding="utf-8") as f:
        profile = list(csv.DictReader(f))
    data = {}
    for t in GRAIN:
        with open(ROOT / f"data/raw/{t}.csv", encoding="utf-8-sig", newline="") as f:
            data[t] = list(csv.DictReader(f))
    out, counts, opens, missing = [], collections.Counter(), [], []
    current = None
    for p in profile:
        t, col = p["table"], p["column"]
        if t != current:
            current = t
            out.append(f"\n## {t}.csv\n\nRow grain: {GRAIN[t]}.\n")
            out.append("| # | Column | Status | Meaning | Type / format | Null rule | Source (Auburn example) | Method | Tier |")
            out.append("|---|---|---|---|---|---|---|---|---|")
        s = spec.get(f"{t[:2]}.{col}") or spec.get(f"*.{col}")
        if not s:
            missing.append(f"{t}.{col}")
            continue
        rows = data[t]
        values = [r[col] for r in rows if r[col] != ""]
        typ, fmt = infer(values)
        if not typ:
            typ, fmt = s["type"] or "text", "proposed (template blank)"
        elif s["type"]:  # observed template format is not the limit (V1 G1-04 re-check)
            typ, fmt = f"observed {typ}", f"{fmt}; allowed: {s['type']}"
        meaning = s["meaning"] or p["readme_definition"]
        if p["readme_definition"] and s["meaning"]:
            meaning += f" (README: {p['readme_definition']})"
        status = {"populated": "pop", "retained_placeholder": "placeholder", "new_final_revision": "new"}[p["status"]]
        cell = lambda x: x.replace("|", "\\|")
        out.append(f"| {p['col_order']} | `{col}` | {status} | {cell(meaning)} | {cell(typ)}; {cell(fmt)} | {s['null'] or null_rule(values, len(rows), typ, s['type'])} | "
                   f"{cell(s['source'])} | {s['method']} | {s['tier']} |")
        counts[(t[:2], s["method"], s["tier"])] += 1
        counts[("all", s["method"], s["tier"])] += 1
        if s["open"]:
            opens.append(f"- `{t[:2]}.{col}`: {s['open']}")
    assert not missing, f"no SPEC for: {missing}"
    bad = {k for k in counts if k[1] not in ("L3", "L4", "D") or k[2] not in ("A", "B", "C")}
    assert not bad, f"bad method/tier: {bad}"
    assert sum(v for k, v in counts.items() if k[0] == "all") == 292, "expected 292 columns"

    methods, tiers = ["L3", "L4", "D"], ["A", "B", "C"]
    summary = ["| Table | " + " | ".join(f"{m}-{t}" for m in methods for t in tiers) + " | Total |",
               "|---|" + "---|" * (len(methods) * len(tiers) + 1)]
    for tbl in ["01", "02", "03", "04", "all"]:
        cells = [counts[(tbl, m, t)] for m in methods for t in tiers]
        summary.append(f"| {tbl} | " + " | ".join(str(c) for c in cells) + f" | {sum(cells)} |")
    by_method = {m: sum(counts[("all", m, t)] for t in tiers) for m in methods}
    by_tier = {t: sum(counts[("all", m, t)] for m in methods) for t in tiers}

    doc = ["# DATA DICTIONARY (292 columns)", "",
           "Generated by `qa/build_data_dictionary.py` from `docs/COLUMN_PROFILE.csv`, the template CSVs (`data/raw/`) and the hand spec in that script. "
           "Do not edit by hand; edit the spec and rerun.", "",
           "- Type / format: inferred from template values when the column is populated (observed format); otherwise proposed. Where we must allow more than the template shows (decimal credits such as 1.5, blank course ids on requirement_only rows), the spec says so; the observed format is not a limit.",
           "- Span coordinates: all char offsets are 0-based, half-open [start, end). `start/end` index the exported text; `source_start/source_end` index the text of `source_block_id` as returned by PyMuPDF `get_text(\"blocks\")` (verified by Codex at G1: AERO 4140 slice [68,228) reconstructs the description).",
           "- Method: L3 = deterministic parser or structure; L4 = LLM returns span refs or small values, code slices text verbatim; D = derived (keys, constants, config, other columns).",
           "- Tier: PLAN section 4. No evidenced column is deferred (V1 G1-02, G1R-05). A = must ship: every raw rule-text column and every structured rule value the text states directly (prefixes, levels, codes, exclusions, flags, bundle and track ids, inheritance source); blank only for documented ambiguity or extraction failure, with `group_rule_resolution_status` = unresolved_rule and the rule kept verbatim. "
           "B = work, not columns: multi-group credit allocation (pairs stay `multi_group_pair_unallocated` until allocated) and year-over-year reuse. "
           "C = columns with no expected evidence in Auburn (campus, effective dates, ...): the generic prompts still ask for them, so they fill wherever another catalog states them; FIELD_COVERAGE reports verified absent vs not extracted.",
           "- All files: UTF-8 with BOM; ids and codes as text; JSON arrays compact (no spaces), as in the template.",
           "- Provenance: 03 sub-fields are substrings of `course_entry_raw` (provenance = the entry's blocks). 01 and 02 new narrative fields have no source column in the schema; see open question P1.",
           "", "## Summary", "",
           f"By method: L3 {by_method['L3']}, L4 {by_method['L4']}, D {by_method['D']}. By tier: A {by_tier['A']}, B {by_tier['B']}, C {by_tier['C']}.", "",
           *summary, "", "## Owner-approved proposals (11-29)", "", "Each open question below was approved by the owner as proposed on 2026-11-29. They are judgment calls, so each is also listed under known blockers and loopholes in the project status.", "",
           "- P1 (all new 01/02 narrative fields): the schema has no per-field page/block column. Proposed: a sidecar `output/<catalog>/field_provenance.csv` (table, row key, column, pdf_pages, block ids, char spans). Not a column, so D6 holds. Adopted at V1 (G1-05) for all 4 tables: `evidence.csv` (D6); owner sign-off on D6 is tracked in DECISIONS.",
           *opens, *out, ""]
    (ROOT / "docs/DATA_DICTIONARY.md").write_text("\n".join(doc), encoding="utf-8")
    print("\n".join(doc[:40]))
    print(f"... {len(opens)} open questions")


if __name__ == "__main__":
    main()
