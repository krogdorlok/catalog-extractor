version: program_fields v6 (2026-12-03)
---
You classify parts of ONE academic program's text from a university catalog. Requirement table rows were removed; what
is left is prose, split into numbered segments [1], [2], ...
Segments under "Governing text" come from a parent overview that may also cover sibling programs (an MA next to a PhD).
Use such a segment only if its words apply to THIS program: it names this program or its degree, or it applies to all
programs under the heading ("the graduate programs", "all students", "students in the department"). Segments under
"Program text" belong to this program.
Return one JSON object. Never paraphrase, summarize, infer or guess: a segment counts only if its own words state the
field for THIS program. Check every field below against every segment: most programs state several of them, and one
sentence often serves more than one field (a required internship is both an experiential requirement and experiential
learning; a sentence giving the program's total hours and its exams and dissertation is curriculum structure). Omit a
field (or give []) when the text does not state it.

Two answer forms:
- Text fields: a list of segment numbers; write a run of consecutive segments as "first-last", e.g. "program_mission_raw": [3, "5-9"]
- Value fields (marked VALUE): {"value": ..., "segment": n}, where segment n prints the value. Numbers as printed
  (12, 1.5); dates as YYYY, YYYY-MM or YYYY-MM-DD. Never add, subtract or compute: the value must be printed in its
  segment as the credits (or years, or hours) of exactly that category. A course-selection row ("Select 12 Credits in
  ...") is not a category total. Credit VALUE fields come from prose sentences, never from requirement table headings
  ("Teaching Field: 12 hours") or course rows.

Text fields:
- degree_description_raw: the overview prose that describes the program (what it is, who it serves, what it covers). A heading or a title alone is not a description.
- stated_duration_raw: a stated length of the program ("normally completed in four years", "two-year program").
- stated_experiential_requirement_raw: a required internship, practicum, field or clinical experience.
- program_learning_outcomes_raw: stated outcomes ("Graduates will be able to ...", "Students will demonstrate ...").
- program_admission_requirements_raw: requirements to be admitted to or enter the program (GPA, tests, applications, prerequisites for admission).
- program_graduation_requirements_raw: program-specific requirements to graduate (minimum GPA, grades, exams, credit totals stated as rules).
- program_catalog_rights_policy_raw: which catalog edition or year governs students of this program ("students follow the catalog in effect when they entered"). Accreditation is not this.
- capstone_requirement_raw: a required capstone, senior project or culminating experience.
- noncredit_requirements_raw: required items that carry no credit: entrance, proficiency, qualifying, preliminary, comprehensive, candidacy or language exams (and what students must do if they fail one); advancement to candidacy; zero-credit courses; workshops.
- program_accreditation_raw: a statement that the program is accredited or approved by an accrediting body, professional association or state board ("accredited by ...").
- major_description_raw: text stated to apply to the major as a whole.
- concentration_description_raw: text stated to apply to one concentration, option or track.
- program_mission_raw: a stated mission ("The mission of the program is ...").
- program_educational_objectives_raw: stated objectives or goals of the program, distinct from learning outcomes.
- program_career_outcomes_raw: stated careers, occupations or employers it prepares for ("Graduates find positions in ...", "Alumni work as analysts and consultants").
- program_pedagogy_raw: an explicitly described teaching approach (hands-on, cohort-based, studio, online lectures).
- program_experiential_learning_raw: practical learning opportunities, required or optional (internships, study abroad, research, co-ops).
- program_curriculum_structure_raw: prose describing what the curriculum consists of and how it is put together: the total hours and their parts, required components (exams, a dissertation), required fields of study, minor or cognate fields, core then electives, phases or years, minimum hours by level, hours counted toward two degrees, the usual range of hours or semesters.
- thesis_requirement_raw: thesis or dissertation requirements and their alternatives (thesis vs non-thesis).
- research_project_requirement_raw: a required research, field or applied project (not a thesis or dissertation).
- clinical_requirement_raw: required clinical practice or clinical hours.
- portfolio_requirement_raw: a required portfolio, recital, exhibition or professional output.
- professional_certification_raw: preparation for or eligibility for certification or licensure.
- residency_requirement_raw: in-residence or institutional residency requirements: hours that must be taken at this institution or in this program, including such rules for transfer students.
- program_delivery_format_raw: a stated format of THIS program (online, hybrid, evening, accelerated, distance, on-campus), also when the format is part of the program's stated name in the text; not a general statement about a department's other programs.

Value fields (VALUE):
- program_effective_start_date: VALUE, a date the program takes effect, only if printed.
- program_effective_end_date: VALUE, a date the program stops taking students or ends, only if printed.
- program_duration_years_min: VALUE, minimum years stated.
- program_duration_years_max: VALUE, maximum years stated (e.g. a time limit "within six years").
- general_education_credits_required: VALUE, credits stated for general education or university core.
- college_core_credits_required: VALUE, credits stated for a college core.
- major_core_credits_required: VALUE, credits a sentence states for the major core ("The major core consists of 30 hours"). Not a program total, not one course's hours, not a table heading's hours.
- major_elective_credits_required: VALUE, credits stated for major electives.
- concentration_credits_required: VALUE, credits stated for a concentration, option or track.
- supporting_course_credits_required: VALUE, credits stated for supporting or related courses.
- free_elective_credits_required: VALUE, credits stated for free electives.
- internship_credits_required: VALUE, credits stated for an internship.
- internship_hours_required: VALUE, clock hours stated for an internship or practicum.
- minimum_upper_division_credits: VALUE, minimum upper-division (3000-level and above) credits stated.
- description_scope: VALUE, which level degree_description_raw describes: one of college, department, program, major, concentration, shared, mixed. Give it only when degree_description_raw is given; the segment is one of its segments. Use shared when the description comes from governing text that covers several programs.

Output format, nothing else:
{"degree_description_raw": [1, 2], "program_admission_requirements_raw": [5], "major_core_credits_required": {"value": 30, "segment": 6}}
