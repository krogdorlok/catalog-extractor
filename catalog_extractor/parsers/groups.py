"""L3 requirement groups (M3, owner 12-03: hybrid 04 design). The structure printed in tables and plans is regular, so its
groups are built deterministically from the L3 items (D3); prose rules and footnotes go to the L4 call, which sees these
groups as numbered context.
- A table is a group (its printed total gives the credits and the rule text).
- A heading inside a table is a group (credits from the heading, 'Teaching Field: 12 hours').
- A selection row ('Select 9 hours from the following:', 'Required: 12 hours:') is a group whose members are the course
  rows after it, up to the next selection row or the end of its heading.
- A course row with an alternative ('ENTM 4020' + 'or 3040 ...', or 'RSED 6000 ... OR state-approved course') is a
  one_of group.
- A plan term (year and term column) is a group (credits from its printed term total); a selection row inside it
  ('Select 7 Credits in 6000-8999') is a child group.
- A heading whose only content is one child group is that group (one requirement, printed as heading plus rule).
Other rule rows and notes are kept as the group's prose items (sent to L4, never guessed here). ponytail: a row such
as 'Core Literature II or Core Humanities' (no course code) is not made a one_of group: '*Group 1 or 2' prints the same
way and is an elective pointer; L4 may still state it."""
import re


def _num(s):
    return float(s) if "." in s else int(s)


