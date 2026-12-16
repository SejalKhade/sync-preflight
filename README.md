# Sync Pre-Flight Checker

Predicts Procore-to-Viewpoint Vista sync errors **before** a sync runs.

**Live demo:** https://sync-preflight-mki9jwfanjxtryej869b2s.streamlit.app/

Portfolio prototype built from Agave's public sync documentation, on simulated
data. Not affiliated with or endorsed by Agave.

---

## The problem

Agave's Procore-Vista troubleshooting docs list 11 sync errors. Seven are
dependency errors: a record fails because a record it references has not synced
yet. When children arrive before parents in the same batch — which is the default
export order — they fail with "Associated X is Not Synced" even though nothing is
wrong with the data.

Chains are discovered one link at a time, after each failed sync. A payment fails
because its invoice is not synced; the invoice fails because its subcontract is not
synced; the subcontract fails because the vendor is missing. Each link surfaces only
after the previous one is fixed.

## Results (simulated batch of 46 records)

|  | Pipeline A: naive sync | Pipeline B: pre-flight |
|---|---|---|
| When errors are found | After each failed sync | Before any sync runs |
| Rounds to a clean batch | **4** | **1** |
| Error messages generated | **42** | **0** |
| Order-only noise | Reported as errors | Resolved by a dependency-ordered plan |
| Parent's issue cascading to children | Each reported separately | Traced to one root cause |
| Free-text inconsistencies | Not detected | Flagged, then reviewed by Claude |
| Precision / Recall (Pipeline B) | — | **77.4% / 100%** |

The dashboard shows every check, every round, every Claude prompt and raw
response, and every metric with its formula and actual numbers.

## Quick start

```bash
git clone https://github.com/SejalKhade/sync-preflight.git
cd sync-preflight
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q              # 44 tests (offline); 46 with ANTHROPIC_API_KEY
streamlit run app.py             # dashboard → http://localhost:8501
uvicorn api:app --reload         # REST API → http://localhost:8000/docs
```

Paste your Anthropic API key in the sidebar or the `X-Anthropic-Key` header to
activate the Claude review stage. Without a key, Pipeline B runs rule-stage only.

## What it covers

**12 checks (R1–R12)** mapped to documented Agave error codes:

| Group | Codes | Applies to |
|---|---|---|
| Dependency blocks | 0530, 0531, 0508, 0504 | Timecards, subcontracts, AP invoices, AP payments |
| Record-level blocks | 0505, 0509, 0529, 0563, 0565, UOM-NS | Line items, cost codes/types, unit of measure, locked phases |
| Ordering (no error) | R10 | Any record whose parent is defined later in the batch |
| Free-text advisory | ADV-JOB, ADV-AMT | Descriptions that may name a different job or amount |

Each free-text candidate is reviewed by Claude at temperature 0. Every answer
passes through a 7-point hallucination guard before it is used; a rejected answer
falls back to flagged, never clears an issue.

## REST API and Postman collection

`api.py` wraps the same pipeline over HTTP (FastAPI, auto-docs at `/docs`):

| Endpoint | Method | Returns |
|---|---|---|
| `/health` | GET | Service status |
| `/preflight/catalog` | GET | All 13 checks with error codes and source URLs |
| `/preflight/batch` | GET | The 46 simulated records and Vista target state |
| `/preflight/issues` | GET | Issues, blocked records, and dependency-ordered sync plan |
| `/preflight/run` | POST | Full pipeline summary: rounds, error counts, precision, recall |

Import `postman/sync-preflight.postman_collection.json` into Postman. Set the
`base_url` collection variable to `http://localhost:8000`. All seven requests
(5 endpoints, with `/preflight/batch` and `POST /preflight/run` each having two
variants) include example responses and `pm.test` assertions — run the collection
with the Postman runner to treat it as an API test suite.

## Documents

| File | What it is |
|---|---|
| [SPEC.md](SPEC.md) | Engineer-ready spec: 12 rules, edge cases, acceptance criteria, 4-phase rollout, 6 monitoring metrics |
| [TEST_PLAN.md](TEST_PLAN.md) | 26 test cases, all passing (24 offline, 2 with `ANTHROPIC_API_KEY`) |
| [INTEGRATION_NOTES.md](INTEGRATION_NOTES.md) | Procore-Vista sync behavior, all documented errors, every source linked |
| [CUSTOMER_FEEDBACK.md](CUSTOMER_FEEDBACK.md) | Public signals, testable hypotheses, feedback synthesis plan |

## Project structure

```
app.py                     Streamlit dashboard
api.py                     FastAPI REST wrapper
postman/                   Postman collection (7 requests, 5 endpoints, pm.test checks)
preflight/
  error_catalog.py         13 checks: code, message, origin, source URL
  data_generator.py        46-record simulated batch + ground truth
  preflight.py             Pipeline B rule engine + dependency graph
  baseline_sync.py         Pipeline A naive sync simulator
  llm_reviewer.py          Claude review stage
  hallucination_guard.py   7-point answer verification
  evaluation.py            Precision, recall, F1, FPR with shown formulas
  pipeline.py              Orchestrator
tests/
  test_plan_cases.py       26 test cases (TC-01 to TC-24, TC-17b, TC-18b)
  test_preflight.py        Unit tests for helpers, guard, evaluation
SPEC.md / TEST_PLAN.md / INTEGRATION_NOTES.md / CUSTOMER_FEEDBACK.md
```

## Limitations

- Data is simulated. Rule-stage recall of 100% is expected by construction; it
  shows the checks are wired correctly, not that they would catch 100% in production.
- Pipeline A simulates documented sync behavior; it does not call Agave's API.
- Free-text descriptions are templated. A tuned regex could resolve many of them;
  Claude is used because real descriptions are open-ended.

## Sources

- Troubleshooting errors: https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3
- Procore and Vista FAQ: https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs
- Agave API FAQ: https://agaveapi.com/faq
