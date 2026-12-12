"""L3 course entries: find course heads in blocks, join continuation blocks, and split each entry into the
deterministic 03 fields. Patterns come from the profile; head style and the numbering policy are learned per document."""
import collections
import dataclasses
import re
from dataclasses import dataclass, field

# lookbehinds sit after the period, so each abbreviation includes its dot
ABBREV = r"(?<!\bPr\.)(?<!\bCoreq\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bU\.S\.)(?<!\bNo\.)(?<!\bvs\.)(?<!\bP/C\.)"


@dataclass
class Entry:
    code: str
    subject: str
    number: str
    title: str
    credits_raw: str
    blocks: list                      # Block objects, first is the head block
    fields: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)   # low-confidence reasons (D3 routes these to L4)

    @property
    def page(self):
        return self.blocks[0].page


class Either:
    """Try several head patterns in order; .match like a compiled regex."""
    def __init__(self, *rx):
        self.rx = rx

    def match(self, text):
        return next((m for m in (r.match(text) for r in self.rx) if m), None)


class CourseParser:
    def __init__(self, profile):
        self.p = profile
        code = profile["course_code"]["pattern"]
        self.head_paren = re.compile(rf"^\s*{code}\s+(?P<title>.+?)\s*{profile['credits']['paren']}", re.S)
        self.head_suffix = re.compile(rf"^\s*{code}\s+(?P<title>[^\n]+?){profile['credits']['suffix']}", re.S)
        self.head = Either(self.head_paren, self.head_suffix)   # both forms, per block (G2aR-07): no minority format is dropped
        self.head_form = "paren"
        code_lex = profile["course_code"]
        self.subject_heading = re.compile(code_lex["subject_code_heading"]) if code_lex.get("subject_code_heading") else None
        self.number_first = re.compile(code_lex["number_first_head"]) if code_lex.get("number_first_head") else None
        self.award_codes = {a.replace(".", "").upper() for a in (profile.get("programs") or {}).get("degree_abbreviations") or []}
        self.cross_list = [re.compile(x) for x in profile["cross_list_patterns"]]
        self.fmt = re.compile(rf"^\s*(?P<fmt>{profile['format_code']['token']}(?:[,;]?\s+{profile['format_code']['token']})*)")
        self.code_list = re.compile(rf"\b{profile['course_code']['list']}\b")
        approved_counting = profile.get("current_reference_counting")
        self.current_reference_counting = re.compile(approved_counting) if approved_counting else None
        self.restrict = [re.compile(x) for x in profile["restriction_patterns"]]
        self.explicit_restriction = re.compile(profile["explicit_enrollment_restriction"]) if profile.get("explicit_enrollment_restriction") else None
        self.trail = {k: [re.compile(x, re.I) if not x.startswith("^") else re.compile(x) for x in v]
                      for k, v in profile["trailing_patterns"].items() if isinstance(v, list)}
        lexical = profile["trailing_patterns"]
        self.term_sequence = re.compile(lexical["term_sequence"]) if lexical.get("term_sequence") else None
        if self.term_sequence:
            self.trail.setdefault("offering_frequency", []).append(self.term_sequence)
        self.restriction_split = [re.compile(p) for p in profile.get("restriction_splits", [])]
        self.require_bold = None   # learned in find_heads

    # ---- heads -------------------------------------------------------------------------------------------
    def match_head(self, block):
        m = self.head.match(block.text)
        if not m:
            return None
        if self.require_bold and block.lines and block.lines[0].spans and not block.lines[0].spans[0].bold:
            return None
        return m

    def _title_only_number_first(self, text):
        """True when the block is only a number, title and credit parentheses, so the description follows."""
        if not self.number_first:
            return False
        line = self._one_line(text)
        if not line:
            return False
        match = self.number_first.match(line)
        return bool(match) and line[match.end():].strip(" .") == ""

    def _one_line(self, text):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return lines[0] if len(lines) == 1 else None

    def _first_line(self, text):
        return next((ln.strip() for ln in text.splitlines() if ln.strip()), "")

    def _heading_subject(self, text):
        """The first line of a block when it is only 'Name (CODE)'. An award abbreviation clears the current subject."""
        if not self.subject_heading:
            return None
        line = self._first_line(text)
        if not line or self.head.match(line):
            return None
        match = self.subject_heading.match(line)
        if not match:
            return None
        return "" if match["subject"] in self.award_codes else match["subject"]

    def _split_number_first(self, block):
        """One entry per line that starts a number-first course, including several in one block."""
        cuts = [0]
        for match in re.finditer(r"\n", block.text):
            if self.number_first.match(block.text[match.end():]):
                cuts.append(match.end())
        if len(cuts) == 1:
            return [block]
        parts = []
        for start, end in zip(cuts, cuts[1:] + [len(block.text)]):
            part = dataclasses.replace(block, text=block.text[start:end], lines=block.lines if start == 0 else [])
            part.text_offset = getattr(block, "text_offset", 0) + start
            parts.append(part)
        return parts

    def _without_heading_line(self, block):
        """The same block with its heading line removed, or None when nothing follows the heading."""
        lines = block.text.splitlines(keepends=True)
        idx = next(i for i, ln in enumerate(lines) if ln.strip())
        rest = "".join(lines[idx + 1:]).lstrip("\n")
        if not rest.strip():
            return None
        body = dataclasses.replace(block, text=rest)
        body.text_offset = getattr(block, "text_offset", 0) + len(block.text) - len(rest)   # spans index the original text
        return body

    def _active_subjects(self, pages):
        """Yield (page, block, subject) for number-first entries under the nearest subject heading."""
        subject = None
        for page in pages:
            for block in page.blocks:
                if block.kind != "text" or not block.text.strip():
                    continue
                heading = self._heading_subject(block.text)
                body = block
                if heading is not None:
                    subject = heading or None
                    body = self._without_heading_line(block)
                if body is None or not subject or not self.number_first:
                    continue
                if self.number_first.match(body.text.lstrip()):
                    for part in self._split_number_first(body):
                        if self.number_first.match(part.text):
                            yield page, part, subject

    def find_heads(self, pages):
        """Learn the head form (parenthesised credits, else a credits suffix) and whether heads are bold in this document
        (>= 80% of matches), then return head blocks. Zero heads is reported by the pipeline and routes to L4 (G2a-16)."""
        cands = [(p, b) for p in pages for b in p.blocks if b.kind == "text" and self.head.match(b.text)]
        forms = collections.Counter("paren" if self.head_paren.match(b.text) else "suffix" for _, b in cands)
        self.head_form = "+".join(k for k, _ in forms.most_common()) or "none"
        if any(self._active_subjects(pages)):
            self.head_form = (self.head_form + "+number_first").replace("none+", "")
        bold = sum(1 for _, b in cands if b.lines and b.lines[0].spans and b.lines[0].spans[0].bold)
        self.require_bold = bool(cands) and bold / len(cands) >= 0.8
        numbered = [(p, b) for p, b, _ in self._active_subjects(pages)]
        return [(p, b) for p, b in cands if self.match_head(b)] + numbered

    # ---- entries -----------------------------------------------------------------------------------------
    def entries(self, pages):
        """Group each head block with its continuation blocks (same column below it, or the top of the next page)."""
        self.page_height = {p.number: p.height for p in pages}
        order = [b for p in pages for b in p.blocks if b.kind == "text" and b.text.strip()]
        out, cur = [], None
        order = [part for b in order for part in self.split_heads(b)]
        subject = None
        for b in order:
            heading = self._heading_subject(b.text)
            body = b
            if heading is not None:
                subject = heading or None
                cur = None
                body = self._without_heading_line(b)
                if body is None:
                    continue
            numbered = self.number_first.match(body.text.lstrip()) if subject and self.number_first else None
            if numbered:
                for part in self._split_number_first(body):
                    match = self.number_first.match(part.text)
                    if not match:
                        continue
                    cur = Entry(normcode(subject, match["number"], part.text), subject, match["number"],
                                match["title"].strip(), match["credits"], [part])
                    out.append(cur)
                continue
            m = self.match_head(body)
            if m:
                cur = Entry(normcode(m["subject"], m["number"], body.text), m["subject"], m["number"],
                            m["title"].strip(), m["credits"], [body])   # raw slice (CTCT 4000); body: heading line cut
                out.append(cur)
                continue
            if cur is not None and self.is_continuation(cur, b):
                cur.blocks.append(b)
                cur.flags.append("crosses_block")
            else:
                cur = None
        for e in out:   # an entry that ends mid-sentence with no continuation found may be truncated
            if not e.blocks[-1].text.rstrip().endswith((".", ")", "?", "!", '"')):
                e.flags.append("possibly_truncated")
        return out

    def _split_restrictions(self, source, spans):
        """Keep source offsets when a restriction shares a printed sentence with other content."""
        parts = []
        for a, b, text in spans:
            flat = text.replace("\n", " ")
            split = next((m for pattern in self.restriction_split if (m := pattern.search(flat))), None)
            if split:
                right = a + split.start("tail")
                left = a + len(text[:split.end("before")].rstrip())
                parts.extend(((a, left, source[a:left]), (right, b, source[right:b])))
            else:
                parts.append((a, b, text))
        return parts

    def split_heads(self, b):
        """A block holding several entries (one head per line start) is split into virtual blocks with the same id and
        a text offset, so spans still index the original block text (G2aR-09)."""
        if b.kind != "text" or not self.head.match(b.text):
            return [b]
        cuts = [0] + [m.start() + 1 for m in re.finditer(r"\n", b.text) if self.head.match(b.text[m.start() + 1:])]
        if len(cuts) == 1:
            return [b]
        parts = []
        for a, z in zip(cuts, cuts[1:] + [len(b.text)]):
            v = dataclasses.replace(b, text=b.text[a:z], lines=b.lines if a == 0 else [])
            v.text_offset = a
            parts.append(v)
        return parts

    def is_continuation(self, entry, b):
        """A non-head block continues an entry when the entry text has not ended a sentence, the block is body text
        (not bold) and it follows on the same page or at the top of the next page."""
        last = entry.blocks[-1]
        # A number-first head that is only '2000. Title (3).' has ended its title line, not the entry.
        if not self._title_only_number_first(last.text) and last.text.rstrip().endswith((".", ")", "?", "!")) and not last.text.rstrip().endswith(("Pr.", "Coreq.")):
            return False
        first = b.lines[0].spans[0] if b.lines and b.lines[0].spans else None
        if first is None or first.bold:
            return False
        h = self.page_height.get(b.page, 792)
        if b.page == last.page:   # same column directly below, or the top of the next column after a bottom-of-column end
            if abs(b.bbox[0] - last.bbox[0]) <= 20 and b.bbox[1] >= last.bbox[3] - 2 and b.bbox[1] - last.bbox[3] <= 30:
                return True
            return b.bbox[0] > last.bbox[0] + 100 and b.bbox[1] <= 0.25 * h and last.bbox[3] >= 0.88 * h   # only a true column-bottom end
        if b.page == last.page + 1:   # top of the next page, same column (headers already removed)
            return abs(b.bbox[0] - entry.blocks[0].bbox[0]) <= 20 and b.bbox[1] <= 0.25 * self.page_height.get(b.page, 792)
        return False

    def expand(self, text):
        """Every code named in rule text, slash lists expanded ('ENTM/HORT 5330/6330' -> 4 codes), in order."""
        out = []
        for m in self.code_list.finditer(text):
            for n in m["numbers"].split("/"):
                for sub in m["subjects"].split("/"):
                    out.append(f"{sub} {n}")
        return list(dict.fromkeys(out))

    # ---- fields ------------------------------------------------------------------------------------------
    def parse(self, e, policy=None):
        """Fill e.fields with the deterministic 03 columns. Offsets index the joined entry text (blocks joined by '')."""
        texts = [b.text for b in e.blocks]
        full = "".join(texts)
        m = self.head.match(full) or (self.number_first.match(full) if self.number_first else None)
        if not m:
            return e
        f = e.fields
        f["course_code_raw"] = e.code
        f["subject_prefix"], f["course_number"] = e.subject, e.number
        f["course_title_raw"] = e.title
        f.update(credits(e.credits_raw, self.p["credits"]["variable_words"]))
        pos = m.end()
        fm = self.fmt.match(full[pos:])
        fmt = fm["fmt"] if fm else ""
        for g in self.p["grading_markers"]:   # 'AAB. SU.': the grading marker is not a format code
            if fmt.rstrip().endswith(g):
                fmt = fmt.rstrip()[: -len(g)]
                break
        f["course_format_raw"] = fmt.strip()   # raw slice: a number on the next line stays on the next line (FISH 2020)
        if fm:
            pos += len(fm.group(0)) - len(fm["fmt"]) + len(fmt)
        f.update(contact_hours(f["course_format_raw"], self.p["format_code"]))
        # practicum / internship / independent-study hours: never from format codes; blank here, an exact stated number
        # on a stated basis is an L4 field ('up to 20 hours per week', SLHS 8920 p.2089, must stay blank: G1R2-08)
        for col in ("practicum_contact_hours", "internship_contact_hours", "independent_study_hours"):
            f.setdefault(col, "")
        rest_start = pos
        sents = self._split_restrictions(full, sentences(full, rest_start))
        grading = [s for s in sents if " ".join(s[2].split()) in self.p["grading_markers"]]
        f["grading_basis_raw"] = grading[0][2].strip() if grading else ""
        sents = [s for s in sents if s not in grading]
        pre, co, res, i = [], [], [], 0
        explicit = []
        if self.explicit_restriction:
            explicit = [s for s in sents if self.explicit_restriction.fullmatch(" ".join(s[2].split()))]
            res.extend(explicit)
            sents = [s for s in sents if s not in explicit]
        while i < len(sents):
            t = " ".join(sents[i][2].split())   # match lexicons across printed line breaks
            if any(t.startswith(k) for k in self.p["clause_markers"]["prerequisites"]):
                rest = re.sub(r"^\S+[,.]?\s*", "", t)
                if not self.code_list.search(rest) and any(r.search(rest) for rs in self.trail.values() for r in rs):
                    a0 = sents[i][0] + sents[i][2].index(rest.split()[0])
                    sents[i] = (a0, sents[i][1], full[a0:sents[i][1]])   # empty 'Pr.,' marker: the sentence is not a prerequisite
                    e.flags.append("empty_prerequisite_marker")
                    break
                pre.append(sents[i])
            elif pre and t.startswith("And ") and pre[-1] == sents[i - 1] and not any(r.search(t) for r in self.restrict):
                pre.append(sents[i])   # 'And three additional courses ...' continues the prerequisite (ARTS 4980);
                                       # 'And permission of the department.' is a restriction (AERO 4730, SYNC-01)
            elif any(t.startswith(k) for k in self.p["clause_markers"]["corequisites"]):
                co.append(sents[i])
            elif any(r.search(t) for r in self.restrict):
                res.append(sents[i])
            else:
                break
            i += 1
        body = sents[i:]
        trail = {k: [] for k in self.trail}
        late = self.p["trailing_patterns"].get("late_restriction")
        while body:
            t = " ".join(body[-1][2].split())
            kind = next((k for k, rs in self.trail.items() if isinstance(rs, list) and any(r.search(t) for r in rs)), None)
            if not kind and late and any(r.search(t) for r in self.restrict):
                res.append(body.pop())   # 'Departmental approval.' after the description
                continue
            if not kind:
                break
            # a run-on sentence holding description text and then the metadata phrase with no period between ('...
            # detection techniques May count either ...', 'Special problems Course may be repeated ...'): split at the phrase
            a0, z0, txt = body[-1]
            flat = txt.replace("\n", " ")   # same length: phrases broken across printed lines still match ('May\ncount')
            mm = min((m for r in self.trail[kind] for m in [r.search(flat)] if m), key=lambda m: m.start(), default=None)
            start = mm.start() if mm else 0
            if kind == "repeatability":
                rp = re.search(self.p["repeat_phrase"], flat)
                start = rp.start() if rp and rp.start() <= start else start
            prefix = txt[:start].rstrip()
            # the part before the phrase is description text only if it is not itself a metadata clause ending in ';'
            # ('Honors College Members Only;' CHEM 4997, '1 CR;' DRDD 8950)
            if start and len(prefix.split()) >= 2 and not prefix.endswith(";"):
                cut = a0 + start
                body[-1] = (a0, a0 + len(txt[:start].rstrip()), txt[:start].rstrip())
                trail[kind].insert(0, (cut, z0, full[cut:z0]))
                break
            trail[kind].insert(0, body.pop())
        res.sort()
        j = lambda ss: " ".join(s[2].strip() for s in ss)
        f["prerequisites_raw"] = keep_lines(full, pre)
        f["corequisites_raw"] = keep_lines(full, co)
        f["restrictions_raw"] = keep_lines(full, res)
        f["repeatability_raw"] = keep_lines(full, trail["repeatability"])
        f["repeatable_flag"] = "1" if trail["repeatability"] else ""
        mx = re.search(self.p["repeat_max_credits"], " ".join(j(trail["repeatability"]).split()))
        f["maximum_repeat_credits"] = repeat_credit_value(mx["n"]) if mx else ""
        f["course_credit_relationships_raw"] = keep_lines(full, trail["credit_exclusion"])
        excl = self.expand(j(trail["credit_exclusion"]))
        f["credit_exclusion_codes"] = [c for c in excl if c != e.code]
        # cross-listing only from evidence: a shared slash listing with this course's subject, or stated cross-list wording
        cross = []
        for mm in self.code_list.finditer(" ".join(full[rest_start:].split())):
            subs, nums = mm["subjects"].split("/"), mm["numbers"].split("/")
            if e.subject in subs and len(subs) > 1 and e.number in nums:
                cross += [f"{x} {e.number}" for x in subs if x != e.subject]
        for snt in sents:
            if any(r.search(snt[2]) for r in self.cross_list):
                cross += [c for c in self.expand(snt[2]) if c != e.code]
        f["cross_listing_codes"] = list(dict.fromkeys(cross))
        f["offering_frequency_raw"] = keep_lines(full, trail["offering_frequency"])
        # trailing kinds stated mid-description (PHIL 4970, SCMN 6720, COUN 7110) are captured too, every matching sentence;
        # the description text itself is unchanged
        field_of = {"repeatability": "repeatability_raw", "credit_exclusion": "course_credit_relationships_raw", "offering_frequency": "offering_frequency_raw"}
        mids = {k: [] for k in field_of}
        for snt in body:
            t = " ".join(snt[2].split())
            kind = next((k for k, rs in self.trail.items() if any(r.search(t) for r in rs)), None)
            if kind == "offering_frequency" and not (self.term_sequence and self.term_sequence.fullmatch(t)):
                continue   # mid-description, only a term-only sentence ('Fall, Spring.') is frequency, never prose (DRDD 7380)
            if kind in field_of:
                mids[kind].append(snt)
        for kind, col in field_of.items():
            if not mids[kind]:
                continue
            parts = sorted(set(trail.get(kind, []) + mids[kind]))   # every matching sentence, in source order (CADS 3970)
            f[col] = " ".join(x[2] for x in parts)
            t = " ".join(f[col].split())
            if kind == "repeatability":
                f["repeatable_flag"] = "1"
                mx2 = re.search(self.p["repeat_max_credits"], t)
                f["maximum_repeat_credits"] = repeat_credit_value(mx2["n"]) if mx2 else f["maximum_repeat_credits"]
            if kind == "credit_exclusion":
                f["credit_exclusion_codes"] = list(dict.fromkeys(f["credit_exclusion_codes"] + [c for c in self.expand(t) if c != e.code]))
        if body:
            a, z = body[0][0], body[-1][1]
            pieces, description_spans = [], []
            start, offset = a, 0
            cuts = [(left, right) for left, right, _ in explicit if a < left and right < z]
            for left, right in [*cuts, (z, z)]:
                piece = full[start:left]
                if piece.strip():
                    for source in spans(e, texts, start, left):
                        description_spans.append({**source, "start": source["start"] + offset, "end": source["end"] + offset})
                    pieces.append(piece)
                    offset += len(piece)
                start = right
                while start < z and full[start].isspace():
                    start += 1
            f["course_description_raw"] = "".join(pieces)
            f["course_description_spans"] = description_spans
            f["description_word_count"] = str(len(f["course_description_raw"].split()))
        else:
            f["course_description_raw"], f["course_description_spans"], f["description_word_count"] = "", [], ""
        f["description_observed"] = "1" if body else "0"
        # A clipped administrative suffix does not make a separately closed description incomplete.
        metadata = res + [s for parts in trail.values() for s in parts]
        metadata_follows = body and any(s[0] >= body[-1][1] for s in metadata)
        ends_before_suffix = metadata_follows and body[-1][2].rstrip().endswith((".", "?", "!"))
        complete = body and ("possibly_truncated" not in e.flags or ends_before_suffix)
        f["description_complete"] = "1" if complete else "0"
        f["missing_reason"] = "" if body else "instructional_description_absent_in_course_block"
        f["review_status"] = "metadata_boundaries_automated"
        f["course_entry_raw"] = full.rstrip("\n")
        if res and len(j(res).split()) > 15:
            e.flags.append("long_restriction_may_hold_description")   # e.g. a missing period after a course code (p.1751)
        if policy:
            f.update(policy.classify(e.number))
            if re.search(self.p["numbering_policy"]["honors_title"], e.title):
                f["honors_flag"] = "1"   # explicit title evidence (CHEM 1128 HONORS GENERAL CHEMISTRY II LABORATORY)
        b0 = e.blocks[0]
        f["course_pdf_pages"] = sorted({b.page for b in e.blocks})
        f["course_source_block_ids"] = [b.id for b in e.blocks]
        f["course_source_box"] = [round(x, 4) for x in b0.bbox]
        return e


