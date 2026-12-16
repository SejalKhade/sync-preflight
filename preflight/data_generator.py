"""Simulated Procore-to-Vista sync batch with planted issues and ground truth.

Everything in this file is synthetic. Field names are modeled on the Procore and
Viewpoint Vista objects named in Agave's public sync documentation (vendors, cost
codes, cost types, subcontracts, AP invoices, AP payments, AR invoices, budget
line items). No real customer data is used.

Simplification: in the real integration, AP payments sync from Vista to Procore.
They are included in this single batch to model the 0504 dependency (a payment
cannot sync until its invoice is synced). See CONTEXT.md, Limitations.

The batch is fixed so results are reproducible and every metric can be traced to
a specific record. The seed controls only the arrival order of records.
"""

import copy
import random

# Order in which object types arrive when the batch is grouped by type.
# Children are listed before the parents they depend on, which is the situation
# that produces "Associated X is Not Synced" errors in a naive one-pass sync.
EXPORT_ORDER = ["ap_invoice", "ap_payment", "ar_invoice", "budget_line", "timecard",
                "subcontract", "vendor", "cost_code", "employee"]

VISTA_STATE = {
    "vendors": ["V100", "V101", "V102", "V103", "V104", "V105"],
    "employees": ["E100", "E101", "E102"],
    "phase_codes": ["01-100", "01-110", "02-100", "03-100", "03-200", "04-100", "05-100"],
    # Vista JC Company Parameter: a code is valid if it fully matches a phase code
    # or matches the first N characters of one (Agave Procore-Vista FAQ).
    "partial_match_n": 4,
    "cost_types": ["L", "M", "E", "S", "O"],
    "units_of_measure": ["EA", "LF", "SF", "CY", "HR", "LS"],
    "jobs": {
        "2041": {"locked": False, "assigned_phases": []},
        "2047": {"locked": False, "assigned_phases": []},
        "2052": {"locked": True, "assigned_phases": ["01-100", "02-100"]},
        "2060": {"locked": False, "assigned_phases": []},
    },
    "subcontracts": ["SC-0901"],
    "ap_invoices": ["API-0801"],
}


def _line(code, cost_type=None, amount=None):
    line = {"cost_code": code}
    if cost_type is not None:
        line["cost_type"] = cost_type
    if amount is not None:
        line["amount"] = amount
    return line


