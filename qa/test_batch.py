"""3-request test batch (PLAN Phase 3 step 6): a transport smoke test of the OpenRouter Batch API on the escalation model,
off the production path. It records what only a submitted batch shows: the submit format, JSON mode, thinking off,
usage and cost, latency, and per-request results. Synthetic course units (made up, no catalog text), built by the
production prompt and numbering, each body the exact real-time body (llm.Client.body). A batch cannot be cancelled
on most providers, so its bound is reserved (runs/reservations.json) until it is final; the budget check counts it.
Steps (each separate; submit only after the owner's go):
  python qa/test_batch.py build            writes runs/<ts>_test_batch/payload.json and prints the bound (no call)
  python qa/test_batch.py submit <dir>     POST /batches with that exact payload, once ever (submit.lock); the bound is
                                           reserved before the POST and moves to the batch id on success
  python qa/test_batch.py poll <dir>       GET /batches/{id}; on a final state fetches results, validates them with the
                                           production validator, books the cost, releases the reservation, writes report.txt
Docs read 12-03 (https://openrouter.ai/docs/batch-quickstart): inline JSON body; endpoint, model and completion_window
before requests; a body may repeat model if it matches; results matched on custom_id; window 24h only."""
import json
import os
import sys
import time
from pathlib import Path

import openai

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog_extractor import l4, llm   # noqa: E402
from catalog_extractor.cost import bounded_cost, load_config   # noqa: E402
from catalog_extractor.llm import estimate_tokens, numbered, segments   # noqa: E402

UNITS = [   # synthetic, made up for this test: no catalog text, no gold text
    ("TEST 1010", "Course: TEST 1010 Introduction to Field Methods\n",
     "Students practice basic field sampling. Topics include site selection, measurement error and record keeping. "
     "Weekly laboratory sessions apply each method outdoors."),
    ("TEST 2020", "Course: TEST 2020 Studio Drawing\n",
     "A studio course in observational drawing. Students complete a portfolio of twelve drawings by the end of the term."),
    ("TEST 3030", "Course: TEST 3030 Seminar in Policy Writing\n",
     "Students write and revise three policy briefs. Class meetings are discussion based."),
]
FINAL = {"completed", "failed", "expired", "cancelled"}


