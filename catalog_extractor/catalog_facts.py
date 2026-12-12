"""Institutional facts and course policies tied to printed document scope."""
import re
from datetime import datetime


def _flat(text):
    return " ".join(text.split())


def _in_section(blocks, sections, titles):
    wanted = {_flat(title).casefold() for title in titles or []}
    ranges = [(s["pos"], s["end_pos"]) for s in sections if s.get("pos") and s.get("end_pos")
              and _flat(s["title"]).casefold() in wanted]
    return [b for b, r in blocks.items() if r.get("kind") == "text"
            and any(lo <= [r["page"], int(b.split(":b")[1])] < hi for lo, hi in ranges)]


def _whole(blocks, ids):
    return "\n".join(blocks[b]["text"].strip() for b in ids if blocks[b]["text"].strip())


def _opening_section(blocks, sections, title):
    """Use the opening page of one exactly identified printed section."""
    matches = [s for s in sections if s.get("pos") and s.get("end_pos")
               and _flat(s["title"]).casefold() == _flat(title).casefold()]
    if len(matches) != 1:
        return []
    first_page = matches[0]["pos"][0]
    ids = _in_section(blocks, matches, [title])
    opening = [b for b in ids if blocks[b]["page"] == first_page and blocks[b]["text"].strip()]
    if opening and _flat(blocks[opening[0]]["text"]).casefold() == _flat(title).casefold():
        return opening[1:]
    return []


def _opening_facts(blocks, sections, school, cfg):
    """Recover explicit scope sentences and institutional prose with a printed directory boundary."""
    result = {}
    scope = []
    for title, pattern in (cfg.get("scope_openings") or {}).items():
        ids = _opening_section(blocks, sections, title)
        matches = [(b, hit[0]) for b in ids if (hit := re.match(pattern, blocks[b]["text"].strip()))]
        if len(matches) == 1:
            b, passage = matches[0]
            scope.append((b, passage))
    if scope:
        scope.sort()
        result["catalog_scope_raw"] = ("\n".join(passage for _, passage in scope),
                                        list(dict.fromkeys(b for b, _ in scope)))
    intro = cfg.get("institution_overview")
    if intro and school:
        ids = _opening_section(blocks, sections, intro["section"])
        if ids and re.match(rf"^{re.escape(school)}\b", _flat(blocks[ids[0]]["text"]), re.I):
            end = next((i for i, b in enumerate(ids) if re.match(intro["directory_item"], blocks[b]["text"].strip())), 0)
            if end:
                result["university_description_raw"] = _whole(blocks, ids[:end]), ids[:end]
    return result


def accelerated_credit_policy(blocks, sections, cfg):
    """Return the shared progression and performance blocks within the named graduate policy."""
    spec = cfg.get("accelerated_credit_policy")
    if not spec:
        return None
    ids = _in_section(blocks, sections, [spec["section"]])
    text = [_flat(blocks[b]["text"]) for b in ids]
    starts = [i for i, line in enumerate(text) if line == spec["heading"]]
    if len(starts) != 1:
        return None
    start = starts[0]
    headings = [i for i in range(start + 1, min(start + 17, len(text) - 1)) if text[i] == spec["performance_heading"]]
    if len(headings) != 1:
        return None
    stop = headings[0]
    progression = [ids[i] for i in range(start + 1, stop) if re.fullmatch(spec["progression"], text[i])]
    if len(progression) != 1 or not re.fullmatch(spec["performance"], text[stop + 1]):
        return None
    return progression[0], ids[stop + 1]


def accelerated_admission_policy(blocks, sections, cfg, anchors):
    """Recover the admission criteria and consecutive application steps between printed policy headings."""
    spec = cfg.get("accelerated_credit_policy") or {}
    admission = spec.get("admission")
    if not (anchors and admission):
        return "", []
    ids = [b for b in _in_section(blocks, sections, [spec["section"]]) if blocks[b]["text"].strip()]
    if any(b not in ids for b in anchors):
        return "", []
    progression, performance = map(ids.index, anchors)
    text = [_flat(blocks[b]["text"]) for b in ids]
    starts = [i for i in range(max(0, progression - 3), progression) if text[i] == admission["criteria_heading"]]
    if not (5 <= performance - progression <= 10 and len(starts) == 1 and starts[0] + 1 < progression
            and re.match(admission["initial_criterion"], text[starts[0] + 1])
            and text[progression + 1] == admission["procedures_heading"]
            and re.fullmatch(admission["application_opening"], text[progression + 2])
            and text[performance - 1] == spec["performance_heading"]):
        return "", []
    start_steps = progression + 3
    end = start_steps
    for i in range(start_steps, performance - 1):
        step = re.match(r"([1-9][0-9]*)\.\s+\S", text[i])
        if not step:
            break
        if int(step[1]) != i - start_steps + 1:
            return "", []
        end = i + 1
    trailing = text[end:performance - 1]
    if end == start_steps or (trailing and (len(trailing) != 1 or not re.match(admission["advisory"], trailing[0]))):
        return "", []
    source = ids[starts[0]:end]
    return _whole(blocks, source), source


