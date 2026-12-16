"""Small, pure helper functions shared by both pipelines."""

import re
from decimal import Decimal, InvalidOperation


def parse_amount(value):
    """Parse a dollar amount stored as a string, e.g. "12,500.00" or "$12,500.00".

    Returns a Decimal, or None if the string is not a valid amount.
    Agave's public FAQ notes several source systems return dollar amounts as strings.
    """
    if value is None:
        return None
    cleaned = str(value).replace("$", "").replace(",", "").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def code_matches(code, phase_codes, n):
    """Apply the Vista phase code rule from Agave's Procore-Vista FAQ.

    A code is valid if it fully matches a phase code, or matches the first N
    characters of one.

    Returns (match_type, matched_codes):
        ("exact", [code])           full match
        ("partial", [codes...])     no full match, first N characters match these
        ("none", [])                no match
    """
    if code in phase_codes:
        return "exact", [code]
    prefix = code[:n]
    partial = [p for p in phase_codes if p[:n] == prefix]
    if partial:
        return "partial", partial
    return "none", []


def record_codes(record):
    """Cost codes a record references, with where each one came from."""
    if record["type"] == "budget_line":
        return [("cost_code", record["cost_code"])]
    if record["type"] in ("ap_invoice", "ar_invoice"):
        return [(f"lines[{i}].cost_code", line["cost_code"]) for i, line in enumerate(record.get("lines", []))]
    return []


def record_cost_types(record):
    if record["type"] == "budget_line":
        return [("cost_type", record["cost_type"])]
    if record["type"] == "ap_invoice":
        return [(f"lines[{i}].cost_type", line["cost_type"])
                for i, line in enumerate(record.get("lines", [])) if "cost_type" in line]
    return []


FOUR_DIGIT = re.compile(r"\b\d{4}\b")
DOLLAR_AMOUNT = re.compile(r"\$\s?[\d,]+(?:\.\d{2})?")
