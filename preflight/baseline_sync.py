"""Pipeline A: a naive one-pass sync, simulated.

This reproduces how the public Agave documentation describes errors surfacing:
records are attempted, failures appear as errors, the user fixes the data and
resyncs. It does NOT call Agave's API. Agave API credentials are issued by
Agave to customers and partners, and a real run also needs connected Procore
and Vista accounts. See CONTEXT.md, "Why Pipeline A is a simulator".

Simulator assumptions (each one is shown in the dashboard):
  A1. Records are attempted once per round, in arrival order.
  A2. A record stops at its first failing check, so later problems on the same
      record stay hidden until the first one is fixed.
  A3. Check order: vendor, subcontract, AP invoice, line items, cost codes,
      cost types, unit of measure, locked phase.
  A4. A record that syncs successfully is immediately available to records
      attempted after it in the same round.
  A5. Between rounds the user fixes exactly the errors that were reported.
      Errors caused only by order or by a parent's problem need no fix; they
      clear once the parent syncs.
  A6. Codes with a partial match follow the documented first-N-characters rule
      and sync without error, even if the match is ambiguous.
"""

import copy

from .checks import code_matches, record_codes, record_cost_types

ASSUMPTIONS = [
    "A1. Records are attempted once per round, in arrival order.",
    "A2. A record stops at its first failing check, so later problems on the same record stay hidden until the first one is fixed.",
    "A3. Check order: employee (timecard), vendor, subcontract, AP invoice, line items, cost codes, cost types, unit of measure, locked phase.",
    "A4. A record that syncs successfully is immediately available to records attempted after it in the same round.",
    "A5. Between rounds the user fixes exactly the errors that were reported. Order-only and cascade errors need no fix; they clear once the parent syncs.",
    "A6. Codes with a partial match follow the documented first-N-characters rule and sync without error, even if the match is ambiguous.",
]

MAX_ROUNDS = 12


def _first_error(record, state, fixed):
    """Return (code, detail) for the first failing check, or None if the record syncs."""
    rid = record["id"]
    rtype = record["type"]

    def skip(code):
        return (rid, code) in fixed

    if rtype == "timecard" and not skip("0530"):
        if record["employee_ref"] not in state["employees"]:
            return "0530", f"employee_ref {record['employee_ref']} is not in Vista"

    if rtype in ("subcontract", "ap_invoice") and not skip("0531"):
        if record["vendor_ref"] not in state["vendors"]:
            return "0531", f"vendor_ref {record['vendor_ref']} is not in Vista"

    if rtype == "ap_invoice" and record.get("subcontract_ref") and not skip("0508"):
        if record["subcontract_ref"] not in state["subcontracts"]:
            return "0508", f"subcontract_ref {record['subcontract_ref']} is not in Vista"

    if rtype == "ap_payment" and not skip("0504"):
        if record["ap_invoice_ref"] not in state["ap_invoices"]:
            return "0504", f"ap_invoice_ref {record['ap_invoice_ref']} is not in Vista"

    if rtype == "ar_invoice" and not record.get("lines") and not skip("0505"):
        return "0505", "lines is empty"

    for field, code in record_codes(record):
        if skip("0509"):
            break
        match_type, _ = code_matches(code, state["phase_codes"], state["partial_match_n"])
        if match_type == "none":
            return "0509", f"{field} {code} has no full or first-{state['partial_match_n']}-character match in Vista"

    for field, ctype in record_cost_types(record):
        if skip("0529"):
            break
        if ctype not in state["cost_types"]:
            return "0529", f"{field} {ctype} is not in Vista"

    if rtype == "budget_line":
        if not record.get("uom") and not skip("0563"):
            return "0563", "uom is blank"
        if record.get("uom") and record["uom"] not in state["units_of_measure"] and not skip("UOM-NS"):
            return "UOM-NS", f"uom {record['uom']} is not in Vista"
        job = state["jobs"].get(record["job_id"], {})
        if job.get("locked") and record["cost_code"] not in job.get("assigned_phases", []) and not skip("0565"):
            return "0565", f"job {record['job_id']} has locked phases and {record['cost_code']} is not assigned"

    return None


def _apply_success(record, state):
    rtype = record["type"]
    if rtype == "vendor":
        state["vendors"].append(record["vista_vendor_id"])
    elif rtype == "employee":
        state["employees"].append(record["vista_employee_id"])
    elif rtype == "cost_code":
        state["phase_codes"].append(record["code"])
    elif rtype == "subcontract":
        state["subcontracts"].append(record["id"])
    elif rtype == "ap_invoice":
        state["ap_invoices"].append(record["id"])


