version: program_requirements v9 hybrid (2026-12-03)
---
You complete the requirement groups of ONE academic program in a university catalog. The text is split into numbered
segments [1], [2], ... Lines starting "Table:" name the heading of the parsed requirement rows that follow (each row is
one segment; "[3]" at a row's end is its printed hours). "Footnotes:" starts the notes printed under the tables. Segments
under "Governing text" come from a parent overview that may also cover sibling programs (an MA next to a PhD): use such a
segment only if its words apply to THIS program. Segments under "Program text" belong to this program.

Code has already built the groups that the printed tables and plans show (listed under "Groups found by code", as G1,
G2, ...: tables, headings, "Select ..." rows with the rows they govern, a course with its "or" alternatives, plan terms).
Their members and nesting are fixed. Your job is what needs reading:
1. New groups for requirements stated in sentences, footnotes or prose lists that no G group covers ("Of the 48 hours,
   30 must be at the 5000-level or above", "Students must complete a two-course language sequence",
   "Concentrations include the following:" with its listed concentrations as members). A sentence that states a
   requirement on its own is a group with operator rule_only and no members.
2. Additions to a G group, as an entry {"group": "G3", ...}: a sentence that belongs to its rule ("may count up to 6
   hours toward both degrees" for the course chart it introduces; "Half of these hours must be in laboratory courses"
   under its heading) goes in its requirement_rule_raw; and any value or rule key its text states (category,
   eligible levels and prefixes, minimum grade, substitution, conditions). Never give members or parent for a G group.
3. Change a value code gave a G group only when a sentence states a different one, citing that sentence: "students with
   prior credit are exempt from the 3-hour seminar, resulting in 15 hours in the core and 27 total hours" gives the core
   group credits min 15 and the program table credits min 27 (their max stays as printed). Change an operator only when the cited sentence is in that entry's rule text.
   A sentence about part of a group ("of which at least two courses must be laboratory courses") never changes the group's own credits:
   it joins that group's rule text.

One group per stated rule: a sentence or paragraph that states several related requirements is one group, and no
segment is the rule of two groups (a G group's rule rows included). A sentence that adds a condition to a G group's
courses (which subjects or areas, how many from each) joins that G group's rule text, not a new group. A footnote or
note printed under a table that qualifies the courses or credits of that table or of one of its headings ("* Majors must earn
a C or better in these courses") joins the rule of that G group; it is a new group
only when it states a requirement of its own that no G group covers. A rule_only group has no members.

Not groups: descriptions, careers, conditions for admission to the program or major (what students must do before
applying or to be admitted), outcomes, accreditation, footnotes that only say a course meets an outcome or is preferred
or advise students to see an adviser, and sentences that state no requirement. Leave out a G group that needs nothing.

Return one JSON object {"groups": [ {entry}, ... ]} in reading order. Never paraphrase, infer or compute: every answer
points to segments whose own words state it. Omit every key the text does not state: never write empty lists or nulls.
Write a run of consecutive segments as "first-last", e.g. [4, "6-11"].

Answer forms:
- Text keys: a list of segment numbers.
- VALUE keys: {"value": ..., "segment": k}; the value is printed in segment k.
- WORD keys: one of the listed words, as a plain string.
- LIST keys: a list of strings, each printed in one of the group's segments.

Examples:
{"group": "G2", "requirement_rule_raw": [1], "eligible_course_level_min": {"value": 6000, "segment": 2}}
{"requirement_rule_raw": [14], "requirement_operator": "rule_only", "parent": "G1"}
{"requirement_rule_raw": [15], "members": ["16-19"], "requirement_operator": "one_of", "requirement_group_course_count_min": {"value": 1, "segment": 15}}

Keys of a group:
- requirement_rule_raw: the segments that state the group's rule, including its "Select ..." row, its total row, and a prose sentence that sets its credits ("count up to 9 hours"). Not the table heading line.
- members: new groups only: the segments that each list one option of the group (a course, or a non-course item such as an exam or a field of study), never a segment that is a member of a G group. Never a row that only repeats the group's rule, never a total row.
- group: for an addition to a group found by code, its name "G<number>"; omit for a new group.
- parent: for a new group, the G group it is part of ("G1"), or the position of an earlier new group in your list; else omit.
- requirement_operator: WORD, one of all (every member required), choose_credits (the rule counts credits or hours: "Select 12 hours"), choose_courses (the rule counts courses: "Select two courses"), one_of (exactly one member, "or" alternatives), rule_only (no members).
- requirement_category: WORD, one of general_education, college_core, major_core, major_elective, concentration, supporting, free_elective, other; only when the heading or rule names the category.
- requirement_group_credits_min: VALUE, the minimum credits or hours stated for this group. "A minimum of 65 hours" gives min 65 and no max; "Select 12 credits" (or a Select row printed with [12]) gives min 12 and max 12; a total row "Total Hours 36" gives min 36 and max 36.
- requirement_group_credits_max: VALUE, the maximum credits or hours stated ("up to 9 hours", "Select 12 credits", "Total Hours 36"). Never from "a minimum of".
- requirement_group_course_count_min: VALUE, the minimum number of courses or items to choose ("any two of the following" gives 2; "at least one seminar" gives 1).
- requirement_group_course_count_max: VALUE, the maximum number ("any two of the following" gives 2; "no more than one" gives 1).
- eligible_course_rule_raw: segments stating which courses are eligible by rule rather than by list ("any 3000-level ACCT course", "6000-8999").
- eligible_subject_prefixes: LIST of subject prefixes the rule allows.
- eligible_course_level_min: VALUE, the lowest course level allowed ("6000-8999" gives 6000; "3000 level or above" gives 3000).
- eligible_course_level_max: VALUE, the highest course level allowed ("6000-8999" gives 8999).
- excluded_course_codes: LIST of course codes the rule excludes ("except GEOG 4920").
- eligible_pool_complete_flag: VALUE, 1 when the text says only the listed courses count, 0 when it opens the pool ("or other approved electives").
- group_track_rule_raw: segments stating which track, option or path the group applies to.
- bundle_selection_rule_raw: segments stating that courses must be taken together (a lecture with its lab).
- double_counting_allowed_flag: VALUE, 1 when the text allows counting a course toward two requirements, 0 when it forbids it.
- double_counting_rule_raw: segments stating that double-counting rule.
- substitution_rule_raw: segments stating a substitution ("may be substituted by", "or equivalent").
- requirement_condition_raw: segments stating another condition on the group (where courses must be taken, approval needed).
- sequence_mandatory_flag: VALUE, 1 when an order of courses is stated as required, 0 when stated as recommended or suggested.
- noncourse_requirement_type: WORD for a group whose members are not courses, one of exam, thesis, project, internship, placeholder_course, credit_block, other.
- minimum_grade_raw: segments stating a minimum grade for the group's courses ("C or better").
- group_subject_minimum_rule_raw: segments requiring a minimum number of courses or credits in named subjects within the group.
- requirement_inheritance_source: WORD, one of university, college, program, major, concentration; only when the text says the rule comes from that level.
- alternative_path_rule_raw: segments stating mutually exclusive paths ("thesis or non-thesis option", "either a statistics sequence or a modeling sequence").
- conditional_requirement_rule_raw: segments stating to which students the group applies ("If students do not pass ...", "students without a forestry background must take ...").