def _range(text):
    """'12' -> (12, 12); '1-6' -> (1, 6); '' -> (None, None)."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)(?:\s*(?:[-–]|to|or)\s*(\d+(?:\.\d+)?))?\s*$", text or "")
    return (_num(m[1]), _num(m[2] or m[1])) if m else (None, None)


class GroupBuilder:
    def __init__(self, profile):
        p = profile["requirements"]
        self.rule_start = re.compile(p["rule_start"], re.I)
        self.required = re.compile(p["required_rule"], re.I)
        self.or_row = re.compile(p["or_in_row"])
        self.count = re.compile(p["course_count"], re.I)
        self.row_heading = re.compile(r"^[^:]{3,80}:\s*" + p["credit_quantity"].replace("(?i)", "") + r"\s*$", re.I)
        self.credit = re.compile(p["credit_quantity"])
        self.words = {w: n for n, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"])}

    def credits(self, text):
        m = self.credit.search(text or "")
        return (_num(m["a"]), _num(m["b"] or m["a"])) if m else (None, None)

    def quantity(self, it):
        """(credits_min, credits_max, count) a selection row states: its hours cell, else its text."""
        lo, hi = _range(it["hours"])
        if lo is None:
            lo, hi = self.credits(it["text"])
        m = self.count.search(it["text"])
        n = (int(m["n"]) if m["n"].isdigit() else self.words.get(m["n"].lower())) if m else None
        return lo, hi, n

    def is_selection(self, it):
        t = " ".join(it["text"].split())
        if not (self.rule_start.match(t) or self.required.match(t)):
            return False
        lo, _, n = self.quantity(it)
        return lo is not None or n is not None or t.endswith(":")

    def selection(self, it, k):
        t = " ".join(it["text"].split())
        lo, hi, n = self.quantity(it)
        op = "all" if self.required.match(t) else "one_of" if n == 1 and lo is None else \
            "choose_credits" if lo is not None else "choose_courses" if n is not None else None
        g = _group("selection", "", op, lo, hi, rule=[k])
        if n is not None and op in ("choose_courses",):
            g["count_min"] = g["count_max"] = n
        return g

    def build(self, items):
        """items: one program's L3 items (dicts, in their order). Returns its groups in reading order; 'parent' is
        the index of the parent group in the returned list, member and rule entries are item indexes."""
        out = []
        alts = {it["alt_of"]: k for k, it in enumerate(items) if it["kind"] == "alternative" and it.get("alt_of") is not None}
        excluded = {"footnote", "plan_heading", "shared_credit_rule"}
        table_items = [(k, it) for k, it in enumerate(items) if it["kind"] not in excluded and not it["kind"].startswith("core_")]
        for t in dict.fromkeys(it["table"] for _, it in table_items):
            rows = [(k, it) for k, it in table_items if it["table"] == t]
            if not rows:
                continue
            caption_index, caption = rows[0]
            if caption["kind"] in {"credited_list_required", "credited_list_minimum"}:
                required = caption["kind"] == "credited_list_required"
                lo, hi = _range(caption["hours"])
                out.append(_group("table", caption["text"], "all" if required else "choose_credits",
                                  lo, hi if required else None, rule=[caption_index],
                                  members=[k for k, it in rows if it["kind"] == "table_item"], path=[caption["text"]]))
                continue
            if all(it["kind"] == "total" for _, it in rows) and any(
                    it["kind"] in {"credited_list_required", "credited_list_minimum"} for it in items):
                continue
            head = rows[0][1]["group"]
            tot = [k for k, it in rows if it["kind"] == "total"]
            lo, hi = _range(items[tot[-1]]["hours"]) if tot else (None, None)
            replacement = [k for k, it in rows if it["kind"] == "replacement_rule"]
            if replacement:
                table = _group("replacement_table", head, None, None, None, rule=replacement, path=[head] if head else [])
            else:
                table = _group("table", head, "all", lo, hi, rule=tot[-1:], path=[head] if head else [])
            out.append(table)
            ti = len(out) - 1
            body = [(k, it) for k, it in rows if it["kind"] not in ("total", "replacement_rule")]
            if any(it.get("term_number") for _, it in body):
                self._grid(items, body, ti, out, alts)
            else:
                self._table(items, body, ti, out, alts)
        for k, it in enumerate(items):
            if it["kind"] == "shared_credit_rule":
                out.append(_group("shared_credit", it["group"], "rule_only", None, None, rule=[k],
                                  path=[it["group"]] if it["group"] else []))
        return out

    def _grid(self, items, body, ti, out, alts):
        terms = {}
        for k, it in body:
            if it["kind"] == "term_total":
                continue
            key = (it.get("year_number"), it.get("term_number"))
            if key not in terms:
                totals = [x for x, o in body if o["kind"] == "term_total" and (o.get("year_label"), o.get("term_label")) == (it["year_label"], it["term_label"])]
                lo, hi = _range(items[totals[0]]["hours"]) if totals else (None, None)
                g = _group("term", f"{it['year_label']} {it['term_label']}".strip(), "all", lo, hi,
                           path=out[ti]["path"] + [x for x in (it["year_label"], it["term_label"]) if x], parent=ti)
                out.append(g)
                terms[key] = len(out) - 1
            self._place(items, k, it, terms[key], out, alts)

    def _table(self, items, body, ti, out, alts):
        heads, cur, row_head = {}, {}, {}
        sgs = {it.get("subgroup") or "" for _, it in body}
        for k, it in body:
            sg = it.get("subgroup") or ""
            if sg and sg not in heads:
                if sgs == {sg}:   # one heading over every row restates the table ('... - PhD' under '... — PhD'): the table
                    heads[sg] = ti
                    if out[ti]["credits_min"] is None:
                        out[ti]["credits_min"], out[ti]["credits_max"] = self.credits(sg)
                else:
                    lo, hi = self.credits(sg)
                    out.append(_group("heading", sg, "all", lo, hi, path=out[ti]["path"] + [sg], parent=ti))
                    heads[sg] = len(out) - 1
            if it["kind"] == "rule" and self.row_heading.match(" ".join(it["text"].split())) and not self.is_selection(it):
                # a heading printed as a row ('Survey of Special Education/Diversity Course: 3 hours'): a peer of the
                # printed heading it falls under (12 + 3 > 'Teaching Field: 12 hours'), so a child of that heading's parent
                t = " ".join(it["text"].split())
                lo, hi = self.credits(t)
                parent = out[heads[sg]]["parent"] if sg and heads[sg] != ti else ti
                out.append(_group("heading", t, "all", lo, hi, path=out[parent]["path"] + [t], parent=parent))
                row_head[sg] = len(out) - 1
                continue
            box = row_head.get(sg, heads.get(sg, ti))
            if it["kind"] == "rule" and self.is_selection(it):
                g = self.selection(it, k)
                g["parent"], g["path"] = box, out[box]["path"] + [" ".join(it["text"].split())]
                out.append(g)
                cur[box] = len(out) - 1
                continue
            self._place(items, k, it, cur.get(box, box), out, alts)
        for h in sorted((set(heads.values()) | set(row_head.values())) - {ti}):   # a heading holding one child group and nothing else is that group
            kids = [i for i, g in enumerate(out) if g is not None and g["parent"] == h]
            if len(kids) == 1 and not out[h]["members"] and not any(g is not None and g["parent"] == kids[0] for g in out):
                c = out[kids[0]]
                for f in ("operator", "rule", "members", "count_min", "count_max"):
                    out[h][f] = c[f] or out[h][f]
                if c["credits_min"] is not None:
                    out[h]["credits_min"], out[h]["credits_max"] = c["credits_min"], c["credits_max"]
                out[h]["prose"] += c["prose"]
                out[kids[0]] = None
        out[:] = _drop_none(out)

    def _place(self, items, k, it, box, out, alts):
        """A row inside a group: an alternative pair or an in-row 'OR' becomes a one_of group; a selection row inside
        a plan term becomes a child group; rule rows and notes are prose; other rows are members."""
        if it["kind"] == "alternative" and it.get("alt_of") is not None:
            return   # placed with its base row
        if it["kind"] == "alternative" and not it["codes"]:
            out[box]["prose"].append(k)   # 'or have the approval of the committee': prose, not a course option
            return
        if it["kind"] in ("rule", "note"):
            if it["kind"] == "rule" or not self.is_selection(it):
                out[box]["prose"].append(k)
                return
        if it["kind"] == "grid_item" and not it["codes"] and self.is_selection(it):
            g = self.selection(it, k)
            g["parent"], g["path"] = box, out[box]["path"] + [" ".join(it["text"].split())]
            out.append(g)
            return
        if k in alts or (it["codes"] and self.or_row.search(it["text"])):
            lo, hi = _range(it["hours"])
            mem = [k]
            while mem[-1] in alts:   # 'A' / 'or B' / 'or C': one choice
                mem.append(alts[mem[-1]])
            out.append(_group("alternative", "", "one_of", lo, hi, rule=mem, members=mem, parent=box,
                              path=out[box]["path"]))
            return
        out[box]["members"].append(k)


def _group(source, name, op, lo, hi, rule=(), members=(), path=(), parent=None):
    return {"source": source, "name": name, "path": list(path), "parent": parent, "operator": op, "credits_min": lo, "credits_max": hi,
            "count_min": None, "count_max": None, "rule": list(rule), "members": list(members), "prose": []}


def _drop_none(out):
    """Remove merged groups (None) and renumber parents."""
    new = {}
    for i, g in enumerate(out):
        if g is not None:
            new[i] = len(new)
    kept = []
    for i, g in enumerate(out):
        if g is not None:
            g["parent"] = new.get(g["parent"]) if g["parent"] is not None else None
            kept.append(g)
    return kept
