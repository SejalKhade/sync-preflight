import json
import types

from preflight import baseline_sync, data_generator, evaluation, hallucination_guard, pipeline, preflight
from preflight.checks import code_matches, parse_amount


def _data():
    return data_generator.generate(seed=7, arrival="export")


# ---------- helpers ----------
def test_parse_amount_handles_strings():
    assert str(parse_amount("$12,500.00")) == "12500.00"
    assert parse_amount("") is None
    assert parse_amount("abc") is None


def test_code_matches_follows_documented_rule():
    codes = ["01-100", "01-110", "02-100"]
    assert code_matches("01-100", codes, 4) == ("exact", ["01-100"])
    assert code_matches("02-150", codes, 4) == ("partial", ["02-100"])
    assert code_matches("01-150", codes, 4) == ("partial", ["01-100", "01-110"])
    assert code_matches("09-900", codes, 4) == ("none", [])


# ---------- ground truth integrity ----------
def test_ground_truth_references_real_records():
    records, _, truth = _data()
    ids = {r["id"] for r in records}
    assert all(t["record_id"] in ids for t in truth)
    assert len(truth) == len({(t["record_id"], t["code"]) for t in truth})


# ---------- Pipeline A ----------
def test_baseline_eventually_syncs_everything():
    records, vista, truth = _data()
    result = baseline_sync.run(records, vista, truth)
    assert result["unsynced"] == []
    assert result["round_count"] > 1


def test_baseline_noise_is_fully_explained():
    records, vista, truth = _data()
    result = baseline_sync.run(records, vista, truth)
    labeled = baseline_sync.classify_noise(result["all_errors"], records, truth)
    assert not [e for e in labeled if e["classification"] == "unexplained"]


def test_baseline_never_reports_advisory_issues():
    records, vista, truth = _data()
    result = baseline_sync.run(records, vista, truth)
    assert not [e for e in result["all_errors"] if e["code"].startswith("ADV")]


# ---------- Pipeline B ----------
def test_preflight_finds_every_documented_issue():
    records, vista, truth = _data()
    found = {(i["record_id"], i["code"]) for i in preflight.run(records, vista)["issues"]}
    documented = {(t["record_id"], t["code"]) for t in truth if not t["code"].startswith("ADV")}
    assert documented <= found


def test_preflight_reports_no_order_noise():
    records, vista, truth = _data()
    issues = {(i["record_id"], i["code"]) for i in preflight.run(records, vista)["issues"]}
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    assert issues <= truth_keys


def test_blocked_records_point_to_root_cause():
    records, vista, _ = _data()
    blocked = preflight.run(records, vista)["blocked"]
    assert blocked["APP-3002"] == ["API-2004", "SC-1004"]


def test_sync_plan_respects_dependencies():
    records, vista, _ = _data()
    result = preflight.run(records, vista)
    position = {rid: i for i, rid in enumerate(result["sync_plan"])}
    for rid in result["sync_plan"]:
        for parent in result["parents"][rid]:
            assert position[parent] < position[rid]


def test_planned_sync_completes_in_one_round():
    result = pipeline.run_all(seed=7)
    assert result["plan_check"]["round_count"] == 1
    assert result["plan_check"]["total_error_messages"] == 0


def test_results_hold_for_random_arrival_order():
    for seed in (1, 2, 3):
        result = pipeline.run_all(seed=seed, arrival="random")
        assert result["plan_check"]["total_error_messages"] == 0
        assert result["scores"]["B_rules"]["recall"] == 1.0


# ---------- evaluation ----------
def test_evaluation_math():
    records, _, truth = _data()
    truth_keys = {(t["record_id"], t["code"]) for t in truth}
    preds = set(list(truth_keys)[:5]) | {("BL-5001", "0563")}
    s = evaluation.evaluate("x", preds, truth, records)
    assert len(s["tp"]) == 5 and len(s["fp"]) == 1
    assert abs(s["precision"] - 5 / 6) < 1e-9
    assert abs(s["recall"] - 5 / len(truth_keys)) < 1e-9
    assert s["fp_records"] == ["BL-5001"]


# ---------- hallucination guard ----------
def _review(record, payload):
    return {"record_view": {k: record[k] for k in ("id", "job_id", "amount", "description") if k in record},
            "parsed": payload, "parse_error": None, "api_error": None}


def _record(rid):
    return next(r for r in _data()[0] if r["id"] == rid)


def test_guard_accepts_grounded_issue():
    rec = _record("API-2002")
    cand = {"record_id": "API-2002", "code": "ADV-JOB"}
    payload = {"candidate_id": "API-2002:ADV-JOB", "verdict": "issue",
               "reason": "Description says job 2052 but job_id is 2047.",
               "evidence": [{"field": "description", "quote": "billed under job 2052"},
                            {"field": "job_id", "quote": "2047"}]}
    assert hallucination_guard.verify(_review(rec, payload), cand)["status"] == "verified"


def test_guard_rejects_fabricated_quote():
    rec = _record("API-2002")
    cand = {"record_id": "API-2002", "code": "ADV-JOB"}
    payload = {"candidate_id": "API-2002:ADV-JOB", "verdict": "issue", "reason": "Mismatch.",
               "evidence": [{"field": "description", "quote": "billed under job 2099"}]}
    result = hallucination_guard.verify(_review(rec, payload), cand)
    assert result["status"] == "unsupported claim"


def test_guard_rejects_invented_number():
    rec = _record("API-2012")
    cand = {"record_id": "API-2012", "code": "ADV-AMT"}
    payload = {"candidate_id": "API-2012:ADV-AMT", "verdict": "issue",
               "reason": "Total due is 4,300.00 but the amount is 3,900.00.",
               "evidence": [{"field": "description", "quote": "total due $4,300.00"}]}
    result = hallucination_guard.verify(_review(rec, payload), cand)
    failed = [c["check"] for c in result["checks"] if not c["passed"]]
    assert "G5 numbers" in failed


def test_guard_rejects_unsupported_issue_verdict():
    rec = _record("API-2001")
    cand = {"record_id": "API-2001", "code": "ADV-JOB"}
    payload = {"candidate_id": "API-2001:ADV-JOB", "verdict": "issue", "reason": "Job mismatch.",
               "evidence": [{"field": "description", "quote": "Job 2041"}]}
    failed = [c["check"] for c in hallucination_guard.verify(_review(rec, payload), cand)["checks"] if not c["passed"]]
    assert "G6 support" in failed


def test_rejected_answer_falls_back_to_flag(monkeypatch):
    def create(**kw):
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="not json")], usage=None)
    client = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
    monkeypatch.setattr(pipeline.llm_reviewer, "make_client", lambda key: client)
    result = pipeline.run_all(seed=7, api_key="sk-secret-123", model="test-model", use_claude=True)
    assert all(d["final_flag"] for d in result["decisions"])
    assert result["scores"]["B_claude"]["fp"] == result["scores"]["B_rules"]["fp"]
    assert "sk-secret-123" not in json.dumps(result, default=str)  # the key is never stored in results
