# Parity v0 (03, deterministic fields)

Run `20261130T121625_auburn-university`. Template rows 3287, ours 6603, matched by code 3284. Template-only codes: 3; ours-only codes: 3319 (the template holds only linked courses). Seed 20261129.

The template is a prior automated extraction, not ground truth: every disagreement category is adjudicated against the PDF before any claim (C3).

| Column | Compared | Agree | Agree % | Ours blank, template filled | Template blank, ours filled |
|---|---|---|---|---|---|
| `school_year_id` | 3284 | 3284 | 100.0 | 0 | 0 |
| `school_id` | 3284 | 3284 | 100.0 | 0 | 0 |
| `catalog_year` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_year_id` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_id` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_id_origin` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_code_raw` | 3284 | 3284 | 100.0 | 0 | 0 |
| `subject_prefix` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_number` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_title_raw` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_section_subject_raw` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_namespace` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_offering_college_ids` | 3241 | 3241 | 100.0 | 0 | 0 |
| `course_offering_college_names` | 3241 | 3241 | 100.0 | 0 | 0 |
| `course_offering_department_names` | 2840 | 2784 | 98.0 | 0 | 14 |
| `course_offering_unit_pdf_pages` | 3241 | 3149 | 97.2 | 0 | 0 |
| `course_offering_unit_source_block_ids` | 3241 | 3149 | 97.2 | 0 | 0 |
| `credits_min` | 3250 | 3250 | 100.0 | 0 | 0 |
| `credits_max` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_level_raw` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_numbering_source_pages` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_number_band_derived` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_format_raw` | 3250 | 3250 | 100.0 | 0 | 0 |
| `grading_basis_raw` | 182 | 182 | 100.0 | 0 | 0 |
| `repeatable_flag` | 417 | 413 | 99.0 | 0 | 4 |
| `repeatability_raw` | 417 | 405 | 97.1 | 0 | 4 |
| `maximum_repeat_credits` | 308 | 307 | 99.7 | 0 | 1 |
| `honors_flag` | 3250 | 3250 | 100.0 | 0 | 0 |
| `cross_listing_codes` | 9 | 5 | 55.6 | 0 | 4 |
| `equivalency_codes` | 0 | 0 | n/a | 0 | 0 |
| `credit_exclusion_codes` | 498 | 384 | 77.1 | 1 | 99 |
| `course_credit_relationships_raw` | 510 | 402 | 78.8 | 1 | 107 |
| `prerequisites_raw` | 1529 | 1515 | 99.1 | 2 | 0 |
| `corequisites_raw` | 90 | 90 | 100.0 | 0 | 0 |
| `restrictions_raw` | 640 | 523 | 81.7 | 45 | 39 |
| `offering_frequency_raw` | 193 | 183 | 94.8 | 9 | 1 |
| `course_pdf_pages` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_printed_page_labels` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_source_block_ids` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_source_box` | 3250 | 3250 | 100.0 | 0 | 0 |
| `course_description_raw` | 3174 | 2934 | 92.4 | 3 | 14 |
| `course_description_spans` | 3174 | 2934 | 92.4 | 3 | 14 |
| `description_observed` | 3284 | 3267 | 99.5 | 0 | 0 |
| `description_complete` | 3284 | 3242 | 98.7 | 0 | 0 |
| `description_word_count` | 3174 | 2934 | 92.4 | 3 | 14 |
| `missing_reason` | 127 | 110 | 86.6 | 14 | 3 |
| `extraction_method` | 3250 | 3250 | 100.0 | 0 | 0 |
| `ocr_used` | 3250 | 3250 | 100.0 | 0 | 0 |
| `ocr_review_required` | 3250 | 3250 | 100.0 | 0 | 0 |
| `source_block_status` | 3284 | 3284 | 100.0 | 0 | 0 |
| `review_status` | 3284 | 3284 | 100.0 | 0 | 0 |
| `course_alternate_text_pdf_pages` | 1 | 0 | 0.0 | 0 | 1 |
| `course_offering_unit_resolution` | 3250 | 3227 | 99.3 | 9 | 0 |

## Template-only codes

ARTS 3000, CADC 5610, INSY 6000

