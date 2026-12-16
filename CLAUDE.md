# CLAUDE.md

Instructions for Claude Code when working in this repository. Read CONTEXT.md for
the background and the reasoning behind each design decision.

## What this project is

A portfolio prototype that predicts Procore-to-Viewpoint Vista sync errors before
a sync runs, and compares that with a naive sync that discovers errors one failed
attempt at a time. Built from Agave's public sync documentation, on simulated data.
It is not affiliated with Agave.

## Commands

```bash
pip install -r requirements.txt   # install
streamlit run app.py              # dashboard at http://localhost:8501
uvicorn api:app --reload          # REST API at http://localhost:8000
python -m pytest -q               # tests (must pass before any commit)
```

## Layout

```
SPEC.md                        product spec (source of truth for behavior)
TEST_PLAN.md                   readable test plan; mirrors tests/test_plan_cases.py
INTEGRATION_NOTES.md           Procore-Vista behavior reference, with sources
CUSTOMER_FEEDBACK.md           public signals, hypotheses, synthesis plan
app.py                         Streamlit dashboard (presentation only, no logic)
api.py                         FastAPI REST wrapper around the same pipeline
postman/
  sync-preflight.postman_collection.json   importable Postman collection (5 requests)
preflight/
  error_catalog.py             every check: code, message, origin, source URL
  data_generator.py            simulated batch, Vista state, ground truth
  checks.py                    pure helpers (amount parsing, partial code rule)
  baseline_sync.py             Pipeline A: naive sync simulator + noise classifier
  preflight.py                 Pipeline B stage 1: rules, dependencies, sync plan
  llm_reviewer.py              Pipeline B stage 2: Claude review of free-text checks
  hallucination_guard.py       deterministic verification of every Claude answer
  evaluation.py                precision, recall, F1, FPR with shown formulas
  pipeline.py                  runs everything, returns one results dict
tests/test_preflight.py        unit and end-to-end tests
tests/test_plan_cases.py       TEST_PLAN.md cases, one test per case ID
```

When behavior changes, update SPEC.md and TEST_PLAN.md in the same change.

## Rules that must not be broken

1. **No invented facts.** Every Agave error code and message in `error_catalog.py`
   must be copied from a public Agave page and carry its source URL. Checks this
   project adds are labeled `origin: proposed` and use the `ADV-` prefix.
2. **Every number is traceable.** Metrics are computed from explicit sets in
   `evaluation.py`, and the dashboard shows each formula with its actual numbers.
   Never hard-code a metric or a result in the UI or the README.
3. **Ground truth never reaches the model.** `llm_reviewer.review_view()` defines
   exactly which fields Claude sees. Do not add ground truth, other records, or
   expected answers to the prompt.
4. **Claude answers are verified before use.** Any answer that fails
   `hallucination_guard.verify()` is discarded and the candidate stays flagged.
   A rejected answer must never clear an issue.
5. **The API key is never persisted.** It is entered in the sidebar, held in
   memory, and passed to `make_client()`. Do not write it to disk, logs, results,
   or the JSON export. Do not add `.env` or secrets-file loading.
6. **Simulation is labeled as simulation.** Pipeline A does not call Agave's API.
   Any change to its behavior must update `baseline_sync.ASSUMPTIONS`.
7. **Professional UI.** No emojis or decorative icons anywhere in the dashboard.
   Neutral palette defined at the top of `app.py` and in `.streamlit/config.toml`.
8. **Keep `app.py` free of business logic.** Compute in `preflight/`, display in `app.py`.

## How to add a check

1. Add the entry to `CATALOG` in `error_catalog.py` with `origin` and `source`.
2. Implement it in `preflight.check_record()` and write a log entry for pass and fail.
3. If it is a documented sync error, add the matching failure to
   `baseline_sync._first_error()` in the documented order and update `ASSUMPTIONS`.
4. Plant at least one true case and one near-miss in `data_generator.py` and add
   the true case to `GROUND_TRUTH` with a plain-English reason.
5. Add a test. Run `python -m pytest -q`.

## Known limitations (keep these visible in the dashboard)

- Rule-stage recall is 100% by construction, because the planted issues come from
  the same documented error list the rules check.
- Free-text descriptions are templated; a tuned regex could resolve many of them.
- A `not_issue` verdict cannot be disproved from its quotes, so guard check G6
  applies only to `issue` verdicts. Evaluation scores all verdicts against ground truth.
