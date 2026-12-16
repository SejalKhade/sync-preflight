"""Executable version of TEST_PLAN.md. Each test name starts with its case ID."""

import json
import types

import pytest

from preflight import pipeline


@pytest.fixture(scope="module")
def run():
    return pipeline.run_all(seed=7, arrival="export")


def issues(run):
    return {(i["record_id"], i["code"]) for i in run["preflight"]["issues"]}


def plan_pos(run):
    return {rid: i for i, rid in enumerate(run["preflight"]["sync_plan"])}


def test_TC01_vendor_missing_everywhere_is_blocked(run):
    assert ("SC-1004", "0531") in issues(run)
    assert "SC-1004" not in run["preflight"]["sync_plan"]


def test_TC02_vendor_defined_later_in_batch_is_ordered_not_reported(run):
    assert not any(r == "SC-1001" for r, _ in issues(run))
    assert plan_pos(run)["PV-01"] < plan_pos(run)["SC-1001"]


def test_TC03_subcontract_missing_everywhere_is_blocked(run):
    assert ("API-2005", "0508") in issues(run)


def test_TC04_subcontract_defined_in_batch_is_ordered(run):
    assert not any(r == "API-2003" and c == "0508" for r, c in issues(run))
    assert plan_pos(run)["SC-1003"] < plan_pos(run)["API-2003"]


def test_TC05_cost_code_with_no_match_is_blocked(run):
    assert ("API-2006", "0509") in issues(run)


def test_TC06_cost_code_defined_in_batch_is_ordered(run):
    assert plan_pos(run)["CC-01"] < plan_pos(run)["BL-5002"]


def test_TC07_unique_partial_code_match_passes(run):
    assert not any(r == "BL-5011" for r, _ in issues(run))


def test_TC08_ambiguous_partial_code_match_is_flagged(run):
    assert ("BL-5010", "ADV-CODE") in issues(run)


def test_TC09_unknown_cost_type_is_blocked(run):
    assert ("API-2008", "0529") in issues(run)


def test_TC10_payment_for_missing_invoice_is_blocked(run):
    assert ("APP-3004", "0504") in issues(run)


def test_TC11_cascade_reports_root_cause_only(run):
    assert run["preflight"]["blocked"]["APP-3002"] == ["API-2004", "SC-1004"]
    assert not any(r == "APP-3002" for r, _ in issues(run))


def test_TC12_ar_invoice_without_lines_is_blocked(run):
    assert ("ARI-4002", "0505") in issues(run)


def test_TC13_blank_unit_of_measure_is_blocked(run):
    assert ("BL-5003", "0563") in issues(run)


def test_TC14_unit_of_measure_missing_in_vista_is_blocked(run):
    assert ("BL-5005", "UOM-NS") in issues(run)


def test_TC15_locked_phase_is_blocked(run):
    assert ("BL-5007", "0565") in issues(run)


def test_TC16_all_issues_on_one_record_found_in_one_pass(run):
    assert {("BL-5009", "0563"), ("BL-5009", "0565")} <= issues(run)


def test_TC17_po_number_is_sent_to_review_not_auto_flagged_as_issue(run):
    cands = {(c["record_id"], c["code"]) for c in run["preflight"]["candidates"]}
    assert ("API-2003", "ADV-JOB") in cands
    assert ("API-2003", "ADV-JOB") not in {(t["record_id"], t["code"]) for t in run["truth"]}


def test_TC18_retainage_amount_is_sent_to_review_not_auto_flagged_as_issue(run):
    cands = {(c["record_id"], c["code"]) for c in run["preflight"]["candidates"]}
    assert ("API-2010", "ADV-AMT") in cands
    assert ("API-2010", "ADV-AMT") not in {(t["record_id"], t["code"]) for t in run["truth"]}


def test_TC19_planned_sync_completes_in_one_round(run):
    assert run["plan_check"]["round_count"] == 1
    assert run["plan_check"]["total_error_messages"] == 0


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_TC20_result_holds_for_random_arrival_order(seed):
    r = pipeline.run_all(seed=seed, arrival="random")
    assert r["plan_check"]["total_error_messages"] == 0
    assert r["scores"]["B_rules"]["recall"] == 1.0


def test_TC21_rejected_model_answer_never_clears_a_flag(monkeypatch):
    def create(**kw):
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="not json")], usage=None)
    monkeypatch.setattr(pipeline.llm_reviewer, "make_client",
                        lambda key: types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
    r = pipeline.run_all(seed=7, api_key="sk-plan-test", model="m", use_claude=True)
    assert r["decisions"] and all(d["final_flag"] for d in r["decisions"])


def test_TC22_api_key_is_never_stored_in_results(monkeypatch):
    def create(**kw):
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="{}")], usage=None)
    monkeypatch.setattr(pipeline.llm_reviewer, "make_client",
                        lambda key: types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
    r = pipeline.run_all(seed=7, api_key="sk-plan-secret-999", model="m", use_claude=True)
    assert "sk-plan-secret-999" not in json.dumps(r, default=str)


def test_TC23_employee_missing_everywhere_is_blocked(run):
    assert ("TC-6003", "0530") in issues(run)
    assert "TC-6003" not in run["preflight"]["sync_plan"]


def test_TC24_employee_defined_in_batch_is_ordered_not_reported(run):
    assert not any(r == "TC-6002" and c == "0530" for r, c in issues(run))
    assert plan_pos(run)["EMP-01"] < plan_pos(run)["TC-6002"]