def normcode(subject, number, text=None):
    return f"{subject} {number}"


def num(s):
    """'3' -> '3', '1.50' -> '1.5'; never adds trailing zeros (dictionary rule)."""
    x = float(s)
    return str(int(x)) if x == int(x) else ("%f" % x).rstrip("0").rstrip(".")


def repeat_credit_value(text):
    """Serialize a printed repeat limit without rounding its significant digits."""
    whole, _, places = text.partition(".")
    whole = whole.lstrip("0") or "0"
    places = places.rstrip("0")
    return f"{whole}.{places}" if places else whole


def credits(raw, variable_words):
    raw = raw.strip()
    if raw in variable_words:
        return {"credits_min": "", "credits_max": "", "credit_variable_raw": raw}
    parts = re.split(r"\s*[-–]\s*", raw)
    lo, hi = num(parts[0]), num(parts[-1])
    return {"credits_min": lo, "credits_max": hi}


def contact_hours(fmt, lex):
    """Scalar hours only when uniquely given: a single known code with one exact number (G1R2-08)."""
    out = {col: "" for col in lex["meaning"].values()}
    if not fmt:
        return out
    toks = re.findall(r"([A-Z][A-Z0-9]{1,3}(?:/[A-Z][A-Z0-9]{1,3})*)\.(?:\s((?:\d+(?:\.\d+)?|\.\d+)(?:[-–](?:\d+(?:\.\d+)?|\.\d+))?)[.,])?", fmt)
    seen = {}
    for codes, hours in toks:
        parts = codes.split("/")
        col = lex["meaning"].get(parts[0]) if len(parts) == 1 else None
        if len(parts) > 1 or parts[0] in lex["no_hours"] or not hours or re.search(r"[-–]", hours):
            if col:
                seen.setdefault(col, set()).add(None)   # this code also appears without a usable number
            continue   # shared (DSL/LEC), arranged, missing or ranged: blank, format kept verbatim
        if col:
            seen.setdefault(col, set()).add(num(hours))
    for col, vals in seen.items():
        if len(vals) == 1 and None not in vals:
            out[col] = vals.pop()   # unique; 'LEC. 2.5. LAB. 0, LEC. 0.' (MECH 5320) stays blank
    return out


