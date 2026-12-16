# Integration Notes: Procore and Viewpoint Vista

Plain-English notes on how the Procore-to-Vista sync behaves, compiled from Agave's
public documentation. Written as internal reference: what each object depends on,
what each error means, and how it is fixed.

Everything here comes from the public pages listed at the end. Where something is
my reading rather than a documented statement, it is marked **Interpretation**.

## 1. What depends on what

A record can sync only after the records it references are synced.

| Procore record | Vista record | Direction | Depends on | Error if missing |
|---|---|---|---|---|
| Subcontractor invoice | AP invoice | Procore to Vista | Vendor, subcontract, cost codes, cost types | 0531, 0508, 0509, 0529 |
| Subcontractor payment | AP payment | **Vista to Procore** | AP invoice | 0504 |
| Owner invoice | AR invoice | Procore to Vista | Line items, cost codes | 0505, 0509 |
| Prime contract payment | AR cash receipt | **Vista to Procore** | AR invoice | 0506 |
| Subcontract | Subcontract | Not stated in the pages I read | Vendor | 0531 |
| Budget line item | Original estimate | Not stated in the pages I read | Cost code, cost type, unit of measure | 0509, 0529, 0563 |
| Timecard entry | Timecard | Not stated in the pages I read | Employee | 0530 |
| Cost type | JC cost type | Vista to Procore | (none) | (none) |

Directions are from the Procore and Vista category page. The troubleshooting list
names the object for 0530, 0531 and 0565 explicitly; the other object mappings in
this table are **Interpretation**, based on what each error message references.

**Interpretation:** when a parent and its child are in the same batch, the child
can fail only because it was attempted first. The data itself may be fine.

## 2. Documented errors

| Code | Message | What it means |
|---|---|---|
| 0504 | Associated AP Invoice is Not Synced | The payment's invoice is not in Vista yet |
| 0505 | AR Invoices with no line items cannot be synced to Vista | Add line items in Procore |
| 0506 | Associated AR Invoice is Not Synced | The payment's AR invoice is not in Vista yet |
| 0507 | Missing setting 'vista.cost-projection.vista-username-for-defaults' for Vista account | Account configuration, set by Agave |
| 0508 | Associated Subcontract is Not Synced | The invoice's subcontract is not in Vista yet |
| 0509 | Associated Cost Code is Not Synced | The cost code has no match in Vista |
| 0529 | Associated Cost Type is Not Synced | The cost type is not in Vista |
| 0530 | Associated Employee is Not Synced | Applies to timecard entries |
| 0531 | Associated Vendor is Not Synced | Applies to subcontracts, purchase orders, change orders, AP invoices, job costs |
| 0563 | The unit of measure field is required. | Unit of measure is blank |
| 0565 | Phase Code is Locked | Applies when syncing budget line items |

## 3. Behaviors worth knowing

### Cost codes: partial matching
A phase code is valid if it fully matches a company phase code, **or** matches the
first N characters of one. N is set in Vista JC Company Parameters (the FAQ's
example uses N = 6).

**Interpretation:** if the first N characters match more than one phase code, the
intended target is ambiguous. The documentation does not say which one is chosen.

### Locked job phases
If "Phases on This Job Are Locked" is enabled on a job, only phases assigned to
that job can be used. Fix: in JC Jobs, open the job, uncheck the setting, and
resync the record.

### Units of measure
"The Unit of Measure associated with this model has not been synced" means the
unit does not exist in Vista. Fix: in Vista, go to Headquarters, HQ Units of
Measure, add the unit, save, and sync again.

### Batch months
| Record | Batch month |
|---|---|
| AP invoice | The month after the last closed AP month in GL Company Parameters |
| AR invoice | Same logic, using the AR last month closed setting |
| AR payment | From the transaction date |
| Timecard | From the PR end date |

Example from the FAQ: an AP invoice synced on 2/5/2022 with the last closed month
of 12/21 posts to batch month 1/22.

### Timecards
- Agave looks for an open batch with the right batch month, PR end date and PR
  group, created by the Agave Vista user. If none exists, it creates one for the
  first timecard and reuses it.
- The PR end date defaults to Saturday. A different day needs a setting change by
  the Agave account manager.
- Hours can be synced instead of units for selected cost types (for example
  Labor). This is also a setting enabled by the account manager.

## 4. Connection errors

| Message | Cause | Fix |
|---|---|---|
| "Phase Group for HQ Company X not found!" or "Job not on file!" | A security group blocks the integration's SQL user from bJob, bPMCO, bHQCO or bJCCM | In VA User Profile, add the correct security group to the integration user |
| "Cannot open database 'Viewpoint'..." | On-prem: database maintenance (overnight reboot or backup). Hosted: static IP not whitelisted | On-prem: wait. Hosted: ask Viewpoint support to whitelist the IP |

**Interpretation:** any check that reads Vista before a sync must handle these
cases without blocking the sync (SPEC.md, edge case E9).

## 5. Known limitations

- Departments syncing from Procore to Vista is not supported.
- Attachments and files (for example invoice PDFs) do not sync, although URLs that
  link to the files can.

## 6. The same problem in other connectors

Not Agave, but the same class of issue:
- Procore's own Sage 300 CRE connector documents that budgets, commitments, change
  orders and invoices fail to export if new cost codes or cost types were added
  in Procore without being synced to the ERP first.
- The same connector reports a failure when a vendor is set to inactive in the ERP
  (relevant to SPEC.md edge case E10).

## Sources

- Agave, Procore and Vista troubleshooting errors: https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3
- Agave, Procore and Vista common errors and FAQs: https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs
- Agave, Procore and Vista known limitations: https://sync-docs.agaveapi.com/docs/category/procore-and-vista
- Procore, cost code or type must be synced: https://support.procore.com/faq/how-to-resolve-record-could-not-be-sent-to-erp-cost-code-type-must-be-synced-sage-300
- Procore, Sage 300 CRE troubleshooting: https://v2.support.procore.com/product-manuals/sage-300-cre/troubleshooting
