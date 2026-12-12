"""L4 request types: build a segment-numbered unit, call the model, validate against the strict schema, slice verbatim.
Text fields come back as segment numbers and code slices them; small values (numbers, dates, vocabulary words, flags,
lists) come back with the segment that prints them and are checked against that segment. Retry once on the same model
with the validator's error, then escalate (D16). A unit with no candidate text gets no call (D17)."""
import collections
import datetime
import functools
import json
import re
from pathlib import Path

from .llm import TOKEN_MARGIN, Client, PauseError, TransportError, estimate_tokens, numbered, segments
from .schemas import l4_fields

ROOT = Path(__file__).resolve().parents[1]


def _evidence(profile="default"):
    import yaml
    return yaml.safe_load((ROOT / "config" / "profiles" / f"{profile}.yaml").read_text()).get("l4_value_evidence", {})


EVIDENCE = _evidence()   # field -> pattern its evidence segment must match (config, not code)


def load_prompt(name, fields):
    """Prompt file: 'version: ...' header, '---', body. Every schema field must be named in the body and no unknown
    '*_raw' field may appear (strict schema: a renamed column fails here, not silently in production)."""
    head, body = (ROOT / "prompts" / f"{name}.md").read_text().split("\n---\n", 1)
    named = {w.strip() for h in re.findall(r"^- ([a-z][a-z0-9_]*(?: / [a-z][a-z0-9_]*)*):", body, re.M) for w in h.split("/")}   # '- a / b:' names two
    missing, unknown = set(fields) - named, named - set(fields)
    if missing or unknown:
        raise ValueError(f"prompt {name} out of sync with the schema: missing {sorted(missing)}, unknown {sorted(unknown)}")
    return head.replace("version:", "").strip(), body.strip()


