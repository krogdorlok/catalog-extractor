# Prompt log

Every prompt change with its before and after scores. Until the owner's gold exists (qa/gold/gold.json), scores are against the Codex pre-extraction and are PROVISIONAL: they steer prompt work and never count toward a pass bar.

## course_fields (03 course sub-fields), qwen/qwen3.7-flash, 15 dev courses

Source: qa/l4_dev_scores_provisional.txt (written by qa/score_l4.py; every reference unit scored, skipped units count as blank).

| Version | Change | Recall | Precision | Billed |
|---|---|---|---|---|
| v1 | segment references over the full entry text | 18/24 | 18/36 | $0.00053 |
| v2 | objectives need an explicit aim; designations never inferred from the title; unit text starts after the format code | 17/24 | 17/27 | $0.00031 |
| v3 | unit text is the description only (deterministic clauses no longer sent, so repeat limits stop reading as credit increments); instructional methods list delivery forms; D17 skips courses with no description | 17/24 | 17/21 | $0.00030 |

Open on v3 (provisional): topics 9/12, student activities 2/4, required deliverables 0/1. Two reference positives sit on courses with no description (D17 skip), so they are recall misses measured, not hidden. Next: rescore on the owner's gold before any further tuning.

## program_fields (02 program narrative fields), qwen/qwen3.7-flash, 4 dev programs

Source: qa/l4_dev_program_scores_provisional.txt. College and department overviews are a separate shared unit (not scored here).

| Version | Change | Recall | Precision | Billed |
|---|---|---|---|---|
| v1 | program prose only (table rows removed) | 6/39 | 6/12 | $0.00081 |
| v2 | adds the governing parent overview, labelled; heading never a description; no computed numbers | 7/39 | 7/10 | $0.00449 (1 unit truncated at 600 output tokens, escalated twice) |
| v3 | segment runs "a-b"; output cap 1,500; sharper noncredit, career, structure fields | 13/39 | 13/26 | $0.00060 |
| v4 | catalog rights vs accreditation; credit values only from prose sentences | 12/39 | 12/21 | $0.00057 |
| v4 + evidence guard | a credit value's segment must name its category (profile l4_value_evidence) | 11/39 | 11/18 | $0.00551 (guard failures retried and escalated; History — PhD failed as a unit) |
| v4 + guard + D16 amended | a value failing its content check after the retry is dropped, the unit kept | 12/39 | 12/23 | $0.00081 (0 errors, 0 escalations; 2 values dropped) |

Before the amendment: the guard is right on the values it rejects (43 = level minimum, 9 = double-counted hours, 12 = table heading) but failing the whole unit for one value is costly and loses the unit (owner question on per-field drop). Recall misses are mostly text outside the unit (school overviews, requirement table rows): the shared overview unit and V3G2a-04.

