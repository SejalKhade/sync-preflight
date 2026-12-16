"""Hallucination guard: verify every Claude answer against the record before use.

Each answer is checked deterministically. If any check fails, the answer is
rejected and the pipeline falls back to the rule-stage result (the candidate stays
flagged for human review). Rejections are counted and shown in the dashboard.

Checks
  G1 format       Response is valid JSON with candidate_id, verdict, reason, evidence;
                  verdict is "issue" or "not_issue".
  G2 identity     candidate_id matches the candidate that was sent.
  G3 fields       Every evidence field exists in the record Claude was shown.
  G4 verbatim     Every quote appears character for character in its field.
  G5 numbers      Every number in the reason appears somewhere in the record.
  G6 support      An "issue" verdict is backed by its own quotes: the quoted
                  description contains a job number different from job_id (ADV-JOB),
                  or a dollar amount different from amount (ADV-AMT).
  G7 coverage     At least one quote comes from the description.

G1 and G2 failures are "invalid output". G3 to G7 failures are "unsupported
claims", which is what this project counts as hallucination.

Limitation: a "not_issue" verdict cannot be disproved from its quotes alone, so
G6 checks only "issue" verdicts. Wrong "not_issue" verdicts are caught by the
Evaluation tab, which scores every decision against ground truth.
"""

import re
from decimal import Decimal, InvalidOperation

from .checks import DOLLAR_AMOUNT, FOUR_DIGIT, parse_amount

NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?")


def _numbers(text):
    values = set()
    for token in NUMBER.findall(str(text)):
        cleaned = token.replace("$", "").replace(",", "").rstrip(".")
        try:
            values.add(Decimal(cleaned))
        except InvalidOperation:
            continue
    return values


def _check(name, passed, detail, category):
    return {"check": name, "passed": bool(passed), "detail": detail, "category": category}


def verify(review, candidate):
    record = review["record_view"]
    expected_id = f"{candidate['record_id']}:{candidate['code']}"
    checks = []

    if review.get("api_error"):
        checks.append(_check("G1 format", False, f"API call failed: {review['api_error']}", "invalid output"))
        return _summary(checks)

    data = review.get("parsed")
    required = {"candidate_id", "verdict", "reason", "evidence"}
    if data is None:
        checks.append(_check("G1 format", False, review.get("parse_error") or "no JSON", "invalid output"))
        return _summary(checks)
    missing = required - set(data)
    verdict_ok = data.get("verdict") in ("issue", "not_issue")
    evidence = data.get("evidence") if isinstance(data.get("evidence"), list) else None
    g1 = not missing and verdict_ok and evidence is not None
    checks.append(_check("G1 format", g1,
                         "valid" if g1 else f"missing keys: {sorted(missing)}; verdict valid: {verdict_ok}; evidence is list: {evidence is not None}",
                         "invalid output"))
    if not g1:
        return _summary(checks)

    checks.append(_check("G2 identity", data["candidate_id"] == expected_id,
                         f"expected {expected_id}, got {data['candidate_id']}", "invalid output"))

    bad_fields = [e.get("field") for e in evidence if e.get("field") not in record]
    checks.append(_check("G3 fields", not bad_fields,
                         "all evidence fields exist" if not bad_fields else f"fields not in record: {bad_fields}",
                         "unsupported claim"))

    not_verbatim = [e for e in evidence
                    if e.get("field") in record and str(e.get("quote", "")) not in str(record[e["field"]])]
    checks.append(_check("G4 verbatim", not not_verbatim,
                         "all quotes found verbatim" if not not_verbatim
                         else "not found: " + "; ".join(f"{e['field']}: \"{e.get('quote')}\"" for e in not_verbatim),
                         "unsupported claim"))

    record_numbers = set()
    for value in record.values():
        record_numbers |= _numbers(value)
    reason_numbers = _numbers(data.get("reason", ""))
    unsupported = sorted(str(n) for n in reason_numbers - record_numbers)
    checks.append(_check("G5 numbers", not unsupported,
                         "all numbers in reason appear in the record" if not unsupported
                         else f"numbers not in record: {unsupported}", "unsupported claim"))

    desc_quotes = [str(e.get("quote", "")) for e in evidence if e.get("field") == "description"]
    checks.append(_check("G7 coverage", bool(desc_quotes),
                         f"{len(desc_quotes)} quote(s) from description", "unsupported claim"))

    if data["verdict"] == "issue":
        if candidate["code"] == "ADV-JOB":
            found = [n for q in desc_quotes for n in FOUR_DIGIT.findall(q) if n != record.get("job_id")]
            checks.append(_check("G6 support", bool(found),
                                 f"quoted job number(s) differing from job_id {record.get('job_id')}: {found}" if found
                                 else f"no quoted number differs from job_id {record.get('job_id')}",
                                 "unsupported claim"))
        else:
            amount = parse_amount(record.get("amount"))
            found = [a for q in desc_quotes for a in DOLLAR_AMOUNT.findall(q) if parse_amount(a) != amount]
            checks.append(_check("G6 support", bool(found),
                                 f"quoted amount(s) differing from amount {record.get('amount')}: {found}" if found
                                 else f"no quoted amount differs from amount {record.get('amount')}",
                                 "unsupported claim"))
    else:
        checks.append(_check("G6 support", True,
                             "not applied: a not_issue verdict cannot be disproved from quotes; scored in Evaluation",
                             "unsupported claim"))

    return _summary(checks, data)


def _summary(checks, data=None):
    failed = [c for c in checks if not c["passed"]]
    if not failed:
        status = "verified"
    elif any(c["category"] == "invalid output" for c in failed):
        status = "invalid output"
    else:
        status = "unsupported claim"
    return {"status": status, "checks": checks, "verdict": data.get("verdict") if data else None,
            "reason": data.get("reason") if data else None,
            "evidence": data.get("evidence") if data else None}