SENT_END = re.compile(ABBREV + r"(?<=[.?!])(\)?|(?<=\b[A-F]\.)[\"”])\s+(?=[A-Z0-9(\"'])")   # a digit can start a sentence ('480-hour field experience')


def sentences(text, start):
    """(start, end, text) sentence spans over text[start:]; ends at a period/?/! followed by space and a capital."""
    out, a = [], start
    while a < len(text) and text[a].isspace():
        a += 1
    for m in SENT_END.finditer(text, a):
        z = m.start() + len(m.group(1))
        if z > a:
            out.append((a, z, text[a:z]))
        a = m.end()
    tail = text[a:].rstrip()
    if tail:
        out.append((a, a + len(tail), tail))
    return out


def keep_lines(full, sents):
    """Verbatim text of consecutive sentences, line breaks kept as printed (template style)."""
    if not sents:
        return ""
    adjacent = all(not full[sents[k][1]:sents[k + 1][0]].strip() for k in range(len(sents) - 1))
    return full[sents[0][0]:sents[-1][1]] if adjacent else " ".join(s[2] for s in sents)   # never the text between (RSED 5130)


def spans(e, texts, a, z):
    """Map [a, z) in the joined entry text to per-block source offsets (0-based, half-open)."""
    out, off, pos = [], 0, 0
    for b, t in zip(e.blocks, texts):
        lo, hi = max(a, off), min(z, off + len(t))
        if lo < hi:
            base = getattr(b, "text_offset", 0)   # virtual block from a split: offsets index the original block text
            out.append({"start": pos, "end": pos + hi - lo, "source_start": lo - off + base, "source_end": hi - off + base,
                        "pdf_page": b.page, "printed_page_label": None, "source_block_id": b.id})
            pos += hi - lo
        off += len(t)
    return out


