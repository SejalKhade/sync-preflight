# Spec: Pre-flight dependency check for Procore to Vista sync

| | |
|---|---|
| Author | Sejal Khade |
| Status | Draft for discussion |
| Date | 2026-12-16 |
| Scope | Agave Sync, Procore to Viewpoint Vista |
| Basis | Agave's public sync documentation only. Statements about current internal behavior are marked as assumptions. |
| Prototype | This repository. Results in the dashboard are on simulated data. |

## 1. Problem

Agave's public Procore-to-Vista troubleshooting page lists 11 sync errors. Seven
have the same cause: a record cannot sync because a record it references has not
synced yet (0504, 0506, 0508, 0509, 0529, 0530, 0531). The others are record-level
problems such as a blank unit of measure (0563) or a locked phase code (0565).

The documentation describes these errors appearing in the Errors tab, and the
documented fixes are manual edits followed by a resync. **Assumption:** errors are
surfaced after a sync attempt, not before.

This creates three costs for the customer:

1. **Chains are discovered one link at a time.** A payment fails because its
   invoice is not synced, the invoice fails because its subcontract is not synced,
   and the subcontract fails because its vendor is missing. Each link appears only
   after the one above it is fixed.
2. **Order-only errors look like real errors.** When a child record is attempted
   before a valid parent in the same batch, it fails with "Associated X is Not
   Synced" even though nothing is wrong with the data.
3. **Later problems are hidden.** A record that fails its first check is not
   checked further, so a second problem on the same record appears only on the
   next resync.

In the prototype's simulated batch of 42 records, a naive sync took **4 rounds and
40 error messages** to reach a clean state. 17 of the 28 first-round errors were
order-only or cascade errors, not data problems.

## 2. Goal

Before a sync runs, tell the user every record that will fail, why, and what to
fix, in one report, in the order the fixes should be made.

**Success measures** (validated in shadow mode before launch, see section 9):
- Prediction precision: share of predicted failures that would actually occur.
- Miss rate: share of actual sync errors that were not predicted.
- Resync cycles per batch, before and after.

## 3. Non-goals

- Changing how records sync, or syncing anything automatically.
- Fixing data on the user's behalf.
- Covering integration pairs other than Procore and Vista in this version.
- Replacing the Errors tab. Errors that still occur during sync appear there as today.

## 4. Users

| User | Need |
|---|---|
| Accounting / AP staff running the sync | Know what will fail before month-end close, fix it once |
| Agave implementation and support team | Fewer "why did my sync fail" tickets; faster triage |

## 5. Behavior

### 5.1 When the check runs

1. On demand: a "Check before sync" action on the sync screen.
2. Automatically before each scheduled sync. Results are stored and shown in a
   "Pre-flight" panel next to the Errors tab.

The check is **read-only**. It reads the pending Procore records and the current
Vista reference data (vendors, phase codes, cost types, units of measure, job
settings, already-synced records). It never writes to either system.

### 5.2 Checks

Each check maps to a documented error so the user sees a familiar message.

| ID | Applies to | Condition | Result | Message to user | Fix shown |
|---|---|---|---|---|---|
| R1 | Subcontract, AP Invoice | Vendor not in Vista and not in this batch | Block (0531) | Vendor {vendor} does not exist in Vista. | Create the vendor in Vista or link it in Procore. |
| R2 | AP Invoice | Subcontract not in Vista and not in this batch | Block (0508) | Subcontract {id} does not exist in Vista. | Sync or create the subcontract first. |
| R3 | AP Payment (syncs Vista to Procore) | Its AP invoice is not synced and not in this batch | Block (0504) | AP invoice {id} is not synced. | Sync the invoice first. |
| R4 | AR Invoice | No line items | Block (0505) | AR invoices with no line items cannot be synced to Vista. | Add line items in Procore. |
| R5 | Any line or budget line | Cost code has no full or first-N-character match in Vista or the batch | Block (0509) | Cost code {code} does not match a Vista phase code. | Add the phase code in Vista or correct it in Procore. |
| R6 | AP line, Budget line | Cost type not in Vista | Block (0529) | Cost type {type} does not exist in Vista. | Add or correct the cost type. |
| R7 | Budget line | Unit of measure blank | Block (0563) | The unit of measure field is required. | Enter a unit of measure in Procore. |
| R8 | Budget line | Unit of measure not in Vista | Block | Unit of measure {uom} is not in Vista. | Add it in Vista: Headquarters, HQ Units of Measure. |
| R9 | Budget line | Job has locked phases and code is not assigned | Block (0565) | Phase {code} is locked on job {job}. | Assign the phase to the job, or uncheck "Phases on This Job Are Locked" in JC Jobs. |
| R10 | Any reference | Target is not in Vista but IS in this batch | **No error.** Add an ordering constraint. | (not shown as an error) | (none) |
| R11 | Any record | A parent in the batch is blocked | Mark as **blocked by {root cause}** | Will sync once {root cause} is fixed. | Fix the root cause. |
| R12 | Timecard | Employee not in Vista and not in this batch | Block (0530) | Employee {id} does not exist in Vista. | Sync the employee first, or add them to Vista. |
| A1 | Any line or budget line | Code has no full match and its first N characters match 2 or more phase codes | **Warn** (not block) | Cost code {code} could map to {codes}. | Confirm the intended phase code. |

