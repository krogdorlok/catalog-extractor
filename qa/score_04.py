"""Score program-requirement results (04 groups and memberships) against the owner's gold for one split.
Gold: qa/gold/REVIEW.md g: and i: rows. 'ok' keeps the Codex value; 'fix: key=value; ...' patches it (owner 12-03:
named keys replace, the others keep the Codex value; new rows are complete); 'blank' marks a Codex group or item that
is not one (a negative).
Measures, per split, with denominators:
- membership recall / precision: (program, course code) pairs, unique (kept for continuity with earlier scores).
- items (G2b-06): occurrence-level, one-to-one: a gold item matches one of our item occurrences with the same course
  codes, or for an item without codes the same row text; group-scoped recall counts it only inside the group matched
  to its gold group; non-course items reported apart.
- rule text recall: a gold group with a rule is found only when its matched group's rule text overlaps it.
- group recall: a gold group with a rule is found when one of our groups' rule text overlaps it (score_l4.overlap);
  a gold group without a rule when one of our groups shares at least half its member codes. Matching is one-to-one
  (12-03): pairs assigned best first by shared member codes, then rule similarity.
- group precision: our groups matched to a gold group / our groups.
- on matched groups: operator, credits min and max, count min and max agree (gold value present).
A gold group also matches one of ours whose name (printed heading) equals its last path entry (M3).
Default (M3 hybrid): the merged groups of results.json (v7 hybrid), L3 groups.jsonl for programs without a result ('-': L3 only);
--merged: the earlier one-call results (v1-v6), with L3 plan terms only.
Usage: python qa/score_04.py <results.json|-> <L3 run dir the units were built from> [dev|held_out] [--list] [--merged]"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "qa"))
sys.path.insert(0, str(ROOT / "qa" / "gold"))

from apply_review import split_row, unescape   # noqa: E402
from score_l4 import overlap   # noqa: E402

VALUES = {"operator": "requirement_operator", "credits_min": "requirement_group_credits_min", "credits_max": "requirement_group_credits_max",
          "count_min": "requirement_group_course_count_min", "count_max": "requirement_group_course_count_max"}


def parse_codex_group(v):
    m = re.match(r"path (\[.*?\]); (\{.*?\}); rule (.*)$", v, re.S)
    if not m:
        return {}
    g = json.loads(m[2])
    g["rule"] = "" if m[3].strip() == "(blank)" else m[3].strip()
    g["path"] = json.loads(m[1])
    return g


def patch(base, fix):
    """'key=value; key=value; rule=...' over base; rule is last and may hold ';'."""
    out = dict(base)
    parts = re.split(r";\s*(?=[a-z_]+=)", fix)
    for p in parts:
        k, _, v = p.partition("=")
        k, v = k.strip(), v.strip()
        out[k] = [c.strip() for c in v.split(",")] if k == "course_codes" else v
    return out


def gold(split):
    sample = json.load(open(ROOT / "qa/gold/sample.json"))
    titles = {p["title"] for p in sample["programs"][split]}
    rows = [split_row(l) for l in (ROOT / "qa/gold/REVIEW.md").read_text(encoding="utf-8").splitlines() if l.startswith(("| g:", "| i:"))]
    g = {t: {"groups": {}, "items": {}, "neg_groups": [], "neg_items": []} for t in titles}
    for r in rows:
        rid, codex, verdict = r[0], unescape(r[-3]), r[-1]
        tag, rest = rid.split(":", 1)
        title, key = (rest.rsplit(":", 2)[0], ":".join(rest.rsplit(":", 2)[1:])) if tag == "i" else rest.rsplit(":", 1)
        if title not in g:
            continue
        base = (parse_codex_group(codex) if tag == "g" else json.loads(codex) if codex.startswith("{") else {})
        v = verdict.strip()
        if v == "blank":
            g[title]["neg_groups" if tag == "g" else "neg_items"].append(key)
            continue
        val = patch(base, unescape(v[4:])) if v.startswith("fix:") else base
        if tag == "i":   # the row text ('item 2: Core History1'): identifies an item without a course code (G2b-06)
            val = dict(val, text=val.get("text") or re.sub(r"^item \d+:\s*", "", unescape(r[1])))
        g[title]["groups" if tag == "g" else "items"][key] = val
    return g


def ours_hybrid(results, run):
    """M3 hybrid (owner 12-03): per program, the merged groups of an L4 results.json (L3 groups with the model's rule
    text and values, plus its prose groups; l4.finish_hybrid); a program with no result or '-' for results: its L3
    groups (groups.jsonl); failed and skipped units are scored as saved (they carry their L3 groups, G2b-02). Rule text of an L3 group = its rule rows; member codes from the L3 rows."""
    items = defaultdict(list)
    for x in open(Path(run) / "req_items.jsonl", encoding="utf-8"):
        it = json.loads(x)
        items[it["program_id"]].append(it)
    at = lambda ref: items[int(ref.split(":")[1])][int(ref.split(":")[2])]
    out = defaultdict(lambda: {"groups": [], "codes": set()})
    done = set()
    if results != "-":
        for uid, r in json.load(open(results)).items():
            gs = (r.get("fields") or {}).get("groups")
            if not gs:   # a failed or skipped unit carries its L3 groups in production results (G2b-02): scored as saved
                continue
            title, _, sid = uid.partition("#")
            done.add((title, sid))
            for grp in gs:
                occ = [(i["text"], i["codes"]) if "codes" in i else (at(i["source"])["text"], at(i["source"])["codes"]) for i in grp["items"]]
                codes = {c for _, cs in occ for c in cs}
                out[title]["codes"] |= codes
                out[title]["groups"].append({"rule": grp["fields"].get("requirement_rule_raw", ""), "codes": codes, "name": grp.get("name") or "",
                                             "values": grp["fields"], "l3": bool(grp.get("l3")), "items": occ})
    for x in open(Path(run) / "groups.jsonl", encoding="utf-8"):
        g = json.loads(x)
        if (g["program"], "") in done or (g["program"], str(g["program_id"])) in done:
            continue
        codes = {c for r in g["members"] for c in at(r)["codes"]}
        vals = {"requirement_operator": g["operator"], "requirement_group_credits_min": g["credits_min"], "requirement_group_credits_max": g["credits_max"],
                "requirement_group_course_count_min": g["count_min"], "requirement_group_course_count_max": g["count_max"]}
        o = out[g["program"]]
        o["codes"] |= codes
        o["groups"].append({"rule": "\n".join(" ".join(at(r)["text"].split()) for r in g["rule"]), "codes": codes, "name": g["name"],
                            "values": {k: v for k, v in vals.items() if v is not None}, "l3": True,
                            "items": [(at(r)["text"], at(r)["codes"]) for r in g["members"]]})
    return out


def ours(results, run):
    """{title: {"groups": [{rule, codes, values}], "codes": set}} from a results.json of the requirements type, plus the
    L3 member rows of the deterministic run (grid rows included: they stay L3)."""
    res = json.load(open(results))
    items = [json.loads(x) for x in open(Path(run) / "req_items.jsonl", encoding="utf-8")]
    out = defaultdict(lambda: {"groups": [], "codes": set()})
    grids, term_hours = defaultdict(set), {}
    for it in items:
        if it["kind"] == "term_total":   # a printed term total is the term group's credits (L3, deterministic)
            term_hours[(it["program"], it["group"], it["year_label"], it["term_label"])] = it.get("hours", "")
        if it["kind"] not in ("rule", "core_rule", "footnote", "note", "total", "term_total", "core_total"):
            out[it["program"]]["codes"] |= set(it.get("codes", []))
        if it["kind"] == "grid_item":   # plan terms stay L3 groups (never sent to L4)
            grids[(it["program"], it["group"], it["year_label"], it["term_label"])] |= set(it.get("codes", []))
    for key, codes in grids.items():
        h = term_hours.get(key, "")
        vals = {"requirement_operator": "all"} | ({"requirement_group_credits_min": h, "requirement_group_credits_max": h} if h else {})
        out[key[0]]["groups"].append({"rule": "", "codes": codes, "values": vals, "l3": True})
    for uid, r in res.items():
        title = uid.split("#")[0]
        for grp in (r.get("fields") or {}).get("groups", []):
            codes = {c for i in grp["items"] for c in i["codes"]}
            out[title]["codes"] |= codes
            out[title]["groups"].append({"rule": grp["fields"].get("requirement_rule_raw", ""), "codes": codes, "values": grp["fields"]})
    return out


def similarity(a, b):
    wa, wb = (set(" ".join(t.split()).lower().split()) for t in (a, b))
    return len(wa & wb) / len(wa | wb) if wa | wb else 0.0


def num_eq(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def norm(t):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(t).lower()).split())


def same_item(g, o):
    """A gold item and one of ours (text, codes): the same course codes, or for an item without codes the same row text."""
    gc = set(g.get("course_codes") or [])
    if gc or o[1]:   # code status must agree: a coded row never stands for a code-free gold item (G2bR-04)
        return gc == set(o[1])
    return bool(norm(o[0])) and gold_text(g) == norm(o[0])


def gold_text(g):
    """The gold row text without what the gold row records apart: its footnote markers and its hours, only as a
    trailing suffix ('Electives5', '*Group 1 or 2 3'); other numbers stay ('United States to 1865', G2bR-04)."""
    t = norm(g.get("text", ""))
    marks = [norm(x) for x in (g.get("footnote_markers") or []) if norm(x)]
    hours = norm(g["hours"]) if g.get("hours") else None
    while True:   # each annotation removed at most once (G2bR2-03); hours only as a whole last word, before any marker
        if hours and t.endswith(" " + hours):   # 'Electives5 35' (hours 35, marker 5): hours first (G2bR3-02)
            t, hours = t[:-len(hours)].rstrip(), None
            continue
        x = max((x for x in marks + [hours] if x and t.endswith(x) and t[:-len(x)].strip()), key=len, default=None)   # attached: 'Electives3'
        if x is None:
            return t
        t = t[:-len(x)].rstrip()
        if x == hours:
            hours = None
        else:
            marks.remove(x)


def pair_items(gold_items, ours):
    """One-to-one matches between gold items and our item occurrences (first fit, document order)."""
    used, hit = set(), 0
    for gi in gold_items:
        j = next((j for j, o in enumerate(ours) if j not in used and same_item(gi, o)), None)
        if j is not None:
            used.add(j)
            hit += 1
    return hit


def measure(G, O):
    t = defaultdict(int)
    lines = []
    for title, g in sorted(G.items()):
        o = O.get(title, {"groups": [], "codes": set()})
        gp = {c for it in g["items"].values() for c in it.get("course_codes", [])}
        t["mem_gold"] += len(gp)
        t["mem_hit"] += len(gp & o["codes"])
        t["mem_ours"] += len(o["codes"])
        t["mem_ours_ok"] += len(o["codes"] & gp)
        # one-to-one (12-03, M3): a merged group of ours that contains several gold rules matches one of them only.
        # Candidate pairs are assigned best first: shared member codes, then rule similarity
        gc = {k: {c for ik, it in g["items"].items() if ik.split(":")[0] == k for c in it.get("course_codes", [])} for k in g["groups"]}
        pairs = []
        for k, gg in g["groups"].items():
            for i, x in enumerate(o["groups"]):
                if (gg.get("rule") and x["rule"] and overlap(gg["rule"], x["rule"])) or \
                        (not gg.get("rule") and gc[k] and len(gc[k] & x["codes"]) * 2 >= len(gc[k])) or \
                        (x.get("name") and gg.get("path") and norm(x["name"]) == norm(gg["path"][-1])):
                    pairs.append((len(gc[k] & x["codes"]), similarity(gg.get("rule") or "", x["rule"]), k, i))
        match, used = {}, set()
        for _, _, k, i in sorted(pairs, key=lambda p: (-p[0], -p[1], str(p[2]), p[3])):
            if k not in match and i not in used:
                match[k], _ = i, used.add(i)
        # G2b-06: item occurrences (README: separate memberships are kept, never collapsed to program-course pairs)
        gitems = {k: [it for ik, it in g["items"].items() if ik.split(":")[0] == k] for k in g["groups"]}
        oitems = [it for x in o["groups"] for it in x.get("items", [])]
        allg = [it for its in gitems.values() for it in its]
        t["occ_gold"] += len(allg)
        t["occ_nocode_gold"] += sum(1 for it in allg if not it.get("course_codes"))
        t["occ_anywhere"] += pair_items(allg, oitems)
        t["occ_nocode_anywhere"] += pair_items([it for it in allg if not it.get("course_codes")], oitems)
        t["occ_ours"] += len(oitems)
        t["occ_ours_ok"] += pair_items(allg, oitems)
        for k, its in gitems.items():   # group-scoped: the item sits in the group matched to its gold group
            t["occ_scoped"] += pair_items(its, o["groups"][match[k]].get("items", [])) if k in match else 0
            gg = g["groups"][k]
            if gg.get("rule"):   # rule text found, apart from group discovery (a name match is not rule text)
                t["rule_gold"] += 1
                t["rule_hit"] += k in match and bool(o["groups"][match[k]]["rule"]) and bool(overlap(gg["rule"], o["groups"][match[k]]["rule"]))
        for k, gg in g["groups"].items():
            t["grp_gold"] += 1
            hit = match.get(k)
            if hit is None:
                lines.append(f"  miss  {title[:40]} g{k}: {(gg.get('rule') or str(sorted(gc[k])))[:100]!r}")
                continue
            t["grp_hit"] += 1
            for gk, ok in VALUES.items():
                if gk in gg and str(gg[gk]).strip():
                    t[f"{gk}_gold"] += 1
                    same = num_eq(gg[gk], o["groups"][hit]["values"].get(ok))
                    t[f"{gk}_ok"] += same
                    if not same:
                        lines.append(f"  value {title[:40]} g{k} {gk}: gold {gg[gk]!r}, ours {o['groups'][hit]['values'].get(ok)!r}")
        for i, x in enumerate(o["groups"]):
            if i not in used:
                lines.append(f"  extra {title[:40]} {'L3 ' if x.get('l3') else ''}{(x['rule'] or str(sorted(x['codes'])))[:100]!r}")
        t["rule_ours"] += sum(bool(x["rule"]) for x in o["groups"])
        t["grp_ours"] += len(o["groups"])
        t["grp_ours_ok"] += len(used)
    return t, lines


def main(results, run, split="dev", *flags):
    candidates = ours(results, run) if "--merged" in flags else ours_hybrid(results, run)
    t, lines = measure(gold(split), candidates)
    print(f"split {split}; results {results}; L3 run {run}")
    print(f"memberships: recall {t['mem_hit']}/{t['mem_gold']}, precision {t['mem_ours_ok']}/{t['mem_ours']}")
    print(f"groups: recall {t['grp_hit']}/{t['grp_gold']}, precision {t['grp_ours_ok']}/{t['grp_ours']} (our groups matched to a gold group)")
    if "--merged" in flags:   # legacy one-call results carry no item occurrences: not measured here (G2bR code review)
        print("items (occurrences) and rule text: not measured in --merged mode (legacy v1-v6 results)")
    else:
        print(f"items (occurrences, G2b-06): group-scoped recall {t['occ_scoped']}/{t['occ_gold']}, anywhere in the program {t['occ_anywhere']}/{t['occ_gold']}, "
              f"precision {t['occ_ours_ok']}/{t['occ_ours']}; items without course codes {t['occ_nocode_anywhere']}/{t['occ_nocode_gold']}")
        print(f"rule text: recall {t['rule_hit']}/{t['rule_gold']} gold groups with a rule (the matched group's rule overlaps)")
    for gk in VALUES:
        print(f"  {gk}: {t[gk + '_ok']}/{t[gk + '_gold']} on matched groups")
    if "--list" in flags:
        print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:])
