"""L4 LLM layer: one OpenAI-compatible client (provider, base URL, key name, model and thinking-off flag from
config/pricing.yaml), segment-reference prompts, local validation, budget guard and usage logging.

The model never copies text: each unit is split into numbered segments and the model returns segment numbers per field
(plus small values with an evidence segment). Code slices the text verbatim, so every value is a substring of the source."""
import contextlib
import fcntl
import json
import os
import re
import time
import uuid
from pathlib import Path

from .cost import bounded_cost, load_config, request_cost

ROOT = Path(__file__).resolve().parents[1]
SPEND = ROOT / "runs" / "spend.json"   # cumulative billed usage across runs, the cap is enforced against it
RESERVE = ROOT / "runs" / "reservations.json"   # {batch id: bound USD} of submitted batches not yet final
CACHE = ROOT / "runs" / "cache"        # D15: one file per complete request, so a repeated request costs $0 and reruns replay


def segments(text, max_len=400):
    """Split text into numbered segments at sentence ends and line breaks between list items; each segment is
    (start, end) into text, so slicing is exact. Long sentences are kept whole (verbatim beats tidy)."""
    out, a = [], 0
    abbrev = r"(?<!\bPr\.)(?<!\bCoreq\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<![A-Z]{3}\.)(?<![A-Z]{2}\.)(?<!\bU\.S\.)"   # 'LEC.', 'Pr.' are not sentence ends
    for m in re.finditer(abbrev + r"(?<=[.;:?!])\s+(?=[A-Z0-9(•\-])|\n(?=\s*(?:[•\-]|\d+\.\s|[A-Z][a-z]+:))", text):
        if text[a:m.start()].strip():
            out.append((a, m.start()))
        a = m.end()
    if text[a:].strip():
        out.append((a, len(text.rstrip())))
    return out


def numbered(text, segs, labels=None):
    """'[n] segment' lines; labels {segment index: line} insert a heading line before that segment. A segment is shown
    with the unsegmented text that follows it up to the next segment (whitespace in prose; a row's printed hours,
    which the model sees but which never enter a verbatim slice)."""
    out = []
    for i, (a, z) in enumerate(segs):
        if labels and i in labels:
            out.append(labels[i])
        end = segs[i + 1][0] if i + 1 < len(segs) else len(text)
        out.append(f"[{i + 1}] {text[a:end].strip()}")
    return "\n".join(out)


TOKEN_PIECE = re.compile(r"[A-Za-z]+|\d|[^\sA-Za-z\d]|\n")
TOKEN_MARGIN = 1.25


