# Auburn held-out gold on assembled tables

Export before the program-field labelling pass (same deterministic run and model runs, without the blocks run; built with the same code as the after build, so it differs from the 12-07 export where the profile changed since, e.g. `contact_hours_period`). Gold and split from `qa/gold/gold.json`, `qa/gold/sample.json` and `qa/gold/REVIEW.md`.
All measured proportions carry Wilson 95% intervals. Cells cluster within courses and programs. Raw text
uses the existing gold overlap rule for positive recall and precision, with whitespace-normalized
exact boundaries shown separately. Numeric values and flags require equality. Blank agreement uses gold blanks as its denominator.

## C4 field accuracy

C4 remains failed under the frozen evaluation. The university sample covers the held-out annotated fields.
The PDF review of all university fields is a separate check.

| Table | Field | Positive recall | Overlap/value precision | Blank agreement | Exact on positives | Evidence |
|---|---|---|---|---|---|---|
| 01 | `catalog_credit_unit` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | insufficient |
| 01 | `catalog_effective_end_date` | 0/0 (n/a) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | untested |
| 01 | `catalog_effective_start_date` | 0/0 (n/a) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | untested |
| 01 | `catalog_title_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | insufficient |
| 01 | `course_numbering_policy_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `credit_hour_policy_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `general_education_objectives_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `institution_country` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `university_core_requirements_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | insufficient |
| 01 | `university_educational_objectives_raw` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `university_graduation_requirements_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 01 | `university_mission_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `capstone_requirement_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `college_description_raw` | 5/6 (83.3% [43.6, 97.0]) | 5/5 (100.0% [56.6, 100.0]) | 0/0 (n/a) | 4/6 (66.7% [30.0, 90.3]) | scored |
| 02 | `concentration_description_raw` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 0/0 (n/a) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 02 | `concentration_name_raw` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 0/0 (n/a) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 02 | `degree_description_raw` | 3/5 (60.0% [23.1, 88.2]) | 3/3 (100.0% [43.8, 100.0]) | 0/0 (n/a) | 1/5 (20.0% [3.6, 62.4]) | scored |
| 02 | `department_description_raw` | 3/3 (100.0% [43.8, 100.0]) | 3/3 (100.0% [43.8, 100.0]) | 0/0 (n/a) | 3/3 (100.0% [43.8, 100.0]) | scored |
| 02 | `description_scope` | 2/5 (40.0% [11.8, 76.9]) | 2/3 (66.7% [20.8, 93.9]) | 0/0 (n/a) | 2/5 (40.0% [11.8, 76.9]) | scored |
| 02 | `description_source_heading_raw` | 3/5 (60.0% [23.1, 88.2]) | 3/3 (100.0% [43.8, 100.0]) | 0/0 (n/a) | 3/5 (60.0% [23.1, 88.2]) | scored |
| 02 | `major_description_raw` | 0/4 (0.0% [0.0, 49.0]) | 0/2 (0.0% [0.0, 65.8]) | 1/1 (100.0% [20.7, 100.0]) | 0/4 (0.0% [0.0, 49.0]) | scored |
| 02 | `major_elective_credits_required` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `major_name_raw` | 2/4 (50.0% [15.0, 85.0]) | 2/2 (100.0% [34.2, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 2/4 (50.0% [15.0, 85.0]) | scored |
| 02 | `noncredit_requirements_raw` | 0/3 (0.0% [0.0, 56.2]) | 0/0 (n/a) | 0/0 (n/a) | 0/3 (0.0% [0.0, 56.2]) | scored |
| 02 | `portfolio_requirement_raw` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `program_accreditation_raw` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `program_admission_requirements_raw` | 2/4 (50.0% [15.0, 85.0]) | 2/2 (100.0% [34.2, 100.0]) | 0/0 (n/a) | 2/4 (50.0% [15.0, 85.0]) | scored |
| 02 | `program_career_outcomes_raw` | 0/3 (0.0% [0.0, 56.2]) | 0/0 (n/a) | 0/0 (n/a) | 0/3 (0.0% [0.0, 56.2]) | scored |
| 02 | `program_curriculum_structure_raw` | 1/4 (25.0% [4.6, 69.9]) | 1/3 (33.3% [6.1, 79.2]) | 0/1 (0.0% [0.0, 79.3]) | 1/4 (25.0% [4.6, 69.9]) | scored |
| 02 | `program_duration_years_max` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 0/0 (n/a) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 02 | `program_duration_years_min` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 0/0 (n/a) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 02 | `program_educational_objectives_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | insufficient |
| 02 | `program_experiential_learning_raw` | 0/5 (0.0% [-0.0, 43.4]) | 0/0 (n/a) | 0/0 (n/a) | 0/5 (0.0% [-0.0, 43.4]) | scored |
| 02 | `program_graduation_requirements_raw` | 1/6 (16.7% [3.0, 56.4]) | 1/3 (33.3% [6.1, 79.2]) | 0/0 (n/a) | 0/6 (0.0% [0.0, 39.0]) | scored |
| 02 | `program_learning_outcomes_raw` | 1/2 (50.0% [9.5, 90.5]) | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 1/2 (50.0% [9.5, 90.5]) | insufficient |
| 02 | `program_pedagogy_raw` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 2/2 (100.0% [34.2, 100.0]) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 02 | `program_record_type` | 4/6 (66.7% [30.0, 90.3]) | 4/6 (66.7% [30.0, 90.3]) | 0/0 (n/a) | 4/6 (66.7% [30.0, 90.3]) | scored |
| 02 | `program_requirements_footnotes_raw` | 2/3 (66.7% [20.8, 93.9]) | 2/2 (100.0% [34.2, 100.0]) | 0/0 (n/a) | 1/3 (33.3% [6.1, 79.2]) | scored |
| 02 | `program_requirements_raw` | 6/6 (100.0% [61.0, 100.0]) | 6/6 (100.0% [61.0, 100.0]) | 0/0 (n/a) | 1/6 (16.7% [3.0, 56.4]) | scored |
| 02 | `research_project_requirement_raw` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `thesis_requirement_raw` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 02 | `total_required_credits_max` | 4/6 (66.7% [30.0, 90.3]) | 4/4 (100.0% [51.0, 100.0]) | 0/0 (n/a) | 4/6 (66.7% [30.0, 90.3]) | scored |
| 02 | `total_required_credits_min` | 4/6 (66.7% [30.0, 90.3]) | 4/4 (100.0% [51.0, 100.0]) | 0/0 (n/a) | 4/6 (66.7% [30.0, 90.3]) | scored |
| 03 | `contact_hours_period` | 16/17 (94.1% [73.0, 99.0]) | 16/16 (100.0% [80.6, 100.0]) | 0/0 (n/a) | 16/17 (94.1% [73.0, 99.0]) | scored |
| 03 | `course_credit_unit` | 13/25 (52.0% [33.5, 70.0]) | 13/25 (52.0% [33.5, 70.0]) | 0/0 (n/a) | 13/25 (52.0% [33.5, 70.0]) | scored |
| 03 | `course_description_raw` | 22/22 (100.0% [85.1, 100.0]) | 22/22 (100.0% [85.1, 100.0]) | 0/0 (n/a) | 18/22 (81.8% [61.5, 92.7]) | scored |
| 03 | `course_entry_raw` | 25/25 (100.0% [86.7, 100.0]) | 25/25 (100.0% [86.7, 100.0]) | 0/0 (n/a) | 25/25 (100.0% [86.7, 100.0]) | scored |
| 03 | `course_format_raw` | 25/25 (100.0% [86.7, 100.0]) | 25/25 (100.0% [86.7, 100.0]) | 0/0 (n/a) | 25/25 (100.0% [86.7, 100.0]) | scored |
| 03 | `course_instructional_methods_raw` | 4/8 (50.0% [21.5, 78.5]) | 4/4 (100.0% [51.0, 100.0]) | 0/0 (n/a) | 3/8 (37.5% [13.7, 69.4]) | scored |
| 03 | `course_learning_outcomes_raw` | 0/2 (0.0% [0.0, 65.8]) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | 0/2 (0.0% [0.0, 65.8]) | insufficient |
| 03 | `course_objectives_raw` | 4/5 (80.0% [37.6, 96.4]) | 4/7 (57.1% [25.0, 84.2]) | 0/2 (0.0% [0.0, 65.8]) | 4/5 (80.0% [37.6, 96.4]) | scored |
| 03 | `course_special_designations_raw` | 1/1 (100.0% [20.7, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 0/0 (n/a) | 1/1 (100.0% [20.7, 100.0]) | insufficient |
| 03 | `course_student_activities_raw` | 5/7 (71.4% [35.9, 91.8]) | 5/5 (100.0% [56.6, 100.0]) | 2/2 (100.0% [34.2, 100.0]) | 5/7 (71.4% [35.9, 91.8]) | scored |
| 03 | `course_topics_raw` | 15/15 (100.0% [79.6, 100.0]) | 15/15 (100.0% [79.6, 100.0]) | 0/0 (n/a) | 11/15 (73.3% [48.0, 89.1]) | scored |
| 03 | `lab_contact_hours` | 4/4 (100.0% [51.0, 100.0]) | 4/4 (100.0% [51.0, 100.0]) | 0/0 (n/a) | 4/4 (100.0% [51.0, 100.0]) | scored |
| 03 | `lecture_contact_hours` | 15/15 (100.0% [79.6, 100.0]) | 15/15 (100.0% [79.6, 100.0]) | 0/0 (n/a) | 15/15 (100.0% [79.6, 100.0]) | scored |
| 03 | `other_contact_hours` | 0/1 (0.0% [0.0, 79.3]) | 0/0 (n/a) | 0/0 (n/a) | 0/1 (0.0% [0.0, 79.3]) | insufficient |
| 03 | `prerequisites_raw` | 7/7 (100.0% [64.6, 100.0]) | 7/7 (100.0% [64.6, 100.0]) | 1/1 (100.0% [20.7, 100.0]) | 7/7 (100.0% [64.6, 100.0]) | scored |
| 03 | `repeatability_raw` | 8/8 (100.0% [67.6, 100.0]) | 8/8 (100.0% [67.6, 100.0]) | 0/0 (n/a) | 7/8 (87.5% [52.9, 97.8]) | scored |
| 03 | `restrictions_raw` | 4/7 (57.1% [25.0, 84.2]) | 4/4 (100.0% [51.0, 100.0]) | 0/0 (n/a) | 4/7 (57.1% [25.0, 84.2]) | scored |

Whole-program agreement across all annotated cells was 0/6 (0.0% [0.0, 39.0]).

Table totals (every field of the table summed, including fields marked insufficient above):

| Table | Positive recall | Overlap/value precision | Blank agreement | Exact on positives | Records fully correct |
|---|---|---|---|---|---|
| 01 | 8/10 (80.0% [49.0, 94.3]) | 8/8 (100.0% [67.6, 100.0]) | 2/2 (100.0% [34.2, 100.0]) | 3/10 (30.0% [10.8, 60.3]) | 0/1 |
| 02 | 45/103 (43.7% [34.5, 53.3]) | 45/54 (83.3% [71.3, 91.0]) | 6/7 (85.7% [48.7, 97.4]) | 34/103 (33.0% [24.7, 42.6]) | 0/6 |
| 03 | 168/194 (86.6% [81.1, 90.7]) | 168/183 (91.8% [86.9, 95.0]) | 4/6 (66.7% [30.0, 90.3]) | 158/194 (81.4% [75.4, 86.3]) | 10/25 |

## C5 requirement structure

C5 remains failed. This score compares the assembled rows to the same signed gold.
Membership scoring follows the gold scope. The institutional core menu is scored as a slot.
Group and item precision here measures alignment to gold; an additional occurrence can
be a separately printed rule requiring PDF disposition.

| Measure | Score |
|---|---|
| Distinct course membership recall | 168/178 (94.4% [90.0, 96.9]) |
| Distinct course membership precision | 168/168 (100.0% [97.8, 100.0]) |
| Group recall | 37/49 (75.5% [61.9, 85.4]) |
| Group precision | 37/58 (63.8% [50.9, 74.9]) |
| Item occurrence recall in matched group | 196/207 (94.7% [90.7, 97.0]) |
| Item occurrence recall anywhere in the program | 196/207 (94.7% [90.7, 97.0]) |
| Item occurrence precision | 196/197 (99.5% [97.2, 99.9]) |
| Course-free item recall | 30/30 (100.0% [88.6, 100.0]) |
| Rule text recall | 11/25 (44.0% [26.7, 62.9]) |
| Rule text precision | 11/18 (61.1% [38.6, 79.7]) |
| Operator | 34/37 (91.9% [78.7, 97.2]) |
| Credits min | 32/32 (100.0% [89.3, 100.0]) |
| Credits max | 31/31 (100.0% [89.0, 100.0]) |
| Count min | 1/1 (100.0% [20.7, 100.0]) |
| Count max | 1/1 (100.0% [20.7, 100.0]) |