def course_policies(blocks, ids, cfg):
    """Publish a consistent institution-wide unit from the policy governing course listings."""
    result = {}
    for field, spec in (cfg.get("course_policies") or {}).items():
        rx = re.compile(spec)
        matches = [(b, match["value"]) for b in ids if (match := rx.search(_flat(blocks[b]["text"])))]
        if len({value.casefold() for _, value in matches}) == 1:
            result[field] = (matches[0][1], [b for b, _ in matches])
    return result


def facts(meta, blocks, sections, cfg):
    """Derived institutional fields plus their source block IDs."""
    values = {}
    for field, titles in (cfg.get("sections") or {}).items():
        ids = _in_section(blocks, sections, titles)
        if ids:
            values[field] = (_whole(blocks, ids), ids)
    numbering = values.get("course_numbering_policy_raw", ("", []))[1]
    policies = course_policies(blocks, numbering, cfg)
    if "course_credit_unit" in policies:
        value, cites = policies["course_credit_unit"]
        values["catalog_credit_unit"] = value, cites
        values["credit_hour_policy_raw"] = _whole(blocks, cites), cites
    front = _in_section(blocks, sections, cfg.get("title_sections"))
    title_pattern = cfg.get("publication")
    if title_pattern:
        matches = [(b, m) for b in front if (m := re.fullmatch(title_pattern, _flat(blocks[b]["text"])))]
        if len(matches) == 1:
            b, m = matches[0]
            values["catalog_title_raw"] = blocks[b]["text"].strip(), [b]
            values["catalog_publication_date"] = datetime.strptime(m["published"], "%B %Y").strftime("%Y-%m"), [b]
    school = meta.get("school") or ""
    values.update(_opening_facts(blocks, sections, school, cfg))
    text = {b: _flat(r["text"]) for b, r in blocks.items() if r.get("kind") == "text"}
    identity = re.compile(rf"^{re.escape(school)}(?=\W|$)", re.I) if school else None
    for field, spec in (cfg.get("identity_patterns") or {}).items():
        rx = re.compile(spec.replace("{school}", re.escape(school)))
        candidates = [(b, m) for b, t in text.items() if (field != "location" or (identity and identity.search(t)))
                      and (m := rx.search(t))]
        if field == "location":
            places = {(m["city"], m["state"]) for _, m in candidates}
            if len(places) == 1:
                city, state = next(iter(places))
                ids = [b for b, _ in candidates]
                values["institution_city"], values["institution_state"] = (city, ids), (state, ids)
                values["institution_location_pdf_pages"] = sorted({blocks[b]["page"] for b in ids}), ids
        elif field in ("institution_zip", "institution_campus_name", "institution_website_url") and len(
                {m["value"] for _, m in candidates}) == 1:
            values[field] = candidates[0][1]["value"], [b for b, _ in candidates]
        elif field == "edition":
            year = str(meta.get("year") or "")
            ids = [b for b, m in candidates if f"{m['start']}-{m['end']}" == year]
            if ids:
                values["catalog_edition_verified"] = "1", ids
    rights = {_flat(title).casefold() for title in cfg.get("curriculum_change_headings") or []}
    ordered = list(text)
    ids = []
    for i, b in enumerate(ordered[:-1]):
        if text[b].casefold() not in rights:
            continue
        first = ordered[i + 1]
        if not re.search(cfg["curriculum_change_provision"], text[first]):
            continue
        ids.extend((b, first))
        if i + 2 < len(ordered) and not text[first].endswith((".", "!", "?")):
            continuation = ordered[i + 2]
            if text[continuation][:1].islower():
                ids.append(continuation)
    if ids:
        values["catalog_rights_policy_raw"] = _whole(blocks, ids), ids
        values["catalog_rights_policy_source"] = [{"source_block_id": b, "pdf_page": blocks[b]["page"]} for b in ids], []
    return values, policies


def course_values(fields, policies, cfg):
    """Pick entry-specific units before a published catalog policy."""
    entry = fields.get("course_entry_raw") or ""
    if not entry:
        return {}
    applicable = {
        "course_credit_unit": any(fields.get(k) not in (None, "") for k in ("credits_min", "credits_max", "credit_variable_raw")),
        "contact_hours_period": any(k.endswith("_contact_hours") and v not in (None, "") for k, v in fields.items()),
    }
    result = {}
    patterns = {"course_credit_unit": ("entry_credit_unit", _flat(entry.splitlines()[0])),
                "contact_hours_period": ("entry_contact_hours_period", _flat(entry))}
    for field, (pattern, scope) in patterns.items():
        if not applicable[field]:
            continue
        match = re.search(cfg[pattern], scope) if cfg.get(pattern) else None
        if match and fields.get("course_source_block_ids"):
            result[field] = (match["value"], fields["course_source_block_ids"])
        elif field in policies and not fields.get(field):
            result[field] = policies[field]
    return result