Rules R1 to R9 and R12 run on every record, and **all** of them run: a record is
not stopped at its first failure. Warnings never block a sync.

### 5.3 Ordering

1. Build a dependency graph from R10 (parent before child).
2. Order records topologically. Ties keep the original Procore order.
3. Records with a block (R1 to R9) or blocked by a parent (R11) are excluded from
   the plan and listed in the report.
4. If a cycle is detected, list the records in the cycle as "needs review" and
   exclude them from the plan. (No cycle is expected in valid data; this is a guard.)

### 5.4 Report format

Grouped by root cause, ordered so that fixing from the top down clears the most records.
Excerpt using the prototype's simulated batch (first two groups shown):

```
16 issues block 15 records, and 1 more record is blocked by them. Fix in this order:

1. Vendor V299 does not exist in Vista.                         [0531]
   Records: SC-1004 (subcontract), API-2004 (AP invoice)
   Also blocked until fixed: APP-3002 (AP payment)
   Fix: create vendor V299 in Vista, or link the correct vendor in Procore.

2. Unit of measure is blank on BL-5009.                          [0563]
   Same record also has: Phase 07-100 is locked on job 2052      [0565]
   Fix: enter a unit of measure and assign the phase to job 2052.

Warnings (will sync, please confirm):
- BL-5010: cost code 01-150 could map to 01-100 or 01-110.

...

26 records are ready and will sync in dependency order.
```

## 6. Edge cases

| # | Case | Expected behavior |
|---|---|---|
| E1 | Parent is defined later in the same batch | No error. Ordered before the child (R10). |
| E2 | Parent is in the batch but has its own block | Child is "blocked by" the parent. Only the parent's issue is counted. |
| E3 | Chain of three or more (payment, invoice, subcontract, vendor) | Every blocked record names the deepest root cause(s). |
| E4 | One record has two problems | Both are reported in the same report. |
| E5 | Code matches the first N characters of exactly one phase code | Passes, per the documented rule. |
| E6 | Code matches the first N characters of several phase codes | Passes, with warning A1. |
| E7 | Code matches nothing in Vista but matches a cost code defined in the batch | No error; ordered after that cost code. |
| E8 | The same parent is referenced by many children | Reported once as a root cause, with the full list of affected records. |
| E9 | Vista is unreachable (on-prem maintenance, or IP not whitelisted, per the FAQ) | Pre-flight shows "could not read Vista; check skipped" and does **not** block the sync. |
| E10 | Vendor exists in Vista but is inactive | **Open question.** Procore's own Sage 300 connector reports an inactive vendor as a sync failure. Need to confirm Vista behavior before adding a rule. |
| E11 | Reference data changes between the check and the sync | Report shows the time of the Vista read. A result older than the latest Vista change is marked stale. |
| E12 | Record already synced in an earlier batch | Not re-checked; treated as present in Vista. |

## 7. Acceptance criteria

1. Given a batch where a child appears before a valid parent, when the check runs,
   then no error is reported for the child and the parent is ordered first.
2. Given a record whose vendor exists nowhere, when the check runs, then exactly
   one 0531 issue is reported for that record.