def build(out_root=ROOT / "runs"):
    cfg = load_config()
    model = cfg["escalation_model"]
    rt = l4.REQUEST_TYPES["course"]
    version, system = l4.load_prompt(rt["prompt"], l4.fields_of("course"))
    cl = llm.Client(model, cfg=cfg)
    reqs, bound = [], 0.0
    for uid, head, text in UNITS:
        segs = segments(text)
        user = head + numbered(text, segs)
        mt = rt["max_tokens"] if not callable(rt["max_tokens"]) else rt["max_tokens"](len(segs))
        reqs.append({"custom_id": uid, "body": cl.body(system, user, mt)})
        bound += bounded_cost(cfg, model, estimate_tokens(system + user), mt, mode="batch")
    payload = {"endpoint": cfg["provider"]["endpoint"], "model": model, "completion_window": "24h", "requests": reqs}   # requests last (docs)
    out = out_root / f"{time.strftime('%Y%m%dT%H%M%S')}_test_batch"
    out.mkdir(parents=True)
    (out / "payload.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    _save(out, {"bound_usd": round(bound, 8), "prompt": version, "model": model, "status": "built"})
    return out, payload, bound


def _state(d):
    return json.loads((Path(d) / "batch.json").read_text())


def _save(d, st):
    llm.write_atomic(Path(d) / "batch.json", json.dumps(st, indent=1))   # whole or not at all (TB-04)


def _reservations():
    return json.loads(llm.RESERVE.read_text()) if llm.RESERVE.exists() else {}


def _reserve(bid, usd, move_from=None):
    """Sets (usd), releases (None) or renames (move_from) a reservation, under the ledger lock, written atomically (TB-04)."""
    with llm.ledger_lock():
        r = _reservations()
        if move_from is not None:
            usd = r.pop(move_from, usd)
        if usd is None:
            r.pop(bid, None)
        else:
            r[bid] = usd
        llm.write_atomic(llm.RESERVE, json.dumps(r))


def _book(bid, usd, also=()):
    """Adds a final batch's cost to the spend file once per batch id (total and booked ids in one atomic write), then
    releases its reservation, under one lock; a repeated or interrupted reconciliation never counts it twice (G2bR-06, TB-04)."""
    with llm.ledger_lock():
        sp = json.loads(llm.SPEND.read_text()) if llm.SPEND.exists() else {"usd": 0.0}
        if bid not in sp.get("batches", []):
            llm.write_atomic(llm.SPEND, json.dumps({**sp, "usd": round(sp["usd"] + usd, 8), "batches": sp.get("batches", []) + [bid]}))
        r = _reservations()
        if any(k in r for k in (bid, *also)):   # also: the pre-submit hold, if an interruption kept it from moving
            for k in (bid, *also):
                r.pop(k, None)
            llm.write_atomic(llm.RESERVE, json.dumps(r))


def submit(d, client=None):
    """One POST per payload, ever. Before it: the client made (a local failure changes nothing), then under the ledger
    lock the budget check, submit.lock created exclusively (a second or concurrent submit, or one after an interruption,
    is refused) and the bound reserved as pending:<dir path>, so two submits can never both pass one budget (TB2-02);
    then the state saved as 'submitting' (TB-01). After it: the reservation moves to the batch id. Only a 4xx answer releases it; a
    5xx, no answer or an interruption leaves an unknown outcome with the bound held (G2bR-07)."""
    d, st = Path(d), _state(d)
    if st.get("id") or st["status"] != "built":
        raise RuntimeError(f"status {st['status']} ({st.get('id')}): never resubmit (no cancel); check GET /batches first")
    payload = json.loads((d / "payload.json").read_text(encoding="utf-8"))
    cl = llm.Client(payload["model"])
    api = client or cl.client()   # before anything irreversible (G2bR3 code review)
    hold = f"pending:{d.resolve()}"
    llm.spend_lock()   # no real-time run may spend while this process submits (G2bR4-02)
    with llm.ledger_lock():   # budget check and hold in one admission (TB2-02); a refused budget leaves no lock
        cl.check_budget(st["bound_usd"], locked=True)
        try:
            os.close(os.open(d / "submit.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise RuntimeError(f"{d / 'submit.lock'} exists: a submit was already attempted; check GET /batches first") from None
        llm.write_atomic(llm.RESERVE, json.dumps({**_reservations(), hold: st["bound_usd"]}))
    t0 = time.time()
    st.update(status="submitting", submitted_at=t0)
    _save(d, st)
    try:   # the client never retries (max_retries=0): a retried submit could create a second batch that cannot be cancelled
        r = api.post("/batches", cast_to=object, body=payload)
    except openai.APIStatusError as e:
        if 400 <= e.status_code < 500:   # a rejection (400 bad input, 402 balance, 413, 429...): no batch was stored
            st.update(status="rejected", submit_error=f"{e.status_code}: {str(e)[:500]}")
            _save(d, st)
            _reserve(hold, None)
            raise
        st.update(status="submit_outcome_unknown", submit_error=f"{e.status_code}: {str(e)[:300]}")   # G2bR-07
        _save(d, st)
        raise
    except BaseException as e:   # no answer, or interrupted (KeyboardInterrupt too): a batch may exist; the bound stays held
        st.update(status="submit_outcome_unknown", submit_error=f"{type(e).__name__}: {str(e)[:300]}")
        _save(d, st)
        raise
    st.update(id=r["id"], status=r.get("status"), submit_response=r)
    _save(d, st)
    _reserve(r["id"], None, move_from=hold)
    return st


def poll(d, client=None):
    d, st = Path(d), _state(d)
    if "booked_usd" in st:   # already reconciled: never booked twice (G2bR-06)
        _book(st["id"], st["booked_usd"], (f"pending:{d.resolve()}",))   # idempotent: completes a booking an interruption left unwritten
        if not (d / "report.txt").exists():   # validation and report resumed from the saved results (TB-03)
            _report(d, st, st["last"], json.loads((d / "results.json").read_text(encoding="utf-8")))
        return st
    cl = llm.Client(st["model"])
    api = client or cl.client()
    b = api.get(f"/batches/{st['id']}", cast_to=object)
    st.update(status=b["status"], last=b)
    if b["status"] not in FINAL:
        _save(d, st)
        return st
    # results inline on the batch, else every /results page, for any final state (failed or expired may hold partial results)
    rows, note = (list(b["results"]), None) if b.get("results") else _results(api, st["id"], d)
    llm.write_atomic(d / "results.json", json.dumps(rows, indent=1, ensure_ascii=False))
    # cost: the batch's usage.cost when given; otherwise its bound stays booked as spent (conservative, never assumed zero)
    usd = (b.get("usage") or {}).get("cost")
    booked = float(usd) if usd is not None else st["bound_usd"]
    st.update(booked_usd=booked, cost_reported=usd is not None, finished_at=time.time(), results_note=note)
    _save(d, st)
    _book(st["id"], booked, (f"pending:{d.resolve()}",))
    _report(d, st, b, rows)
    return st


def _results(api, bid, d):
    """All /results pages, following next_cursor until it is absent or repeats (TB-02). Only 404 or 410 (no results for
    this batch) is final and recorded as a note; any other error (429, 401, 5xx...) raises before anything is booked, so
    the next poll fetches every page again (TB2-01)."""
    rows, cursor, seen = [], None, set()
    while True:
        try:
            page = api.get(f"/batches/{bid}/results", cast_to=object, options={"params": {"limit": 1000, **({"cursor": cursor} if cursor else {})}})
        except openai.APIStatusError as e:
            if e.status_code in (404, 410):
                return rows, f"results unavailable: {e.status_code}"
            raise
        llm.write_atomic(d / f"results_page_{len(seen)}.json", json.dumps(page, indent=1, ensure_ascii=False))
        rows += page.get("data", page.get("results")) or []
        seen.add(cursor)
        cursor = page.get("next_cursor")
        if not cursor or cursor in seen:
            return rows, None


def _report(d, st, b, rows):
    fields = l4.fields_of("course")
    texts = {uid: (text, segments(text)) for uid, _, text in UNITS}
    lines = [f"Test batch {st['id']} ({st['model']}, {st['prompt']}): status {b['status']}; batch usage {b.get('usage')}; "
             f"booked ${st['booked_usd']:.8f} ({'reported' if st['cost_reported'] else 'bound, no cost reported'}); "
             f"latency {round(st['finished_at'] - st['submitted_at'])} s to this poll; error {b.get('error')}; results {st.get('results_note') or 'ok'}"]
    for r in sorted(rows, key=lambda x: x.get("custom_id", "")):
        uid, resp = r.get("custom_id"), r.get("response") or {}
        body = resp.get("body") or {}
        u = body.get("usage") or {}
        content = ((body.get("choices") or [{}])[0].get("message") or {}).get("content")
        parsed = llm.Client._parse(content)
        err = l4.validate(parsed, fields, *texts[uid])[1] if uid in texts and parsed is not None else "no JSON content"
        lines.append(f"{uid}: http {resp.get('status_code')}, error {r.get('error')}, model {body.get('model')}, finish "
                     f"{((body.get('choices') or [{}])[0]).get('finish_reason')}, prompt {u.get('prompt_tokens')}, completion {u.get('completion_tokens')}, "
                     f"reasoning {(u.get('completion_tokens_details') or {}).get('reasoning_tokens')}, cost {u.get('cost')}, JSON {parsed is not None}, "
                     f"validator {err or 'ok'}")
    missing = {uid for uid, *_ in UNITS} - {r.get("custom_id") for r in rows}
    lines.append(f"missing results: {sorted(missing) or 'none'}")
    llm.write_atomic(Path(d) / "report.txt", "\n".join(lines) + "\n")   # whole or absent: a later poll regenerates it (TB-03)
    print("\n".join(lines))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "build":
        out, payload, bound = build()
        print(f"{out}: {len(payload['requests'])} requests, model {payload['model']}, batch bound ${bound:.8f}")
    elif cmd == "submit":
        print(json.dumps(submit(sys.argv[2]), indent=1))
    elif cmd == "poll":
        print(json.dumps({k: v for k, v in poll(sys.argv[2]).items() if k != "last"}, indent=1))
