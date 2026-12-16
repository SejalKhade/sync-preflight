"""Pipeline B, stage 1: deterministic pre-flight checks.

Runs before any sync. For every record it:
  1. Runs every check (it does not stop at the first failure).
  2. Treats a reference as satisfied if the target is in Vista OR is defined
     elsewhere in the batch. Order problems are solved by the sync plan, so
     they are not reported as errors.
  3. Traces records blocked by a parent's issue back to the root cause.
  4. Flags ambiguous partial cost code matches (ADV-CODE).
  5. Collects free-text candidates (ADV-JOB, ADV-AMT) for the Claude review stage.
  6. Builds a sync plan in dependency order.

Every check writes a log entry, so each result in the dashboard can be traced.
"""

from .checks import (DOLLAR_AMOUNT, FOUR_DIGIT, code_matches, record_codes,
                     record_cost_types)


def _index(records):
    return {
        "vendors": {r["vista_vendor_id"]: r["id"] for r in records if r["type"] == "vendor"},
        "employees": {r["vista_employee_id"]: r["id"] for r in records if r["type"] == "employee"},
        "codes": {r["code"]: r["id"] for r in records if r["type"] == "cost_code"},
        "subcontracts": {r["id"] for r in records if r["type"] == "subcontract"},
        "ap_invoices": {r["id"] for r in records if r["type"] == "ap_invoice"},
    }


def _log(log, rid, check, passed, detail):
    log.append({"record_id": rid, "check": check, "result": "pass" if passed else "fail", "detail": detail})


def check_record(record, vista, idx, log):
    """Return (issues, parents, candidates) for one record."""
    rid, rtype = record["id"], record["type"]
    issues, parents, candidates = [], [], []
    n = vista["partial_match_n"]

    if rtype in ("subcontract", "ap_invoice"):
        v = record["vendor_ref"]
        if v in vista["vendors"]:
            _log(log, rid, "vendor reference", True, f"{v} exists in Vista")
        elif v in idx["vendors"]:
            parents.append(idx["vendors"][v])
            _log(log, rid, "vendor reference", True, f"{v} is defined in batch record {idx['vendors'][v]}; sync it first")
        else:
            issues.append(("0531", f"vendor_ref {v} is not in Vista and not defined in the batch"))
            _log(log, rid, "vendor reference", False, f"{v} not found in Vista or batch")

    if rtype == "ap_invoice" and record.get("subcontract_ref"):
        s = record["subcontract_ref"]
        if s in vista["subcontracts"]:
            _log(log, rid, "subcontract reference", True, f"{s} exists in Vista")
        elif s in idx["subcontracts"]:
            parents.append(s)
            _log(log, rid, "subcontract reference", True, f"{s} is defined in the batch; sync it first")
        else:
            issues.append(("0508", f"subcontract_ref {s} is not in Vista and not defined in the batch"))
            _log(log, rid, "subcontract reference", False, f"{s} not found in Vista or batch")

    if rtype == "ap_payment":
        a = record["ap_invoice_ref"]
        if a in vista["ap_invoices"]:
            _log(log, rid, "AP invoice reference", True, f"{a} exists in Vista")
        elif a in idx["ap_invoices"]:
            parents.append(a)
            _log(log, rid, "AP invoice reference", True, f"{a} is defined in the batch; sync it first")
        else:
            issues.append(("0504", f"ap_invoice_ref {a} is not in Vista and not defined in the batch"))
            _log(log, rid, "AP invoice reference", False, f"{a} not found in Vista or batch")

    if rtype == "timecard":
        e = record["employee_ref"]
        if e in vista["employees"]:
            _log(log, rid, "employee reference", True, f"{e} exists in Vista")
        elif e in idx["employees"]:
            parents.append(idx["employees"][e])
            _log(log, rid, "employee reference", True, f"{e} is defined in batch record {idx['employees'][e]}; sync it first")
        else:
            issues.append(("0530", f"employee_ref {e} is not in Vista and not defined in the batch"))
            _log(log, rid, "employee reference", False, f"{e} not found in Vista or batch")

    if rtype == "ar_invoice":
        has_lines = bool(record.get("lines"))
        if not has_lines:
            issues.append(("0505", "AR invoice has no line items"))
        _log(log, rid, "AR line items present", has_lines, f"{len(record.get('lines', []))} line item(s)")

    for field, code in record_codes(record):
        match_type, matched = code_matches(code, vista["phase_codes"], n)
        if match_type == "exact":
            _log(log, rid, f"cost code ({field})", True, f"{code} fully matches a Vista phase code")
        elif match_type == "partial" and len(matched) == 1:
            _log(log, rid, f"cost code ({field})", True,
                 f"{code} matches the first {n} characters of exactly one Vista code ({matched[0]})")
        elif match_type == "partial":
            issues.append(("ADV-CODE", f"{field} {code} matches the first {n} characters of {', '.join(matched)}"))
            _log(log, rid, f"cost code ({field})", False,
                 f"{code} matches the first {n} characters of {len(matched)} Vista codes ({', '.join(matched)}); target is ambiguous")
        else:
            batch_type, batch_match = code_matches(code, list(idx["codes"]), n)
            if batch_type != "none":
                parent = idx["codes"][batch_match[0]]
                parents.append(parent)
                _log(log, rid, f"cost code ({field})", True, f"{code} is defined in batch record {parent}; sync it first")
            else:
                issues.append(("0509", f"{field} {code} has no full or first-{n}-character match in Vista or the batch"))
                _log(log, rid, f"cost code ({field})", False, f"{code} not found in Vista or batch")

    for field, ctype in record_cost_types(record):
        ok = ctype in vista["cost_types"]
        if not ok:
            issues.append(("0529", f"{field} {ctype} is not in Vista"))
        _log(log, rid, f"cost type ({field})", ok, f"{ctype} {'exists' if ok else 'does not exist'} in Vista")

    if rtype == "budget_line":
        uom = record.get("uom", "")
        if not uom:
            issues.append(("0563", "uom is blank"))
            _log(log, rid, "unit of measure present", False, "uom is blank")
        else:
            ok = uom in vista["units_of_measure"]
            if not ok:
                issues.append(("UOM-NS", f"uom {uom} is not in Vista HQ Units of Measure"))
            _log(log, rid, "unit of measure in Vista", ok, f"{uom} {'exists' if ok else 'does not exist'} in Vista")
        job = vista["jobs"].get(record["job_id"], {})
        if job.get("locked"):
            ok = record["cost_code"] in job.get("assigned_phases", [])
            if not ok:
                issues.append(("0565", f"job {record['job_id']} has locked phases and {record['cost_code']} is not assigned"))
            _log(log, rid, "locked job phases", ok,
                 f"job {record['job_id']} is locked; assigned phases: {', '.join(job['assigned_phases'])}")

    desc = record.get("description")
    if desc and rtype in ("ap_invoice", "ar_invoice"):
        numbers = FOUR_DIGIT.findall(desc)
        if numbers:
            candidates.append({"record_id": rid, "code": "ADV-JOB", "trigger": f"4-digit number(s) in description: {', '.join(numbers)}"})
            _log(log, rid, "job reference candidate", True, f"description contains {', '.join(numbers)}; sent to review")
        amounts = DOLLAR_AMOUNT.findall(desc)
        if amounts:
            candidates.append({"record_id": rid, "code": "ADV-AMT", "trigger": f"dollar amount(s) in description: {', '.join(amounts)}"})
            _log(log, rid, "amount candidate", True, f"description contains {', '.join(amounts)}; sent to review")

    return issues, parents, candidates


