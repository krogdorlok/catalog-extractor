"""L3 requirement items inside a program unit: plan-of-study grids and Code/Title/Hours tables.
Columns come from each table's own header spans (x positions), so the parser learns the layout per table.
Spans are grouped into visual rows by y, across blocks, because one row's cells can sit in different blocks (p.597).
Tables and grids end at structural transitions (a new header, a year label, a total, a bold heading followed by a header)
or at a layout gap, never by counting words (G2a-05)."""
import re
from dataclasses import dataclass, field

HOURS = re.compile(r"^\d+(?:\.\d+)?(?:\s*(?:[-–]|or|to)\s*\d+(?:\.\d+)?)?$")   # '3', '1-6', '4 or 3' (MMCB p.1177, V3G2a-05)


def is_table_header(low, table_header):
    """A requirement table's column header row (profile table_header, 'Code Title Hours'), lowercased words."""
    h = [w.lower() for w in table_header]
    return low[:len(h)] == h or set(h) <= set(low) and len(low) <= len(h) + 1


@dataclass
class Item:
    program: str
    kind: str              # grid_item | table_item | rule | alternative | total | term_total (core_* in the core section)
    text: str
    hours: str = ""
    code: str = ""
    codes: list = field(default_factory=list)   # members: the item's own course expression ('UNIV 2710/HONR 2717', 'or MATH 1150')
    mentions: list = field(default_factory=list)  # other codes in the item, with their role: [code, excluded|prerequisite|reference]
    footnotes: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    group: str = ""        # table: governing heading; grid: plan heading
    subgroup: str = ""     # bold sub-heading inside a table ('Group A'), the next level of requirement_group_path_raw
    year_label: str = ""
    year_number: int | None = None
    term_label: str = ""
    term_number: int | None = None
    order: int = 0         # 1-based within its table or plan, reading order (dictionary 04.requirement_item_order)
    table: int = 0         # index of the table or plan within the program
    program_id: int = -1   # the owning program record's id (its outline section id): titles are not unique (V3G2a-03)
    alt_of: int | None = None   # an alternative's base row: its index among the program's items (grid: same column; M3)


def unit_spans(unit_blocks, by_id):
    """(page, block_id, x0, y0, text, superscript, bold) for every non-blank span of the unit's text blocks."""
    out = []
    for bid in unit_blocks:
        b = by_id[bid]
        if b.kind != "text":
            continue
        for l in b.lines:
            for s in l.spans:
                if s.text.strip():
                    out.append((b.page, b.id, s.bbox[0], round(s.bbox[1], 1), s.text, s.superscript, s.bold))
    return out


def rows(spans, tol=3.0):
    """Group spans into visual rows: same page, y within `tol` points. Returns rows sorted top to bottom."""
    out = []
    for sp in sorted(spans, key=lambda s: (s[0], s[3], s[2])):
        if out and out[-1][0][0] == sp[0] and abs(out[-1][0][3] - sp[3]) <= tol:
            out[-1].append(sp)
        else:
            out.append([sp])
    return [sorted(r, key=lambda s: s[2]) for r in out]


def gap(a, b):
    """Vertical gap in points between two rows on the same page; None across pages."""
    if a is None or b is None:
        return None
    return b[0][3] - a[0][3] if a[0][0] == b[0][0] else None


