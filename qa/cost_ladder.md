# Cost ladder (dev gold units; catalog dry runs on 20261203T193056_auburn-university)

Measured = from usage.jsonl of real dev calls or from a dry run (bounds, no spend). Extrapolated = a dry-run bound times a dev ratio, labelled. Accuracy lines are copied from the score files named.

## Catalog cost by type (Auburn, one catalog)

| type | units sent | skipped (D17) | flash first-call bound | plus first-call bound | dev: flash actual / bound | flash expected (extrapolated) |
|---|---|---|---|---|---|---|
| course | 6363 | 240 | $0.3107 | $3.1788 | $0.000266 / $0.000584 = 0.46 | $0.1414 |
| program | 645 | 0 | $0.1901 | $1.9250 | $0.000893 / $0.001392 = 0.64 | $0.1220 |
| requirements | 645 | 0 | $0.1978 | $2.0144 | $0.011175 / $0.002323 = 4.81 | $0.9516 |
| university | 12 | 0 | $0.0097 | $0.1015 | $0.007004 / $0.009692 = 0.72 | $0.0070 |
| overview | 114 | 0 | $0.0128 | $0.1320 | $0.000838 / $0.001365 = 0.61 | $0.0079 |
| total | | | $0.7212 | $7.3517 | | $1.2299 |

Dev ratio = billed $ in the production mode (flash, D16 retry and plus escalation) over the first-call bound of the same units. Dev units are few and chosen for rich content; the 20-unit payload check measures the ratio on a random sample.

## Levers

| # | lever | before | after | source |
|---|---|---|---|---|
| 1 | deterministic first (D3) | requirements v6 one merged call: groups: recall 57/73, precision 57/99 (our groups matched to a gold group) | L3 groups plus hybrid v9: groups: recall 67/73, precision 67/75 (our groups matched to a gold group) | qa/l3_groups_scores_gold.txt, qa/comparison.md; $0 cell share: Phase 4 (qa/cost_report.json) |
| 2 | send only what needs meaning (D17) | 18,694 course entries printed | 6,603 course records after dedupe, 6,363 sent, 240 skipped; about $0.6022 first-call bound avoided (extrapolated: mean course bound $0.0000488 per unit) | qa/l4_dry_run_report.txt, run.json |
| 3 | span pointers vs copied text (D4) | not measured (owner 12-03: needs a copied-text prompt variant; schedule) | | |
| 4 | cheapest model, thinking off (D5) | plus catalog first-call bound $7.3517 | flash $0.7212; reasoning tokens on dev 0; accuracy trade-off in qa/comparison.md | dry runs; qa/comparison.md |
| 5 | batch API | not measured: flash has no batch variant; plus batch saving measured by the 3-request test batch | | PLAN 3a |
| 6 | static prompt prefix, cached tokens | not measured: this client did not record cached tokens before 12-03 (G2b-10; recorded since); 0 of 49 usage rows here carry a value; production records it | | usage.jsonl |
| 7 | pack several units per request | not measured (owner 12-03: schedule) | | |
| 8, 9 | JSON mode plus validation; cascade (D16) | retries and escalations per type on dev (table below) | | results.json |
| 10 | exact-request cache (D15) | dev comparison replays: 37 of 49 requests replayed at $0 | production rate: measured in production (one catalog, first run: expected near 0) | usage.jsonl |

| type | dev units sent | retried | escalated to plus |
|---|---|---|---|
| course | 12 | 0 | 0 |
| program | 4 | 1 | 0 |
| requirements | 4 | 3 | 3 |
| university | 12 | 3 | 0 |
| overview | 7 | 0 | 0 |
