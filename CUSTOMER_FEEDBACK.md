# Customer Feedback: Public Signals, Hypotheses, and Synthesis Plan

I do not have access to Agave's customers, support tickets or call notes, so this
document does **not** contain customer feedback. It contains:

1. Public signals about the same class of problem, clearly labeled with their source.
2. Hypotheses those signals suggest, each with a way to confirm or reject it.
3. The method I would use to collect and synthesize real feedback in the first weeks.

## 1. Public signals

None of these sources are Agave customers. They describe Procore-to-ERP sync in
general, which is the same problem space.

| # | Source | What it says | Why it matters for the spec |
|---|---|---|---|
| S1 | Sage community forum, "Procore to Sage sync fails" | A contractor reports that prime contract change orders, budget updates and similar records fail to sync every month | Failures recur on a monthly cycle, which points to month-end close as the moment of highest pain |
| S2 | Same thread, reply | Suggests checking a data limit if the same jobs always fail, and mentions single records being rejected | Some failures are per-record and repeat, which a pre-flight check could surface before close |
| S3 | Procore support, Sage 300 CRE | Budgets, commitments, change orders and invoices fail to export if new cost codes or cost types were added in Procore without being synced to the ERP first | The same dependency-order problem as Agave's 0509 and 0529, in a different connector |
| S4 | Procore support, Sage 300 CRE troubleshooting | Several errors are resolved only by contacting ERP support | Each of these is a support ticket; earlier detection could reduce ticket volume |
| S5 | Procore support, Sage 300 CRE troubleshooting | A sync fails when a vendor is set to inactive in the ERP | A candidate rule not yet in the spec (SPEC.md, edge case E10) |
| S6 | Adaptive help center, Procore sync errors | Failures are recorded on a "Sync errors" tab, and the record is pushed again after fixing | Finding errors after the fact, then retrying, is the common pattern across vendors |

## 2. Hypotheses to test

| ID | Hypothesis | Signal | How to confirm or reject | What changes if true |
|---|---|---|---|---|
| H1 | Most sync errors per batch are dependency errors, not data errors | Agave's error list (7 of 11), S3 | Group 4 weeks of Errors-tab logs by code | Build the dependency rules first |
| H2 | Errors cluster around month-end close | S1 | Plot sync errors by day of month | Run pre-flight automatically in the days before close |
| H3 | Users fix one error, resync, then hit the next one in the same chain | Masked errors in the prototype | Count resync attempts per record before success | Group the report by root cause (SPEC.md 5.4) |
| H4 | A meaningful share of support tickets are "why did my sync fail" | S4 | Tag a month of tickets by cause | Show pre-flight results to support first (rollout phase 1) |
| H5 | Inactive vendors cause failures in Vista too | S5 | Ask the integration team; test in a sandbox | Add an inactive-vendor rule |

## 3. How I would collect and synthesize real feedback

### Sources, in priority order
1. **Errors-tab logs:** which codes, which objects, how often, how many resyncs.
2. **Support tickets** tagged to sync: what customers ask, how long resolution takes.
3. **Onboarding and account manager notes:** problems that appear during setup.
4. **Short calls with 5 accounting users** who run syncs, ideally just after a month-end close.

### Interview guide (20 minutes, accounting user)
1. Walk me through your last month-end sync. What happened, step by step?
2. When a sync failed, how did you find out, and what did you do next?
3. How many times did you resync before everything went through?
4. Which error do you see most often? What do you do when you see it?
5. Have you ever fixed one error and then hit a new one on the same record?
6. Has a record ever synced but landed on the wrong job or cost code?
7. If you could know about problems before syncing, when would you want to know?

Questions 1 to 3 measure the current cost. Question 5 tests H3. Question 6 tests
whether the advisory checks (ambiguous partial codes) matter to users at all.

### Synthesis template

| Theme | Example (quote or ticket ID) | Frequency | Severity (1-3) | Object / error code | Current workaround | Spec impact |
|---|---|---|---|---|---|---|
| | | | | | | |

### Prioritization

Rank themes by **frequency x severity**, then by effort. A theme moves into the
spec only if it is seen in at least two independent sources (for example, logs
and interviews), so one loud customer does not set the roadmap.

### Output
A one-page summary each week during shadow mode: top themes, what changed in the
spec, and which hypotheses were confirmed or rejected.

## Sources

- S1, S2: https://communityhub.sage.com/us/sage_construction_and_real_estate/f/sage-300-construction-and-real-estate/277297/procore-to-sage-sync-fails
- S3: https://support.procore.com/faq/how-to-resolve-record-could-not-be-sent-to-erp-cost-code-type-must-be-synced-sage-300
- S4, S5: https://v2.support.procore.com/product-manuals/sage-300-cre/troubleshooting
- S6: https://help.adaptive.build/en/articles/16630636-procore-sync-errors