class RequirementParser:
    def __init__(self, profile):
        self.p = profile["requirements"]
        self.code = re.compile(rf"^\s*{profile['course_code']['pattern']}\b")
        self.code_list = re.compile(rf"\b{profile['course_code']['list']}\b")
        self.years = {w.lower(): n for w, n in self.p["year_words"].items()}
        self.terms = [t.lower() for t in self.p["term_words"]]
        self.hours_word = self.p["hours_word"].lower()
        code = re.sub(r"\(\?P<\w+>", "(?:", profile["course_code"]["pattern"])
        pattern = self.p.get("vertical_year_row")
        self.vertical_year_row = re.compile(pattern.replace("{code}", code)) if pattern else None
        total = self.p.get("vertical_year_total")
        self.vertical_year_total = re.compile(total) if total else None
        option = self.p.get("continuation_option_heading")
        self.continuation_option_heading = re.compile(option) if option else None
        self.replacement_plan_scope = re.compile(self.p["replacement_plan_scope"]) if self.p.get("replacement_plan_scope") else None
        self.replacement_table_intro = re.compile(self.p["replacement_table_intro"]) if self.p.get("replacement_table_intro") else None
        self.replacement_plan_credit_cap = re.compile(self.p["replacement_plan_credit_cap"]) if self.p.get("replacement_plan_credit_cap") else None
        self.grid_stage_heading = re.compile(self.p["grid_stage_heading"]) if self.p.get("grid_stage_heading") else None
        self.marked_grid_row = re.compile(self.p["marked_grid_row"]) if self.p.get("marked_grid_row") else None
        self.credited_list_heading = re.compile(self.p["credited_list_heading"]) if self.p.get("credited_list_heading") else None
        self.credited_list_row = re.compile(self.p["credited_list_row"]) if self.p.get("credited_list_row") else None
        self.credited_certificate_total = re.compile(self.p["credited_certificate_total"]) if self.p.get("credited_certificate_total") else None
        leader = self.p.get("dot_leader_item")
        self.dot_leader_item = re.compile(leader.replace("{code}", code)) if leader else None

    # ---- members --------------------------------------------------------------------------------------------
    def codes_in(self, text):
        """Codes in a text with slash lists expanded; level ranges skipped, checked against the text that follows."""
        out = []
        for m in self.code_list.finditer(text):
            if not self.is_range(text, m.end()):
                out += [f"{s} {n}" for n in m["numbers"].split("/") for s in m["subjects"].split("/")]
        return out

    def is_range(self, text, end):
        """'INSY 6000-8999', 'ARCH 3000+', 'MUSE 1000-level', 'COMP 7000 and above': an eligibility rule, not a course."""
        return bool(re.match(self.p["level_range"], text[end:end + 14], re.I))

    def expand(self, text):
        """(members, mentions) for one requirement item, decided per code occurrence on the original text (G2aR2):
        - inside parentheses: a member if the parenthetical is an alternative or bundle ('(OR BIOL 3000 & BIOL 3001)'),
          otherwise a mention ('(MATH 1100 will not count)', '(Replaces ...)', '(May count as ...)');
        - after a prerequisite marker in the same clause: a mention with role prerequisite;
        - level ranges are never codes; everything else is a member, whatever precedes it ('*AGEC 5010', '3 Credits in CHEM 7750')."""
        parens = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\([^)]*(?:\)|$)", text)]
        pre = [m.start() for m in re.finditer(self.p["prerequisite_marker"], text)]
        members, mentions = [], []
        for m in self.code_list.finditer(text):
            if self.is_range(text, m.end()):
                continue
            codes = [f"{x} {n}" for n in m["numbers"].split("/") for x in m["subjects"].split("/")]
            par = next((p for p in parens if p[0] <= m.start() < p[1]), None)
            lo, hi = (par[0], par[1]) if par is not None else (0, len(text))
            # the code's own sentence inside its scope: role words before or after it count ('... are pre-requisites.', p.223)
            ends = [lo + x.end() for x in re.finditer(r"(?<!\bPr)(?<!\bCoreq)[.;]\s", text[lo:m.start()])]   # 'Pr.' is not a sentence end
            s0 = ends[-1] if ends else lo
            nx = re.search(r"[.;](?:\s|$)", text[m.end():hi])
            s1 = m.end() + nx.end() if nx else hi
            window = text[s0:s1]
            if par is None:   # a code outside parentheses never takes its role from a parenthetical (CSES 5030, AGEC 4000)
                window = re.sub(r"\([^)]*(?:\)|$)", " ", window)
            role = self.role_before(window, par[2] if par is not None else "")
            if par is not None and role is None and re.match(self.p["paren_alternative"], par[2][1:].lstrip(), re.I):
                members += codes      # '(OR BIOL 3000 & BIOL 3001)': alternative or bundle
                continue
            if par is not None or role is not None:
                mentions += [[c, role or "reference"] for c in codes]
                continue
            members += codes
        members = list(dict.fromkeys(members))
        seen = set()
        mentions = [x for x in mentions if x[0] not in members and not (x[0] in seen or seen.add(x[0]))]
        return members, mentions

    def role_before(self, before, paren):
        """The role named closest before a code in its clause: replaced, excluded or prerequisite ('pre-requisite for',
        'Pr.'); None if the clause names no role. Decided per code, not per parenthetical (G2a targeted check)."""
        hits = []
        for role, pat in (("replaced", self.p["not_members_word"]), ("excluded", self.p["excluded_words"]), ("prerequisite", self.p["prerequisite_marker"])):
            for m in re.finditer(pat, before, re.I):
                hits.append((m.start(), role))
        return max(hits)[1] if hits else None

    # ---- driver ---------------------------------------------------------------------------------------------
    def parse(self, prog_title, unit_blocks, by_id):
        rs = rows(unit_spans(unit_blocks, by_id))
        items, i, table = [], 0, 0
        replacement_plan = not self.replacement_plan_scope or self.replacement_plan_scope.fullmatch(prog_title)
        heading, year_label, plan = "", "", None   # plan: {"table": n, "terms": count of term columns seen}
        table_end, columns = None, {}
        while i < len(rs):
            r = rs[i]
            words = [s[4].strip() for s in r]
            low = [w.lower() for w in words]
            joined = " ".join(words)
            if len(r) == 1 and low[0] in self.years:
                year_label = words[0]
                prior_years = [it for it in items if it.table == table and it.kind in ("grid_item", "alternative") and it.term_number]
                if self.vertical_year_row and self.vertical_year_total and prior_years and \
                        (prior_years[-1].year_number or 0) + 1 == self.years[low[0]]:
                    end, vertical = self.vertical_year(prog_title, rs, i + 1, year_label, heading, table, len(prior_years))
                    if vertical:
                        items += vertical
                        i, plan = end, None
                        continue
                i += 1
                continue
            if self.is_grid_header(low):
                if plan is None:
                    table += 1
                    plan = {"table": table, "terms": 0}
                i, got = self.grid(prog_title, rs, i + 1, self.grid_columns(r), year_label, heading, plan, replacement_plan)
                items += got
                continue
            if self.is_term_header(low):     # 'Term | Course 1 | Hours | Course 2 | Hours' (p.640, G2aR-01)
                plan = None
                table += 1
                i, got = self.term_table(prog_title, rs, i + 1, r, heading, table)
                items += got
                continue
            if self.is_table_header(low):
                plan = None
                table += 1
                columns = {w.lower(): position[2] for w, position in zip(words, r)}
                prior = by_id[rs[i - 1][0][1]] if i and rs[i - 1][0][0] == r[0][0] else None
                replacement = replacement_plan and prior and self.replacement_table_intro \
                    and self.replacement_table_intro.fullmatch(" ".join(prior.text.split()))
                start = i
                i, got = self.table(prog_title, rs, i + 1, columns, heading, table)
                if replacement and got and got[0].kind == "table_item" and all(
                        (it.kind, bool(it.subgroup)) in {("table_item", False), ("rule", True)} for it in got):
                    # A plain chart of replacements can be followed by prose under a separate heading.
                    # Tables with named subgroups of courses keep their existing interpretation.
                    items.append(Item(prog_title, "replacement_rule", prior.text.strip(), blocks=[prior.id],
                                      pages=[prior.page], group=heading, table=table))
                    if self.replacement_plan_credit_cap:
                        preceding = dict.fromkeys(s[1] for row in rs[:start] for s in row)
                        caps = [(b, m.group()) for b in preceding for m in self.replacement_plan_credit_cap.finditer(by_id[b].text)]
                        if len(caps) == 1:
                            block, text = caps[0]
                            items.append(Item(prog_title, "shared_credit_rule", text, blocks=[block],
                                              pages=[by_id[block].page], group=heading, table=table))
                items += got
                table_end = i if got and got[-1].kind == "total" else None
                continue
            if i == table_end and self.continuation_option_heading and self.continuation_option_heading.fullmatch(joined):
                end, got = self.table(prog_title, rs, i + 1, columns, joined, table + 1)
                if len(got) >= 2 and got[-1].kind == "total" and all(it.hours for it in got):
                    table += 1
                    items += got
                    i = table_end = end
                    continue
            m = re.match(self.p["program_total"], joined) or re.match(self.p["table_total"] + r"\s*$", joined) or \
                re.match(self.p["named_total"], joined)   # 'Total Nurse Educator Credits 35; Total Clinical Hours 240' (p.1595)
            if m and m["n"]:   # a total, with or without a colon, is never a heading (G2a-06: 'Total Hours 50', 'Total Hours: 38')
                items.append(Item(prog_title, "total", joined, m["n"], blocks=sorted({s[1] for s in r}), pages=[r[0][0]], group=heading, table=table))
                # a subtotal does not end the plan: Nursing's annual totals sit inside one admission path (G2aR-02)
            elif all(s[6] for s in r) and not HOURS.match(joined):
                heading = joined   # bold line: governing heading for what follows; a new heading starts a new plan
                plan = None
                if replacement_plan and self.starts_award_stage(rs, i):
                    items.append(Item(prog_title, "plan_heading", joined, blocks=sorted({s[1] for s in r}),
                                      pages=[r[0][0]], group=heading, table=table + 1))
            elif re.match(r"^\d{1,2}$", r[0][4].strip()) and ((len(r) > 1 and r[1][2] > r[0][2] + 10) or
                    (len(r) == 1 and i + 1 < len(rs) and rs[i + 1][0][0] == r[0][0] and 0 <= rs[i + 1][0][3] - r[0][3] <= 8 and rs[i + 1][0][2] > r[0][2] + 10)):
                # a footnote: number at the margin, text indented, on the same row or a few points lower (p.1252);
                # continuation lines sit at the text's indent
                first = r[1:] if len(r) > 1 else rs[i + 1]
                fx = first[0][2]
                text, blocks, j = " ".join(s[4].strip() for s in first), {s[1] for s in r} | {s[1] for s in first}, i + (1 if len(r) > 1 else 2)
                while j < len(rs) and abs(rs[j][0][2] - fx) <= 4 and rs[j][0][0] == r[0][0] and not all(s[6] for s in rs[j]):
                    text += " " + " ".join(s[4].strip() for s in rs[j])
                    blocks |= {s[1] for s in rs[j]}
                    j += 1
                items.append(Item(prog_title, "footnote", text, footnotes=[r[0][4].strip()], blocks=sorted(blocks), pages=[r[0][0]], group=heading, table=table))
                i = j
                continue
            i += 1
        for it in items:
            # a grid cell with no hours that does not start with a course and grew into running text is a note printed
            # inside the plan (summer-design criteria, p.334): rule text, its codes are references, not members
            if it.kind == "grid_item" and not it.hours and not self.code.match(it.text) and len(it.text.split()) > self.p["prose_words"]:
                it.kind = "note"
            if it.kind in ("grid_item", "table_item", "alternative", "rule", "note", "footnote"):
                it.codes, it.mentions = self.expand(it.text)
                if it.kind == "alternative" and getattr(it, "base", None) is not None:
                    it.alt_of = next(n for n, x in enumerate(items) if x is it.base)   # a bare number is resolved in the pipeline
                if it.kind in ("note", "footnote"):   # footnote and note codes are references; the text keeps the rule verbatim
                    it.mentions += [[c, "reference"] for c in it.codes]
                    it.codes = []
                it.code = it.codes[0] if it.codes else ""
        for it in items:
            it.__dict__.pop("base", None)   # alt_of holds the link; the object reference is not output
        # plan order: academic year, then term column in printed order, then rows (dictionary 04.requirement_item_order)
        for t in {x.table for x in items if x.kind in ("grid_item", "alternative") and x.term_number}:
            grid = [x for x in items if x.kind in ("grid_item", "alternative") and x.table == t and x.term_number]
            for n, it in enumerate(sorted(grid, key=lambda x: x.term_number), 1):
                it.order = n
        return items

    def parse_credited_lists(self, program, unit_blocks, by_id):
        """Parse exact standalone credited lists and their printed certificate total."""
        if not self.credited_list_heading or not self.credited_list_row:
            return []
        items = []
        caption = None
        members = []
        table = 0

        def finish_list():
            if members:
                items.extend([caption, *members])

        for bid in unit_blocks:
            block = by_id[bid]
            if block.kind != "text":
                continue
            text = " ".join(block.text.split())
            head = self.credited_list_heading.fullmatch(text)
            code = self.code.match(text)
            row = self.credited_list_row.fullmatch(text[code.end():]) if code else None
            codes = self.codes_in(code[0]) if row else []
            location = {"blocks": [bid], "pages": [block.page]}
            if caption and row and len(codes) == 1:
                members.append(Item(program, "table_item", text, row["hours"], code=codes[0], codes=codes,
                                    group=caption.text, table=table, order=len(members) + 1, **location))
                continue
            finish_list()
            caption, members = None, []
            if head and bool(head["required"]) != bool(head["minimum"]):
                table += 1
                kind = "credited_list_required" if head["required"] else "credited_list_minimum"
                caption = Item(program, kind, text, head["hours"], group=text, table=table, **location)
            elif self.credited_certificate_total and (total := self.credited_certificate_total.search(text)):
                items.append(Item(program, "total", total[0], total["hours"], **location))
        finish_list()
        return items if any(it.kind == "table_item" for it in items) else []

    def dot_leader_rows(self, program, unit_blocks, by_id, start=0):
        """Course rows whose hours follow a dot leader, when the line is not already a table cell."""
        if not self.dot_leader_item:
            return []
        items = []
        order = start
        for bid in unit_blocks:
            block = by_id[bid]
            if block.kind != "text":
                continue
            lines = (" ".join(line.split()) for line in block.text.splitlines())   # per line: a match never spans rows
            for match in (m for line in lines for m in self.dot_leader_item.finditer(line)):
                order += 1
                raw = match.group(0)
                codes, mentions = self.expand(raw)
                items.append(Item(program, "table_item", raw, match["hours"], code=codes[0] if codes else "",
                                  codes=codes, mentions=mentions, blocks=[bid], pages=[block.page], order=order))
        return items

    def vertical_year(self, prog, rs, start, label, heading, table, order):
        """A final year can continue a term grid as one column, closed by its explicit program total."""
        found, pending_note, count = [], False, 0
        for i in range(start, len(rs)):
            row = rs[i]
            text = " ".join(s[4].strip() for s in row)
            pages = [row[0][0]]
            blocks = sorted({s[1] for s in row})
            total = self.vertical_year_total.fullmatch(text)
            if total and count >= 2 and not pending_note:
                found.append(Item(prog, "total", text, total["n"], blocks=blocks, pages=pages, group=heading, table=table))
                return i + 1, found
            course = self.vertical_year_row.fullmatch(text)
            if course and not pending_note:
                codes, mentions = self.expand(course["entry"])
                if len(codes) != 1 or mentions:
                    break
                count += 1
                found.append(Item(prog, "grid_item", course["entry"], course["hours"], blocks=blocks, pages=pages,
                                  group=heading, year_label=label, year_number=self.years[label.lower()],
                                  order=order + count, table=table))
            elif count and (pending_note or text.startswith("(")) and not self.codes_in(text):
                pending_note = not text.endswith(")")
            else:
                break
        return start, []

    # ---- plan-of-study grids --------------------------------------------------------------------------------
    def is_grid_header(self, low):
        return any(w in self.terms for w in low) and self.hours_word in low and all(w in self.terms + [self.hours_word] for w in low)

    def grid_columns(self, r):
        """Each term column runs from its term word's x to the next term word; its hours sit at its 'Hours' header."""
        cells = [(s[4].strip(), s[2]) for s in r]
        cols = []
        for k, (w, x) in enumerate(cells):
            if w.lower() in self.terms:
                hx = next((x2 for w2, x2 in cells[k + 1:] if w2.lower() == self.hours_word), None)
                cols.append([w, x, None, hx])
        for k in range(len(cols)):
            cols[k][2] = cols[k + 1][1] if k + 1 < len(cols) else 10 ** 6
        return cols

    def starts_award_stage(self, rs, i):
        """A printed award heading above an intervening year label and a plan header."""
        if not self.grid_stage_heading or i + 2 >= len(rs) or len(rs[i + 1]) != 1:
            return False
        row, year, header = rs[i:i + 3]
        return all(s[6] for s in row) and self.grid_stage_heading.fullmatch(" ".join(s[4].strip() for s in row)) \
            and year[0][4].strip().lower() in self.years and self.is_grid_header([s[4].strip().lower() for s in header])

    def grid(self, prog, rs, i, cols, year_label, heading, plan, replacement_plan=False):
        items, last, last_row, last_bold = [], [None] * len(cols), [None] * len(cols), [False] * len(cols)
        year_no = self.years.get(year_label.lower())
        base = plan["terms"]
        plan["terms"] += len(cols)
        term_no = lambda k: base + k + 1   # cumulative within the plan: a Summer column in one year shifts nothing else
        prev = None
        while i < len(rs):
            r = rs[i]
            low = [s[4].strip().lower() for s in r]
            if (len(r) == 1 and low[0] in self.years) or self.is_grid_header(low) or self.is_table_header(low):
                break
            if all(x[6] for x in r) and i + 1 < len(rs):
                next_words = [x[4].strip().lower() for x in rs[i + 1]]
                if self.is_grid_header(next_words):
                    break                              # a bold label over the next grid header heads the next plan
                if replacement_plan and self.starts_award_stage(rs, i):
                    break                              # a named award stage can head a grid with a year label
            g = gap(prev, r)
            if g is not None and g > self.p["max_row_gap"]:
                break
            line = " ".join(s[4] for s in r)
            if re.match(self.p["program_total"], line) or re.match(self.p["named_total"], line):
                break                                   # a total ends the plan; the driver records it (never a continuation)
            if self.is_prose(r):
                break                                   # paragraph after the grid (admission rules, p.334; thesis rules, p.1653)
            cells = [[s for s in r if lo - 2 <= s[2] < hi - 2] for _, lo, hi, _ in cols]
            # hours: a number at the column's hours position only; any other number is item text ('or 1000 Sociology')
            nums = [[s for s in c if HOURS.match(s[4].strip()) and not s[5] and (hx is None or s[2] >= hx - 15)] for c, (_, _, _, hx) in zip(cells, cols)]
            texts = [[s for s in c if s not in n and not s[5]] for c, n in zip(cells, nums)]
            sups = [[s[4].strip() for s in c if s[5]] for c in cells]
            if not any(texts) and any(nums):   # totals row: term credits
                for k, n in enumerate(nums):
                    if n:
                        items.append(Item(prog, "term_total", "", n[-1][4].strip(), blocks=[n[-1][1]], pages=[n[-1][0]], group=heading,
                                          year_label=year_label, year_number=year_no, term_label=cols[k][0], term_number=term_no(k), table=plan["table"]))
                i += 1
                break
            for k in range(len(cols)):
                text = " ".join(s[4].strip() for s in texts[k]).strip()
                hrs = nums[k][-1][4].strip() if nums[k] else ""
                marked_row = replacement_plan and sups[k] and self.marked_grid_row and self.marked_grid_row.match(text)
                gk = gap(last_row[k], r)
                near = gk is not None and gk <= self.p["continuation_gap"]
                bold = bool(texts[k]) and all(s[6] for s in texts[k])
                # a standalone bold line under a regular row is its own row ('Urban & Rural Studio -- Optional', p.325,
                # V3G2a-05); a regular line under a bold row still wraps ('(180 Practicum Hrs., 3 clinical)', p.1595)
                if text and not hrs and last[k] is not None and near and not self.code.match(text) and not re.match(self.p["alternative"], text) \
                        and not marked_row and (last[k].kind == "note" or self.title_fragment(text)) and not (bold and not last_bold[k]):
                    last[k].text += " " + text      # wrapped item text ('and Scientists'), only directly below its item
                    last[k].blocks = sorted(set(last[k].blocks + [s[1] for s in texts[k]]))
                    last[k].footnotes += sups[k]
                    last_row[k] = r
                    continue
                if not text and hrs and last[k] is not None and not last[k].hours:
                    last[k].hours = hrs
                    continue
                if text or hrs:
                    kind = "alternative" if re.match(self.p["alternative"], text) else \
                        "note" if text and not hrs and not self.code.match(text) and not self.title_fragment(text) else "grid_item"
                    it = Item(prog, kind, text, hours=hrs, footnotes=sups[k],
                              blocks=sorted({s[1] for s in texts[k] + nums[k]}), pages=[r[0][0]], group=heading, year_label=year_label,
                              year_number=year_no, term_label=cols[k][0], term_number=term_no(k), table=plan["table"])
                    if kind == "alternative" and last[k] is not None and last[k].kind in ("grid_item", "alternative"):
                        it.base = last[k]   # 'or 3040 General Entomology' under 'ENTM 4020' in the same term column
                    items.append(it)
                    last[k], last_row[k], last_bold[k] = it, r, bold
            prev = r
            i += 1
        return i, items

    # ---- Code / Title / Hours tables ------------------------------------------------------------------------
    def is_table_header(self, low):
        return is_table_header(low, self.p["table_header"])

    @staticmethod
    def title_fragment(text):
        """A wrapped course title is title-case ('and Scientists', 'Methods of Construction I'); sentence text such as
        'To qualify for summer design,' has several long lowercase words and starts a new cell instead."""
        t = text.strip()
        if t[:1] == "(" or t[:1].islower() or len(t.split()) <= 4:
            return True   # '(30 project hours, ...)', 'level Genre course)', 'Literature to complete sequence'
        return sum(1 for w in re.findall(r"[A-Za-z]+", t) if len(w) >= 4 and w.islower()) <= 1

    def is_prose(self, r):
        """A row of running text: no hours, more words than prose_words, and it reads as a sentence."""
        text = " ".join(s[4].strip() for s in r if not s[5])
        return not any(HOURS.match(s[4].strip()) for s in r) and len(text.split()) > self.p["prose_words"] and \
            bool(re.search(r"[a-z]{3,}\s+[a-z]{3,}\s+[a-z]{3,}", text))

    def is_term_header(self, low):
        return bool(low) and low[0] == self.p["term_column_word"].lower() and any(w.startswith("course") for w in low) and self.hours_word in low

    def term_table(self, prog, rs, i, header, heading, table):
        """Numbered terms as rows, course slots as columns: each slot runs from its 'Course N' x to the next slot."""
        slots = [s[2] for s in header if s[4].strip().lower().startswith("course")]
        hours_x = [s[2] for s in header if s[4].strip().lower() == self.hours_word]
        bounds = [(x, slots[k + 1] if k + 1 < len(slots) else 10 ** 6, hours_x[k] if k < len(hours_x) else None) for k, x in enumerate(slots)]
        items, prev, order = [], None, 0
        while i < len(rs):
            r = rs[i]
            low = [s[4].strip().lower() for s in r]
            g = gap(prev, r)
            if self.is_term_header(low) or self.is_table_header(low) or self.is_grid_header(low) or (g is not None and g > self.p["max_row_gap"]):
                break
            label = r[0][4].strip() if r[0][2] < slots[0] - 5 else ""
            if not label and all(s[6] for s in r):
                break                                   # bold heading: the term table has ended
            for k, (lo, hi, hx) in enumerate(bounds):
                cell = [s for s in r if lo - 2 <= s[2] < hi - 2 and not s[5]]
                hrs = [s for s in cell if HOURS.match(s[4].strip()) and (hx is None or s[2] >= hx - 15)]
                text = " ".join(s[4].strip() for s in cell if s not in hrs).strip()
                if not text and not hrs:
                    continue
                if label:
                    order += 1
                    items.append(Item(prog, "grid_item", text, hours=hrs[-1][4].strip() if hrs else "", blocks=sorted({s[1] for s in cell}),
                                      pages=[r[0][0]], group=heading, term_label=f"Term {label}", term_number=int(label) if label.isdigit() else None,
                                      order=order, table=table))
                elif items and text:                    # wrapped title of the previous row's item in this slot
                    tgt = next((x for x in reversed(items) if x.term_label and x.blocks and x is not None), None)
                    same = [x for x in items if x.term_number == (tgt.term_number if tgt else None)]
                    if k < len(same):
                        same[k].text += " " + text
            prev = r
            i += 1
        return i, items

    def heads_next_table(self, rs, i):
        """A bold line heads the next table if a table header follows within 3 rows, before any course row
        ('Fine Arts (at least 3 hours)' then a sentence then 'Code Title Hours', p.115)."""
        for nx in rs[i + 1:i + 4]:
            if self.is_table_header([s[4].strip().lower() for s in nx]):
                return True
            if self.code.match(" ".join(s[4] for s in nx)):
                return False
        return False

    def table(self, prog, rs, i, cols, heading, table):
        x_hours = cols.get(self.hours_word, 10 ** 6)
        x_title = cols.get("title", 0)
        items, order, sub, prev = [], 0, "", None
        while i < len(rs):
            r = rs[i]
            words = [s[4].strip() for s in r]
            low = [w.lower() for w in words]
            joined = " ".join(words)
            if self.is_table_header(low) or self.is_grid_header(low) or (len(r) == 1 and low[0] in self.years):
                break
            g = gap(prev, r)
            if g is not None and g > self.p["max_row_gap"]:
                break
            tot = re.match(self.p["table_total"], joined)
            bold_hours = any(s[2] >= x_hours - 15 and HOURS.match(s[4].strip()) for s in r)
            if all(s[6] for s in r) and not self.code.match(joined) and not tot and not bold_hours:   # bold with hours is an item
                if self.heads_next_table(rs, i):
                    break                               # heading of the next table: leave it to the driver (G2a CR P1-e)
                sub = joined                            # bold sub-heading inside the table ('Group A')
                prev = r
                i += 1
                continue
            hrs = [s for s in r if s[2] >= x_hours - 15 and HOURS.match(s[4].strip()) and not s[5]]
            body = [s for s in r if s not in hrs and not s[5]]
            sups = [s[4].strip() for s in r if s[5]]
            text = " ".join(s[4].strip() for s in body)
            blocks = sorted({s[1] for s in r})
            if tot:
                items.append(Item(prog, "total", joined, hrs[-1][4].strip() if hrs else (tot["n"] or ""), blocks=blocks, pages=[r[0][0]],
                                  group=heading, subgroup=sub, table=table))
                i += 1
                break
            alt = bool(re.match(self.p["alternative"], text))   # checked before the wrap rule (G2a CR P1-c: 'or CTRD 6000')
            m = self.code.match(re.sub(self.p["alternative"], "", text))
            in_title_col = bool(body) and body[0][2] >= x_title - 10   # a wrapped title starts in the title column, not the margin
            if re.match(self.p["bundle_joiner"], text) and items and items[-1].kind in ("table_item", "alternative"):
                items[-1].text += " " + text            # '& BIOL 1001' (lab bundle, p.117): part of the previous item
                items[-1].blocks = sorted(set(items[-1].blocks + blocks))
                prev = r
                i += 1
                continue
            if not alt and not m and not hrs and items and items[-1].kind in ("table_item", "alternative") and in_title_col and \
                    not re.match(self.p["rule_start"], text) and g is not None and g <= self.p["continuation_gap"]:
                items[-1].text += " " + text            # wrapped title line, directly below its item
                items[-1].blocks = sorted(set(items[-1].blocks + blocks))
                prev = r
                i += 1
                continue
            order += 1
            it = Item(prog, "alternative" if alt else "table_item" if m else "rule", text, hours=hrs[-1][4].strip() if hrs else "",
                      footnotes=sups, blocks=blocks, pages=[r[0][0]], group=heading, subgroup=sub, order=order, table=table)
            if alt and items and items[-1].kind in ("table_item", "alternative"):
                it.base = items[-1]   # 'or CTRD 6000' under its row
            items.append(it)
            prev = r
            i += 1
        return i, items


TOTAL_EXACT = re.compile(r"\bTotal (?:Credit )?Hours?:?\s*(?P<a>\d+(?:\.\d+)?)(?:\s*[-–]\s*(?P<b>\d+(?:\.\d+)?))?", re.I)
TOTAL_MIN = re.compile(r"\b(?:a )?minimum of (?P<a>\d+(?:\.\d+)?) (?:semester |credit )*(?:hours|credits)\b", re.I)
TOTAL_MAX = re.compile(r"\b(?:a )?maximum of (?P<a>\d+(?:\.\d+)?) (?:semester |credit )*(?:hours|credits)\b", re.I)


def total_credits(text):
    """(min, max) per dictionary 02.total_required_credits_*: an exact total fills both; 'a minimum of N' fills min only
    (Child Life MS p.1453); a range fills both; a maximum fills max only; the maximum is never inferred (G1-03)."""
    m = TOTAL_EXACT.search(text)
    if m:
        return m["a"], m["b"] or m["a"]
    lo, hi = TOTAL_MIN.search(text), TOTAL_MAX.search(text)
    return (lo["a"] if lo else ""), (hi["a"] if hi else "")
