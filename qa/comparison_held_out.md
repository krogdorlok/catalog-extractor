# Flash vs plus on held_out gold units

Same units, prompts and validators; real-time; cost = first billed $ per run (usage.jsonl). Reports the trade-off only (D5): production stays on qwen3.7-flash.

## course
- flash: $0.000501 for 22 units (runs/20261204T093644_held_out_course_fields_v3_qwen3.7-flash_final)
  - overall recall 29/38, precision 29/41
- plus: $0.004473 for 22 units (runs/20261204T093751_held_out_course_fields_v3_qwen3.7-plus_final)
  - overall recall 27/38, precision 27/33

## program
- flash: $0.000536 for 6 units (runs/20261204T093707_held_out_program_fields_v6_qwen3.7-flash_final)
  - overall recall 10/56, precision 10/21
- plus: $0.004492 for 6 units (runs/20261204T093826_held_out_program_fields_v6_qwen3.7-plus_final)
  - overall recall 15/56, precision 15/24

## requirements
- flash: $0.001927 for 6 units (runs/20261204T093720_held_out_program_requirements_v9_qwen3.7-flash_final)
  - memberships: recall 165/178, precision 165/165
  - groups: recall 31/49, precision 31/38 (our groups matched to a gold group)
  - operator: 28/31 on matched groups
  - credits_min: 27/27 on matched groups
  - credits_max: 26/26 on matched groups
- plus: $0.006298 for 6 units (runs/20261204T093851_held_out_program_requirements_v9_qwen3.7-plus_final)
  - memberships: recall 165/178, precision 165/165
  - groups: recall 34/49, precision 34/40 (our groups matched to a gold group)
  - operator: 32/34 on matched groups
  - credits_min: 27/27 on matched groups
  - credits_max: 26/26 on matched groups

## overview
- flash: $0.000700 for 8 units (runs/20261204T093743_held_out_overview_fields_v2_qwen3.7-flash_final)
  - total college_description_raw: recall 547/573, precision 547/547
  - total department_description_raw: recall 285/285, precision 285/285
- plus: $0.007529 for 8 units (runs/20261204T093919_held_out_overview_fields_v2_qwen3.7-plus_final)
  - total college_description_raw: recall 550/573, precision 550/886
  - total department_description_raw: recall 285/285, precision 285/470

## university
- flash: $0.006618 for 12 units (runs/20261204T093750_held_out_university_fields_v2_qwen3.7-flash_final)
  - catalog_credit_unit: words: recall 0/2, precision 0/0
  - catalog_effective_end_date: match
  - catalog_effective_start_date: match
  - credit_hour_policy_raw: words: recall 6/38, precision 6/20
  - general_education_objectives_raw: words: recall 54/54, precision 54/130
  - university_educational_objectives_raw: words: recall 0/225, precision 0/0
  - university_graduation_requirements_raw: words: recall 116/1294, precision 116/116
  - university_mission_raw: words: recall 26/26, precision 26/303
- plus: $0.079978 for 12 units (runs/20261204T093937_held_out_university_fields_v2_qwen3.7-plus_final)
  - catalog_credit_unit: words: recall 1/2, precision 1/9
  - catalog_effective_end_date: match
  - catalog_effective_start_date: differs
  - credit_hour_policy_raw: words: recall 9/38, precision 9/53
  - general_education_objectives_raw: words: recall 54/54, precision 54/157
  - university_educational_objectives_raw: words: recall 8/225, precision 8/19
  - university_graduation_requirements_raw: words: recall 328/1294, precision 328/392
  - university_mission_raw: words: recall 26/26, precision 26/273
