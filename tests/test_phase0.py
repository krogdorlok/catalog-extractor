import csv
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "qa"))
import build_data_dictionary as bdd  # noqa: E402


def test_dictionary_spec_covers_all_292_columns():
    spec = bdd.parse_spec()
    with open(ROOT / "docs/COLUMN_PROFILE.csv", encoding="utf-8") as f:
        cols = [(r["table"][:2], r["column"]) for r in csv.DictReader(f)]
    assert len(cols) == 292
    missing = [c for c in cols if f"{c[0]}.{c[1]}" not in spec and f"*.{c[1]}" not in spec]
    assert not missing
    assert {s["method"] for s in spec.values()} <= {"L3", "L4", "D"}
    assert {s["tier"] for s in spec.values()} <= {"A", "B", "C"}


def test_pricing_config_and_tiers():  # regression: V1 G1-17, G1R2-07 (missing long-prompt tiers, false 50% batch claim)
    from catalog_extractor.cost import bounded_cost, load_config, request_cost
    cfg = load_config()
    assert cfg["budget_usd_total"] == 3.0 and cfg["production_model"] == "qwen/qwen3.7-flash" and cfg["production_mode"] == "realtime"
    assert cfg["provider"]["api_key_env"] == "OPENROUTER_API_KEY" and cfg["provider"]["extra_body"] == {"reasoning": {"enabled": False}}
    f = "qwen/qwen3.7-flash"
    assert abs(request_cost(cfg, f, 1_000_000, 0) - 0.20) < 1e-9          # >= 256K tier
    assert abs(request_cost(cfg, f, 300_000, 1000) - (0.06 + 0.0008)) < 1e-9
    assert abs(request_cost(cfg, f, 31_999, 0) - 31_999 * 0.03 / 1e6) < 1e-12  # base tier below 32K
    assert abs(request_cost(cfg, f, 32_000, 0) - 0.0032) < 1e-9            # 32K tier is inclusive
    p = "qwen/qwen3.7-plus"
    saving = 1 - request_cost(cfg, p, 100_000, 0, "batch") / request_cost(cfg, p, 100_000, 0)
    assert abs(saving - 0.28125) < 1e-9                                      # batch saves 28.1%, not 50%
    try:
        bounded_cost(cfg, f, 40_000, 100)
        raise AssertionError("ceiling not enforced")
    except ValueError:
        pass


def test_census_regex_accepts_alphanumeric_codes():  # regression: V1 G1-10, AERO 4AA0 was missed
    import recon_check as rc
    for head in ["AERO 4AA0 PROGRAM ASSESSMENT (0) AAB.", "GRAD 8XX0 X (1-10)", "POLI 7AA1 X (0)", "ACCT 2301 X (3)", "CS 101L X (1)"]:
        assert rc.COURSE_HEAD.match(head), head
        assert rc.COURSE_LINE.search(head), head
    assert not rc.COURSE_LINE.search("CTCT 4000 Classroom/Laboratory Management, 2")  # mixed-case grid line is not an entry head


def test_estimate_rounding():
    import recon_check as rc
    assert rc.near(0.1063, 0.11, 2) and not rc.near(0.1063, 0.15, 2) and rc.near(2.0069, 2.0, 1)
    assert not rc.near(1.14, 1.10, 2)  # regression: V1 G1-13 re-check, 1.10 must keep its 2 places


def test_prompt_ceiling_keeps_base_tier():  # regression: SYNC-06, 32,000 is already the next tier
    from catalog_extractor.cost import bounded_cost, load_config, tier
    cfg = load_config()
    assert cfg["max_prompt_tokens"] == 31999 and tier(cfg, cfg["production_model"], 31999)["min_prompt_tokens"] == 0
    try:
        bounded_cost(cfg, cfg["production_model"], 32000, 1)
        raise AssertionError("32,000 must be refused")
    except ValueError:
        pass
