# Cost

Figures below are copied from files already in the repo. LLM dollars only, except the fee line, which is labelled as an assumption.

## One Auburn catalog

From `qa/cost_ladder.md`, dry-run bounds on `runs/20261203T193056_auburn-university`:

| | flash first-call bound | plus first-call bound |
|---|---:|---:|
| course | $0.3107 | $3.1788 |
| program | $0.1901 | $1.9250 |
| requirements | $0.1978 | $2.0144 |
| university | $0.0097 | $0.1015 |
| overview | $0.0128 | $0.1320 |
| total | $0.7212 | $7.3517 |

The finished production run recorded `spent_usd` 0.45133626 in `runs/20261206T164202_production_20261203T193056_auburn-university/run.json`. That is under the $0.80 allocation and under the $0.7212 first-call bound. The ledger `runs/spend.json` read `usd` 0.85546273 at that point; on 12-11, after the labelling pass and quickstart tests, it reads 0.92273412 with an empty in-flight map. The cap is $3.

Program-field labelling pass (12-11, `--fields-mode blocks`, 647 programs, 13,230 passages): `spent_usd` 0.06180407 in `runs/20261211T190716_program_blocks_20261207T141658_auburn-university/run.json` (quote $0.11844 first-call bound, $1.47598 worst case, allocation $1.40). The PharmD/Pre-Vet supplement cost $0.00059770. The shipped Auburn tables therefore cost $0.45133626 + $0.00059770 + $0.06180407 = $0.51373803 in model calls; a fresh one-command run (production pass plus labelling pass, no supplement) would cost about $0.45133626 + $0.06180407 = $0.51314033. After the 12-11 review fixes the labelling results were rebuilt from cached answers (`runs/20261211T211653_program_blocks_20261207T141658_auburn-university`, 289 replayed requests, $0 billed; its `spent_usd` counts replays at their first cost).

Quickstart test on an 11-page Auburn sample from a fresh clone: $0.00863496 (`runs/20261211_quickstart_clone2/spend.json`); an earlier attempt that stopped at assembly cost $0.00595509 (`runs/20261211_quickstart_clone/spend.json`).

Production model is qwen/qwen3.7-flash, real time, thinking off. Plus is the escalation and comparison model. `qa/cost_ladder.md` records a 28.1% plus batch discount against plus real-time prices. Flash has no batch price in that file. The 3-request test batch was built and not submitted.

## 20,000 files

The cost draft (`private/reviews/PHASE5_C9_COST_DRAFT.md`, kept outside this repository) scales the measured Auburn receipt and the Harvard first-call quote. It is a forecast, not a second measurement.

| Scenario | LLM only | With the draft's card-fee line |
|---|---:|---:|
| 20,000 Auburn-like catalogs at the observed $0.45133626 | $9,026.73 | $9,523.20 |
| 20,000 Auburn-like catalogs at the $0.7212 first-call ceiling | $14,424.32 | $15,217.66 |
| 16,000 Auburn catalogs plus 2,000 Harvard bundles | $7,645.77 | $8,066.29 |
| 20,000 Auburn-like catalogs at $0.51314033 (production plus labelling pass; arithmetic on the two receipts, not in the draft) | $10,262.81 | not computed |

The draft states the corpus mix, the 5.5% card fee, OCR, and human review as unmeasured. Cross-year cache savings are unmeasured. Deterministic parsing of the Auburn PDF is recorded there as 31.7 seconds and $0 of model spend.