def estimate_tokens(text):
    """Dry-run prompt tokens: words, single digits, symbols and line breaks counted one each (chars/4 as a floor),
    times a 1.25 margin. Measured 12-03 on 24 billed dev calls of all four types: the count without the margin was
    0.94 to 1.10 of billed tokens; chars/4 alone was 0.43 on list-heavy text (short segments, page numbers).
    ponytail: a counted approximation, not the provider tokenizer; use the tokenizer if a run bills above its bound."""
    return int(TOKEN_MARGIN * max(len(TOKEN_PIECE.findall(text)), len(text) // 4)) + 1


class TransportError(RuntimeError):
    """A request that failed every transport attempt (D9): its unit is listed as not extracted."""


class BudgetError(RuntimeError):
    pass


class PauseError(RuntimeError):
    """Projected spend passes the run's allocation: the run stops cleanly and the owner decides (PLAN Phase 3 step 7)."""


def write_atomic(path, text):
    """Writes a whole file or nothing: a temporary file in the same folder, then an atomic rename (TB-04). An
    interrupted write leaves the previous content. ponytail: no fsync, so a power loss may still lose the last write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@contextlib.contextmanager
def ledger_lock():
    """One writer at a time for the spend and reservation files (read-modify-write; TB-04). Not re-entrant: take it
    once per change. ponytail: fcntl is POSIX only (macOS, Linux)."""
    SPEND.parent.mkdir(parents=True, exist_ok=True)
    with open(SPEND.parent / ".ledger.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


_SPENDER = None   # this process's hold on the one-spender lock, kept until the process exits


def spend_lock():
    """Only one process may spend at a time (G2bR4-02): taken before the first paid request or batch submit and held
    until the process exits (the OS releases it, also on a crash). A second spender (a production run, a dev run, a
    batch submit) is refused at once, so admissions can never overlap and pass the shared cap together. Every call then
    recovers unresolved holds, also ones this process left after a caught interrupt (G2bR7-01).
    ponytail: one spending thread per process, so no hold is in flight when a new request starts."""
    global _SPENDER
    if _SPENDER is None:
        SPEND.parent.mkdir(parents=True, exist_ok=True)
        f = open(SPEND.parent / ".spender.lock", "w")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            raise BudgetError("another process is spending (runs/.spender.lock): run paid steps one at a time") from None
        _SPENDER = f
    _recover()


def _recover():
    """Holds left by a process that died mid-request (G2bR5-02), counted once each (G2bR6-02): if the request's usage
    row reached its run's usage.jsonl (matched by hold id), that row's cost; else a row is appended there now, assumed
    billed at the bound, so a resumed production restores it into its allocation. Row first, then one atomic spend write:
    an interruption in between finds the row next time and never counts it twice."""
    with ledger_lock():
        sp = _spend()
        add = 0.0
        for h, v in (sp.get("inflight") or {}).items():
            v = _hold(v)
            usd = v["usd"]
            if v.get("run"):
                use = Path(v["run"]) / "usage.jsonl"
                row = next((r for r in usage_rows(use) if r.get("hold") == h), None)
                if row is None:
                    use.parent.mkdir(parents=True, exist_ok=True)
                    data = use.read_bytes() if use.exists() else b""
                    if data and not data.endswith(b"\n"):   # the row this hold's kill cut short: replaced by the whole row below
                        os.truncate(use, data.rfind(b"\n") + 1)
                    append_row(use, {"hold": h, "unit": v.get("unit"), "model": v.get("model"), "usd": usd, "bound_usd": usd, "assumed": True,
                                     "error": "interrupted"})
                else:
                    usd = row.get("usd") or 0.0
            add += usd
        if sp.get("inflight"):
            write_atomic(SPEND, json.dumps({**sp, "usd": round(sp["usd"] + add, 8), "inflight": {},
                                            "interrupted_usd": round(sp.get("interrupted_usd", 0.0) + add, 8)}))


def _hold(v):
    return v if isinstance(v, dict) else {"usd": float(v)}   # a hold written by 48651da was a bare number (G2bR7 code review)


def append_row(path, rec):
    """One usage row, its hold first ('{"hold": null' marks a row that carries no charge: a cache replay), appended with
    a single write call so a kill cannot cut it (G2bR9-01); a line break first if the file ends mid-row, so a row cut
    another way (power loss, full disk) never swallows the next one. ponytail: no fsync, as in write_atomic."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"hold": rec.get("hold"), **{k: v for k, v in rec.items() if k != "hold"}}) + "\n"
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        size = os.fstat(fd).st_size
        if size and os.pread(fd, 1, size - 1) != b"\n":
            line = "\n" + line
        data = line.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def usage_rows(path, strict=False):
    """Rows of a usage.jsonl. A row is written before its hold is settled, so a row a kill cut short has an open hold:
    recovery removes the cut row and writes a whole one. strict (production restore): any other row that does not parse
    stops the run for reconciliation, since its charge may be settled and nowhere else (G2bR8 code review), except a cut
    row that begins '{"hold": null': a cache replay, which carries no charge (G2bR9-01)."""
    out = []
    for i, x in enumerate(Path(path).read_text(encoding="utf-8").splitlines() if Path(path).exists() else [], 1):
        try:
            out.append(json.loads(x))
        except ValueError:
            if strict and not x.startswith('{"hold": null'):   # a cut cache-replay row carries no charge (G2bR9-01)
                raise BudgetError(f"{path} row {i} does not parse: reconcile it against the provider's activity before resuming") from None
    return out


def _spend():
    return json.loads(SPEND.read_text()) if SPEND.exists() else {"usd": 0.0}


def committed():
    """Billed + in-flight real-time holds + batch reservations, read together (call under ledger_lock; G2bR5-01)."""
    sp = _spend()
    return sp["usd"] + sum(_hold(v)["usd"] for v in sp.get("inflight", {}).values()) + (sum(json.loads(RESERVE.read_text()).values()) if RESERVE.exists() else 0.0)


def settle(hold, usd):
    """A request's hold replaced by what it cost, in one atomic write of the spend file (G2bR5-02)."""
    with ledger_lock():
        sp = _spend()
        write_atomic(SPEND, json.dumps({**sp, "usd": round(sp["usd"] + usd, 8), "inflight": {k: v for k, v in sp.get("inflight", {}).items() if k != hold}}))


def add_spend(usd):
    """Adds to the cumulative spend file, keeping its other keys (the ids of booked test batches)."""
    with ledger_lock():
        sp = _spend()
        write_atomic(SPEND, json.dumps({**sp, "usd": round(sp["usd"] + usd, 8)}))


class Allocation:
    """Spend allocation of one run (owner 12-03): before every paid request (first call, retry, escalation, transport
    retry), projected = billed so far + this request's bound + first-call bounds of the units not yet sent; above the
    allocation the run pauses. A cache replay counts what it cost when first billed, so a resumed run still sees the
    money spent before its pause (dev calls replayed here are counted again: conservative)."""
    def __init__(self, usd, outstanding, spent=0.0, count_replays=True):
        """spent: charges restored from earlier runs of the same production (their usage.jsonl, G2bR-01); then replays
        count $0 (count_replays False), since what they first cost is already in spent."""
        self.usd, self.outstanding, self.spent, self.count_replays = usd, outstanding, spent, count_replays

    def projected(self, bound, first_bound=0.0):
        return self.spent + bound + self.outstanding - first_bound

    def check(self, bound, first_bound=0.0):
        p = self.projected(bound, first_bound)
        if p > self.usd + 1e-12:
            raise PauseError(f"projected spend ${p:.6f} passes the allocation ${self.usd:.2f} (billed ${self.spent:.6f}, "
                             f"units not yet sent ${self.outstanding - first_bound:.6f}): stop and ask the owner")

    def record(self, usd, first_bound=0.0):
        self.spent += usd
        self.outstanding -= first_bound


class Client:
    def __init__(self, model=None, run_dir=None, cfg=None, allocation=None, replay=True):
        self.cfg = cfg or load_config()
        self.model = model or self.cfg["production_model"]
        self.run_dir = Path(run_dir) if run_dir else None
        self.allocation = allocation
        self.replay = replay   # False (dev only, owner 12-04: a second sample of a varying model): the cached answer is not read;
        # the request is sent and billed like any other, and its answer replaces the cached one
        self._client = None

    def bound(self, system, user, max_tokens, extra_tokens=0):
        """The request's bounded cost: estimated prompt tokens (plus extra_tokens, e.g. a capped retry message counted
        at one token per character) at the output cap (refuses prompts above the ceiling)."""
        return bounded_cost(self.cfg, self.model, estimate_tokens(system + user) + extra_tokens, max_tokens)

    def client(self):
        if self._client is None:
            from dotenv import dotenv_values
            from openai import OpenAI
            key = dotenv_values(ROOT / ".env").get(self.cfg["provider"]["api_key_env"])   # never printed or logged
            if not key:
                raise RuntimeError(f"{self.cfg['provider']['api_key_env']} missing from .env")
            self._client = OpenAI(api_key=key, base_url=self.cfg["provider"]["base_url"],
                                  timeout=self.cfg["provider"]["timeout_seconds"], max_retries=0)   # a hung request stops the run
        return self._client

    @staticmethod
    def spent():
        return json.loads(SPEND.read_text())["usd"] if SPEND.exists() else 0.0

    @staticmethod
    def reserved():
        """Bounds held by submitted batches until they reach a final state (PLAN step 7: no cancel on OpenRouter)."""
        return sum(json.loads(RESERVE.read_text()).values()) if RESERVE.exists() else 0.0

    def check_budget(self, bound, hold=None, locked=False, unit=None):
        """Refuses a bound above the cap minus everything committed, all read in one locked step (G2bR5-01). hold: also
        records the bound as in flight in the same step, durable until settle() (G2bR5-02). locked: the caller already
        holds ledger_lock (the lock is not re-entrant)."""
        with (contextlib.nullcontext() if locked else ledger_lock()):
            left = self.cfg["budget_usd_total"] - committed()
            if bound > left:
                raise BudgetError(f"request bound ${bound:.6f} exceeds remaining budget ${left:.6f}: stop and ask the owner")
            if hold:
                sp = _spend()
                rec = {"usd": round(bound, 8), "run": str(self.run_dir) if self.run_dir else None, "unit": unit, "model": self.model}
                write_atomic(SPEND, json.dumps({**sp, "inflight": {**sp.get("inflight", {}), hold: rec}}))

    def body(self, system, user, max_tokens):
        """The request as sent on the wire (chat completions): the real-time call and the test batch use this one body."""
        p = self.cfg["provider"]
        return {"model": self.model, "max_tokens": max_tokens, "temperature": p["temperature"], "response_format": {"type": p["response_format"]},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **p["extra_body"]}

    def request_key(self, system, user, max_tokens):
        """D15 key: hash of the complete request (model, prompt with its version line, unit text with its headings and
        context, output cap, provider endpoint and settings). ponytail: exact text, not whitespace-normalized; segment numbers depend
        on the text, so normalizing would need re-segmenting; normalize when the measured hit rate says it pays."""
        import hashlib
        p = self.cfg["provider"]
        blob = json.dumps([p["base_url"], self.model, system, user, max_tokens, p["temperature"], p["response_format"], p["extra_body"]],
                          ensure_ascii=False)   # the endpoint answers the request: part of the key (G2b-07); the API key never is
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def call(self, unit_id, system, user, max_tokens, first_bound=0.0):
        """One JSON-mode request. Returns (parsed JSON or None, usage record). Never prints the key. A cached identical
        request is replayed at $0 and marked cached (D15); hits are counted in usage, never assumed. first_bound: the
        unit's first-call bound when this is its first call (already counted in the allocation's outstanding units)."""
        alloc = self.allocation or Allocation(float("inf"), 0.0)
        key = self.request_key(system, user, max_tokens)
        hit, failed = CACHE / f"{key}.json", CACHE / f"{key}.failed.json"
        c = _read_json(hit) if self.replay else None   # a cache file a kill cut short reads as absent: sent again (G2bR8-01)
        if c:   # a replay counts its first billed cost plus the transport failures it took (G2b-05)
            rec = {**c["rec"], "unit": unit_id, "usd": 0.0, "cached": True, "billed_originally": c["rec"]["usd"]}
            alloc.record(((c["rec"]["usd"] or 0.0) + c["rec"].get("assumed_usd", 0.0)) if alloc.count_replays else 0.0, first_bound)
            self._log(rec, c["content"])
            return self._parse(c["content"]), rec
        # transport failures of this request in an earlier run (exhausted, so no answer was cached): counted once more
        # here, so a resumed run's allocation still sees them (G2b-05)
        assumed = (_read_json(failed) or {}).get("usd", 0.0)   # cut short: 0 here; the charges stay in spend and usage rows
        alloc.record(assumed if alloc.count_replays else 0.0)   # a restored production ledger already holds them
        bound = self.bound(system, user, max_tokens)
        spend_lock()
        alloc.check(bound, first_bound)
        retries = self.cfg["provider"]["transport_retries"]
        for attempt in range(retries + 1):   # D9: a transport error gets up to 3 retries with backoff (owner 12-03: with the timeout)
            t0 = time.time()
            hold = uuid.uuid4().hex   # unique per attempt: a repeat of the same request never overwrites a hold (G2bR6-01)
            self.check_budget(bound, hold, unit=unit_id)   # admitted and held in one step; an interruption leaves the hold (G2bR5-01, -02)
            try:
                extra = self.cfg["provider"]["extra_body"]
                r = self.client().chat.completions.create(**{k: v for k, v in self.body(system, user, max_tokens).items() if k not in extra}, extra_body=extra)
                break
            except Exception as e:   # timeout or provider error: the provider may still bill it, so its bound is counted as spent
                # row first, then settle: a kill in between is recovered once from the row (G2bR6-02)
                self._log({"unit": unit_id, "model": self.model, "usd": round(bound, 8), "bound_usd": round(bound, 8), "assumed": True,
                           "seconds": round(time.time() - t0, 2), "error": type(e).__name__, "hold": hold}, None)
                assumed += bound
                CACHE.mkdir(parents=True, exist_ok=True)
                write_atomic(failed, json.dumps({"usd": round(assumed, 8)}))   # whole or absent (G2bR8-01)
                settle(hold, bound)
                alloc.record(bound, first_bound)
                first_bound = 0.0
                if attempt == retries:
                    raise TransportError(f"{type(e).__name__} after {retries + 1} attempts") from e
                alloc.check(bound)
                time.sleep(2 ** (attempt + 1))
        u = r.usage
        billed = getattr(u, "cost", None) or (u.model_extra or {}).get("cost") or request_cost(self.cfg, self.model, u.prompt_tokens, u.completion_tokens)
        rec = {"unit": unit_id, "model": self.model, "resolved_model": r.model, "prompt_tokens": u.prompt_tokens,
               "completion_tokens": u.completion_tokens, "reasoning_tokens": getattr(getattr(u, "completion_tokens_details", None), "reasoning_tokens", 0),
               "cached_tokens": getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", None),   # recorded from 12-03 (G2b-10)
               "usd": billed, "bound_usd": round(bound, 8), "seconds": round(time.time() - t0, 2), "finish": r.choices[0].finish_reason}
        if assumed:
            rec["assumed_usd"] = round(assumed, 8)   # transport failures counted as spent before this answer (D9)
        content = r.choices[0].message.content
        CACHE.mkdir(parents=True, exist_ok=True)
        write_atomic(hit, json.dumps({"rec": rec, "content": content}, ensure_ascii=False))   # whole or absent (G2bR8-01)
        failed.unlink(missing_ok=True)   # its failures now live in the cached record
        self._log({**rec, "hold": hold}, content)   # row first, then settle (G2bR6-02)
        settle(hold, billed)
        alloc.record(billed, first_bound)
        return self._parse(content), rec

    def _log(self, rec, content):
        if self.run_dir:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            append_row(self.run_dir / "usage.jsonl", rec)
            with open(self.run_dir / "responses.jsonl", "a", encoding="utf-8") as fh:   # raw answers, for audit and replay
                fh.write(json.dumps({"unit": rec["unit"], "model": rec["model"], "content": content}, ensure_ascii=False) + "\n")

    @staticmethod
    def _parse(content):
        try:
            return json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return None