## Disagreement samples (3 per column, seeded)

- `course_offering_department_names` BATM 2110: ours `["Biosystems Engineering", "Biosystems Engineering"]` | template `["Biosystems Engineering"]`
- `course_offering_department_names` BSEN 5510: ours `["Biosystems Engineering", "Biosystems Engineering"]` | template `["Biosystems Engineering"]`
- `course_offering_department_names` ENVD 2010: ours `["School of Industrial and Graphic Design"]` | template ``
- `course_offering_unit_pdf_pages` COMM 7620: ours `[918]` | template `[918,929]`
- `course_offering_unit_pdf_pages` COMM 7010: ours `[917]` | template `[917,928]`
- `course_offering_unit_pdf_pages` CMJN 4000: ours `[913]` | template `[913,924]`
- `course_offering_unit_source_block_ids` COMM 7980: ours `["p0918:b020"]` | template `["p0918:b020","p0929:b017"]`
- `course_offering_unit_source_block_ids` COMM 7640: ours `["p0918:b009"]` | template `["p0918:b009","p0929:b006"]`
- `course_offering_unit_source_block_ids` COMM 7010: ours `["p0917:b009"]` | template `["p0917:b009","p0928:b008"]`
- `repeatable_flag` RSED 7400: ours `"1"` | template ``
- `repeatable_flag` RSED 7410: ours `"1"` | template ``
- `repeatable_flag` COUN 7520: ours `"1"` | template ``
- `repeatability_raw` DRDD 7950: ours `"1 CR; may be repeated multiple times for credit. Course may be repeated for a maximum of 6\ncredit hours."` | template `Course may be repeated for a maximum of 6
credit hours.`
- `repeatability_raw` RSED 7400: ours `"may be repeated for a maximum combined total of 6 credit hours."` | template ``
- `repeatability_raw` DRDD 8950: ours `"1 CR; may be repeated multiple times for credit. Course may be repeated for a maximum of 10\ncredit hours."` | template `Course may be repeated for a maximum of 10
credit hours.`
- `maximum_repeat_credits` WILD 3920: ours `"6"` | template ``
- `cross_listing_codes` ENTM 6700: ours `["PLPA 6700"]` | template `[]`
- `cross_listing_codes` PLPA 6700: ours `["ENTM 6700"]` | template `[]`
- `cross_listing_codes` ENTM 5700: ours `["PLPA 5700"]` | template `[]`
- `credit_exclusion_codes` RSED 6000: ours `["RSED 5000", "RSED 6006"]` | template `[]`
- `credit_exclusion_codes` PLPA 5330: ours `["ENTM 5330", "HORT 5330", "ENTM 5333", "HORT 5333", "PLPA 5333", "ENTM 6330", "HORT 6330", "PLPA 6330", "ENTM 6336", "HORT 6336", "PLPA 6336"]` | template `["ENTM 5330","ENTM 5333","ENTM 6330","ENTM 6336","HORT 5330","HORT 5333","HORT 6330","HORT 6336","PLPA 5333","PLPA 6330","PLPA 6336"]`
- `credit_exclusion_codes` FDSC 5660: ours `["BIOL 5660", "FDSC 6660", "BIOL 6660"]` | template `[]`
- `course_credit_relationships_raw` PLPA 5300: ours `"May count PLPA\n5300 or PLPA 6300 or PLPA 7300."` | template ``
- `course_credit_relationships_raw` AGEC 4000: ours `"(Credit will not be given to majors\nin AGEC, ECON, or business)."` | template ``
- `course_credit_relationships_raw` MATH 1620: ours `"Students may receive credit for only one of MATH 1620, MATH 1627, or MATH 1720."` | template ``
- `prerequisites_raw` MECH 3020: ours `"Pr. ENGR 2010."` | template `Pr. ENGR 2010.
Pr. ENGR 2010 with a grade
of C or higher.`
- `prerequisites_raw` PSYC 8990: ours `""` | template `Pr.,`
- `prerequisites_raw` COMP 2000: ours `"Pr. COMP 1000 or COMP 1003 or ENGR 1110 or\nENGR 1113."` | template `Pr. COMP 1000 or COMP 1003 or ENGR 1110 or
ENGR 1113.
Pr., COMP 1000 or higher, or ENGR 1110.`
- `restrictions_raw` CTSE 4160: ours `"Admission\nto Teacher Education. Admission to Teacher Education required."` | template `Admission to Teacher Education required.`
- `restrictions_raw` MATH 2637: ours `"Must have earned a \"C\" or better\nin MATH 1620, MATH 1623 or MATH 1627."` | template `Membership in the Honors College or Departmental
approval required.`
- `restrictions_raw` HORP 7520: ours `""` | template `Enrollment in the MS or PhD Program in Pharmaceutical
Science with Health Outcomes Research and Policy Option Introduction to the basic theories of behavior and`
- `offering_frequency_raw` CSES 5100: ours `""` | template `Fall`
- `offering_frequency_raw` FORY 7330: ours `""` | template `Fall odd years.`
- `offering_frequency_raw` SCMN 3720: ours `""` | template `Fall, Spring, Summer`
- `course_description_raw` PLPA 5300: ours `"Comprehensive review of plant-bacterial\ninteractions, including colonization, pathogenesis, symbiotic and associative nitrogen fixation, and transformation."` | template `Comprehensive review of plant-bacterial
interactions, including colonization, pathogenesis, symbiotic and associative nitrogen fixation, and transformation. May`
- `course_description_raw` FORY 7170: ours `"Interactions among the environment,\nsilvicultural practices, physiological mechanisms and tree growth. Integration of root, shoot and foliar functions and lea` | template `Interactions among the environment,
silvicultural practices, physiological mechanisms and tree growth. Integration of root, shoot and foliar functions and leaf,`
- `course_description_raw` BIOL 5800: ours `"Overview of\ncomputational approaches to biological data analysis. Additionally, students will learn basic statistical and graphical analysis."` | template `Overview of
computational approaches to biological data analysis. Additionally, students will learn basic statistical and graphical analysis. May count
either B`
- `course_description_spans` AGEC 7960: ours `[]` | template `[{"start":0,"end":93,"source_start":96,"source_end":189,"pdf_page":1758,"printed_page_label":"1758","source_block_id":"p1758:b007"}]`
- `course_description_spans` ISMN 8990: ours `[]` | template `[{"start":0,"end":84,"source_start":52,"source_end":136,"pdf_page":1957,"printed_page_label":"1957","source_block_id":"p1957:b015"}]`
- `course_description_spans` GEOL 4740: ours `[{"start": 0, "end": 198, "source_start": 37, "source_end": 235, "pdf_page": 1912, "printed_page_label": "1912", "source_block_id": "p1912:b017"}]` | template `[{"start":0,"end":239,"source_start":37,"source_end":276,"pdf_page":1912,"printed_page_label":"1912","source_block_id":"p1912:b017"}]`
- `description_observed` WILD 7990: ours `"1"` | template `0`
- `description_observed` AGEC 7960: ours `"0"` | template `1`
- `description_observed` GEOL 7990: ours `"1"` | template `0`
- `description_complete` WILD 7990: ours `"1"` | template `0`
- `description_complete` SCMN 3730: ours `"0"` | template `1`
- `description_complete` HORP 7950: ours `"1"` | template `0`
- `description_word_count` JRNL 3220: ours `"27"` | template `48`
- `description_word_count` AGEC 5090: ours `"25"` | template `33`
- `description_word_count` MATH 1617: ours `"108"` | template `118`
- `missing_reason` FORY 8990: ours `""` | template `instructional_description_absent_in_course_block`
- `missing_reason` CIVL 7990: ours `""` | template `instructional_description_absent_in_course_block`
- `missing_reason` HORP 8950: ours `""` | template `instructional_description_absent_in_course_block`
- `course_alternate_text_pdf_pages` RSOC 7700: ours `[1629]` | template `[]`
- `course_offering_unit_resolution` HONR 1017: ours `""` | template `no_scoped_listing_found`
- `course_offering_unit_resolution` ENVD 5030: ours `"matching_course_catalog_listing"` | template `multiple_department_listings`
- `course_offering_unit_resolution` ENVD 3200: ours `"matching_course_catalog_listing"` | template `multiple_department_listings`
