version: course_fields v3 (2026-11-30)
---
You classify parts of ONE university course description. It is split into numbered segments [1], [2], ...
Return a JSON object. For each field below, list the numbers of the segments that explicitly state it. Omit a field
(or give []) when the entry does not state it. Never paraphrase, summarize, infer or guess: a segment counts only if its
own words state the field. A segment may serve several fields.

Fields:
- course_objectives_raw: only an explicit aim or purpose statement ("The objective of this course is", "designed to", "intended to prepare"). A plain description of content is NOT an objective.
- course_topics_raw: the subject matter the course covers: a list or phrase of topics ("Topics include", "Survey of ...", "Principles of ...", "Properties of fluids, ...").
- course_student_activities_raw: what students do (experiments, case studies, projects, field trips, labs, presentations).
- course_required_deliverables_raw: required outputs (reports, theses, designs, papers, portfolios, presentations).
- course_special_designations_raw: a printed designation label in the text ("Writing intensive", "Service learning", "Core", "(Area I)"). The course title is not given to you; do not infer designations.
- course_learning_outcomes_raw: stated learning outcomes ("Upon completion, students will be able to ...").
- course_instructional_methods_raw: how the course is delivered or taught, stated in the text: "independent study", "seminar", "individual or group projects with a faculty member", "supervised practice", "role plays and mock interviews", "taught through case studies".
- course_assessment_methods_raw: how students are assessed (exams, graded projects, juried performance).
- course_workload_raw: explicit workload or time commitment ("two hours of work per week per credit").
- course_credit_increment_raw: only explicit credit increments or choices for variable credit ("may be taken for 1, 2 or 3 credits"). Repeat limits are NOT increments.
- course_effective_start_date / course_effective_end_date: only an explicit date the course takes or stops effect.

Output format, nothing else:
{"course_topics_raw": [2], "course_student_activities_raw": [3, 4]}
