# Sync Pre-Flight Checker

Predicts Procore-to-Viewpoint Vista sync errors **before** a sync runs, then
compares that with the documented baseline: discovering errors one failed sync
attempt at a time.

Portfolio prototype built from Agave's public sync documentation, on simulated
data. Not affiliated with or endorsed by Agave.

## The problem

Agave's public Procore-Vista troubleshooting docs list 11 sync errors. Seven are
dependency errors — a record fails because a record it references hasn't synced
yet. When a child is attempted before a valid parent in the same batch, it fails
with "Associated X is Not Synced" even though nothing is wrong with the data.

The result: **chains are discovered one link at a time, after each resync.** A
payment fails because its invoice isn't synced, the invoice fails because its
subcontract isn't synced, and the subcontract fails because its vendor is missing.

## The result

| | Pipeline A: naive sync | Pipeline B: pre-flight |
|---|---|---|
| When errors are found | After each failed sync | Before any sync |
| Rounds to a clean batch | 4 | 1 |
| Error messages shown | 42 | 0 (issues reported up front, fixes applied before sync) |
| Order-only noise | Reported as errors | Resolved by a dependency-ordered plan |
| Records blocked by a parent | Each reported as a separate error | Traced to one root cause |
| Free-text inconsistencies | Not detected | Flagged, then reviewed by Claude |
| Claude answers | — | Verified by a hallucination guard before use |

The dashboard shows every check, every round, every prompt and raw response, and
every metric with its formula and actual numbers.

## Documents

| Document | What it is |
|---|---|
| [SPEC.md](SPEC.md) | Engineer-ready spec: problem, 12 rules, ordering, edge cases, acceptance criteria, 4-phase rollout, and monitoring |
| [TEST_PLAN.md](TEST_PLAN.md) | 26 test cases: 24 pass offline, 2 more run with `ANTHROPIC_API_KEY` |
| [INTEGRATION_NOTES.md](INTEGRATION_NOTES.md) | Plain-English reference for Procore-Vista sync behavior and all documented errors, with sources |
| [CUSTOMER_FEEDBACK.md](CUSTOMER_FEEDBACK.md) | Public signals, testable hypotheses, and a feedback synthesis plan |

The code below is the prototype that validates the spec.

## Quick start

**Live demo:** https://sync-preflight-mki9jwfanjxtryej869b2s.streamlit.app/

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                # 44 pytest tests (offline)
ANTHROPIC_API_KEY=sk-... python -m pytest -q  # 46 with live Claude tests
streamlit run app.py               # dashboard at http://localhost:8501
uvicorn api:app --reload           # REST API at http://localhost:8000
```

Paste your Anthropic API key in the sidebar (dashboard) or the `X-Anthropic-Key`
header (API) to run the Claude review stage. Without a key, Pipeline B runs its
rule stage only.

## REST API and Postman collection

`api.py` exposes the same pipeline as the dashboard over HTTP:

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check |
| `/preflight/catalog` | GET | All 13 error checks with codes and source URLs |
| `/preflight/batch` | GET | The 46 simulated records and Vista state |
| `/preflight/issues` | GET | Rule-stage issues, blocked records, sync plan |
| `/preflight/run` | POST | Full pipeline run; returns precision, recall, rounds |

The Postman collection is at `postman/sync-preflight.postman_collection.json`.
Import it into Postman, set the `base_url` variable to `http://localhost:8000`,
and optionally set `anthropic_key` to activate the Claude review stage on
`POST /preflight/run`.

## What the prototype covers

12 checks (R1–R12) mapped to documented Agave error codes:

- **Dependency blocks** (0530, 0531, 0508, 0504): employee, vendor, subcontract,
  and AP invoice not yet synced
- **Record-level blocks** (0505, 0509, 0529, 0563, 0565, UOM-NS): missing line
  items, unrecognised cost codes/types, blank or unknown unit of measure, locked
  phase codes
- **Ordering** (R10): a parent in the same batch is synced first, no error raised
- **Free-text advisory checks** (ADV-JOB, ADV-AMT): Claude reviews descriptions
  that may name a different job or state a different amount

## Project structure

See CLAUDE.md for the file layout and rules, and CONTEXT.md for the background,
design decisions, and limitations.

## Limitations

- Data is simulated. Rule-stage recall of 100% is expected by construction.
- Pipeline A simulates documented behavior; it does not call Agave's API.
- Free-text descriptions are templated; a tuned regex could resolve many of them.

## Sources

- https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3
- https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs
- https://agaveapi.com/faq
