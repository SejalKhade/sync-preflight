"""Streamlit dashboard for the Sync Pre-Flight Checker.

Run:  streamlit run app.py

The Anthropic API key is entered in the sidebar at run time. It is held in
memory for the current session only: it is not written to disk, logged, or
included in any downloadable result.
"""

import json

import altair as alt
import pandas as pd
import streamlit as st

from preflight import pipeline
from preflight.error_catalog import CATALOG, LLM_REVIEWED_CODES
from preflight.hallucination_guard import __doc__ as GUARD_DOC

st.set_page_config(page_title="Sync Pre-Flight Checker", layout="wide")

INK, MUTED, BORDER, ACCENT = "#0f172a", "#475569", "#e2e8f0", "#1e3a5f"
SERIES = {"A: naive sync (first pass)": "#94a3b8",
          "B: pre-flight rules only": "#3b6ea5",
          "B: pre-flight rules + Claude review": "#1e3a5f"}

st.markdown(f"""
<style>
  #MainMenu, footer, [data-testid="stToolbar"] {{visibility: hidden;}}
  html, body, [class*="css"] {{font-family: "Inter", -apple-system, "Segoe UI", Roboto, sans-serif;}}
  h1, h2, h3, h4 {{color: {INK}; font-weight: 600; letter-spacing: -0.01em;}}
  .subtle {{color: {MUTED}; font-size: 0.92rem; line-height: 1.5;}}
  .card {{border: 1px solid {BORDER}; border-radius: 6px; padding: 14px 16px; background: #ffffff;}}
  .card .label {{color: {MUTED}; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em;}}
  .card .value {{color: {INK}; font-size: 1.6rem; font-weight: 600; margin-top: 2px;}}
  .card .note {{color: {MUTED}; font-size: 0.8rem; margin-top: 2px;}}
  .formula {{font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 0.85rem;
             background: #f8fafc; border: 1px solid {BORDER}; border-radius: 4px; padding: 6px 10px; margin: 4px 0;}}
  .tag {{display: inline-block; border: 1px solid {BORDER}; border-radius: 3px; padding: 1px 6px;
         font-size: 0.75rem; color: {MUTED}; margin-right: 6px;}}
  .rule {{border-top: 1px solid {BORDER}; margin: 18px 0 12px 0;}}
  [data-testid="stSidebar"] {{background: #f8fafc; border-right: 1px solid {BORDER};}}
</style>
""", unsafe_allow_html=True)


def card(label, value, note=""):
    st.markdown(f'<div class="card"><div class="label">{label}</div><div class="value">{value}</div>'
                f'<div class="note">{note}</div></div>', unsafe_allow_html=True)


def formula(text):
    st.markdown(f'<div class="formula">{text}</div>', unsafe_allow_html=True)


def pct(x):
    return f"{x * 100:.1f}%"


def table(rows, **kwargs):
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, use_container_width=True, **kwargs)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown("### Run configuration")
    arrival_label = st.radio("Record arrival order",
                             ["Grouped by object type (export order)", "Random"],
                             help="Export order lists invoices and payments before the vendors, "
                                  "subcontracts and cost codes they depend on.")
    arrival = "export" if arrival_label.startswith("Grouped") else "random"
    seed = st.number_input("Seed", min_value=0, max_value=10_000, value=7, step=1,
                           help="Controls only the arrival order. The records and planted issues are fixed.")

    st.markdown('<div class="rule"></div>', unsafe_allow_html=True)
    st.markdown("### Claude review stage")
    api_key = st.text_input("Anthropic API key", type="password",
                            help="Used only for this session. Not written to disk, logged, or exported.")
    model_choice = st.selectbox("Model", ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "Custom"])
    model = st.text_input("Custom model ID") if model_choice == "Custom" else model_choice
    use_claude = st.checkbox("Run Claude review", value=True,
                             help="Without a key, Pipeline B runs rules only.")
    st.markdown('<p class="subtle">Claude reviews only the free-text checks (ADV-JOB, ADV-AMT). '
                'One call per candidate, temperature 0.</p>', unsafe_allow_html=True)
    run = st.button("Run pipelines", type="primary", width="stretch")

# ---------------------------------------------------------------- header
st.markdown("## Sync Pre-Flight Checker")
st.markdown('<p class="subtle">Predicts Procore-to-Viewpoint Vista sync errors before a sync runs, and compares that '
            'with discovering them one failed sync at a time. Portfolio prototype built from Agave\'s public sync '
            'documentation on simulated data. Not affiliated with or endorsed by Agave.</p>', unsafe_allow_html=True)