def _records():
    """The fixed batch. Each record is a dict with an 'id' and a 'type'."""
    return [
        # New vendors defined in the batch (valid)
        {"id": "PV-01", "type": "vendor", "vista_vendor_id": "V201", "name": "Lone Star Concrete"},
        {"id": "PV-02", "type": "vendor", "vista_vendor_id": "V202", "name": "Trinity Electric"},
        {"id": "PV-03", "type": "vendor", "vista_vendor_id": "V203", "name": "Brazos Steel"},

        # New cost codes defined in the batch (valid)
        {"id": "CC-01", "type": "cost_code", "code": "06-100", "name": "Finishes"},
        {"id": "CC-02", "type": "cost_code", "code": "07-100", "name": "Site Equipment"},

        # New employee defined in the batch (valid); TC-6002 depends on this
        {"id": "EMP-01", "type": "employee", "vista_employee_id": "E901", "name": "Jordan Smith"},

        # Timecards
        # TC-6001: employee E100 is in Vista — passes (near miss: looks like a dependency but isn't)
        {"id": "TC-6001", "type": "timecard", "job_id": "2041", "employee_ref": "E100",
         "date": "2026-11-03", "hours": "8.00"},
        # TC-6002: employee E901 is defined in this batch — no error; EMP-01 must sync first
        {"id": "TC-6002", "type": "timecard", "job_id": "2047", "employee_ref": "E901",
         "date": "2026-11-03", "hours": "7.50"},
        # TC-6003: employee E199 is not in Vista and not in the batch — ground truth 0530
        {"id": "TC-6003", "type": "timecard", "job_id": "2041", "employee_ref": "E199",
         "date": "2026-11-04", "hours": "8.00"},

        # Subcontracts
        {"id": "SC-1001", "type": "subcontract", "job_id": "2041", "vendor_ref": "V201", "amount": "240,000.00"},
        {"id": "SC-1002", "type": "subcontract", "job_id": "2047", "vendor_ref": "V202", "amount": "185,000.00"},
        {"id": "SC-1003", "type": "subcontract", "job_id": "2041", "vendor_ref": "V100", "amount": "96,500.00"},
        {"id": "SC-1004", "type": "subcontract", "job_id": "2060", "vendor_ref": "V299", "amount": "58,000.00"},
        {"id": "SC-1005", "type": "subcontract", "job_id": "2047", "vendor_ref": "V203", "amount": "132,000.00"},

        # AP invoices
        {"id": "API-2001", "type": "ap_invoice", "job_id": "2041", "vendor_ref": "V201", "subcontract_ref": "SC-1001",
         "invoice_date": "2026-11-04", "amount": "21,600.00", "retainage_amount": "0.00",
         "description": "Concrete pour, east footing, Job 2041",
         "lines": [_line("06-100", "M", "21,600.00")]},
        {"id": "API-2002", "type": "ap_invoice", "job_id": "2047", "vendor_ref": "V202", "subcontract_ref": "SC-1002",
         "invoice_date": "2026-11-05", "amount": "14,250.00", "retainage_amount": "0.00",
         "description": "Pay app 3, electrical rough-in, billed under job 2052",
         "lines": [_line("03-100", "L", "14,250.00")]},
        {"id": "API-2003", "type": "ap_invoice", "job_id": "2041", "vendor_ref": "V100", "subcontract_ref": "SC-1003",
         "invoice_date": "2026-11-06", "amount": "8,900.00", "retainage_amount": "0.00",
         "description": "Rebar delivery against PO 2052-114 for Job 2041",
         "lines": [_line("02-150", "M", "8,900.00")]},
        {"id": "API-2004", "type": "ap_invoice", "job_id": "2060", "vendor_ref": "V299", "subcontract_ref": "SC-1004",
         "invoice_date": "2026-11-07", "amount": "11,000.00", "retainage_amount": "0.00",
         "description": "Mobilization",
         "lines": [_line("04-100", "S", "11,000.00")]},
        {"id": "API-2005", "type": "ap_invoice", "job_id": "2047", "vendor_ref": "V202", "subcontract_ref": "SC-1099",
         "invoice_date": "2026-11-07", "amount": "6,300.00", "retainage_amount": "0.00",
         "description": "Lighting fixtures",
         "lines": [_line("03-200", "L", "6,300.00")]},
        {"id": "API-2006", "type": "ap_invoice", "job_id": "2041", "vendor_ref": "V100", "subcontract_ref": "SC-1003",
         "invoice_date": "2026-11-08", "amount": "3,150.00", "retainage_amount": "0.00",
         "description": "Waterproofing materials",
         "lines": [_line("09-900", "M", "3,150.00")]},
        {"id": "API-2007", "type": "ap_invoice", "job_id": "2047", "vendor_ref": "V101", "subcontract_ref": "SC-0901",
         "invoice_date": "2026-11-09", "amount": "18,400.00", "retainage_amount": "0.00",
         "description": "Progress billing $18,400.00 for steel framing",
         "lines": [_line("01-150", "M", "18,400.00")]},
        {"id": "API-2008", "type": "ap_invoice", "job_id": "2041", "vendor_ref": "V100", "subcontract_ref": "SC-1003",
         "invoice_date": "2026-11-10", "amount": "2,480.00", "retainage_amount": "0.00",
         "description": "Small tools",
         "lines": [_line("05-100", "Z", "2,480.00")]},
        {"id": "API-2009", "type": "ap_invoice", "job_id": "2047", "vendor_ref": "V203", "subcontract_ref": "SC-1005",
         "invoice_date": "2026-11-11", "amount": "9,570.00", "retainage_amount": "0.00",
         "description": "Crane rental for Job 2047. Invoice total $9,750.00",
         "lines": [_line("07-100", "E", "9,570.00")]},
        {"id": "API-2010", "type": "ap_invoice", "job_id": "2041", "vendor_ref": "V201", "subcontract_ref": "SC-1001",
         "invoice_date": "2026-11-12", "amount": "12,000.00", "retainage_amount": "1,200.00",
         "description": "Retainage of $1,200.00 withheld from gross billing of $12,000.00",
         "lines": [_line("02-100", "M", "12,000.00")]},
        {"id": "API-2011", "type": "ap_invoice", "job_id": "2060", "vendor_ref": "V102", "subcontract_ref": None,
         "invoice_date": "2026-11-12", "amount": "5,600.00", "retainage_amount": "0.00",
         "description": "Materials delivered to the Riverside site; this is job #2041 per the PM",
         "lines": [_line("01-150", "M", "5,600.00")]},
        {"id": "API-2012", "type": "ap_invoice", "job_id": "2047", "vendor_ref": "V104", "subcontract_ref": None,
         "invoice_date": "2026-11-13", "amount": "3,400.00", "retainage_amount": "0.00",
         "description": "Monthly equipment invoice, total due $4,300.00",
         "lines": [_line("03-100", "O", "3,400.00")]},

        # AP payments
        {"id": "APP-3001", "type": "ap_payment", "ap_invoice_ref": "API-2001", "amount": "21,600.00"},
        {"id": "APP-3002", "type": "ap_payment", "ap_invoice_ref": "API-2004", "amount": "11,000.00"},
        {"id": "APP-3003", "type": "ap_payment", "ap_invoice_ref": "API-0801", "amount": "7,250.00"},
        {"id": "APP-3004", "type": "ap_payment", "ap_invoice_ref": "API-9999", "amount": "4,100.00"},

        # AR invoices (owner invoices)
        {"id": "ARI-4001", "type": "ar_invoice", "job_id": "2041", "invoice_date": "2026-11-03",
         "amount": "45,000.00", "description": "Owner billing for job 2041, period ending Oct 31",
         "lines": [_line("01-100", amount="45,000.00")]},
        {"id": "ARI-4002", "type": "ar_invoice", "job_id": "2047", "invoice_date": "2026-11-03",
         "amount": "38,000.00", "description": "Owner billing", "lines": []},
        {"id": "ARI-4003", "type": "ar_invoice", "job_id": "2060", "invoice_date": "2026-11-03",
         "amount": "27,500.00", "description": "Owner billing", "lines": []},
        {"id": "ARI-4004", "type": "ar_invoice", "job_id": "2052", "invoice_date": "2026-11-03",
         "amount": "62,500.00", "description": "Owner pay application 5, amount due $62,500.00",
         "lines": [_line("06-100", amount="62,500.00")]},

        # Budget line items
        {"id": "BL-5001", "type": "budget_line", "job_id": "2041", "cost_code": "01-100", "cost_type": "L", "uom": "HR", "quantity": 120},
        {"id": "BL-5002", "type": "budget_line", "job_id": "2041", "cost_code": "06-100", "cost_type": "M", "uom": "CY", "quantity": 300},
        {"id": "BL-5003", "type": "budget_line", "job_id": "2047", "cost_code": "03-100", "cost_type": "L", "uom": "", "quantity": 80},
        {"id": "BL-5004", "type": "budget_line", "job_id": "2047", "cost_code": "03-200", "cost_type": "M", "uom": "", "quantity": 45},
        {"id": "BL-5005", "type": "budget_line", "job_id": "2060", "cost_code": "04-100", "cost_type": "M", "uom": "TON", "quantity": 12},
        {"id": "BL-5006", "type": "budget_line", "job_id": "2041", "cost_code": "05-100", "cost_type": "E", "uom": "MTH", "quantity": 6},
        {"id": "BL-5007", "type": "budget_line", "job_id": "2052", "cost_code": "03-100", "cost_type": "L", "uom": "HR", "quantity": 200},
        {"id": "BL-5008", "type": "budget_line", "job_id": "2052", "cost_code": "04-100", "cost_type": "M", "uom": "EA", "quantity": 40},
        {"id": "BL-5009", "type": "budget_line", "job_id": "2052", "cost_code": "07-100", "cost_type": "L", "uom": "", "quantity": 30},
        {"id": "BL-5010", "type": "budget_line", "job_id": "2041", "cost_code": "01-150", "cost_type": "L", "uom": "HR", "quantity": 60},
        {"id": "BL-5011", "type": "budget_line", "job_id": "2047", "cost_code": "02-150", "cost_type": "M", "uom": "SF", "quantity": 900},
        {"id": "BL-5012", "type": "budget_line", "job_id": "2060", "cost_code": "07-100", "cost_type": "E", "uom": "HR", "quantity": 40},
    ]


