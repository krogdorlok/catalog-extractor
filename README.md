# Catalog extractor

Turns a text-layer university catalog PDF into four tables plus `evidence.csv`:

- `01_university_year.csv`: one row for the catalog
- `02_program_year.csv`: programs
- `03_course_year.csv`: courses
- `04_program_course_requirement_year.csv`: requirement rows linking programs to courses
- `evidence.csv`: source page and block for every filled value

Measured scores, cost and limits are in `RESULTS.md`.

## Quickstart

Python 3.11. From a fresh clone:

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo "OPENROUTER_API_KEY=$MY_OPENROUTER_KEY" > .env   # set MY_OPENROUTER_KEY in your shell first
```

(`uv venv --python 3.11 .venv` and `uv pip install -r requirements.txt --python .venv/bin/python` work too.)

The key is read from `.env` only. It is never printed or logged, and `.env` is gitignored.

Quote first. This types the document, parses it and prints units, tokens and dollars. No API call, no tables:

```bash
.venv/bin/python -m catalog_extractor run path/to/catalog.pdf --school "Auburn University" --year 2022-2023 --fields-mode blocks --dry-run
```

Then one command writes the four CSVs:

```bash
.venv/bin/python -m catalog_extractor run path/to/catalog.pdf --school "Auburn University" --year 2022-2023 --fields-mode blocks --call --allocation 1.00 --out output
```

Tables land in `output/<school>-<year>/`. `--allocation` is the dollar limit for each model pass. A pass that would go above it pauses and says so. Rerunning the same command replays finished requests from the local cache at $0. Total model spend is also capped by `budget_usd_total` in `config/pricing.yaml`.

Without `--call`, the same command writes the deterministic tables at $0, with the model-filled columns left blank.

## Other commands

Rebuild the tables from saved runs, without a new API call:

```bash
.venv/bin/python -m catalog_extractor assemble runs/<deterministic-run> --l4 runs/<model-run> [--l4 runs/<blocks-run>] --out output/new-run
```

Run the program-field labelling pass on its own (quote with `--dry-run` first):

```bash
.venv/bin/python -m catalog_extractor l4 runs/<deterministic-run> --fields-mode blocks --base runs/<model-run> --allocation 0.50
```

Tests:

```bash
.venv/bin/python -m pytest -q
```

## Scope

Tested on text-layer PDFs only (Auburn 2022-2023, AUM 2022-2023, Harvard FAS 2022-2023 course listings). Scanned PDFs are untested. Catalog-specific patterns live in `config/profiles/`, not in code.