if run:
    if use_claude and api_key and not model:
        st.error("Enter a model ID to run the Claude review.")
        st.stop()
    bar = st.progress(0.0, text="Running pipelines")

    def progress(i, n, label):
        bar.progress(i / n, text=f"Claude review {i} of {n}: {label}")

    st.session_state["results"] = pipeline.run_all(seed=int(seed), arrival=arrival, api_key=api_key or None,
                                                   model=model, use_claude=use_claude, progress=progress)
    bar.empty()

res = st.session_state.get("results")
if res is None:
    st.info("Set the configuration in the sidebar and select Run pipelines. "
            "An API key is optional: without one, Pipeline B runs its rule stage only.")
    st.stop()

scores, base, pre = res["scores"], res["baseline"], res["preflight"]
by_id = {r["id"]: r for r in res["records"]}
truth_keys = {(t["record_id"], t["code"]) for t in res["truth"]}
truth_reason = {(t["record_id"], t["code"]): t["reason"] for t in res["truth"]}

if res["claude_status"] not in ("completed", "not run"):
    st.warning(f"Claude review: {res['claude_status']}")

tabs = st.tabs(["Summary", "Data", "Pipeline A: Naive Sync", "Pipeline B: Pre-Flight",
                "Evaluation", "Hallucination Audit", "Method and Sources"])