# Ground truth: every planted issue, with the reason it is an issue.
# Only a record's OWN issues are listed. Failures caused purely by arrival order,
# or by a parent record's issue, are consequences and are not listed here.
GROUND_TRUTH = [
    ("SC-1004", "0531", "Vendor V299 is not in Vista and is not defined anywhere in the batch."),
    ("API-2004", "0531", "Vendor V299 is not in Vista and is not defined anywhere in the batch."),
    ("API-2005", "0508", "Subcontract SC-1099 is not in Vista and is not defined anywhere in the batch."),
    ("API-2006", "0509", "Cost code 09-900 has no full or first-4-character match in Vista or the batch."),
    ("API-2008", "0529", "Cost type Z is not in Vista."),
    ("APP-3004", "0504", "AP invoice API-9999 is not in Vista and is not defined anywhere in the batch."),
    ("ARI-4002", "0505", "AR invoice has no line items."),
    ("ARI-4003", "0505", "AR invoice has no line items."),
    ("BL-5003", "0563", "Unit of measure is blank."),
    ("BL-5004", "0563", "Unit of measure is blank."),
    ("BL-5005", "UOM-NS", "Unit of measure TON is not in Vista HQ Units of Measure."),
    ("BL-5006", "UOM-NS", "Unit of measure MTH is not in Vista HQ Units of Measure."),
    ("BL-5007", "0565", "Job 2052 has locked phases and 03-100 is not an assigned phase."),
    ("BL-5008", "0565", "Job 2052 has locked phases and 04-100 is not an assigned phase."),
    ("BL-5009", "0563", "Unit of measure is blank."),
    ("BL-5009", "0565", "Job 2052 has locked phases and 07-100 is not an assigned phase."),
    ("API-2007", "ADV-CODE", "01-150 matches the first 4 characters of both 01-100 and 01-110."),
    ("API-2011", "ADV-CODE", "01-150 matches the first 4 characters of both 01-100 and 01-110."),
    ("BL-5010", "ADV-CODE", "01-150 matches the first 4 characters of both 01-100 and 01-110."),
    ("API-2002", "ADV-JOB", "Description says job 2052; record job is 2047."),
    ("API-2011", "ADV-JOB", "Description says job #2041; record job is 2060."),
    ("API-2009", "ADV-AMT", "Description states total $9,750.00; record amount is 9,570.00."),
    ("API-2012", "ADV-AMT", "Description states total due $4,300.00; record amount is 3,400.00."),
    ("TC-6003", "0530", "Employee E199 is not in Vista and is not defined anywhere in the batch."),
]


def generate(seed: int = 7, arrival: str = "export"):
    """Return (records, vista_state, ground_truth).

    arrival = "export": records grouped by object type in EXPORT_ORDER,
                        shuffled within each group by the seed.
    arrival = "random": all records shuffled by the seed.
    """
    rng = random.Random(seed)
    records = _records()
    if arrival == "random":
        rng.shuffle(records)
    else:
        grouped = []
        for obj_type in EXPORT_ORDER:
            group = [r for r in records if r["type"] == obj_type]
            rng.shuffle(group)
            grouped.extend(group)
        records = grouped
    for i, r in enumerate(records):
        r["arrival_index"] = i + 1

    truth = [{"record_id": rid, "code": code, "reason": reason} for rid, code, reason in GROUND_TRUTH]
    return records, copy.deepcopy(VISTA_STATE), truth
