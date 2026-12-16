"""Scoring. Every metric is computed from explicit sets so it can be shown and traced.

Issue-level (unit = one (record_id, code) pair):
    TP = predicted and in ground truth
    FP = predicted but not in ground truth
    FN = in ground truth but not predicted
    precision = TP / (TP + FP)
    recall    = TP / (TP + FN)
    F1        = 2 * precision * recall / (precision + recall)

Record-level (unit = one record; needed for a false positive rate, because a
rate needs a set of true negatives):
    a record is "truly at issue" if it has at least one ground-truth issue
    a record is "flagged" if it has at least one prediction
    FPR = flagged clean records / all clean records
"""

from .error_catalog import CATALOG


def _ratio(num, den):
    return num / den if den else 0.0


def evaluate(name, predictions, truth, records):
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    pred_keys = set(predictions)
    tp, fp, fn = pred_keys & truth_keys, pred_keys - truth_keys, truth_keys - pred_keys
    precision = _ratio(len(tp), len(tp) + len(fp))
    recall = _ratio(len(tp), len(tp) + len(fn))
    f1 = _ratio(2 * precision * recall, precision + recall)

    all_ids = {r["id"] for r in records}
    issue_ids = {rid for rid, _ in truth_keys}
    clean_ids = all_ids - issue_ids
    flagged = {rid for rid, _ in pred_keys}
    fp_records = flagged & clean_ids
    tn_records = clean_ids - flagged
    fpr = _ratio(len(fp_records), len(clean_ids))

    per_code = []
    for code in CATALOG:
        t = {k for k in truth_keys if k[1] == code}
        p = {k for k in pred_keys if k[1] == code}
        if not t and not p:
            continue
        per_code.append({"code": code, "message": CATALOG[code]["message"],
                         "origin": CATALOG[code]["origin"], "in_truth": len(t), "predicted": len(p),
                         "tp": len(t & p), "fp": len(p - t), "fn": len(t - p),
                         "recall": _ratio(len(t & p), len(t))})

    return {
        "name": name,
        "tp": sorted(tp), "fp": sorted(fp), "fn": sorted(fn),
        "precision": precision, "recall": recall, "f1": f1,
        "records_total": len(all_ids), "records_with_issue": len(issue_ids),
        "records_clean": len(clean_ids), "records_flagged": len(flagged),
        "fp_records": sorted(fp_records), "tn_records": len(tn_records), "fpr": fpr,
        "per_code": per_code,
        "formulas": {
            "precision": f"TP / (TP + FP) = {len(tp)} / ({len(tp)} + {len(fp)}) = {precision:.3f}",
            "recall": f"TP / (TP + FN) = {len(tp)} / ({len(tp)} + {len(fn)}) = {recall:.3f}",
            "f1": f"2 x P x R / (P + R) = 2 x {precision:.3f} x {recall:.3f} / ({precision:.3f} + {recall:.3f}) = {f1:.3f}",
            "fpr": f"flagged clean records / clean records = {len(fp_records)} / {len(clean_ids)} = {fpr:.3f}",
        },
    }


def llm_decision_accuracy(decisions, truth):
    """Score Claude's verdicts (only the verified ones) against ground truth."""
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    rows, correct, scored = [], 0, 0
    for d in decisions:
        actual = (d["record_id"], d["code"]) in truth_keys
        row = {**d, "ground_truth": "issue" if actual else "not_issue"}
        if d["status"] == "verified":
            scored += 1
            row["correct"] = (d["verdict"] == "issue") == actual
            correct += row["correct"]
        else:
            row["correct"] = None
        rows.append(row)
    return {"rows": rows, "scored": scored, "correct": correct, "accuracy": _ratio(correct, scored)}