# ---------------------------------------------------------------- Summary
with tabs[0]:
    st.markdown("#### Before and after")
    cols = st.columns(len(scores))
    for col, (key, s) in zip(cols, scores.items()):
        with col:
            st.markdown(f"**{s['name']}**")
            c1, c2, c3 = st.columns(3)
            with c1:
                card("Precision", pct(s["precision"]), f"{len(s['tp'])} TP / {len(s['tp']) + len(s['fp'])} flagged")
            with c2:
                card("Recall", pct(s["recall"]), f"{len(s['tp'])} of {len(res['truth'])} issues")
            with c3:
                card("False positive rate", pct(s["fpr"]), f"{len(s['fp_records'])} of {s['records_clean']} clean records")

    st.markdown('<div class="rule"></div>', unsafe_allow_html=True)
    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### Metrics by pipeline")
        rows = []
        for s in scores.values():
            for metric in ("precision", "recall", "fpr"):
                rows.append({"Pipeline": s["name"], "Metric": {"precision": "Precision", "recall": "Recall",
                                                               "fpr": "False positive rate"}[metric],
                             "Value": s[metric]})
        chart = alt.Chart(pd.DataFrame(rows)).mark_bar().encode(
            x=alt.X("Pipeline:N", title=None, axis=alt.Axis(labels=False, ticks=False)),
            y=alt.Y("Value:Q", title=None, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("Pipeline:N", scale=alt.Scale(domain=[s["name"] for s in scores.values()],
                                                          range=[SERIES[s["name"]] for s in scores.values()]),
                            legend=alt.Legend(orient="bottom", title=None, labelLimit=320)),
            column=alt.Column("Metric:N", title=None, header=alt.Header(labelFontWeight="bold")),
            tooltip=["Pipeline", "Metric", alt.Tooltip("Value:Q", format=".1%")],
        ).properties(width=150, height=220).configure_view(stroke=None)
        st.altair_chart(chart)
    with right:
        st.markdown("#### Rounds to a clean sync")
        plan = res["plan_check"]
        rounds_rows = [{"Run": "A: naive sync", "Round": r["round"], "Errors": len(r["errors"])} for r in base["rounds"]]
        rounds_rows += [{"Run": "B: planned sync", "Round": r["round"], "Errors": len(r["errors"])} for r in plan["rounds"]]
        rchart = alt.Chart(pd.DataFrame(rounds_rows)).mark_bar().encode(
            x=alt.X("Round:O"), y=alt.Y("Errors:Q", title="Error messages"),
            color=alt.Color("Run:N", scale=alt.Scale(range=["#94a3b8", ACCENT]),
                            legend=alt.Legend(orient="bottom", title=None)),
            xOffset="Run:N", tooltip=["Run", "Round", "Errors"]).properties(height=220)
        st.altair_chart(rchart, width="stretch")
        c1, c2 = st.columns(2)
        with c1:
            card("Naive sync", f"{base['round_count']} rounds", f"{base['total_error_messages']} error messages")
        with c2:
            card("Planned sync", f"{plan['round_count']} round", f"{plan['total_error_messages']} error messages")

    st.markdown('<div class="rule"></div>', unsafe_allow_html=True)
    st.markdown("#### Read this before quoting these numbers")
    st.markdown(
        "- The data is simulated and the planted issues were written from the same public error list the rules "
        "check. Rule-stage recall of 100% is therefore expected by construction. It shows the checks are wired "
        "correctly, not that they would find 100% of issues in production.\n"
        "- Pipeline A is a simulator of the documented behavior, not a call to Agave's API. Its assumptions are "
        "listed on the Pipeline A tab.\n"
        "- The free-text descriptions are templated. A tuned regular expression could resolve many of them; Claude "
        "is used because real descriptions are open-ended. This comparison likely overstates the gap.")

# ---------------------------------------------------------------- Data
with tabs[1]:
    st.markdown("#### Batch records (simulated Procore export)")
    flat = []
    for r in sorted(res["records"], key=lambda r: r["arrival_index"]):
        flat.append({"arrival": r["arrival_index"], "record_id": r["id"], "type": r["type"],
                     "job_id": r.get("job_id", ""), "vendor_ref": r.get("vendor_ref", r.get("vista_vendor_id", "")),
                     "subcontract_ref": r.get("subcontract_ref") or "", "ap_invoice_ref": r.get("ap_invoice_ref", ""),
                     "cost_codes": ", ".join(l["cost_code"] for l in r.get("lines", [])) or r.get("cost_code", r.get("code", "")),
                     "uom": r.get("uom", ""), "amount": r.get("amount", ""),
                     "description": r.get("description", "")})
    table(flat)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Vista target state (simulated)")
        st.json(res["vista"], expanded=False)
    with c2:
        st.markdown("#### Ground truth: planted issues")
        table(res["truth"])
    st.markdown("#### Check catalog")
    table([{"code": k, "message": v["message"], "origin": v["origin"], "kind": v["kind"],
            "applies_to": v["applies_to"], "source": v["source"] or "", "note": v.get("note", "")}
           for k, v in CATALOG.items()])

# ---------------------------------------------------------------- Pipeline A
with tabs[2]:
    st.markdown("#### Pipeline A: naive one-pass sync, repeated until clean")
    st.markdown('<p class="subtle">Records are attempted in arrival order. Each failure is reported, the user fixes '
                'what was reported, and the batch is resynced.</p>', unsafe_allow_html=True)
    st.markdown("**Simulator assumptions**")
    for a in res["baseline_assumptions"]:
        st.markdown(f"- {a}")
    labeled = pd.DataFrame(res["baseline_all_rounds"])
    st.markdown("**How each reported error is classified**")
    st.markdown("- *planted issue*: matches a ground-truth issue on that record.\n"
                "- *order*: the referenced parent is in the batch with no issue; the child was simply attempted first.\n"
                "- *cascade*: the referenced parent is in the batch but has its own issue.")
    for rd in base["rounds"]:
        with st.expander(f"Round {rd['round']}: attempted {rd['attempted']}, synced {len(rd['synced'])}, "
                         f"errors {len(rd['errors'])}, fixes applied after round {len(rd['fixes_applied'])}",
                         expanded=rd["round"] == 1):
            if rd["errors"]:
                st.dataframe(labeled[labeled["round"] == rd["round"]][
                    ["record_id", "record_type", "code", "detail", "classification", "parent_record"]],
                    hide_index=True, width="stretch")
            else:
                st.markdown("No errors. All remaining records synced.")
    counts = labeled[labeled["round"] == 1]["classification"].value_counts().to_dict() if len(labeled) else {}
    st.markdown("**First-pass result, used as Pipeline A's prediction set**")
    formula(f"reported in round 1 = {len(res['baseline_first_pass'])} errors: "
            + ", ".join(f"{k} {v}" for k, v in counts.items()))

# ---------------------------------------------------------------- Pipeline B
with tabs[3]:
    st.markdown("#### Pipeline B: pre-flight checks, then a planned sync")
    st.markdown("**Step 1. Every check on every record**")
    rid_filter = st.selectbox("Filter by record", ["All"] + [r["id"] for r in sorted(res["records"], key=lambda r: r["arrival_index"])])
    log = pd.DataFrame(pre["check_log"])
    st.dataframe(log if rid_filter == "All" else log[log["record_id"] == rid_filter], hide_index=True, width="stretch")

    st.markdown("**Step 2. Issues found by rules**")
    table([{**i, "in_ground_truth": (i["record_id"], i["code"]) in truth_keys} for i in pre["issues"]])

    st.markdown("**Step 3. Records blocked by a parent's issue (root causes)**")
    if pre["blocked"]:
        table([{"record_id": k, "blocked_by": ", ".join(v),
                "note": "Not counted as a prediction. Clears when the root cause is fixed."}
               for k, v in pre["blocked"].items()])
    else:
        st.markdown("None.")

    st.markdown("**Step 4. Sync plan in dependency order (records with no hard issue and no block)**")
    table([{"position": i + 1, "record_id": rid, "type": by_id[rid]["type"],
            "sync_after": ", ".join(pre["parents"].get(rid, [])),
            "status": "hold for review" if rid in pre["advisory_records"] else "ready"}
           for i, rid in enumerate(pre["sync_plan"])])

    st.markdown("**Step 5. Free-text candidates sent to review**")
    st.markdown('<p class="subtle">The rule stage uses a deliberately wide filter: any 4-digit number (ADV-JOB) or '
                'dollar amount (ADV-AMT) in a description. In rules-only mode every candidate counts as flagged.</p>',
                unsafe_allow_html=True)
    table(pre["candidates"])

    st.markdown("**Step 6. Claude review with verification**")
    if not res["reviews"]:
        st.markdown(f"Not run ({res['claude_status']}).")
    for rv in res["reviews"]:
        g = rv["guard"]
        decision = next(d for d in res["decisions"] if d["record_id"] == rv["record_id"] and d["code"] == rv["code"])
        with st.expander(f"{rv['candidate_id']}  |  status: {g['status']}  |  verdict: {g['verdict']}  |  "
                         f"final: {'flagged' if decision['final_flag'] else 'cleared'}"):
            st.markdown(f"Trigger: {rv['trigger']}")
            st.markdown(f"Basis for final decision: {decision['basis']}")
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("System prompt")
                st.code(rv["system_prompt"], language=None, wrap_lines=True)
                st.markdown("User prompt (includes the exact record fields Claude saw)")
                st.code(rv["prompt"], language=None, wrap_lines=True)
            with c2:
                st.markdown("Raw response")
                st.code(rv["raw_response"] or rv["api_error"] or "", language=None, wrap_lines=True)
                st.markdown("Verification checks")
                table(g["checks"])
                st.markdown(f"Tokens: {rv['input_tokens']} in, {rv['output_tokens']} out. Latency: {rv['latency_s']} s.")

    st.markdown("**Step 7. Verify the plan by re-running the simulator**")
    plan = res["plan_check"]
    st.markdown(f"The Pipeline A simulator was re-run with the {len(res['hard_fixes'])} rule-stage fixes applied "
                f"first and records attempted in dependency order.")
    formula(f"rounds = {plan['round_count']}, error messages = {plan['total_error_messages']}, "
            f"unsynced records = {len(plan['unsynced'])}")
    if plan["all_errors"]:
        table(plan["all_errors"])

# ---------------------------------------------------------------- Evaluation
with tabs[4]:
    st.markdown("#### How each number is calculated")
    st.markdown("Unit for precision and recall: one (record, issue code) pair. Unit for the false positive rate: one "
                "record, because a rate needs true negatives. Pipeline A's predictions are the errors reported in "
                "its first sync attempt, which is the first point a user learns anything.")
    for s in scores.values():
        st.markdown(f"##### {s['name']}")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            card("True positives", len(s["tp"]))
        with c2:
            card("False positives", len(s["fp"]))
        with c3:
            card("False negatives", len(s["fn"]))
        with c4:
            card("Clean records flagged", f"{len(s['fp_records'])} / {s['records_clean']}")
        for k in ("precision", "recall", "f1", "fpr"):
            formula(f"{k.upper() if k != 'f1' else 'F1'}: {s['formulas'][k]}")
        with st.expander("Per-code breakdown and every FP and FN"):
            table(s["per_code"])
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("False positives")
                first = {(e["record_id"], e["code"]): e["classification"] for e in res["baseline_first_pass"]}
                table([{"record_id": r, "code": c,
                        "why_not_an_issue": f"baseline noise: {first[(r, c)]}" if (r, c) in first
                        else "candidate flagged by the wide filter; not a contradiction in ground truth"}
                       for r, c in s["fp"]])
            with c2:
                st.markdown("False negatives")
                table([{"record_id": r, "code": c, "ground_truth_reason": truth_reason[(r, c)]} for r, c in s["fn"]])

    hall = res["hallucination"]
    if hall:
        st.markdown("##### Claude verdicts against ground truth")
        acc = hall["accuracy"]
        formula(f"accuracy of verified verdicts = {acc['correct']} / {acc['scored']} = {pct(acc['accuracy'])}")
        table([{k: r[k] for k in ("record_id", "code", "status", "verdict", "ground_truth", "correct", "final_flag", "basis")}
               for r in acc["rows"]])

# ---------------------------------------------------------------- Hallucination
with tabs[5]:
    st.markdown("#### Hallucination audit")
    hall = res["hallucination"]
    if not hall:
        st.markdown(f"No Claude calls in this run ({res['claude_status']}). Provide an API key to populate this tab.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            card("Calls", hall["calls"])
        with c2:
            card("Verified", hall["verified"], pct(hall["verified"] / hall["calls"]))
        with c3:
            card("Unsupported claims", hall["unsupported"], pct(hall["unsupported"] / hall["calls"]))
        with c4:
            card("Invalid output", hall["invalid"], pct(hall["invalid"] / hall["calls"]))
        formula(f"hallucination rate = unsupported claims / calls = {hall['unsupported']} / {hall['calls']} = "
                f"{pct(hall['unsupported'] / hall['calls'])}")
        st.markdown("**Policy:** an answer that fails any check is not used. The candidate stays flagged for human "
                    "review, exactly as in rules-only mode, so a hallucination can never clear a real issue.")
        st.markdown("**Failed checks**")
        table([{"check": k, "failures": v} for k, v in hall["failed_checks"].items()] or [{"check": "none", "failures": 0}])
        st.markdown("**Every call**")
        table([{"candidate": r["candidate_id"], "status": r["guard"]["status"], "verdict": r["guard"]["verdict"],
                "failed_checks": "; ".join(c["check"] for c in r["guard"]["checks"] if not c["passed"]),
                "input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"]} for r in res["reviews"]])
        formula(f"total tokens: {hall['input_tokens']} input, {hall['output_tokens']} output")
    st.markdown("**Check definitions**")
    st.code(GUARD_DOC.strip(), language=None, wrap_lines=True)

# ---------------------------------------------------------------- Method
with tabs[6]:
    st.markdown("#### What is real and what is simulated")
    table([
        {"component": "Error codes and messages (0504 to 0565)", "status": "real",
         "detail": "Copied from Agave's public Procore-Vista troubleshooting pages."},
        {"component": "Unit of measure and partial cost code rules", "status": "real",
         "detail": "From Agave's public Procore-Vista FAQ."},
        {"component": "Batch records and Vista state", "status": "simulated",
         "detail": "Synthetic, with field names modeled on the objects in the docs. AP payments sync from "
                   "Vista to Procore in the real integration; they share one batch here to model the 0504 dependency."},
        {"component": "Pipeline A sync behavior", "status": "simulated",
         "detail": "Reproduces the documented behavior. Does not call Agave's API."},
        {"component": "Claude review", "status": "real",
         "detail": "Live Anthropic API calls when a key is provided."},
        {"component": "Advisory checks (ADV-*)", "status": "proposed",
         "detail": "Added by this project. Not Agave errors."},
    ])
    st.markdown("#### Why Pipeline A is a simulator")
    st.markdown("Agave issues API credentials to customers and partners by request, and a real sync also needs "
                "connected Procore and Vista accounts. To run Pipeline A against real systems, implement the "
                "`sync_record` adapter described in CONTEXT.md and use it in place of `baseline_sync._first_error`.")
    st.markdown("#### Sources")
    for label, url in [("Troubleshooting errors (Procore and Vista)", "https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3"),
                       ("Common errors and FAQs (Procore and Vista)", "https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs"),
                       ("Agave API FAQ (dollar amounts as strings)", "https://agaveapi.com/faq"),
                       ("Agave Link quickstart (how API credentials are issued)", "https://docs.agaveapi.com/agave-link/quickstart")]:
        st.markdown(f"- [{label}]({url})")
    st.markdown("#### Export")
    export = {k: v for k, v in res.items() if k not in ("reviews",)}
    export["reviews"] = [{k: v for k, v in r.items()} for r in res["reviews"]]
    st.download_button("Download full results (JSON)", json.dumps(export, indent=2, default=str),
                       file_name="preflight_results.json", mime="application/json")
