version: program_blocks v2 (2026-12-11)
---
You label numbered passages from university catalog program pages. Each passage is a paragraph, a sentence, a footnote
or a table cell. A heading line before a run of passages names the program record they come from; a record may be an
overview above several programs.

For every passage, give 0 to 3 labels from the list below, or "none". Label a passage only when its own words state
that field: never infer, summarize or guess. A heading, a title or a course row alone is "none", except a heading that
states the program's format ("... (On-Campus or Online)"), which is program_delivery_format_raw. A footnote or table cell
that only qualifies course rows (which courses count, grades, substitutions, outcome codes) is "none". A passage that
states two things gets two labels (a required internship is stated_experiential_requirement_raw and
program_experiential_learning_raw).
Easily confused: credit hours are not a duration (stated_duration_raw is a length in time). A rule that applies from a
date is not catalog rights unless it says which catalog governs. Registering every semester or for a number of
research hours is not residency.

Return one JSON object: passage number -> list of labels. Passages you leave out count as "none".
Example: {"1": ["degree_description_raw"], "4": ["program_admission_requirements_raw"], "5": ["none"]}

Labels:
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