def run(records, vista_state, truth, order=None, prefixed=None):
    """Simulate rounds of sync, fix, resync.

    order: optional list of record ids to attempt in that order (used to verify a
           pre-flight sync plan). Defaults to arrival order.
    prefixed: optional set of (record_id, code) fixes applied before round 1.

    Returns a dict with per-round logs and the round-1 error list.
    """
    state = copy.deepcopy(vista_state)
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    by_id = {r["id"]: r for r in records}
    sequence = [by_id[i] for i in order] if order else sorted(records, key=lambda r: r["arrival_index"])
    fixed = set(prefixed or ())
    synced, rounds = [], []

    for round_no in range(1, MAX_ROUNDS + 1):
        pending = [r for r in sequence if r["id"] not in synced]
        if not pending:
            break
        errors, succeeded = [], []
        for record in pending:
            err = _first_error(record, state, fixed)
            if err is None:
                _apply_success(record, state)
                synced.append(record["id"])
                succeeded.append(record["id"])
            else:
                code, detail = err
                errors.append({"round": round_no, "record_id": record["id"], "record_type": record["type"],
                               "code": code, "detail": detail})
        fixes = [(e["record_id"], e["code"]) for e in errors if (e["record_id"], e["code"]) in truth_keys]
        rounds.append({"round": round_no, "attempted": len(pending), "synced": succeeded,
                       "errors": errors, "fixes_applied": fixes})
        if not errors:
            break
        if not succeeded and not fixes:
            break  # no progress possible
        fixed.update(fixes)

    all_errors = [e for r in rounds for e in r["errors"]]
    return {
        "rounds": rounds,
        "round_count": len(rounds),
        "first_pass_errors": rounds[0]["errors"] if rounds else [],
        "all_errors": all_errors,
        "total_error_messages": len(all_errors),
        "unsynced": [r["id"] for r in records if r["id"] not in synced],
    }


def classify_noise(errors, records, truth):
    """Label each reported error that is not a planted issue.

    order:   the referenced parent is in the batch and has no issue of its own;
             the error appears only because the child was attempted first.
    cascade: the referenced parent is in the batch but has its own issue.
    """
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    issue_records = {t["record_id"] for t in truth if not t["code"].startswith("ADV")}
    by_id = {r["id"]: r for r in records}
    vendor_def = {r["vista_vendor_id"]: r["id"] for r in records if r["type"] == "vendor"}
    emp_def = {r["vista_employee_id"]: r["id"] for r in records if r["type"] == "employee"}
    code_def = {r["code"]: r["id"] for r in records if r["type"] == "cost_code"}
    ids = set(by_id)

    def parent_of(err):
        rec = by_id[err["record_id"]]
        if err["code"] == "0530":
            return emp_def.get(rec["employee_ref"])
        if err["code"] == "0531":
            return vendor_def.get(rec["vendor_ref"])
        if err["code"] == "0508":
            return rec["subcontract_ref"] if rec["subcontract_ref"] in ids else None
        if err["code"] == "0504":
            return rec["ap_invoice_ref"] if rec["ap_invoice_ref"] in ids else None
        if err["code"] == "0509":
            for _, code in record_codes(rec):
                for defined, rid in code_def.items():
                    if code == defined or code[:4] == defined[:4]:
                        return rid
        return None

    labeled = []
    for err in errors:
        key = (err["record_id"], err["code"])
        if key in truth_keys:
            label, parent = "planted issue", None
        else:
            parent = parent_of(err)
            if parent is None:
                label = "unexplained"
            elif parent in issue_records or _blocked(parent, by_id, issue_records, vendor_def, emp_def, code_def):
                label = "cascade"
            else:
                label = "order"
        labeled.append({**err, "classification": label, "parent_record": parent})
    return labeled


def _blocked(rid, by_id, issue_records, vendor_def, emp_def, code_def, depth=0):
    """True if a batch record depends (directly or not) on a record with an issue."""
    if depth > 10 or rid not in by_id:
        return False
    rec = by_id[rid]
    parents = []
    if rec["type"] == "timecard" and rec.get("employee_ref") in emp_def:
        parents.append(emp_def[rec["employee_ref"]])
    if rec["type"] in ("subcontract", "ap_invoice") and rec["vendor_ref"] in vendor_def:
        parents.append(vendor_def[rec["vendor_ref"]])
    if rec["type"] == "ap_invoice" and rec.get("subcontract_ref") in by_id:
        parents.append(rec["subcontract_ref"])
    if rec["type"] == "ap_payment" and rec["ap_invoice_ref"] in by_id:
        parents.append(rec["ap_invoice_ref"])
    for p in parents:
        if p in issue_records or _blocked(p, by_id, issue_records, vendor_def, emp_def, code_def, depth + 1):
            return True
    return False
