"""One cheap real-time call to confirm the provider key, base URL and thinking-off flag work (PLAN Phase 0 step 2).

Usage: python qa/api_check.py [model] [--dry-run]
Provider, base URL, key name and prices come from config/pricing.yaml. The key is read from .env via python-dotenv only
and is never printed. Usage and cost go to runs/<run_id>/usage.json.
"""
import json
import re
import sys
import time
from pathlib import Path

import yaml
from dotenv import dotenv_values
from openai import OpenAI

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog_extractor.cost import bounded_cost, request_cost  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MAX_TOKENS = 8
PROMPT = "Reply with the single word OK."


def redact(text):
    return re.sub(r"sk-[A-Za-z0-9_\-]+", "sk-[redacted]", str(text))


def main():
    cfg = yaml.safe_load(open(ROOT / "config/pricing.yaml"))
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    model = args[0] if args else cfg["production_model"]
    est_in = len(PROMPT) // 4 + 20  # chars/4 plus chat-template overhead (estimate)
    est = bounded_cost(cfg, model, est_in, MAX_TOKENS)
    print(f"dry run: model={model}, ~{est_in} input tokens, max {MAX_TOKENS} output, bounded cost ${est:.6f} (real-time price)")
    if "--dry-run" in sys.argv:
        return
    key = dotenv_values(ROOT / ".env").get(cfg["provider"]["api_key_env"])  # never printed
    assert key, f"{cfg['provider']['api_key_env']} missing from .env"
    client = OpenAI(api_key=key, base_url=cfg["provider"]["base_url"])
    run_id = time.strftime("%Y%m%dT%H%M%S") + "_api_check"
    out = ROOT / "runs" / run_id
    out.mkdir(parents=True)
    try:
        r = client.chat.completions.create(model=model, messages=[{"role": "user", "content": PROMPT}],
                                           max_tokens=MAX_TOKENS, extra_body=cfg["provider"]["extra_body"])
    except Exception as e:  # report status and provider code only, redacted
        rec = {"run_id": run_id, "model": model, "ok": False, "error_type": type(e).__name__,
               "status": getattr(e, "status_code", None), "error": redact(getattr(e, "body", None) or e)}
        (out / "usage.json").write_text(json.dumps(rec, indent=1))
        print(json.dumps(rec, indent=1))
        sys.exit(1)
    u = r.usage
    cost = request_cost(cfg, model, u.prompt_tokens, u.completion_tokens)
    billed = getattr(u, "cost", None) or (u.model_extra or {}).get("cost")  # OpenRouter reports usage.cost in USD credits
    rec = {"run_id": run_id, "requested_model": model, "resolved_model": r.model, "ok": True,
           "reply": r.choices[0].message.content, "finish_reason": r.choices[0].finish_reason,
           "usage": u.model_dump(), "cost_usd_list_price": round(cost, 8), "cost_usd_billed": billed}
    (out / "usage.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