PREREQUISITE_JOINER = re.compile(r"[\s)]*(?:,\s*(?:and|or)?|and|or)[\s(]*", re.I)


def explicit_current_references(parser, entry, observed, variant_numbers=()):
    """Yield full codes and their exact printed current relationship, from their owning entry."""
    def code(match):
        if match and "/" not in match["subjects"] + match["numbers"]:
            return f"{match['subjects']} {match['numbers']}"
        return None

    pre = entry.fields.get("prerequisites_raw") or ""
    for _, _, printed in sentences(pre, 0):
        text = " ".join(printed.split())
        marker = next((x for x in parser.p["clause_markers"]["prerequisites"] if text.startswith(x)), "")
        if not marker:
            continue
        body = text[len(marker):].strip()
        mentions = [(m, code(m)) for m in parser.code_list.finditer(body)]
        if (not mentions or any(c is None for _, c in mentions)
                or not re.fullmatch(r"[\s(]*", body[:mentions[0][0].start()])
                or not re.fullmatch(r"[\s)]*[.]?", body[mentions[-1][0].end():])
                or not all(PREREQUISITE_JOINER.fullmatch(body[a.end():z.start()])
                           for (a, _), (z, _) in zip(mentions, mentions[1:]))):
            continue
        alternatives = [[mentions[0][1]]]
        for (first, _), (second, candidate) in zip(mentions, mentions[1:]):
            if re.search(r"\bor\b", body[first.end():second.start()], re.I):
                alternatives[-1].append(candidate)
            else:
                alternatives.append([candidate])
        for choices in alternatives:
            listed = observed.intersection(choices)
            for candidate in dict.fromkeys(choices):
                if candidate in observed:
                    continue
                number = candidate.split()[1]
                documented_variant = any(rule.fullmatch(number) for rule in variant_numbers)
                same_number = any(other.split()[1] == number for other in listed)
                related = choices if documented_variant else listed
                sibling = any(other != candidate and other[:-1] == candidate[:-1] for other in related)
                if not (same_number or sibling):
                    yield candidate, "prerequisite", printed

    counting = parser.current_reference_counting
    for _, _, printed in sentences(entry.fields.get("course_credit_relationships_raw") or "", 0):
        match = counting.fullmatch(" ".join(printed.split())) if counting else None
        if not match:
            continue
        pair = {code(parser.code_list.fullmatch(match[key])) for key in ("first", "second")}
        if None not in pair and len(pair) == 2 and entry.code in pair:
            candidate = next(iter(pair - {entry.code}))
            yield candidate, "credit equivalency", printed