WORDS = {w: float(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}   # ponytail: English up to twelve; extend when a catalog spells larger counts


def _num(s):
    return float(s.replace(",", ""))


def printed(val, s):
    """True when number val is printed in s, as digits or as an English number word ('four-year' prints 4)."""
    nums = [_num(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]
    nums += [WORDS[w] for w in re.findall(r"[a-z]+", s.lower()) if w in WORDS]
    try:
        return _num(str(val)) in nums
    except ValueError:
        return False


def expand_ids(v, n):
    """[2, "4-7", 9] -> [2, 4, 5, 6, 7, 9]; None when anything is malformed or out of 1..n (runs keep output short)."""
    if not isinstance(v, list):
        return None
    out = set()
    for x in v:
        if isinstance(x, int) and 1 <= x <= n:
            out.add(x)
            continue
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", x) if isinstance(x, str) else None   # "7" or "3-9"
        if not m or not 1 <= int(m[1]) <= int(m[2] or m[1]) <= n:
            return None
        out.update(range(int(m[1]), int(m[2] or m[1]) + 1))
    return sorted(out)


def value_error(k, v, spec, n, seg):
    """Why the VALUE answer v for field k is malformed or unsupported, else None. Form {"value", "segment"}; numbers
    printed in the segment and, for profiled fields, the segment names the category; dates carry a printed year. A
    list value may cite several segments (owner 12-03): each item printed in one of them."""
    kind = spec["kind"]
    at = v.get("segment") if isinstance(v, dict) else None
    ids = at if kind == "list" and isinstance(at, list) and at else [at]
    if not isinstance(v, dict) or "value" not in v or not all(isinstance(i, int) and 1 <= i <= n for i in ids):
        return f'{k}: give {{"value": ..., "segment": <number 1..{n}>}}' + (" (a list may give several segments)" if kind == "list" else "")
    val, s = v["value"], seg(ids[0])
    if kind == "number":
        if not printed(val, s):
            return f"{k}: {val!r} is not printed in segment {v['segment']}"
        ev = EVIDENCE.get(k)
        if ev and not re.search(ev, s):
            return f"{k}: segment {v['segment']} does not state this category; give it only from a segment that names it, else omit"
    elif kind == "date":
        if not date_printed(str(val), s):
            return f"{k}: give YYYY, YYYY-MM or YYYY-MM-DD, a real date whose year, month and day are each printed in segment {v['segment']}"
    elif kind == "vocab":
        if val not in spec["vocab"]:
            return f"{k}: {val!r} is not one of {spec['vocab']}"
    elif kind == "flag":
        if val not in (0, 1, "0", "1"):
            return f"{k}: give 0 or 1"
    elif kind == "list":
        if not isinstance(val, list) or not all(isinstance(x, str) and any(x in seg(i) for i in ids) for x in val):
            return f"{k}: give a list of strings, each printed in one of segments {ids}"
    return None


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def printed_dates(s):
    """Every date expression printed in s, as YYYY-MM-DD, YYYY-MM or YYYY (each expression whole, G2bR-02): ISO
    ('2022-08-15', '2022-08'), numeric month/day/year ('8/15/2022'), month names with or without a day ('August 15,
    2022', '15 August 2022', 'Aug. 2022'), and a bare year."""
    mon = r"(?P<m>" + "|".join(f"{n[:3]}(?:{n[3:]}|{n[3]})?\\.?" if n == "september" else f"{n[:3]}(?:{n[3:]})?\\.?" for n in MONTHS) + r")"   # 'Sept.' (G2bR2-04)
    v = re.sub(r"\d+(?:[./-]\d+)*\.\d+(?:[./-]\d+)*", " ", s)   # numeric forms: version numbers ('8.15.2022.1', '2022.1') hold no date or year (G2bR4-01)
    out = set()
    for m in re.finditer(r"(?<![\d.-])(\d{4})-(\d\d)(?:-(\d\d))?(?![\d-]|\.\d)", v):
        out.add("-".join(x for x in m.groups() if x))
    for m in re.finditer(r"(?<![\d/.-])(\d{1,2})([/-])(\d{1,2})\2(\d{4})(?![\d/-]|\.\d)", v):   # one separator throughout: 8/15/2022, 8-15-2022; dots read as version numbers ('8.15.2022.1', G2bR3-01)
        out.add(f"{m[4]}-{int(m[1]):02d}-{int(m[3]):02d}")
    sep = r"(?:\s*[,.]\s*|\s+)"   # 'August 15, 2022', 'August 15,2022', 'Sept. 1. 2017' (G2bR2-04)
    for pat in (mon + r"\s*(?P<d>\d{1,2})(?:st|nd|rd|th)?" + sep + r"(?P<y>\d{4})", r"(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+" + mon + r",?\s+(?P<y>\d{4})",
                mon + r",?\s*(?P<y>\d{4})"):
        for m in re.finditer(r"\b" + pat + r"\b(?!\.\d)", s, re.I):   # month names read on the unmasked text ('Sept. 1.2017', G2bR5 code review)
            mo = next(k for k, n in enumerate(MONTHS, 1) if m["m"].lower().startswith(n[:3]))
            out.add(f"{m['y']}-{mo:02d}" + (f"-{int(m['d']):02d}" if m.groupdict().get("d") else ""))
    out |= set(re.findall(r"(?<!\d)(\d{4})(?!\d)", v))
    return out


def date_printed(val, s):
    """A real date (YYYY, YYYY-MM, YYYY-MM-DD) that one printed date expression in s states, whole or as its leading
    part ('2022' from 'August 15, 2022'); components from different expressions never combine (G2b-04, G2bR-02)."""
    m = re.fullmatch(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?", val)
    if not m or (m[3] and not m[2]):
        return False
    try:
        datetime.date(int(m[1]), int(m[2] or 1), int(m[3] or 1))
    except ValueError:
        return False
    return any(d == val or d.startswith(val + "-") for d in printed_dates(s))


def whole(ids, text, segs):
    """ids plus the other parts of every sentence they cut (owner 12-03): a sentence printed across two PDF blocks is two
    segments (each keeps its own block id); one ending without sentence punctuation, then a blank line (the block
    joint), then a lowercase start continues it. Citing one part cites the whole sentence."""
    cont = {i for i in range(1, len(segs)) if "\n\n" in text[segs[i - 1][1]:segs[i][0]]
            and text[segs[i - 1][0]:segs[i - 1][1]].rstrip()[-1:] not in ".:;?!)" and text[segs[i][0]:segs[i][1]].lstrip()[:1].islower()}
    out = set(ids)   # cont holds i when segment i continues into segment i + 1
    for i in sorted(out):
        j = i
        while j - 1 in cont:
            j -= 1
            out.add(j)
        j = i
        while j in cont:
            j += 1
            out.add(j)
    return sorted(out)


def validate(resp, fields, text, segs, dropped=None):
    """Returns (clean dict, error or None). Text fields: sorted segment numbers. Value fields: {'value', 'segment'}.
    With dropped={} (the retry and the escalation, D16 as amended 11-30 and 12-03), a malformed or unsupported value
    (not printed in its segment, the segment does not name its category, wrong form) is left blank and its reason
    recorded in dropped, instead of failing the unit. Skeleton errors (not an object, unknown field, bad segment lists)
    always fail."""
    if not isinstance(resp, dict):
        return None, "response is not a JSON object"
    n, clean = len(segs), {}
    seg = lambda k: text[segs[k - 1][0]:segs[k - 1][1]]
    for k, v in resp.items():
        if k not in fields:
            if dropped is None:
                return None, f"unknown field {k!r}"
            dropped[k] = f"unknown field {k!r}: dropped"   # D16 amended 12-03 (owner): on the retry and the escalation
            continue
        kind = fields[k]["kind"]
        if kind == "text":
            ids = expand_ids(v, n)
            if ids is None:
                return None, f'{k}: give a list of segment numbers between 1 and {n} (a run may be written "3-9")'
            if ids:
                clean[k] = whole(ids, text, segs)
            continue
        if v in (None, "", [], {}):
            continue
        why = value_error(k, v, fields[k], n, seg)
        if why:   # D16 amended 11-30 and 12-03: on the retry and the escalation a bad value is dropped, the unit kept
            if dropped is None:
                return None, why
            dropped[k] = why
            continue
        val = v["value"]
        clean[k] = {"value": int(val) if kind == "flag" else val, "segment": v["segment"]}
    return clean, None


def slice_fields(text, segs, clean):
    """Verbatim text per text field (adjacent segments as one slice when only whitespace lies between them, others
    joined by a space); values as given. A row's printed hours sit between row segments ('[3]', shown to the model):
    they never enter a slice (M3b: 'Select 3 hours from the following: [3]' was sliced as one run)."""
    out = {}
    for k, ids in clean.items():
        if isinstance(ids, dict):
            out[k] = ids["value"]
            continue
        parts, run = [], [ids[0]]
        for x in ids[1:]:
            if x == run[-1] + 1 and not text[segs[run[-1] - 1][1]:segs[x - 1][0]].strip():
                run.append(x)
            else:
                parts.append(run)
                run = [x]
        parts.append(run)
        out[k] = " ".join(text[segs[r[0] - 1][0]:segs[r[-1] - 1][1]].strip() for r in parts)
    return out


# ---- units: (unit id, header line, text, segments, segment -> block id) ----

def course_unit(course):
    """The unit text is the course description: prerequisites, restrictions, repeatability, credit relationships,
    frequency and format are deterministic fields already, and leaving them out stops the model mistaking them for
    sub-fields (repeat limits read as credit increments). Slices stay verbatim (substrings of course_description_raw)."""
    text = course.get("course_description_raw") or ""
    return course["course_code_raw"], f"Course: {course['course_code_raw']} {course.get('course_title_raw', '')}\nDescription:\n", text, segments(text), None


STRUCTURAL = {"grid_item", "plan_heading", "table_item", "term_total", "total", "alternative", "core_table_item", "core_total", "core_alternative"}


def covered_blocks(items):
    """Blocks L3 already parsed as grid or table rows: never sent as prose."""
    return {b for i in items if i["kind"] in STRUCTURAL for b in i["blocks"]}


def _norm(t):
    return " ".join(t.split()).lower()


def unit_ids(programs):
    """{id(program): unit id}: the title, or title#section when titles repeat (two records, one title), so no unit's
    result overwrites another's. Every program-level request type and join uses this one rule."""
    n = collections.Counter(p["title"] for p in programs)
    return {id(p): p["title"] + (f"#{p['section_id']}" if n[p["title"]] > 1 else "") for p in programs}


def add_rows(rows, text, segs, owner, labels):
    """Append L3 rows [(owner key, item)] to a unit, one segment per row (the row text, whitespace collapsed), table
    headings as labels. A row's printed hours follow it as ' [3]', shown to the model and outside every slice."""
    head = None
    for n, it in rows:
        h = "Footnotes:" if it["kind"] == "footnote" else "Table: " + " > ".join(x for x in (it.get("group"), it.get("subgroup")) if x)
        if h != head:
            labels[len(segs)] = h
            head = h
        line = " ".join(it["text"].split())
        text += ("\n" if text else "") + line
        segs.append((len(text) - len(line), len(text)))   # the slice is the row text only
        text += f" [{it['hours']}]" if it.get("hours") else ""
        owner.append(n)
    return text


def item_rows(items, kinds=None):
    """{program_id: [(owner key, item)]}: owner 'item:<program_id>:<index among that program's items>' (the key the
    requirement groups use), only items of the given kinds (all when None)."""
    out, seen = collections.defaultdict(list), collections.Counter()
    for it in items:
        k = seen[it.get("program_id")]
        seen[it.get("program_id")] += 1
        if kinds is None or it["kind"] in kinds:
            out[it.get("program_id")].append((f"item:{it.get('program_id')}:{k}", it))
    return out


def program_unit(program, blocks, covered, governing=(), uid=None):
    """The program's prose plus the prose of the program records that govern it (a parent overview such as
    'History — MA, PhD, Graduate Certificate' above 'History — PhD'), labelled by heading, so the model picks only what
    applies to THIS program. The program's own heading block is left out (the header names the program). Blocks are
    segmented one by one: no segment crosses a block and every slice keeps its block id. Table rows are left out
    (program_fields v7 and v8 added them; not adopted, owner 12-04)."""
    text, segs, owner, labels = "", [], [], {}
    parts = [(g, f"Governing text (heading: {g['title']}):") for g in governing] + [(program, "Program text:")]
    for prog, label in parts:
        first = True
        for bid in prog["blocks"]:
            b = blocks.get(bid)
            if b is None or b["kind"] != "text" or bid in covered or not b["text"].strip():
                continue
            if bid == prog["blocks"][0] and _norm(b["text"]) == _norm(prog["title"]):
                continue
            if first:
                labels[len(segs)] = label
                first = False
            if text:
                text += "\n\n"
            start = len(text)
            text += b["text"].rstrip()
            for a, z in segments(b["text"].rstrip()):
                segs.append((start + a, start + z))
                owner.append(bid)
    if not any(o in program["blocks"] for o in owner) and not governing:
        segs, owner = [], []   # nothing of its own and nothing governing: D17 skip
    head = f"Program: {program['title']}\nPath: {' > '.join(program.get('path', []))}\n"
    return uid or program["title"], head, text, segs, owner, labels


# ---- program requirements (PLAN Phase 3 step 3a merged with the 04 group semantics, owner 12-03) ----
# One unit per program: the L3 table rows, rules and footnotes as segments (headings as labels), then the prose no L3
# item used, from the program and its governing parents. The model returns every requirement group as segment numbers
# plus small values; code slices the text and takes member codes from the L3 items or, for prose, by the L3 rules.

GROUP_EXTRA = {"members": {"kind": "text"}, "parent": {"kind": "parent"}, "group": {"kind": "ref"}}
GROUP_EXCLUDE = ["group_bundle_id"]   # a generated id, not text: assigned at assembly (Phase 4) to the bundles the groups state (G2b-09)
GRID_KINDS = {"grid_item", "plan_heading", "term_total"}   # plan-of-study rows stay deterministic (sequence fields come from L3)


def validate_groups(resp, fields, text, segs, dropped=None):
    """{"groups": [{field: answer}]} -> (clean, error or None). Answer forms by kind: text -> segment numbers;
    number -> {"value", "segment"} printed in a segment of this group; vocab -> one stated word; flag -> {"value": 0|1,
    "segment"}; list -> {"value": [strings printed in the segment], "segment"}; parent -> number of an earlier group.
    With dropped={} (the retry, D16 amended) a value failing its content check is dropped with its reason; format
    errors always fail. A segment is a member of at most one group."""
    if not isinstance(resp, dict) or set(resp) != {"groups"} or not isinstance(resp["groups"], list):
        return None, 'give {"groups": [...]}'
    n, out, seen = len(segs), [], set()
    seg = lambda k: text[slice(*segs[k - 1])]
    for gi, g in enumerate(resp["groups"], 1):
        if not isinstance(g, dict):
            return None, f"group {gi}: give an object"
        if set(g) - set(fields):
            if dropped is None:
                return None, f"group {gi}: unknown keys {sorted(set(g) - set(fields))}; use only {sorted(fields)}"
            dropped[f"{gi}.unknown"] = f"group {gi}: unknown keys {sorted(set(g) - set(fields))}: dropped"   # D16 amended 12-03 (owner)
            g = {k: v for k, v in g.items() if k in fields}
        clean = {}
        for k, v in g.items():
            if fields[k]["kind"] == "text" and v not in (None, []):
                ids = expand_ids(v, n)
                if ids is None:
                    return None, f'group {gi} {k}: give a list of segment numbers between 1 and {n} (a run may be written "3-9")'
                if ids:
                    clean[k] = ids
        if not clean:
            return None, f"group {gi}: give at least one segment (rule or members)"
        both = set(clean.get("requirement_rule_raw", [])) & set(clean.get("members", []))
        if both:   # a member row is never the rule: members win, on every attempt (flash writes the rule as one range over
            # the table; a retry for it doubled the cost with no gain, PROMPT_LOG program_requirements v3); recorded per group
            clean["requirement_rule_raw"] = [i for i in clean["requirement_rule_raw"] if i not in both]
            if not clean["requirement_rule_raw"]:
                del clean["requirement_rule_raw"]
            clean["normalized"] = f"rule segments {sorted(both)} are members: removed from the rule"
        dup = seen & set(clean.get("members", []))
        if dup:
            return None, f"group {gi}: segments {sorted(dup)} are members of an earlier group"
        seen |= set(clean.get("members", []))
        own = {i for k, ids in clean.items() if k != "normalized" for i in ids}
        v = g.get("parent")
        if v not in (None, "", [], {}):   # nesting only: an invalid parent is dropped with its reason, never fails the unit
            if isinstance(v, int) and 1 <= v < gi:
                clean["parent"] = v
            elif dropped is not None:
                dropped[f"{gi}.parent"] = f"group {gi} parent {v!r} is not an earlier group"
            else:
                clean["normalized"] = (clean.get("normalized", "") + f"; parent {v!r} is not an earlier group: dropped").lstrip("; ")
        err = _group_values(gi, g, fields, own, seg, n, dropped, clean)
        if err:
            return None, err
        out.append(clean)
    return {"groups": out}, None


def _group_values(gi, g, fields, own, seg, n, dropped, clean):
    """The value answers of one group (number, vocab, flag, list) into clean, each checked against the group's own
    segments (own). Returns the first error; with dropped={} (retry, escalation: D16 amended) a value failing its
    content check is dropped with its reason instead."""
    for k, v in g.items():
        kind = fields[k]["kind"]
        if kind in ("text", "parent", "ref") or v in (None, "", [], {}):
            continue
        why = None
        if kind == "vocab":
            why = None if v in fields[k]["vocab"] else f"group {gi} {k}: {v!r} is not one of {fields[k]['vocab']}"
        elif kind == "list":   # plain strings, each printed in one of this group's segments
            why = (f"group {gi} {k}: give a list of strings" if not isinstance(v, list) or not all(isinstance(x, str) for x in v) else
                   None if all(any(x in seg(i) for i in own) for x in v) else f"group {gi} {k}: {v} not all printed in this group's segments")
        elif not isinstance(v, dict) or not isinstance(v.get("segment"), int) or not 1 <= v["segment"] <= n or "value" not in v:
            why = f'group {gi} {k}: give {{"value": ..., "segment": <number 1..{n}>}}'
        elif v["segment"] not in own:   # number or flag: evidence from this group's own segments (G2b-04)
            why = f"group {gi} {k}: segment {v['segment']} is not one of this group's segments"
        elif kind == "flag":
            why = None if v["value"] in (0, 1, "0", "1") else f"group {gi} {k}: give 0 or 1"
        elif not printed(v["value"], seg(v["segment"])):
            why = f"group {gi} {k}: {v['value']!r} is not printed in segment {v['segment']}"
        if why:   # D16 amended 11-30 and 12-03: on the retry and the escalation a bad value is dropped, the unit kept
            if dropped is None:
                return why
            dropped[f"{gi}.{k}"] = why
            continue
        clean[k] = v if kind in ("vocab", "list") else {"value": int(v["value"]) if kind == "flag" else v["value"], "segment": v["segment"]}
    return None


_PARSER = None


def _parser():
    global _PARSER
    if _PARSER is None:   # ponytail: default profile only, as EVIDENCE; pass the run's profile when a second one exists
        import yaml
        from .parsers.requirements import RequirementParser
        _PARSER = RequirementParser(yaml.safe_load((ROOT / "config" / "profiles" / "default.yaml").read_text()))
    return _PARSER


def finish_groups(text, segs, clean, owner):
    """Text fields sliced verbatim; each member segment becomes one item. A member that is an L3 row keeps its item
    reference (codes already parsed); a prose member's codes and mentions come from the L3 rules (members,
    '(Replaces ...)' and prerequisite mentions, level ranges skipped)."""
    seg = lambda i: text[slice(*segs[i - 1])].strip()
    out = []
    for g in clean["groups"]:
        items = []
        for i in g.get("members", []):
            src = owner[i - 1] if owner else None
            codes, mentions = _parser().expand(seg(i))
            items.append({"text": seg(i), "codes": codes, "mentions": mentions, "segment": i, "source": src})
        texts = {k: v for k, v in g.items() if k != "members" and isinstance(v, list) and all(isinstance(i, int) for i in v)}   # segment lists; LIST values hold strings
        out.append({"fields": slice_fields(text, segs, texts) | {k: (v["value"] if isinstance(v, dict) else v) for k, v in g.items() if k not in texts and k != "members"},
                    "items": items, "sources": {k: sorted({owner[i - 1] for i in v}) for k, v in texts.items()} if owner else {},
                    "segments": g})
    return {"groups": out}, {}


# ---- 04 hybrid (M3, owner 12-03): L3 groups fixed, the model adds prose groups and rule text or values to them ----
OPERATOR = "requirement_operator"
L3_VALUES = {"operator": OPERATOR, "credits_min": "requirement_group_credits_min", "credits_max": "requirement_group_credits_max",
             "count_min": "requirement_group_course_count_min", "count_max": "requirement_group_course_count_max"}


def _same(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def validate_hybrid(resp, fields, text, segs, dropped=None, ctx=None):
    """{"groups": [entry]}: an entry with "group": "G<k>" adds rule text or values to L3 group k (its members and
    parent are fixed); any other entry is a new prose group (members: segments no L3 group holds; parent "G<k>" or
    the number of an earlier new group). Owner 12-03: a value that differs from the one code read from the printed
    table is kept only when it cites a segment outside the L3 rule and member rows (a prose row, footnote or text);
    an operator change needs such a segment among the entry's text answers. Value checks as in validate_groups."""
    if not isinstance(resp, dict) or set(resp) != {"groups"} or not isinstance(resp["groups"], list):
        return None, 'give {"groups": [...]}'
    L3, fixed, taken = ctx["groups"], set(ctx["fixed"]), set(ctx["members"])
    n, out, seen, given = len(segs), [], set(), set()
    rule_of = {i: f"G{k}" for k, g in enumerate(L3, 1) for i in g["rule"]}   # a segment states one group's rule (L3 rule rows included)
    seg = lambda k: text[slice(*segs[k - 1])]
    for gi, g in enumerate(resp["groups"], 1):
        if not isinstance(g, dict):
            return None, f"group {gi}: give an object"
        if set(g) - set(fields):
            if dropped is None:
                return None, f"group {gi}: unknown keys {sorted(set(g) - set(fields))}; use only {sorted(fields)}"
            dropped[f"{gi}.unknown"] = f"group {gi}: unknown keys {sorted(set(g) - set(fields))}: dropped"   # D16 amended 12-03 (owner)
            g = {k: v for k, v in g.items() if k in fields}
        ref, clean = g.get("group"), {}
        if ref is not None:
            m = re.fullmatch(r"G(\d+)", str(ref))
            if not m or not 1 <= int(m[1]) <= len(L3):
                return None, f'group {gi}: "group" must be one of G1-G{len(L3)}' if L3 else f'group {gi}: no groups were found by code: omit "group"'
            if ref in given:
                return None, f"group {gi}: {ref} is given twice: put all its answers in one entry"
            if g.get("members") or g.get("parent") is not None:
                return None, f"group {gi}: {ref} was found by code: its members and parent are fixed; give only rule text and values"
            given.add(ref)
            clean["group"] = ref
        for k, v in g.items():
            if fields[k]["kind"] == "text" and v not in (None, []):
                ids = expand_ids(v, n)
                if ids is None:
                    return None, f'group {gi} {k}: give a list of segment numbers between 1 and {n} (a run may be written "3-9")'
                if ids:   # a sentence split across blocks is cited whole; a member stays one item (ponytail: a member cut by a block joint stays cut)
                    clean[k] = ids if k == "members" else whole(ids, text, segs)
        texts = [i for k, ids in clean.items() if k != "group" for i in ids]
        if ref is None and not texts:
            return None, f"group {gi}: give at least one segment (rule or members)"
        both = set(clean.get("requirement_rule_raw", [])) & (taken | set(clean.get("members", [])))
        if both:   # a member row is never the rule (as in validate_groups): members win, recorded
            clean["requirement_rule_raw"] = [i for i in clean["requirement_rule_raw"] if i not in both]
            if not clean["requirement_rule_raw"]:
                del clean["requirement_rule_raw"]
            clean["normalized"] = f"rule segments {sorted(both)} are members: removed from the rule"
        dup = (taken | seen) & set(clean.get("members", []))
        if dup:
            return None, f"group {gi}: segments {sorted(dup)} are members of another group"
        seen |= set(clean.get("members", []))
        me = ref or f"entry {gi}"
        other = {i: rule_of[i] for i in clean.get("requirement_rule_raw", []) if rule_of.get(i, me) != me}
        if other:
            why = f"group {gi}: segments {sorted(other)} are already the rule of {sorted(set(other.values()))}: one sentence states one group's rule"
            if dropped is None:
                return None, why
            # retry and escalation (owner 12-03, as D16 for content errors): the first group to claim a sentence keeps it
            dropped[f"{gi}.requirement_rule_raw"] = why
            clean["requirement_rule_raw"] = [i for i in clean["requirement_rule_raw"] if i not in other]
            if not clean["requirement_rule_raw"]:
                del clean["requirement_rule_raw"]
            if ref is None and not any(k not in ("normalized",) for k in clean):
                dropped[f"{gi}"] = f"group {gi}: nothing left once its rule was dropped: entry dropped"
                out.append({"dropped": True})   # keeps entry numbers (parent references) aligned
                continue
            texts = [i for k, ids in clean.items() if k not in ("group", "normalized") for i in ids]
        rule_of |= {i: me for i in clean.get("requirement_rule_raw", [])}
        base = L3[int(ref[1:]) - 1] if ref else None
        if g.get(OPERATOR) == "rule_only" and (clean.get("members") or (base and base["member_refs"])):
            why = f"group {gi}: rule_only means no members, but {me} has members"
            if dropped is None:
                return None, why
            dropped[f"{gi}.{OPERATOR}"] = why
            g = {k: v for k, v in g.items() if k != OPERATOR}
        own = {i for k, ids in clean.items() if k not in ("normalized", "group") for i in ids}
        own |= set(base["rule"] + base["members"] + base["prose"]) if base else set()
        p = g.get("parent")
        if ref is None and p not in (None, "", [], {}):   # nesting only: an invalid parent is dropped with its reason
            ok = (isinstance(p, str) and re.fullmatch(r"G(\d+)", p) and 1 <= int(p[1:]) <= len(L3)) or \
                 (isinstance(p, int) and 1 <= p < gi and "group" not in out[p - 1] and "dropped" not in out[p - 1])
            if ok:
                clean["parent"] = p
            elif dropped is not None:
                dropped[f"{gi}.parent"] = f"group {gi} parent {p!r} is not a G group or an earlier new group"
            else:
                clean["normalized"] = (clean.get("normalized", "") + f"; parent {p!r} is not a G group or an earlier new group: dropped").lstrip("; ")
        err = _group_values(gi, g, fields, own, seg, n, dropped, clean)
        if err:
            return None, err
        for key, col in (L3_VALUES.items() if base else ()):   # owner 12-03: a code-read value changes only on prose evidence
            if col not in clean or base[key] is None:
                continue
            new = clean[col] if key == "operator" else clean[col]["value"]
            if _same(new, base[key]):
                continue
            # an operator change cites its prose in this entry's rule text, not in another field (G2b-03)
            prose = [i for i in clean.get("requirement_rule_raw", []) if i not in fixed] if key == "operator" else \
                [clean[col]["segment"]] * (clean[col]["segment"] not in fixed)
            cues = (ctx or {}).get("cues", {}).get(new) if key == "operator" else None
            if prose and cues is not None and not any(re.search(c, " ".join(seg(i) for i in prose), re.I) for c in cues):
                prose = []   # the cited rule text does not state the new operator: the code-read one stays (G2bR-03)
            if not prose:
                why = (f"group {gi} {col}: {ref} reads {base[key]!r} from the printed rows; to change it to {new!r}, cite the prose segment "
                       f"that states it" + (" in the entry's rule text" if key == "operator" else ""))
                if dropped is None:
                    return None, why
                dropped[f"{gi}.{col}"] = why
                del clean[col]
        out.append(clean)
    return {"groups": out}, None


def finish_hybrid(text, segs, clean, owner, ctx=None):
    """One merged group list per program: every L3 group (code-read values, plus the model's rule text and values; a
    changed value keeps the code-read one in 'l3_values'), then the new prose groups (members as in finish_groups).
    Keys: L3 groups 'G<k>', new groups 'N<j>'; parent is a key."""
    L3 = ctx["groups"]
    seg = lambda i: text[slice(*segs[i - 1])].strip()
    att = {g["group"]: g for g in clean["groups"] if "group" in g}
    is_seg = lambda v: isinstance(v, list) and all(isinstance(i, int) for i in v)
    out, new_key = [], {}
    for k, base in enumerate(L3, 1):
        a = att.get(f"G{k}", {})
        texts = {f: v for f, v in a.items() if is_seg(v) and f not in ("members", "group")}
        rule = sorted(set(base["rule"]) | set(texts.get("requirement_rule_raw", [])))
        if rule:
            texts["requirement_rule_raw"] = rule
        vals = {col: base[key] for key, col in L3_VALUES.items() if base[key] is not None}
        mine = {f: (v["value"] if isinstance(v, dict) else v) for f, v in a.items() if f not in texts and f not in ("group", "normalized")}
        changed = {f: vals[f] for f, v in mine.items() if f in vals and not _same(v, vals[f])}
        out.append({"key": f"G{k}", "l3": base["key"], "name": base["name"], "path": base["path"],
                    "parent": f"G{base['parent']}" if base["parent"] else None,
                    "fields": slice_fields(text, segs, texts) | vals | mine, "l3_values": changed,
                    "items": [{"source": r, "segment": base["ref_seg"].get(r)} for r in base["member_refs"]],
                    "sources": {f: sorted({owner[i - 1] for i in v}) for f, v in texts.items()} if owner else {},
                    "segments": a, "normalized": a.get("normalized")})
    for gi, g in enumerate(clean["groups"], 1):
        if "group" in g or "dropped" in g:
            continue
        new_key[gi] = f"N{len(new_key) + 1}"
        items = []
        for i in g.get("members", []):
            codes, mentions = _parser().expand(seg(i))
            items.append({"text": seg(i), "codes": codes, "mentions": mentions, "segment": i, "source": owner[i - 1] if owner else None})
        texts = {f: v for f, v in g.items() if f != "members" and is_seg(v)}
        p = g.get("parent")
        out.append({"key": new_key[gi], "l3": None, "parent": p if isinstance(p, str) else new_key.get(p),
                    "fields": slice_fields(text, segs, texts) | {f: (v["value"] if isinstance(v, dict) else v) for f, v in g.items()
                                                                if f not in texts and f not in ("members", "parent", "normalized")},
                    "items": items, "sources": {f: sorted({owner[i - 1] for i in v}) for f, v in texts.items()} if owner else {},
                    "segments": g, "normalized": g.get("normalized")})
    return {"groups": out}, {}


def l3_context(groups, owner):
    """The L3 groups of one program in segment numbers (owner: segment owners of the unit) and the header lines that
    show them to the model."""
    at = {o: i for i, o in enumerate(owner, 1)}
    pos = {g["key"]: n for n, g in enumerate(groups, 1)}
    segs_of = lambda refs: [at[r] for r in refs if r in at]
    ctx = {"groups": [], "fixed": set(), "members": set()}
    lines = ['Groups found by code (fixed). Refer to one as "G<number>":']
    for n, g in enumerate(groups, 1):
        c = {"key": g["key"], "name": g["name"], "path": g["path"], "parent": pos.get(g["parent"]), "source": g["source"],
             "rule": segs_of(g["rule"]), "members": segs_of(g["members"]), "prose": segs_of(g["prose"]),
             "member_refs": g["members"], "ref_seg": {r: at[r] for r in g["members"] if r in at}} | {k: g[k] for k in L3_VALUES}
        ctx["groups"].append(c)
        ctx["fixed"] |= set(c["rule"] + c["members"])
        ctx["members"] |= set(c["members"])
        cr = "" if g["credits_min"] is None else f"; credits {g['credits_min']}" + (f"-{g['credits_max']}" if g["credits_max"] != g["credits_min"] else "")
        cnt = "" if g["count_min"] is None else f"; courses {g['count_min']}" + (f"-{g['count_max']}" if g["count_max"] != g["count_min"] else "")
        hidden = len(g["members"]) - len(c["members"])
        parts = [f"rule {compact(c['rule'])}" if c["rule"] else "", f"members {compact(c['members'])}" if c["members"] else "",
                 f"{hidden} plan rows (not shown)" if hidden else "", f"other text {compact(c['prose'])}" if c["prose"] else ""]
        lines.append(f"G{n} {g['source']}" + (f' "{g["name"]}"' if g["name"] else "") + (f" (in G{c['parent']})" if c["parent"] else "")
                     + f": {g['operator'] or 'operator not stated'}{cr}{cnt}; " + "; ".join(x for x in parts if x))
    ctx["fixed"], ctx["members"] = sorted(ctx["fixed"]), sorted(ctx["members"])
    return ctx, "\n".join(lines) + "\n"


def compact(ids):
    """[3, 4, 5, 8] -> '[3-5, 8]' (the form the model answers in)."""
    runs = []
    for i in ids:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return "[" + ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs) + "]"


def _finish_fields(text, segs, clean, owner):
    at = lambda v: v if isinstance(v, list) else v["segment"] if isinstance(v["segment"], list) else [v["segment"]]
    blocks = {k: sorted({owner[i - 1] for i in at(v)}) for k, v in clean.items()} if owner else {}
    return slice_fields(text, segs, clean), blocks


def requirement_units(programs, blocks, items, groups=None, cues=None):
    """One unit per program (uid = title, or title#section when titles repeat). Segments: L3 rows other than grid rows
    (owner 'item:<program_id>:<index among that program's items>', stable when other programs change), group headings
    as labels, then the prose no L3 item used from the program and its governing parents (owner = block id), all of it:
    a non-credit rule ('a dissertation and its defense') has no code or credit amount (G2b-01, owner 12-03; D17: a
    program with no rows and no prose gets no call). With groups (groups.jsonl of the run: M3 hybrid, owner 12-03) a plan row that is
    the rule of an L3 group ('Select 7 Credits in 6000-8999') is a segment too, every program with L3 groups gets a unit,
    the header lists the groups (l3_context) and the unit carries them as a 7th element for the validator and the merge."""
    by_pid = collections.defaultdict(list)
    for g in groups or []:
        by_pid[g["program_id"]].append(g)
    rule_refs = {r for g in groups or [] for r in g["rule"]}
    used = {b for i in items for b in i["blocks"]}
    by_title = {p["title"]: p for p in programs}
    ids = unit_ids(programs)
    rows = {pid: [(n, it) for n, it in r if it["kind"] not in GRID_KINDS or n in rule_refs] for pid, r in item_rows(items).items()}
    out = []
    for p in programs:
        uid = ids[id(p)]
        segs, owner, labels = [], [], {}
        text = add_rows(rows.get(p["section_id"], []), "", segs, owner, labels)
        _, _, ptext, psegs, powner, plabels = program_unit(p, blocks, used, [by_title[t] for t in p.get("path", []) if t in by_title])
        if psegs:
            base = len(text) + 2 if text else 0
            labels |= {len(segs) + k: v for k, v in plabels.items()}
            text += ("\n\n" if text else "") + ptext
            segs += [(a + base, z + base) for a, z in psegs]
            owner += powner
        head = f"Program: {p['title']}\nPath: {' > '.join(p.get('path', []))}\n"
        if groups is not None and by_pid.get(p["section_id"]):
            ctx, lines = l3_context(by_pid[p["section_id"]], owner)
            ctx["cues"] = cues or {}   # profile operator cues: an operator change must be stated by its rule text (G2bR-03)
            out.append((uid, head + lines, text, segs, owner, labels, ctx))
        elif segs:
            out.append((uid, head, text, segs, owner, labels) + ((l3_context([], owner)[0],) if groups is not None else ()))
    return out


# ---- 01 university fields (PLAN Phase 3 step 3b, owner 12-03) ----
UNIVERSITY_EXCLUDE = ["catalog_rights_policy_source"]   # provenance of catalog_rights_policy_raw: built by code from its blocks
CHUNK_TOKENS = 20000   # estimated tokens of chunk text as sent (llm.estimate_tokens; owner 12-03): requests stay under the 31,999 ceiling


def _page_blocks(blocks):
    """Non-empty text blocks by page, in block order."""
    by_page = {}
    for b in blocks.values():
        if b["kind"] == "text" and b["text"].strip():
            by_page.setdefault(b["page"], []).append(b)
    for v in by_page.values():
        v.sort(key=lambda b: int(b["id"].split(":b")[1]))
    return by_page


def _span(by_page, a, z):
    """(position, block) for the blocks from outline position a up to, not including, z ([page, block index])."""
    for pg in range(a[0], z[0] + 1):
        for b in by_page.get(pg, []):
            k = (pg, int(b["id"].split(":b")[1]))
            if a <= k < z:
                yield k, b


def university_units(sections, blocks, programs, skip_titles, chunk_tokens=CHUNK_TOKENS):
    """University-level text in chunks: every top-level outline section with no program unit and no course entries in
    full (skip_titles from the profile, e.g. an index), and the intro of the others (their text before the first child
    section). Section titles are labels; a chunk holds at most chunk_tokens (llm.estimate_tokens of each block as sent, segment markers included) and segments
    never cross a block."""
    tops = [s for s in sections if s["level"] == 1 and s.get("pos") and s["pos"][1] >= 0]
    prog_pages = [p["start_page"] for p in programs]
    by_page = _page_blocks(blocks)
    starts = {tuple(s["pos"]): s["title"] for s in sections if s.get("pos") and s["pos"][1] >= 0}
    spans = []
    for i, s in enumerate(tops):
        if s["title"].strip().lower() in skip_titles:
            continue
        whole = s["kind"] != "courses" and not any(s["start"] <= pg <= s["end"] for pg in prog_pages)
        idx = sections.index(s)
        child = sections[idx + 1] if idx + 1 < len(sections) and sections[idx + 1]["level"] > 1 and sections[idx + 1].get("pos") else None
        end = tuple(s["end_pos"]) if whole or child is None else tuple(child["pos"])
        spans.append((tuple(s["pos"]), end, "" if whole else " (intro)"))
    units, cur = [], None
    for a, z, tag in spans:
        for k, b in _span(by_page, a, z):
            bt = b["text"].rstrip()   # counted as sent: each segment with its '[n] ' marker
            n = estimate_tokens("\n".join(f"[{len(cur[3]) + i + 1 if cur else i + 1}] {bt[x:y]}" for i, (x, y) in enumerate(segments(bt))))
            if cur is None or (cur[2] and cur[6] + n > chunk_tokens):
                cur = [f"01:{len(units) + 1}", "", "", [], [], {}, 0]
                units.append(cur)
            cur[6] += n
            _, _, text, segs, owner, labels, _ = cur
            if k in starts:
                labels[len(segs)] = f"Section: {starts[k]}{tag if k == a else ''}"
            start = len(text) + (2 if text else 0)
            text = text + ("\n\n" if text else "") + b["text"].rstrip()
            for x, y in segments(b["text"].rstrip()):
                segs.append((start + x, start + y))
                owner.append(b["id"])
            cur[2] = text
    return [(u[0], f"University-level catalog text, chunk {u[0].split(':')[1]} of {len(units)}\n", u[2], u[3], u[4], u[5]) for u in units if u[3]]


def merge_university(results):
    """One 01 row from the chunk results, in chunk order: passage fields (text, name ending '_raw') join their slices
    with a blank line; any other field (values, short text such as a campus name; owner 12-03) keeps its first answer
    and any differing later answer is listed as a conflict; blocks are kept per field."""
    fields, blocks, conflicts = {}, {}, []
    for uid in sorted(results, key=lambda u: int(u.split(":")[1])):
        r = results[uid]
        for k, v in (r.get("fields") or {}).items():
            seg = (r.get("segments") or {}).get(k)
            if isinstance(seg, list) and k.endswith("_raw"):   # passage field
                fields[k] = (fields[k] + "\n\n" + v) if k in fields else v
            elif k not in fields:
                fields[k] = v
            elif fields[k] != v:
                conflicts.append({"field": k, "kept": fields[k], "other": v, "unit": uid})
            if k.endswith("_raw") or fields[k] == v:   # blocks of the kept answer only
                blocks.setdefault(k, []).extend(r.get("blocks", {}).get(k, []))
    if blocks.get("catalog_rights_policy_raw"):
        fields["catalog_rights_policy_source"] = [{"source_block_id": b, "pdf_page": int(b[1:5])} for b in dict.fromkeys(blocks["catalog_rights_policy_raw"])]
    return {"fields": fields, "blocks": blocks, "conflicts": conflicts}


# ---- shared overview units (PLAN Phase 3 step 3c, owner 12-03; D15: each overview extracted once) ----
OVERVIEW_FIELDS = ["college_description_raw", "department_description_raw"]


def program_units(sections, programs, college_word, generic_titles, separator, prefix):
    """College and department section of every program: {uid: {"college", "department", "governing", "via"}} (section
    ids or None). On the outline path: the college is the first title below the top level with a unit word (profile),
    the department the next title below it that is neither generic nor a program record. A program with no college on
    its path (a graduate or accelerated program) is matched by name (owner 12-03): the title before the separator (its
    governing parent's title if it has one, else its own) equals exactly one department title, else exactly one title
    of a program placed by path (profile prefix such as 'Curriculum in' and the award suffix removed). The match gives
    the college; it gives the department too only when the program has no governing parent (an accelerated program),
    since a governing parent's own overview is the department text of a graduate program. 'via' is 'path', 'name', or
    the ledger reason ('unit_unmatched', 'unit_ambiguous')."""
    by_id = {s["id"]: s for s in sections}
    prog_ids = {p["section_id"] for p in programs}
    generic = {t.lower() for t in generic_titles}
    uid = unit_ids(programs)

    def chain(sid):
        out, s = [], by_id.get(by_id[sid].get("parent")) if sid in by_id else None
        while s:
            out.append(s)
            s = by_id.get(s.get("parent"))
        return out[::-1]   # top down, the program's own section excluded

    out, depts, titles = {}, {}, {}
    key = lambda t: " ".join(re.sub(prefix, "", re.split(separator, t)[0]).lower().split())
    for p in programs:
        c = chain(p["section_id"])
        if "printed_heading" in (p.get("list_refs") or []) and p["section_id"] in by_id:
            c = c + [by_id[p["section_id"]]]   # a unit started by a printed heading sits inside its section ('Doctor of Pharmacy Curriculum' in its college's entry)
        col = next((s for s in c[1:] if re.search(college_word, s["title"])), None)
        if col is None:
            continue
        below = [s for s in c[c.index(col) + 1:] if s["title"].lower() not in generic and s["id"] not in prog_ids]
        dep = below[0] if below else None
        out[uid[id(p)]] = {"college": col["id"], "department": dep["id"] if dep else None, "governing": None, "via": "path"}
        titles.setdefault(key(p["title"]), set()).add((col["id"], dep["id"] if dep else None))
        if dep:
            depts.setdefault(key(dep["title"]), set()).add((col["id"], dep["id"]))
    for p in programs:
        if uid[id(p)] in out:
            continue
        gov = next((s for s in chain(p["section_id"])[::-1] if s["id"] in prog_ids), None)
        k = key((gov or p)["title"])
        hits = depts.get(k) or titles.get(k, set())
        col, dep = next(iter(hits)) if len(hits) == 1 else (None, None)
        out[uid[id(p)]] = {"college": col, "department": None if gov else dep, "governing": gov["id"] if gov else None,
                           "via": "name" if len(hits) == 1 else "unit_ambiguous" if hits else "unit_unmatched"}
    return out


def governing_overview_units(programs, blocks, covered, section_ids):
    """Department text of a graduate program (owner 12-03): ONE overview call on its governing parent's own prose
    (a parent such as 'History — MA, PhD, Graduate Certificate'), shared by its sibling programs (D15)."""
    units = []
    for p in programs:
        if p["section_id"] in section_ids:
            uid, head, text, segs, owner, labels = program_unit(p, blocks, covered)
            units.append((f"ov:{p['section_id']}", f"Overview of: {p['title']} (a department or program family)\n", text, segs, owner))
    return units


def overview_units(sections, blocks, section_ids, exclude=frozenset()):
    """One unit per college or department section: its prose before its first child heading (its heading block left
    out), minus excluded blocks (course entries and requirement rows printed inside the section: one college's span
    held 100 pages of course entries). Sections with an unresolved position give no unit (no candidate text, D17)."""
    by_id, by_page = {s["id"]: s for s in sections}, _page_blocks(blocks)
    units = []
    for sid in sorted(section_ids):
        s = by_id[sid]
        if not s.get("pos") or s["pos"][1] < 0:
            continue
        child = next((c for c in sections if c.get("parent") == sid and c.get("pos") and c["pos"][1] >= 0), None)
        a, z = tuple(s["pos"]), tuple(child["pos"] if child else s["end_pos"])
        text, segs, owner = "", [], []
        for k, b in _span(by_page, a, z):
            if b["id"] in exclude or (k == a and _norm(b["text"]) == _norm(s["title"])):
                continue
            start = len(text) + (2 if text else 0)
            text = text + ("\n\n" if text else "") + b["text"].rstrip()
            for x, y in segments(b["text"].rstrip()):
                segs.append((start + x, start + y))
                owner.append(b["id"])
        units.append((f"ov:{sid}", f"Overview of: {s['title']}\nPath: {' > '.join(s.get('path', []))}\n", text, segs, owner))
    return units


def merge_overviews(mapping, results):
    """Per program: college_description_raw from its college's overview unit; department_description_raw from its
    department's overview unit, else from its governing parent's overview unit. Blocks kept per field."""
    def desc(sid):
        r = results.get(f"ov:{sid}") if sid is not None else None
        f = (r or {}).get("fields") or {}
        k = next((k for k in OVERVIEW_FIELDS if f.get(k)), None)   # a unit has one description; either key is accepted
        return (f[k], (r.get("blocks") or {}).get(k, [])) if k else ("", [])
    out = {}
    for uid, m in mapping.items():
        col, dep = desc(m["college"]), desc(m["department"] if m["department"] is not None else m.get("governing"))
        out[uid] = {"fields": {"college_description_raw": col[0], "department_description_raw": dep[0]},
                    "blocks": {"college_description_raw": col[1], "department_description_raw": dep[1]}, "via": m["via"]}
    return out


REQUEST_TYPES = {   # prompt file, schema table or fields, fields excluded (filled elsewhere), output token cap
    "course": {"prompt": "course_fields", "table": "03", "exclude": [], "max_tokens": 200},
    "program": {"prompt": "program_fields", "table": "02", "max_tokens": 1500,
                "exclude": OVERVIEW_FIELDS},   # shared overview units (D15, PLAN 3c)
    "overview": {"prompt": "overview_fields", "table": "02", "only": OVERVIEW_FIELDS, "exclude": [], "max_tokens": 400},
    "university": {"prompt": "university_fields", "table": "01", "exclude": UNIVERSITY_EXCLUDE, "max_tokens": 1500},
    "blocks": {"prompt": "program_blocks", "table": "02", "exclude": [], "max_tokens": lambda n: 40 + 20 * n,   # --fields-mode blocks
               "only": [k for k, v in l4_fields("02").items() if v["kind"] == "text" and k not in OVERVIEW_FIELDS],
               "validate": lambda *a, **k: validate_labels(*a, **k), "finish": lambda *a, **k: finish_labels(*a, **k)},
    "requirements": {"prompt": "program_requirements", "table": "04", "exclude": GROUP_EXCLUDE, "extra": GROUP_EXTRA,
                     "max_tokens": lambda n_segs: max(1000, min(8000, 25 * n_segs)),   # output grows with the unit (a flat 2,500 cut a 281-segment unit)
                     "validate": validate_hybrid, "finish": finish_hybrid,   # M3 hybrid (owner 12-03); v4-v6 used validate_groups
                     "empty": {"groups": []}},   # a skipped or failed unit still carries its fixed L3 groups (G2b-02)
}


def fields_of(rtype):
    rt = REQUEST_TYPES[rtype]
    only = rt.get("only")
    return {k: v for k, v in l4_fields(rt["table"]).items() if k not in rt["exclude"] and (only is None or k in only)} | rt.get("extra", {})


RETRY = "\n\nYour previous answer was invalid: {}. Answer again in the required format."
FEEDBACK_CHARS = 2000   # the validator message on a retry is cut to this (longest seen in dev: 855; G2bR-05)
# the dry-run allowance for that message: the estimator's ceiling for FEEDBACK_CHARS characters (at most one piece per
# character, times its margin) plus rounding slack, so the retry bound the runtime computes never exceeds it (G2bR2-01)
FEEDBACK_TOKENS = int(TOKEN_MARGIN * FEEDBACK_CHARS) + 4
TRANSPORT_ATTEMPTS = 4   # D9: a request and up to 3 transport retries, each assumed billed at its bound


def run(units, rtype, model=None, run_dir=None, dry_run=False, allocation=None, replay=True):
    """units: list of (unit id, header, text, segments, segment owners). Returns {unit id: result}. With an allocation
    (llm.Allocation, production) a pause raises llm.PauseError carrying the results finished so far (.results).
    replay=False (dev only): cached answers are not read, every request is sent (llm.Client)."""
    dup = [u for u, k in collections.Counter(u[0] for u in units).items() if k > 1]
    if dup:   # results are keyed by unit id: a repeated id would overwrite a paid result
        raise ValueError(f"repeated unit ids {dup[:5]}: use unit_ids()")
    rt = REQUEST_TYPES[rtype]
    fields = fields_of(rtype)
    check, finish = rt.get("validate", validate), rt.get("finish", _finish_fields)
    version, system = load_prompt(rt["prompt"], fields)
    cl = Client(model, run_dir, allocation=allocation, replay=replay)
    cap = rt["max_tokens"] if callable(rt["max_tokens"]) else (lambda n, c=rt["max_tokens"]: c)
    results, plan = {}, []
    for uid, head, text, segs, owner, *rest in units:
        labels, ctx = (rest + [None, None])[:2]
        bind = (lambda f: functools.partial(f, ctx=ctx)) if ctx is not None else (lambda f: f)   # the unit's L3 groups (M3 hybrid)
        if not segs:   # D17: no candidate text, no call; blank with a reason (code-built content kept), misses measured on gold
            fixed = bind(finish)(text, segs, rt["empty"], owner) if "empty" in rt else ({}, {})
            results[uid] = {"fields": fixed[0], "segments": {}, "blocks": fixed[1], "error": None, "skipped": "no candidate text", "attempts": 0,
                            "usd": 0.0, "prompt": version}
            continue
        plan.append((uid, head + numbered(text, segs, labels), text, segs, owner, bind(check), bind(finish), cap(len(segs))))
    empty = rt.get("empty")
    if dry_run:
        from .llm import estimate_tokens
        tok = [estimate_tokens(system + u) for _, u, *_ in plan]
        esc = Client(cl.cfg["escalation_model"], cfg=cl.cfg)
        w = lambda u, m: cl.bound(system, u, m) + cl.bound(system, u + RETRY.format(""), m, FEEDBACK_TOKENS) + esc.bound(system, u, m)
        return {"units": len(plan), "skipped": len(results), "prompt_tokens_est": sum(tok), "max_prompt_tokens_est": max(tok, default=0),
                "max_output_tokens": sum(x[-1] for x in plan), "bound_usd": round(sum(cl.bound(system, u, m) for _, u, *_, m in plan), 6),
                # worst case (owner 12-03), the D16 scenario: every unit fails, is retried on this model with the validator's
                # message (cut to FEEDBACK_CHARS, priced at FEEDBACK_TOKENS) and escalated; transport failures not
                # included (G2b-08). Prompt tokens are estimates (llm.estimate_tokens, 1.25 margin), so these are estimated bounds
                "worst_case_usd": round(sum(w(u, m) for _, u, *_, m in plan), 6),
                # D9 envelope: each of those three requests also hits every transport retry, each assumed billed (G2b-08)
                "d9_envelope_usd": round(TRANSPORT_ATTEMPTS * sum(w(u, m) for _, u, *_, m in plan), 6),
                "model": cl.model, "prompt": version}
    for uid, user, text, segs, owner, chk, fin, max_tokens in plan:
        try:
            results[uid] = _run_unit(cl, uid, system, user, text, segs, owner, max_tokens, fields, chk, fin, version, run_dir, empty)
        except PauseError as e:   # the paused unit is left out; a rerun replays finished requests from the cache at $0
            e.results = results
            raise
        except TransportError as e:   # D9: listed as not extracted with the reason; never passes a release gate silently
            out, blocks = fin(text, segs, empty, owner) if empty is not None else ({}, {})   # code-built content kept (G2b-02)
            results[uid] = {"fields": out, "segments": {}, "blocks": blocks, "error": f"not extracted: transport {e}", "attempts": None,
                            "usd": None, "prompt": version}
    return results


def _run_unit(cl, uid, system, user, text, segs, owner, max_tokens, fields, check, finish, version, run_dir, empty=None):
    resp, rec = cl.call(uid, system, user, max_tokens, first_bound=cl.bound(system, user, max_tokens) if cl.allocation else 0.0)
    clean, err = check(resp, fields, text, segs)
    attempts, errors = [rec], [err]
    dropped = {}
    if err:   # one retry with the validator's error; on it, values failing their content check are dropped (D16 amended)
        resp, rec = cl.call(uid, system, user + RETRY.format(err[:FEEDBACK_CHARS]), max_tokens)   # capped: the bound prices it (G2bR-05)
        clean, err = check(resp, fields, text, segs, dropped)
        attempts.append(rec)
        errors.append(err)
    if err:   # skeleton errors only reach the escalation model; its bad values are dropped too (D16 amended 12-03)
        dropped = {}
        esc = Client(cl.cfg["escalation_model"], run_dir, cl.cfg, cl.allocation, cl.replay)
        resp, rec = esc.call(uid, system, user, max_tokens)
        clean, err = check(resp, fields, text, segs, dropped)
        attempts.append(rec)
        errors.append(err)
    # a unit that still fails keeps its code-built content (hybrid: the fixed L3 groups) next to its error (G2b-02)
    out, blocks = finish(text, segs, clean, owner) if clean else finish(text, segs, empty, owner) if empty is not None else ({}, {})
    return {"fields": out, "segments": clean or {}, "blocks": blocks, "error": err, "attempt_errors": [e for e in errors if e], "dropped": dropped,
            "finish": [a["finish"] for a in attempts],
            "attempts": len(attempts), "escalated": len(attempts) == 3, "usd": round(sum(a["usd"] for a in attempts), 8), "prompt": version}


def run_courses(courses, model=None, run_dir=None, dry_run=False):
    return run([course_unit(c) for c in courses], "course", model, run_dir, dry_run)


# ---- unit building from a deterministic run: one builder for dev, the payload check and production ----
PRODUCTION_TYPES = ["course", "program", "requirements", "overview", "university"]


def _read_run(run, name):
    return [json.loads(x) for x in open(Path(run) / name, encoding="utf-8")]


def _profile(run):
    from .pipeline import load_profile
    return load_profile(json.load(open(Path(run) / "run.json"))["profile"])


def overview_map(run, progs):
    """College and department section of every program of the run (program_units with the run's profile)."""
    cfg = _profile(run)
    uw = cfg["unit_words"]
    return program_units(json.load(open(Path(run) / "sections.json")), progs, uw["college"], uw["generic_titles"],
                         cfg["programs"]["family_separator"], cfg["programs"]["family_prefix"])


def load_units(run, rtype, keep=None):
    """Every unit of one request type from a deterministic run dir; keep (course codes for 'course', program titles
    otherwise) narrows them to a gold split. The 01 unit is catalog-level: keep does not apply."""
    run = Path(run)
    if rtype == "course":
        return [course_unit(c["fields"]) for c in _read_run(run, "courses.jsonl") if keep is None or c["fields"]["course_code_raw"] in keep]
    progs, items = _read_run(run, "programs.jsonl"), _read_run(run, "req_items.jsonl")
    blocks = {b["id"]: b for b in _read_run(run, "blocks.jsonl")}
    sections = json.load(open(run / "sections.json"))
    if rtype == "university":
        return university_units(sections, blocks, progs, _profile(run)["university_text_skip_titles"])
    covered = covered_blocks(items)
    if rtype == "overview":   # college and department sections, and governing parents, of the kept programs (D15: each once)
        mine = [m for u, m in overview_map(run, progs).items() if keep is None or u.split("#")[0] in keep]
        entries = {o["block"] for c in _read_run(run, "courses.jsonl") for o in c["occurrences"]}
        return (overview_units(sections, blocks, {x for m in mine for x in (m["college"], m["department"]) if x}, entries | covered)
                + governing_overview_units(progs, blocks, covered, {m["governing"] for m in mine if m["department"] is None and m["governing"]}))
    if rtype == "program":
        by_title, ids = {p["title"]: p for p in progs}, unit_ids(progs)
        out = [program_unit(p, blocks, covered, [by_title[t] for t in p["path"] if t in by_title], ids[id(p)]) for p in progs]
    elif rtype == "requirements":
        if not (run / "groups.jsonl").exists():
            raise ValueError(f"{run} has no groups.jsonl: rerun the deterministic pipeline (M3 hybrid units need the L3 groups)")
        out = requirement_units(progs, blocks, items, _read_run(run, "groups.jsonl"), _profile(run)["requirements"].get("operator_cues"))
    else:
        raise ValueError(f"unknown request type {rtype!r}")
    return [u for u in out if keep is None or u[0].split("#")[0] in keep]


# ---- --fields-mode blocks (owner 12-11): label passages, code copies the text ----
# Every prose block of a program and of the records that govern it, and every footnote, rule, note or course-free
# table cell with words, gets 0-3 narrative labels. Many passages share one call; a passage with 2+ labels is split into
# sentences and labelled again. The model returns passage numbers and labels only.

PACK_TOKENS, PACK_PASSAGES = 3000, 60   # ponytail: fixed pack size; tune on dev cost per unit if calls get slow
CELL_KINDS = {"footnote", "note", "rule", "core_rule"}


def validate_labels(resp, fields, text, segs, dropped=None):
    """{passage number: [labels]} -> ({n: [labels]}, error). 'none' and omitted passages carry no label. At most 3 labels.
    On the retry (dropped={}) an unknown or fourth label is dropped with its reason; a bad skeleton always fails."""
    if not isinstance(resp, dict):
        return None, "give one JSON object: passage number -> list of labels"
    clean = {}
    for k, v in resp.items():
        if not str(k).isdecimal() or not 1 <= int(k) <= len(segs) or not isinstance(v, list):   # '²' is a digit, not decimal
            return None, f"{k!r}: keys are passage numbers 1-{len(segs)}, values are lists of labels"
        bad = [x for x in v if not isinstance(x, str) or x not in fields and x != "none"]   # a nested list is unhashable
        got = list(dict.fromkeys(x for x in v if isinstance(x, str) and x in fields))
        if (bad or len(got) > 3) and dropped is None:
            return None, f"passage {k}: use 0 to 3 of the listed labels or none" + (f"; unknown {bad}" if bad else "")
        if bad or len(got) > 3:
            dropped[str(k)] = bad + got[3:]
        if got:
            clean[int(k)] = got[:3]
    return clean, None


def finish_labels(text, segs, clean, owner):
    return {}, {owner[n - 1]: labels for n, labels in (clean or {}).items()}


def label_scope(run, keep=None):
    """{program unit id: [(passage id, record title, text)]}: passage id is the block id for prose, 'block|n' for a cell."""
    run = Path(run)
    progs, items = _read_run(run, "programs.jsonl"), _read_run(run, "req_items.jsonl")
    blocks = {b["id"]: b for b in _read_run(run, "blocks.jsonl")}
    covered, by_title, ids = covered_blocks(items), {p["title"]: p for p in progs}, unit_ids(progs)
    cells = collections.defaultdict(list)
    for it in items:
        words = len(re.findall(r"[A-Za-z]{3,}", it["text"]))
        if it["blocks"] and words >= 2 and (it["kind"] in CELL_KINDS or not (it.get("code") or it.get("codes"))):
            cells[it.get("program_id")].append(it)
    def own(prog):
        out = []
        for bid in prog["blocks"]:
            b = blocks.get(bid)
            if b is None or b["kind"] != "text" or bid in covered or not b["text"].strip():
                continue
            if bid == prog["blocks"][0] and _norm(b["text"]) == _norm(prog["title"]):
                continue
            out.append((bid, prog["title"], b["text"].strip()))
        n = 0
        for it in cells.get(prog["section_id"], []):
            n += 1
            out.append((f"{it['blocks'][0]}|{n}", prog["title"], " ".join(it["text"].split())))
        return out
    from .assemble import _award_forms, _words   # the profile's award spellings ('MA', 'M.A.', 'Master of Arts')
    w = _words(_profile(run))
    awards = lambda t: [a for a in re.split(r"[,/]\s*", re.split(w.dash, t)[-1]) if a.strip()] if w.dash.search(t) else []
    def sibling_only(text, g, p):   # names an award of the overview that is not this program's, and none of this program's
        mine, theirs = awards(p["title"]), [a for a in awards(g["title"]) if a not in awards(p["title"])]
        said = lambda a: _award_forms(a.strip(), w).search(text)
        return bool(mine) and any(said(a) for a in theirs) and not any(said(a) for a in mine)
    def governing(g, p):   # overview text about a sibling award ('The MA requires 31 hours' above the PhD) is left out by sentence
        out = []
        for pid, title, t in own(g):
            sents = segments(t)
            keep_ = [(j, t[a:z].strip()) for j, (a, z) in enumerate(sents) if not sibling_only(t[a:z], g, p)]
            if len(keep_) == len(sents):
                out.append((pid, title, t))
            else:
                out += [(f"{pid}~g{j}", title, st) for j, st in keep_]
        return out
    scope = {}
    for p in progs:
        uid = ids[id(p)]
        if keep is None or uid.split("#")[0] in keep:
            scope[uid] = [x for g in [by_title[t] for t in p["path"] if t in by_title] for x in governing(g, p)] + own(p)
    return scope


def pack(passages, prefix):
    """Units of up to PACK_PASSAGES passages and PACK_TOKENS tokens, a heading line where the record changes."""
    units, cur, size = [], [], 0
    def close():
        if cur:
            text, segs, owner, labels, last = "", [], [], {}, None
            for pid, title, t in cur:
                if title != last:
                    labels[len(segs)] = f"Record: {title}"
                    last = title
                text += ("\n" if text else "")
                segs.append((len(text), len(text) + len(t)))
                text += t
                owner.append(pid)
            units.append((f"{prefix}{len(units) + 1}", "", text, segs, owner, labels))
    for x in passages:
        n = estimate_tokens(x[2])
        if cur and (size + n > PACK_TOKENS or len(cur) >= PACK_PASSAGES):
            close()
            cur, size = [], 0
        cur.append(x)
        size += n
    close()
    return units


def run_blocks(run_dir_det, keep=None, base=None, model=None, run_dir=None, dry_run=False, allocation=None, replay=True):
    """Program results in the 'program' record format: narrative fields from passage labels, every other field (values,
    their segments and blocks) kept from base {unit id: record}. Dry run: the first pass and an equal bound for the
    sentence pass (each passage is relabelled at most once)."""
    scope = label_scope(run_dir_det, keep)
    passages = list({pid: (pid, title, t) for v in scope.values() for pid, title, t in v}.values())
    first_units = pack(passages, "blocks:")
    if dry_run:
        est = run(first_units, "blocks", model, dry_run=True)
        return {**est, "passages": len(passages), "programs": len(scope),
                **{k: round(2 * est[k], 6) for k in ("bound_usd", "worst_case_usd", "d9_envelope_usd")}}
    labels, usd, errors, failed = {}, 0.0, [], set()
    def collect(units, results):
        nonlocal usd
        for u in units:
            r = results[u[0]]
            labels.update(r["blocks"])
            usd += r["usd"] or 0
            if r["error"]:
                errors.append(r["error"])
                failed.update(pid.split("~")[0] for pid in u[4])
    collect(first_units, run(first_units, "blocks", model, run_dir, allocation=allocation, replay=replay))
    pieces = {}
    for pid, title, t in passages:   # 2+ labels: relabel sentence by sentence
        segs = segments(t)
        if len(labels.get(pid, [])) >= 2 and len(segs) > 1:
            pieces[pid] = [(f"{pid}~{j}", title, t[a:z].strip()) for j, (a, z) in enumerate(segs)]
    if pieces:
        units = pack([x for v in pieces.values() for x in v], "sentences:")
        collect(units, run(units, "blocks", model, run_dir, allocation=allocation, replay=replay))
    narrative = set(fields_of("blocks")) | {"description_scope"}   # scope was judged on the base text, not the new one
    out, kept = {}, []
    for uid, ps in scope.items():
        b0 = (base or {}).get(uid) or {}
        if any(pid in failed for pid, _, _ in ps):   # a failed unit: keep the base record rather than blank fields
            out[uid] = b0 or {"fields": {}, "segments": {}, "blocks": {}, "error": "program_blocks unit failed"}
            kept.append(uid)
            continue
        fields, cites = {}, {}
        for pid, title, t in ps:
            for sid, _, st in pieces.get(pid, [(pid, title, t)]):
                for f in labels.get(sid, []):
                    fields.setdefault(f, []).append(st)
                    b = sid.split("|")[0].split("~")[0]
                    cites.setdefault(f, []).append(b) if b not in cites.get(f, []) else None
        keep_ = lambda d: {k: v for k, v in (d or {}).items() if k not in narrative}
        out[uid] = {**b0, "fields": keep_(b0.get("fields")) | {f: " ".join(v) for f, v in fields.items()},
                    "segments": keep_(b0.get("segments")), "blocks": keep_(b0.get("blocks")) | cites,
                    "error": b0.get("error"), "prompt": f"program_blocks v2 + {b0.get('prompt', 'no base')}"}
    return out, {"usd": round(usd, 8), "errors": errors, "passages": len(passages), "sentence_split": len(pieces),
                 "programs_kept_from_base": kept}