program_fields v6 (M4, 2026-12-03, temperature 0, owner approved the prompt change only): general definitions for the categories v4 missed (curriculum structure, accreditation or state approval, field projects, entrance exams, residency incl. transfer rules, delivery format), check every field, neutral examples (v4's career example quoted a dev sentence; removed). Dev recall 21/38, precision 21/28 (v4: 15/38, 15/22); billed $0.000893 (qa/l4_dev_program_scores_gold_v6.txt). Bar proposed 22/38: missed by one; owner 12-03: v6 accepted, move on. Still missed: experiential learning 0/3 (2 in course rows, not in the unit), delivery format 0/2, careers 0/1.

## Temperature 0 (owner 12-03)
Identical requests gave different dev scores at the provider default (program_requirements v3: group recall 53/73, then 50/73). From 12-03 every L4 request sends temperature 0 (config/pricing.yaml). Baselines rerun at temperature 0, owner gold, dev:
- course_fields v3: recall 21/22, precision 21/22 (was 18/22, 18/21 at the default; qa/l4_dev_scores_gold.txt; runs/20261203T015951_dev_course_fields_v3_qwen3.7-flash_t0), $0.000275.
- program_fields v4: recall 15/38, precision 15/22 (was 16/38, 16/23; qa/l4_dev_program_scores_gold.txt; runs/20261203T020004_dev_program_fields_v4_qwen3.7-flash_t0), $0.000675.

## program_requirements (04 groups: PLAN 3a merged with the group semantics; hybrid from v7, owner 12-03), qwen/qwen3.7-flash, 4 dev programs
Unit: L3 table rows, rules and footnotes as segments (grid rows stay L3), plus the prose no L3 item used from the program and its governing parents. Scorer: qa/score_04.py (owner gold; fixes patch the Codex value; L3 grid terms count as our groups with their printed term totals). Memberships count L3 rows plus L4 prose members.

| Version | Change | Groups recall | Groups precision | Operator | Credits min / max | Memberships | Billed |
|---|---|---|---|---|---|---|---|
| req_text v1 | prose only, own blocks plus governing parent (V2 unit) | not scored (superseded before the scorer) | | | | | $0.000507 |
| v1 | merged unit, flat 2,500-token cap | 48/73 | 32/66 | 26/48 | 12/36, 11/35 | 54/56, 54/54 | $0.001814 |
| v2 | footnotes labelled; standalone total is the program group; choose_credits vs choose_courses; rule and members never overlap (validator) | 41/73 | 29/52 | 34/41 | 19/28, 22/28 | 54/56, 54/56 | $0.012730 (cap cut one unit, 2 escalations) then $0.001256 with the cap sized per unit (25 x segments, 1,000-8,000) |
| v3 | rule_only groups have no members; a total belongs to its table only; admission conditions are not groups | 53/73, then 50/73 at the default temperature | 36/59, 28/57 | 38/53, 28/50 | 18/37, 19/37 | 54/56, 54/54 | $0.002027, $0.005016 (rule/member overlap now resolved by code: members win, recorded) |
| v3, temperature 0 | same prompt | 30/73 (Social Science Education lost: list format, then a plus content failure) | 28/41 | 27/30 | 13/15, 14/15 | 54/56, 54/54 | $0.015231 |
| v4, temperature 0 | example group; LIST keys as plain strings checked against the group's segments; invalid parent dropped, recorded | 53/73 | 30/60 | 34/53 | 20/42, 21/43 | 54/56, 54/54 | $0.004420 (History — PhD lost: a bare flag escalated, then a plus content failure) |

| v4, D16 amended 12-03 | same prompt; bad optional values dropped on the retry and the escalation | 59/73 | 36/88 | 32/59 | 16/45, 16/44 | 54/56, 54/54 | $0.005919 |
| v4 rescored | verbatim fix (a row's printed hours are shown to the model but never sliced); scorer ranks matches by shared members, then rule text | 59/73 | 35/88 | 36/59 | 16/45, 16/44 | 54/56, 54/54 | (no new calls) |
| v5 | a Select row is always the rule; credits from Select and total rows | 53/73 | 35/111 | 46/53 | 28/39, 31/39 | 54/56, 54/56 | $0.001659 (0 escalations; qa/l4_dev_requirements_scores_gold_v5.txt) |
| v6 | one group per stated rule; one group per table, its prose total joins the rule | 60/73 | 38/99 | 34/60 | 20/45, 21/45 | 54/56, 54/54 | $0.002073 (qa/l4_dev_requirements_scores_gold.txt) |
| v6 rescored one-to-one (12-03) | scorer: one of our groups matches at most one gold group | 57/73 | 57/99 | 35/57 | 20/42, 21/42 | 54/56, 54/54 | (no new calls; qa/l3_groups_scores_gold.txt) |
| L3 groups only (M3a) | no call: tables, headings, Select rows, alternatives, plan terms built by code | 59/73 | 59/60 | 57/59 | 48/52, 51/52 | 55/56, 55/55 | $0 (qa/l3_groups_scores_gold.txt) |
| v7 hybrid (M3b) | L3 groups fixed as context; entries add rule text and values to them or are new prose groups; prose may change a code-read value (owner) | 64/73 | 64/74 | 57/64 | 43/50, 46/50 | 55/56, 55/55 | $0.003791 (History escalated; qa/l4_dev_requirements_scores_gold_v7.txt). Exit criterion not met: precision and values below L3 |
| v8 hybrid (M3b) | found in v7: hours leaked into joined rule slices (fixed in slice_fields, all types); one sentence as the rule of several groups and rule_only on a table with members (refused by the validator); 'one group per stated rule' restored; a sentence cut by a block joint is cited whole (owner) | 60/73 | 60/66 | 56/60 | 47/52, 49/52 | 55/56, 55/55 | $0.003609; History — PhD lost (all 3 attempts cited one sentence as two groups' rule; L3 groups kept) (qa/l4_dev_requirements_scores_gold_v8.txt) |
| v8, offline replay | History's first answer with a first-claimant rule (a sentence already a group's rule dropped from a later entry) | 66/73 | 66/85 | 59/66 | 46/52, 49/52 | 55/56, 55/55 | $0 (qa/l4_dev_requirements_scores_gold_v8_replay.txt) |
| v9 hybrid (M3b) | owner: one more round: a sentence's first rule claim keeps it on the retry (D16); a footnote that qualifies a table's courses or credits joins that table's or heading's rule | 65/73 | 65/71 | 62/65 | 48/52, 51/52 | 55/56, 55/55 | $0.011175 (3 escalations; Journalism lost on an unknown key; qa/l4_dev_requirements_scores_gold_v9.txt) |
| v9, D16 amended 12-03b | same answers; Journalism's stored escalation answer re-validated offline with the unknown key dropped (owner) | 67/73 | 67/75 | 62/67 | 48/52, 51/52 | 55/56, 55/55 | $0 (qa/l4_dev_requirements_scores_gold_v9_d16.txt) |

M3b exit criterion (recall above 59/73, precision and values not below L3 59/60, 57/59, 48/52, 51/52) not met by v7 or v8. v9 met recall and credits but not precision (65/71) or the operator rate (62/65); owner 12-03: hybrid v9 goes to production (code-built groups lost no values; the extras are mostly History prose sentences gold folds into neighbouring groups), and D16 amended so an unknown key on the retry or escalation is dropped. Main remaining cause: gold puts a sentence that qualifies a code-built group into that group's rule (SSE waiver sentence, min 33), the model makes a separate rule_only group, and the one-to-one match pairs the gold group with the new group. PLAN step 4: two iterations without a clear gain; tuning stopped, choice to the owner.

v5 and v6 trade recall against value accuracy; neither dominates on 4 dev programs, one of which (Social Science Education) holds 35 of the 73 gold groups. PLAN step 4: two iterations without a clear gain, so tuning stops here and the choice goes to the owner. Deterministic gaps found on the way (no prompt can fix them): grid "or" rows and grid "Select" rows are groups in gold (L3 assembly), and gold counts some admission rules as groups (Horticulture) but not others (Journalism).

One extra run crashed on my bug (LIST values read as segment numbers) and cost $0.011928 with no results (runs/20261203T020419_dev_program_requirements_v4_crashed); fixed with a regression test. Raw responses are now kept in runs/<id>/responses.jsonl.
Resolved 12-03: History — PhD was lost whenever a malformed value escalated; the owner amended D16 (bad optional values dropped on the retry and the escalation), and the v4 rerun keeps it (row 'v4, D16 amended 12-03'). Owner 12-03: v6 kept; its value accuracy is revisited in the flash vs plus comparison before the freeze.

## university_fields (01, PLAN 3b), 2026-12-03, flash, temperature 0

13 chunks of institution-level text (whole top-level sections with no program and no courses, intros of the others), merged into one row by l4.merge_university. Scored on the 9 dev 01 fields the unit fills (qa/score_01.py, owner gold): text as word recall and word precision against the gold passage, lists and sources as sets, values exact. Both rows use the merge as amended 12-03 (only '_raw' passages are joined; short fields keep the first answer). Dev cost is stated as billed; the first-call bound was $0.0100 for each.

| version | change | calendar | rights policy words (recall, precision) | rights source blocks | scope words | alternate names | campus name | description words | experiential words | learning outcomes words | billed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 | first version | match | 94/213, 94/94 | 1/8 | 27/27, 27/83 | 0/5 | wrong (catalog title) | 125/125, 125/154 | 587/675, 587/1800 | 79/87, 79/250 | $0.0060 (qa/l4_dev_university_scores_gold.txt) |
| v2 | passage may start or end at the chunk edge; campus only from a segment naming a campus; experiential as passages, not lists; alternate names of the institution only; a list value may cite several segments (owner 12-03) | match | 98/213, 98/110 | 1/8 | 22/27, 22/259 | 3/5 (3/3 correct) | wrong (a sentence) | 125/125, 125/273 | 579/675, 579/615 | 0/87 | $0.0067 (qa/l4_dev_university_scores_gold_v2.txt) |

v2 gains on experiential education and alternate names and loses learning outcomes and scope precision; neither version dominates. Owner 12-03: v2 kept; 01 is revisited in the flash vs plus gold comparison. The first v1 attempt hung (no request timeout) and was stopped; see WORKLOG 12-03.

M6 (2026-12-03): v2 on qwen3.7-plus, same 12 chunks (owner approved the test; $0.076115; qa/l4_dev_university_scores_gold_v2_plus.txt): plus better on 6 of 9 dev fields (rights policy 108/213 words vs 16, description recall 125/125 vs 47, learning outcomes 53/87 vs blank, campus name, rights source, alternate names 3/5 vs 0/5) and worse on experiential education (204/675 vs 574) and scope precision; it also lists Auburn University Montgomery and AUM (a separate institution) as alternate names. Word recall overall: flash 664/1127, plus 517/1127. Cause in both: every chunk (500 to 1,300 segments) is asked every 01 field, so chunks without the field answer and chunks with it miss. Owner 12-03: flash v2 stays (no D5 change); 01 documented as unstable across chunk edges, revisited only if time remains after production.

## overview_fields (college and department descriptions, PLAN 3c), 2026-12-03, flash, temperature 0

One call per college or department section (its prose before the first child heading, course entries and requirement rows left out) and per governing parent of a graduate program (its own prose). Joined per program by l4.merge_overviews through the deterministic mapping; scored on the 4 dev programs by qa/score_overview.py (word recall and word precision against owner gold).

| version | change | college words (recall, precision) | department words (recall, precision) | billed |
|---|---|---|---|---|
| v1, graduate department text from program_fields v5 | first version | 252/413, 252/252 | 150/215, 150/158 | $0.000663 overview + $0.000952 program_fields v5 |
| v1, graduate department text from governing overview units | one shared call per governing parent (owner 12-03) | 252/413, 252/252 | 209/215, 209/217 | $0.000169 for the 2 governing units (qa/l4_dev_overview_scores_gold.txt) |
| v2 | keep the lists that belong to the overview (areas, departments, curricula offered) | 363/413, 363/363 | 191/215, 191/199 | $0.000838 (qa/l4_dev_overview_scores_gold_v2.txt) |

v2 kept (net 554/628 gold words vs 461/628). program_fields v5 (department text in the program call) lowered the other program fields from 15/38 to 13/38 and was dropped; program_fields stays at v4.

## Freeze (2026-12-03, git tag prompts-freeze-1)

Frozen for G2b, the payload check and production: course_fields v3, program_fields v6, program_requirements v9 hybrid, university_fields v2, overview_fields v2. Model comparison on dev: qa/comparison.md; cost ladder: qa/cost_ladder.md. Held-out scores (flash and plus) are taken on these versions only. A prompt change after the freeze needs the owner, a new tag and a rerun of the affected scores.
