"""Tier-aware LLM cost from config/pricing.yaml: one function for dry runs, reservations, bake-off ranking and projections."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path=ROOT / "config/pricing.yaml"):
    return yaml.safe_load(open(path))


def tier(cfg, model, prompt_tokens, mode="realtime"):
    """Price tier ({input, output} USD per 1M tokens) for one request; the highest tier whose threshold the prompt reaches."""
    tiers = cfg["models"][model][f"{mode}_tiers"]
    if not isinstance(tiers, list):
        raise ValueError(f"{model} has no {mode} pricing")
    return max((t for t in tiers if prompt_tokens >= t["min_prompt_tokens"]), key=lambda t: t["min_prompt_tokens"])


def request_cost(cfg, model, prompt_tokens, completion_tokens, mode="realtime"):
    t = tier(cfg, model, prompt_tokens, mode)
    return (prompt_tokens * t["input"] + completion_tokens * t["output"]) / 1e6


def bounded_cost(cfg, model, prompt_tokens, max_tokens, mode="realtime"):
    """Upper bound for a request before it is sent; refuses prompts above the configured ceiling."""
    if prompt_tokens > cfg["max_prompt_tokens"]:
        raise ValueError(f"prompt {prompt_tokens} tokens exceeds max_prompt_tokens {cfg['max_prompt_tokens']}: split the unit")
    return request_cost(cfg, model, prompt_tokens, max_tokens, mode)
