"""Pipeline B, stage 2: Claude reviews free-text candidates.

Why an LLM here: the ADV-JOB and ADV-AMT checks depend on reading a free-text
description ("billed under job 2052", "retainage of $1,200 withheld from gross
billing of $12,000"). The rule stage finds candidates with a wide filter; Claude
decides whether each candidate is a real contradiction.

Claude never computes metrics, never sees ground truth, and every answer goes
through hallucination_guard.verify() before it is used.

The API key is passed in from the dashboard at run time. It is never written to
disk, logged, or included in results.
"""

import json
import time

SYSTEM_PROMPT = (
    "You review one construction accounting record before it syncs from Procore to "
    "Viewpoint Vista. You answer one narrow question: does the free-text description "
    "contradict the record's structured fields for the check described? Use only the "
    "record provided. Do not use outside knowledge, do not guess, and do not state any "
    "value that is not written in the record. Respond with a single JSON object and "
    "nothing else."
)

CHECK_RULES = {
    "ADV-JOB": (
        'Return "issue" only if the description explicitly identifies a job number '
        '(for example "Job 2052" or "job #2041") that is different from the record\'s '
        "job_id. Numbers that are PO numbers, pay application numbers, invoice numbers, "
        "addresses, or dates are not job references. If the description's job number "
        'equals job_id, or no job number is identified, return "not_issue".'
    ),
    "ADV-AMT": (
        'Return "issue" only if the description states the billed total (gross billing, '
        "invoice total, total due, or amount due) as a dollar value different from the "
        "record's amount field. Dollar values that describe something else, such as "
        'retainage withheld, are not the billed total. If the stated total equals amount, '
        'return "not_issue". Compare numerically: "$9,750.00" equals "9,750.00".'
    ),
}

REVIEW_FIELDS = ["id", "type", "job_id", "amount", "retainage_amount", "description"]


def review_view(record):
    """The exact subset of the record that Claude sees."""
    return {k: record[k] for k in REVIEW_FIELDS if k in record and record[k] is not None}


def build_prompt(candidate, record):
    view = review_view(record)
    cid = f"{candidate['record_id']}:{candidate['code']}"
    return (
        f"Check: {candidate['code']}\n"
        f"Rule: {CHECK_RULES[candidate['code']]}\n\n"
        f"Record:\n{json.dumps(view, indent=2)}\n\n"
        "Respond with this JSON object only:\n"
        "{\n"
        f'  "candidate_id": "{cid}",\n'
        '  "verdict": "issue" or "not_issue",\n'
        '  "reason": "one or two sentences that cite only values written in the record",\n'
        '  "evidence": [\n'
        '    {"field": "<field name from the record>", "quote": "<text copied exactly from that field>"}\n'
        "  ]\n"
        "}\n"
        "Every quote must be copied character for character from the named field. "
        "Include at least one quote from description and one from the structured "
        "field you compared it with."
    )


def _extract_json(text):
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None, "no JSON object found in response"
    try:
        return json.loads(text[start:end + 1]), None
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc.msg}"


def review_candidate(client, model, candidate, record):
    """Call Claude for one candidate. Returns a dict with prompt, raw text, parsed JSON."""
    prompt = build_prompt(candidate, record)
    result = {"candidate_id": f"{candidate['record_id']}:{candidate['code']}", "record_id": candidate["record_id"],
              "code": candidate["code"], "model": model, "system_prompt": SYSTEM_PROMPT, "prompt": prompt,
              "record_view": review_view(record), "raw_response": None, "parsed": None,
              "parse_error": None, "api_error": None, "input_tokens": None,
              "output_tokens": None, "latency_s": None}
    started = time.time()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=500,
            temperature=0,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as exc:  # surfaced in the dashboard, never swallowed silently
        result["api_error"] = f"{type(exc).__name__}: {exc}"
        result["latency_s"] = round(time.time() - started, 2)
        return result
    result["latency_s"] = round(time.time() - started, 2)
    text = "".join(getattr(block, "text", "") for block in response.content)
    result["raw_response"] = text
    usage = getattr(response, "usage", None)
    if usage is not None:
        result["input_tokens"] = getattr(usage, "input_tokens", None)
        result["output_tokens"] = getattr(usage, "output_tokens", None)
    result["parsed"], result["parse_error"] = _extract_json(text)
    return result


def make_client(api_key):
    import anthropic  # imported here so the rest of the project runs without the SDK
    return anthropic.Anthropic(api_key=api_key)


def is_fatal(error_text):
    """Errors that make further calls pointless (bad key, no access to model)."""
    if not error_text:
        return False
    fatal = ("AuthenticationError", "PermissionDeniedError", "NotFoundError")
    return error_text.startswith(fatal)