def run(records, vista):
    idx = _index(records)
    log, findings, parents_of, candidates = [], {}, {}, []
    for record in sorted(records, key=lambda r: r["arrival_index"]):
        issues, parents, cands = check_record(record, vista, idx, log)
        findings[record["id"]] = issues
        parents_of[record["id"]] = parents
        candidates.extend(cands)

    hard = {rid for rid, iss in findings.items() if any(not c.startswith("ADV") for c, _ in iss)}

    def roots(rid, seen=None):
        seen = seen or set()
        found = []
        for p in parents_of.get(rid, []):
            if p in seen:
                continue
            seen.add(p)
            if p in hard:
                found.append(p)
            found.extend(roots(p, seen))
        return sorted(set(found))

    blocked = {rid: roots(rid) for rid in findings if roots(rid)}

    # Sync plan: Kahn topological sort over records with no hard issue and not blocked.
    eligible = [r for r in sorted(records, key=lambda r: r["arrival_index"])
                if r["id"] not in hard and r["id"] not in blocked]
    eligible_ids = {r["id"] for r in eligible}
    remaining = {r["id"]: {p for p in parents_of[r["id"]] if p in eligible_ids} for r in eligible}
    plan = []
    while remaining:
        ready = [rid for rid in (r["id"] for r in eligible) if rid in remaining and not remaining[rid]]
        if not ready:
            break  # cycle; leftover records are reported as unplanned
        for rid in ready:
            plan.append(rid)
            del remaining[rid]
        for deps in remaining.values():
            deps.difference_update(ready)

    advisory = {rid for rid, iss in findings.items() if any(c.startswith("ADV") for c, _ in iss)}
    issue_rows = [{"record_id": rid, "code": c, "detail": d}
                  for rid, iss in findings.items() for c, d in iss]
    return {
        "check_log": log,
        "issues": issue_rows,
        "hard_issue_records": sorted(hard),
        "blocked": blocked,
        "parents": parents_of,
        "candidates": candidates,
        "sync_plan": plan,
        "advisory_records": sorted(advisory),
        "unplanned": sorted(remaining),
    }
