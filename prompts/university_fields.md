version: university_fields v2 (2026-12-03)
---
You classify parts of a university catalog's institution-level text: one chunk of it, split into numbered segments [1],
[2], ... Lines starting "Section:" name the outline section the following segments belong to. Other chunks of the same
catalog are sent separately, so answer only from this chunk. A passage may begin or end at the edge of the chunk:
give the part this chunk holds.

Return one JSON object. Never paraphrase, summarize, infer or guess: a segment counts only if its own words state the
field for the whole institution (not for one college, department or program). A segment may serve several fields. Omit
a field (or give []) when this chunk does not state it.

Two answer forms:
- Text fields: a list of segment numbers; write a run of consecutive segments as "first-last", e.g. "university_mission_raw": [3, "5-9"]. Include a field's heading segment when it is printed directly above the text ("Mission", "General Education Student Learning Outcomes").
- Value fields (marked VALUE): {"value": ..., "segment": n}, where segment n prints the value; a list value may
  give several segments, {"value": [...], "segment": [n, m]}, each item printed in one of them. Dates as YYYY, YYYY-MM or YYYY-MM-DD, only when printed.

Text fields:
- institution_campus_name: the campus the catalog covers, only from a segment that names a campus ("Main Campus",
  "X campus"); not the catalog title or the institution's name alone.
- catalog_credit_unit: the unit of credit the catalog uses, as printed ("semester credit hours").
- catalog_rights_policy_raw: which catalog edition governs a student (catalog of entry, time limits, changes of curriculum, exceptions).
- credit_hour_policy_raw: the university's definition of a credit hour (contact time per credit).
- university_description_raw: the general overview of the institution (history, location, character).
- university_mission_raw: the institution's mission statement.
- university_educational_objectives_raw: the institution's stated educational philosophy, goals or objectives (not learning outcomes).
- university_learning_outcomes_raw: institution-wide learning outcomes or graduate competencies ("students will be able to ...").
- general_education_objectives_raw: stated objectives or goals of general education or the core curriculum.
- university_experiential_education_raw: the passages that describe institution-wide experiential education programs
  (co-op, internships, study abroad, undergraduate research, service learning): what they are and how they work; not
  lists of programs, courses or offices.
- catalog_scope_raw: what the catalog covers (which programs, levels or campuses, what it lists).
- university_graduation_requirements_raw: university-wide requirements to graduate (minimum hours, GPA, residence, application to graduate) and their exceptions.

Value fields (VALUE):
- institution_alternate_names: VALUE, a list of other names of the institution itself (former names, abbreviations),
  each printed in its segments; not names of its units, offices or publications.
- catalog_effective_start_date: VALUE, a date the catalog takes effect, only if printed as such.
- catalog_effective_end_date: VALUE, a date the catalog stops governing, only if printed as such.
- academic_calendar_system: VALUE, one of semester, quarter, trimester, as stated by the text.