class NumberingPolicy:
    """Learned from the catalog's own numbering table ('1XXX — Undergraduate courses primarily for freshmen')."""
    def __init__(self, pages, profile):
        self.rules, self.pages = [], []
        rx = re.compile(profile["numbering_policy"]["line"])
        self.honors_words = profile["numbering_policy"]["honors_words"]
        for p in pages:
            for b in p.blocks:
                for line in b.text.split("\n"):
                    m = rx.match(line.strip())
                    if m:
                        self.rules.append((m["mask"], m["text"].strip(), p.number, b.id))
                        if p.number not in self.pages:
                            self.pages.append(p.number)
        # a numbering table is several rules close together; drop isolated matches elsewhere in the catalog
        if self.rules:
            core = max(set(self.pages), key=lambda pg: sum(1 for r in self.rules if abs(r[2] - pg) <= 1))
            self.rules = [r for r in self.rules if abs(r[2] - core) <= 2]
            self.pages = sorted({r[2] for r in self.rules})
        self.texts = {}   # rule text per block, to keep the full multi-line text
        for p in pages:
            for b in p.blocks:
                for mask, text, pg, bid in self.rules:
                    if b.id == bid and b.text.strip().startswith(mask):
                        self.texts[mask] = b.text.strip().split("—", 1)[-1].strip() if "—" in b.text else text

    def classify(self, number):
        lead = [(m, t) for m, t, _, _ in self.rules if not m.startswith("X") and len(m) == len(number) and m[0] == number[0]]
        tail = [(m, t) for m, t, _, _ in self.rules if m.startswith("X") and len(m) == len(number) and m[-1] == number[-1]]
        level = self.texts.get(lead[0][0], lead[0][1]) if lead else ""
        honors = any(any(w in t for w in self.honors_words) for _, t in tail)
        band = number[0] + "X" * (len(number) - 1) if number[:1].isdigit() else ""
        page = next((pg for m, _, pg, _ in self.rules if lead and m == lead[0][0]), None)
        return {"course_level_raw": level, "course_number_band_derived": band, "honors_flag": "1" if honors else "0",
                "course_numbering_source_pages": [page] if page else []}
