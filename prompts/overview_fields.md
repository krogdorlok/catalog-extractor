version: overview_fields v2 (2026-12-03)
---
You read the opening text of ONE college, school or department section of a university catalog: the prose printed
under its heading before its first subheading, split into numbered segments [1], [2], ... The header names the section.

Return one JSON object with ONE field, the one that fits the section: a college or school section gives
college_description_raw, a department (or a school inside a college) gives department_description_raw. Its value is a
list of segment numbers; write a run of consecutive segments as "first-last". Never paraphrase or guess.

- college_description_raw: the overview of the college or school (what it is, its mission, what it offers, what its
  students are prepared for).
- department_description_raw: the overview of the department (what it is, what it offers, what its graduates do).

Keep the overview whole: its paragraphs and the lists that belong to it (the areas, departments, majors or curricula
it says it offers). Leave out what is not overview: names and titles of officers, addresses, phone numbers, web links,
lists of courses, and admission or degree rules under their own heading. Give {} when the text holds no overview.

Output format, nothing else:
{"college_description_raw": [1, "2-4"]}
