"""Runs both pipelines end to end and returns everything the dashboard shows."""

from . import baseline_sync, data_generator, evaluation, hallucination_guard, llm_reviewer, preflight
from .error_catalog import LLM_REVIEWED_CODES


def _full_order(records, parents_of):
    """Dependency order over ALL records (used after fixes are applied)."""
    ordered, placed = [], set()
    pending = sorted(records, key=lambda r: r["arrival_index"])
    while pending:
        progressed = False
        for r in list(pending):
            if all(p in placed for p in parents_of.get(r["id"], [])):
                ordered.append(r["id"])
                placed.add(r["id"])
                pending.remove(r)
                progressed = True
        if not progressed:
            ordered.extend(r["id"] for r in pending)
            break
    return ordered


def run_all(seed=7, arrival="export", api_key=None, model=None, use_claude=False, progress=None):
    records, vista, truth = data_generator.generate(seed=seed, arrival=arrival)
    by_id = {r["id"]: r for r in records}

    # ---------- Pipeline A: naive sync ----------
    base = baseline_sync.run(records, vista, truth)
    first_pass = baseline_sync.classify_noise(base["first_pass_errors"], records, truth)
    all_rounds = baseline_sync.classify_noise(base["all_errors"], records, truth)
    pred_a = {(e["record_id"], e["code"]) for e in base["first_pass_errors"]}

    # ---------- Pipeline B stage 1: rules ----------
    pre = preflight.run(records, vista)
    rule_preds = {(i["record_id"], i["code"]) for i in pre["issues"]}
    cand_keys = {(c["record_id"], c["code"]) for c in pre["candidates"]}
    pred_b_rules = rule_preds | cand_keys

    # ---------- Pipeline B stage 2: Claude review ----------
    reviews, decisions, claude_status = [], [], "not run"
    if use_claude and api_key:
        client = llm_reviewer.make_client(api_key)
        claude_status = "completed"
        cands = [c for c in pre["candidates"] if c["code"] in LLM_REVIEWED_CODES]
        for i, cand in enumerate(cands, start=1):
            if progress:
                progress(i, len(cands), f"{cand['record_id']}:{cand['code']}")
            review = llm_reviewer.review_candidate(client, model, cand, by_id[cand["record_id"]])
            guard = hallucination_guard.verify(review, cand)
            keep = guard["verdict"] == "issue" if guard["status"] == "verified" else True
            reviews.append({**review, "guard": guard, "trigger": cand["trigger"]})
            decisions.append({"record_id": cand["record_id"], "code": cand["code"], "status": guard["status"],
                              "verdict": guard["verdict"], "final_flag": keep,
                              "basis": "Claude verdict (verified)" if guard["status"] == "verified"
                              else "fallback to rule flag (Claude output rejected)"})
            if llm_reviewer.is_fatal(review.get("api_error")):
                claude_status = f"stopped after call {i}: {review['api_error']}"
                break
    elif use_claude:
        claude_status = "skipped: no API key provided"

    pred_b_claude = None
    if decisions:
        dropped = {(d["record_id"], d["code"]) for d in decisions if not d["final_flag"]}
        pred_b_claude = pred_b_rules - dropped

    # ---------- Verify the sync plan by re-running the simulator ----------
    hard_fixes = {(i["record_id"], i["code"]) for i in pre["issues"] if not i["code"].startswith("ADV")}
    order = _full_order(records, pre["parents"])
    plan_check = baseline_sync.run(records, vista, truth, order=order, prefixed=hard_fixes)

    # ---------- Score ----------
    scores = {
        "A": evaluation.evaluate("A: naive sync (first pass)", pred_a, truth, records),
        "B_rules": evaluation.evaluate("B: pre-flight rules only", pred_b_rules, truth, records),
    }
    if pred_b_claude is not None:
        scores["B_claude"] = evaluation.evaluate("B: pre-flight rules + Claude review", pred_b_claude, truth, records)

    hall = None
    if reviews:
        statuses = [r["guard"]["status"] for r in reviews]
        failed_checks = {}
        for r in reviews:
            for c in r["guard"]["checks"]:
                if not c["passed"]:
                    failed_checks[c["check"]] = failed_checks.get(c["check"], 0) + 1
        hall = {
            "calls": len(reviews),
            "verified": statuses.count("verified"),
            "unsupported": statuses.count("unsupported claim"),
            "invalid": statuses.count("invalid output"),
            "failed_checks": failed_checks,
            "input_tokens": sum(r["input_tokens"] or 0 for r in reviews),
            "output_tokens": sum(r["output_tokens"] or 0 for r in reviews),
            "accuracy": evaluation.llm_decision_accuracy(decisions, truth),
        }

    return {
        "config": {"seed": seed, "arrival": arrival, "model": model if use_claude and api_key else None},
        "records": records, "vista": vista, "truth": truth,
        "baseline": base, "baseline_first_pass": first_pass, "baseline_all_rounds": all_rounds,
        "baseline_assumptions": baseline_sync.ASSUMPTIONS,
        "preflight": pre, "reviews": reviews, "decisions": decisions, "claude_status": claude_status,
        "plan_check": plan_check, "plan_order": order, "hard_fixes": sorted(hard_fixes),
        "scores": scores, "hallucination": hall,
    }
