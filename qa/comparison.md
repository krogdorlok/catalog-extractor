# Flash vs plus on dev gold units

Same units, prompts and validators; real-time; cost = first billed $ per run (usage.jsonl). Reports the trade-off only (D5): production stays on qwen3.7-flash.

## course
- flash: $0.000266 for 12 units (runs/20261203T193657_dev_course_fields_v3_qwen3.7-flash_cmp)
  - overall recall 21/22, precision 21/22
- plus: $0.002453 for 12 units (runs/20261203T193457_dev_course_fields_v3_qwen3.7-plus_cmp)
  - overall recall 19/22, precision 19/20

## program
- flash: $0.000893 for 4 units (runs/20261203T193710_dev_program_fields_v6_qwen3.7-flash_cmp)
  - overall recall 21/38, precision 21/28
- plus: $0.006063 for 4 units (runs/20261203T193518_dev_program_fields_v6_qwen3.7-plus_cmp)
  - overall recall 20/38, precision 20/23

## requirements
- flash: $0.011175 for 4 units (runs/20261203T193711_dev_program_requirements_v9_qwen3.7-flash_cmp)
  - memberships: recall 55/56, precision 55/55
  - groups: recall 67/73, precision 67/75 (our groups matched to a gold group)
  - operator: 62/67 on matched groups
  - credits_min: 48/52 on matched groups
  - credits_max: 51/52 on matched groups
- plus: $0.019821 for 4 units (runs/20261203T193541_dev_program_requirements_v9_qwen3.7-plus_cmp)
  - memberships: recall 55/56, precision 55/55
  - groups: recall 64/73, precision 64/71 (our groups matched to a gold group)
  - operator: 59/64 on matched groups
  - credits_min: 48/52 on matched groups
  - credits_max: 51/52 on matched groups

## overview
- flash: $0.000838 for 7 units (runs/20261203T193712_dev_overview_fields_v2_qwen3.7-flash_cmp)
  - total college_description_raw: recall 363/413, precision 363/363
  - total department_description_raw: recall 191/215, precision 191/199
- plus: $0.008977 for 7 units (runs/20261203T193629_dev_overview_fields_v2_qwen3.7-plus_cmp)
  - total college_description_raw: recall 413/413, precision 413/601
  - total department_description_raw: recall 186/215, precision 186/230

## university
- flash: $0.007004 for 12 units (runs/20261203T193713_dev_university_fields_v2_qwen3.7-flash_cmp)
  - academic_calendar_system: match
  - catalog_rights_policy_raw: words: recall 16/213, precision 16/28
  - catalog_rights_policy_source: set: 0/8 gold found, 0/1 ours in gold
  - catalog_scope_raw: words: recall 27/27, precision 27/36
  - institution_alternate_names: set: 0/5 gold found, 0/1 ours in gold
  - institution_campus_name: words: recall 0/4, precision 0/0
  - university_description_raw: words: recall 47/125, precision 47/200
  - university_experiential_education_raw: words: recall 574/675, precision 574/581
  - university_learning_outcomes_raw: words: recall 0/87, precision 0/0
- plus: $0.076115 for 12 units (runs/20261203T193644_dev_university_fields_v2_qwen3.7-plus_cmp)
  - academic_calendar_system: match
  - catalog_rights_policy_raw: words: recall 108/213, precision 108/134
  - catalog_rights_policy_source: set: 2/8 gold found, 2/4 ours in gold
  - catalog_scope_raw: words: recall 27/27, precision 27/161
  - institution_alternate_names: set: 3/5 gold found, 3/5 ours in gold
  - institution_campus_name: words: recall 4/4, precision 4/6
  - university_description_raw: words: recall 125/125, precision 125/307
  - university_experiential_education_raw: words: recall 204/675, precision 204/224
  - university_learning_outcomes_raw: words: recall 53/87, precision 53/88