3. Given a payment whose invoice is blocked, when the check runs, then the payment
   is listed as blocked by the invoice's root cause and is not counted as its own issue.
4. Given a budget line with a blank unit of measure on a locked phase, when the check
   runs, then both 0563 and 0565 appear in the same report.
5. Given a code that partially matches one phase code, then no warning is shown.
   Given a code that partially matches two, then warning A1 lists both codes.
6. Given Vista is unreachable, then the check reports that it was skipped and the
   sync is not blocked.
7. When all reported blocks are fixed and records are synced in plan order, the
   sync completes with no dependency errors. (Verified in the prototype: TC-19.)

## 8. Rollout

| Phase | Who | What happens | Exit criteria |
|---|---|---|---|
| 0. Shadow | Internal, all Procore-Vista customers | Check runs before each sync, **results are stored but not shown**. Predictions are compared with the errors the real sync produces. | Precision and miss rate measured over at least 4 weeks including one month-end close |
| 1. Internal view | Support and implementation team | Pre-flight results shown inside internal tools during ticket triage | Team confirms reports are accurate and useful on real tickets |
| 2. Beta | 5 to 10 customers who volunteer | "Check before sync" visible behind a per-customer feature flag | No increase in sync errors; customer feedback collected |
| 3. General availability | All Procore-Vista customers | Automatic check before scheduled syncs | Success measures in section 2 hold for 4 weeks |

**Kill switch:** a per-customer flag disables the check immediately. Because the
check is read-only, turning it off has no effect on sync behavior.

**Release notes / docs:** add a "Pre-flight" page to the Procore and Vista sync
docs, linking each message to the matching troubleshooting entry.

## 9. Monitoring

| Metric | Definition | Starting alert threshold |
|---|---|---|
| Prediction precision | Predicted blocks that the real sync also failed on, divided by predicted blocks | Below 90% over 7 days |
| Miss rate | Real sync errors with no matching prediction, divided by real sync errors | Above 10% over 7 days |
| Resync cycles per batch | Sync attempts until a batch is clean | No decrease versus shadow baseline after 4 weeks |
| Check failures | Checks that could not read Vista | Above 5% of runs per customer per day |
| Check latency | Time to produce the report | p95 above 30 seconds |
| Sync-error support tickets | Tickets tagged "sync error" per active customer | Rising for 2 consecutive weeks |

Thresholds are starting points to tune during shadow mode, not targets.
Every miss should be reviewed weekly: it is either a missing rule or a new edge case.

## 10. Open questions for the team

1. Does Agave Sync already resolve dependency order internally? If so, which part
   of this spec is still useful (likely the root-cause report and the
   multiple-issues-per-record behavior)?
2. How is an inactive Vista vendor handled today (E10)?
3. Are batch months ever a source of user confusion? The FAQ documents the logic
   (AP batch month = month after the last closed AP month), but I have not added a
   rule because I could not tell whether it causes failures or only questions.
4. Which object types produce the most resync cycles? That should set the order
   in which rules are built.
5. Is reading Vista reference data before every scheduled sync acceptable for
   on-prem customers, or should it be cached?

## 11. Validation in the prototype

The prototype in this repository implements R1 to R12 and A1 on simulated data
(46 records including timecards and employees):

- Naive sync: 4 rounds, error messages in the first pass.
- Planned sync after fixing the reported blocks: 1 round, 0 errors (TC-19).
- Results hold across random arrival orders (TC-20).
- Employee dependency check (R12): TC-23 and TC-24.

These numbers come from a simulator built from the documentation, not from a real
Agave sync. The simulator also simplifies direction: it puts AP payments, which
sync from Vista to Procore, in the same batch as Procore exports. They show the logic is consistent, not how it performs on customer data.
Shadow mode (section 8, phase 0) is how real performance would be measured.

## References

- Troubleshooting errors: https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3
- Procore and Vista FAQ: https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs
- Procore and Vista known limitations: https://sync-docs.agaveapi.com/docs/category/procore-and-vista
- Procore, Sage 300 CRE troubleshooting (inactive vendor, for E10): https://v2.support.procore.com/product-manuals/sage-300-cre/troubleshooting
