# CONTEXT.md

Background, evidence, and design decisions for the Sync Pre-Flight Checker.

## The company

Agave builds an AI platform for construction financials that runs on top of the
systems contractors already use. Its products include cross-system data sync
(Agave Sync), AP invoice automation, expense management, vendor compliance,
analytics and an agent builder. Agave Sync connects project management software
such as Procore with accounting systems such as Viewpoint Vista, Sage, Spectrum,
Acumatica and Foundation.

## The problem this prototype targets

Agave's public Procore-to-Vista troubleshooting page lists 11 errors. Seven of
them have the same shape: a record cannot sync because something it references
has not synced yet.

| Code | Message |
|------|---------|
| 0504 | Associated AP Invoice is Not Synced |
| 0506 | Associated AR Invoice is Not Synced |
| 0508 | Associated Subcontract is Not Synced |
| 0509 | Associated Cost Code is Not Synced |
| 0529 | Associated Cost Type is Not Synced |
| 0530 | Associated Employee is Not Synced |
| 0531 | Associated Vendor is Not Synced |

The others are record-level problems: 0505 (AR invoice with no line items),
0507 (missing account setting), 0563 (unit of measure required) and 0565 (phase
code locked). The FAQ adds a unit-of-measure-not-synced message and a locked-job
fix that requires editing the job in Vista and resyncing.

The documentation describes these errors appearing in the Errors tab, which
suggests they surface after a sync attempt. The documented fixes are manual,
followed by a resync.

**What this implies for a customer.** One invoice can fail because its subcontract
has not synced, which fails because its vendor has not synced. A user learns
about the chain one error at a time: fix, resync, hit the next error.

**What this prototype does not claim.** Agave may already run internal checks
that are not in its public documentation. This is an outside view, built only
from public pages. The right framing is "here is what I noticed and how I would
approach it", not "the product is missing this".

## Sources

- Troubleshooting errors: https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3
- Procore and Vista FAQ: https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs
- Agave API FAQ (dollar amounts returned as strings): https://agaveapi.com/faq
- Agave Link quickstart (how API credentials are issued): https://docs.agaveapi.com/agave-link/quickstart

## Design

### Two pipelines

**Pipeline A, naive sync (simulated).** Attempts records in arrival order, stops
each record at its first failure, reports errors, applies only the reported fixes,
and resyncs until everything syncs. Its prediction set is what the user sees after
the first attempt. Its assumptions are listed in `baseline_sync.ASSUMPTIONS` and
shown in the dashboard.

**Pipeline B, pre-flight.**
1. Rules run every check on every record without stopping at the first failure.
2. A reference counts as satisfied if the target is in Vista or defined elsewhere
   in the batch. Order problems are solved by the sync plan, so they are not errors.
3. Records blocked by a parent's issue are traced to the root cause and are not
   counted as separate predictions.
4. Ambiguous partial cost code matches are flagged (ADV-CODE, proposed).
5. A wide filter sends free-text candidates (ADV-JOB, ADV-AMT, proposed) to Claude.
6. Every Claude answer is verified by the hallucination guard before use.
7. A sync plan is built in dependency order and verified by re-running the
   Pipeline A simulator with the predicted fixes applied.

### Why Pipeline A is a simulator

Agave issues API credentials to customers and partners by request. A real sync
also needs connected Procore and Vista accounts, and Vista is enterprise software
that is often installed on-premise. An individual cannot run a real sync, so the
simulator reproduces the documented behavior with the published error codes.

To connect real systems later, write an adapter with this shape and call it in
place of `baseline_sync._first_error()`:

```python
def sync_record(record) -> tuple[str, str] | None:
    """Attempt one sync through the real integration.
    Return (error_code, message) on failure, or None on success."""
```

### Why Claude is used only for the free-text checks

Every documented error is a deterministic rule, so a rule is the right tool and an
LLM would only add cost and risk. The ADV-JOB and ADV-AMT checks require reading a
sentence: "billed under job 2052" is a job reference, "PO 2052-114" is not;
"retainage of $1,200 withheld from gross billing of $12,000" does not contradict an
amount of 12,000.00. That is where an LLM is useful.

### Hallucination guard

Each answer must pass seven deterministic checks (format, identity, field
existence, verbatim quotes, grounded numbers, verdict supported by its own
quotes, quote coverage). Failures are counted as invalid output or unsupported
claims. A rejected answer is discarded and the candidate stays flagged, so a
hallucination can never clear a real issue.

### SDK compatibility note

The original `llm_reviewer.py` passed `temperature=0` to `client.messages.create()`.
Anthropic SDK 1.x removed that parameter from the method signature. Every Claude
call silently failed with a `TypeError`, the hallucination guard reported
"invalid output", and the pipeline fell back to the rule-stage result for every
candidate — meaning the Claude stage did nothing in any run before this was fixed.
The parameter was removed in commit `06867ce`. Without an explicit temperature,
Claude's answers can vary slightly between runs; TC-17b and TC-18b will usually
pass but are not guaranteed on every execution.

### Metrics

- Issue level (unit: record and issue code): precision, recall, F1.
- Record level (unit: record): false positive rate = flagged clean records divided
  by all clean records. A rate needs true negatives, which issue-level counting lacks.
- Claude verdict accuracy against ground truth, for verified answers only.
- Rounds and error messages to reach a fully synced batch.

## Limitations

1. Simulated data. The planted issues were written from the same documented error
   list the rules check, so 100% rule-stage recall is expected by construction.
2. Templated descriptions. A tuned regex could resolve many of them; real
   descriptions are open-ended, which is the case for using an LLM.
3. Pipeline A assumptions (first-failure stop, check order) are reasonable
   readings of the documentation, not confirmed Agave behavior.
4. One integration pair (Procore and Vista) and a subset of its object types.
5. Sync direction is simplified. In the real integration, AP payments and AR cash
   receipts flow from Vista to Procore. The prototype puts AP payments in the same
   batch as Procore exports to model the 0504 dependency (a payment cannot sync
   until its invoice is synced). The dependency holds in either direction; the
   single-batch model does not.

## Questions to ask the Agave team

1. Is dependency order already resolved before a sync, or only surfaced as errors?
2. How often do customers hit chains of "Associated X is Not Synced" errors?
3. Which object types produce the most resync cycles?
4. Would an ambiguous partial cost code match be useful to flag before sync?
