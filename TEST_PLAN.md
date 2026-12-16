# Test Plan: Pre-flight dependency check

Tests the behavior defined in SPEC.md. Every case below is also an automated test
in `tests/test_plan_cases.py` with the same case ID, so this plan can be re-run at
any time with one command.

## Scope

**In scope:** rules R1 to R12 and warning A1 (SPEC.md section 5.2), ordering
(5.3), edge cases E1 to E8 (section 6), plan verification, model-answer safety,
and API key handling.

**Out of scope for this run:** E9 to E12 (they need a live Vista connection),
real Agave Sync behavior, and live Claude verdict quality (see "Pending").

## Environment

| Item | Value |
|---|---|
| Build | This repository |
| Data | Simulated batch of 46 records (`preflight/data_generator.py`) |
| Default run | Seed 7, records grouped by object type (children before parents) |
| Robustness runs | Seeds 1, 2, 3 with fully random arrival order |
| Command | `python -m pytest tests/test_plan_cases.py -v` |

## Entry and exit criteria

- **Entry:** all unit tests in `tests/test_preflight.py` pass.
- **Exit:** every case below passes. Any failure blocks release until it is fixed
  or the spec is updated with a documented reason.

## Cases

| ID | Area | Input | Expected result | Spec ref | Status |
|---|---|---|---|---|---|
| TC-01 | Missing vendor | SC-1004 references vendor V299, which is not in Vista or the batch | One 0531 issue; SC-1004 excluded from the plan | R1 | Pass |
| TC-02 | Order: vendor | SC-1001 arrives before PV-01, which defines its vendor V201 | No error on SC-1001; PV-01 planned before SC-1001 | R10, E1 | Pass |
| TC-03 | Missing subcontract | API-2005 references SC-1099, which exists nowhere | One 0508 issue | R2 | Pass |
| TC-04 | Order: subcontract | API-2003 arrives before SC-1003 | No 0508 on API-2003; SC-1003 planned first | R10, E1 | Pass |
| TC-05 | Missing cost code | API-2006 uses 09-900, which matches nothing | One 0509 issue | R5 | Pass |
| TC-06 | Order: cost code | BL-5002 uses 06-100, defined by CC-01 later in the batch | CC-01 planned before BL-5002 | R10, E7 | Pass |
| TC-07 | Unique partial code | BL-5011 uses 02-150; first 4 characters match only 02-100 | No issue | R5, E5 | Pass |
| TC-08 | Ambiguous partial code | BL-5010 uses 01-150; first 4 characters match 01-100 and 01-110 | Warning A1 | A1, E6 | Pass |
| TC-09 | Unknown cost type | API-2008 line uses cost type Z | One 0529 issue | R6 | Pass |
| TC-10 | Missing AP invoice | APP-3004 pays API-9999, which exists nowhere | One 0504 issue | R3 | Pass |
| TC-11 | Cascade | APP-3002 pays API-2004, whose vendor is missing (via SC-1004) | APP-3002 blocked by API-2004 and SC-1004; no separate issue counted | R11, E2, E3 | Pass |
| TC-12 | AR without lines | ARI-4002 has no line items | One 0505 issue | R4 | Pass |
| TC-13 | Blank unit of measure | BL-5003 has an empty uom | One 0563 issue | R7 | Pass |
| TC-14 | Unknown unit of measure | BL-5005 uses TON, not in Vista | One unit-of-measure issue | R8 | Pass |
| TC-15 | Locked phase | BL-5007 uses 03-100 on job 2052, which allows only 01-100 and 02-100 | One 0565 issue | R9 | Pass |
| TC-16 | Two issues, one record | BL-5009 has a blank uom and a locked phase | Both 0563 and 0565 in the same report | E4 | Pass |
| TC-17 | Free text: PO number | API-2003 description mentions "PO 2052-114" for Job 2041 | Sent to review; not a ground-truth issue | A2 candidate filter | Pass |
| TC-18 | Free text: retainage | API-2010 description mentions retainage of $1,200.00 on gross $12,000.00 | Sent to review; not a ground-truth issue | A2 candidate filter | Pass |
| TC-19 | Plan verification | Apply the reported fixes, sync in plan order | 1 round, 0 errors | Acceptance 7 | Pass |
| TC-20 | Arrival order | Seeds 1, 2, 3 with random order | 0 errors after plan; 100% of documented issues found | 5.3 | Pass (3 of 3) |
| TC-21 | Model safety | Model returns an unreadable answer for every candidate | Every candidate stays flagged; nothing is cleared | Guard policy | Pass |
| TC-22 | Key handling | Run with an API key | Key does not appear anywhere in results or export | CLAUDE.md rule 5 | Pass |
| TC-23 | Missing employee | TC-6003 references employee E199, which is not in Vista or the batch | One 0530 issue; TC-6003 excluded from the plan | R12 | Pass |
| TC-24 | Order: employee | TC-6002 arrives before EMP-01, which defines employee E901 | No error on TC-6002; EMP-01 planned before TC-6002 | R10, E1 | Pass |
| TC-17b | Claude clears PO number | API-2003 description has "PO 2052-114"; 2052 is a PO ref, not a job number | Claude returns not_issue; ADV-JOB candidate cleared | ADV-JOB rule | Pass |
| TC-18b | Claude clears retainage | API-2010 description: "retainage of $1,200.00 withheld from gross billing of $12,000.00"; billed total equals amount | Claude returns not_issue; ADV-AMT candidate cleared | ADV-AMT rule | Pass |

## Execution record

| Date | Command | Result |
|---|---|---|
| 2026-12-16 | `python -m pytest -q` | 44 passed, 2 skipped (TC-17b and TC-18b skip without ANTHROPIC_API_KEY) |
| 2026-12-16 | `ANTHROPIC_API_KEY=... python -m pytest -q` | 46 passed, 0 skipped (model: claude-sonnet-5-5) |

To run the live Claude tests:
```bash
ANTHROPIC_API_KEY=your_key python -m pytest tests/test_plan_cases.py -k "TC17b or TC18b" -v
```

## Pending

| ID | Case | Why pending |
|---|---|---|
| TC-25 | Vista unreachable: check is skipped, sync not blocked (E9) | Needs a live Vista connection |
| TC-26 | Inactive vendor (E10) | Expected behavior is an open question in SPEC.md |

## Known limits of this test plan

- Cases were written from the same documented error list as the rules, so passing
  them shows the rules are implemented as specified, not that the list is complete.
- Simulated data cannot reproduce timing problems such as reference data changing
  between the check and the sync (E11).
- TC-17b and TC-18b call the Anthropic API without a fixed temperature. Claude's
  answers can vary between runs; both tests will usually pass but are not
  guaranteed on every execution.
