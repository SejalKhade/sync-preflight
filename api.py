"""REST API for the Sync Pre-Flight Checker.

Wraps the same pipeline the Streamlit dashboard uses. Useful for testing
endpoint behaviour with Postman and for understanding how a production
integration would be structured.

Run:
    uvicorn api:app --reload          # http://localhost:8000
    # Interactive docs: http://localhost:8000/docs

The API key for the Claude review stage is passed per-request in the
X-Anthropic-Key header. It is never logged or stored.
"""

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from typing import Literal, Optional

from preflight import data_generator, pipeline
from preflight.error_catalog import CATALOG

app = FastAPI(
    title="Sync Pre-Flight Checker",
    description=(
        "Predicts Procore-to-Vista sync errors before a sync runs. "
        "Portfolio prototype built from Agave's public sync documentation "
        "on simulated data. Not affiliated with Agave."
    ),
    version="1.0.0",
)


# ---------------------------------------------------------------- schemas

class RunRequest(BaseModel):
    seed: int = Field(7, ge=0, le=10_000, description="Controls record arrival order")
    arrival: Literal["export", "random"] = Field(
        "export",
        description=(
            "'export' groups records by type with children before parents "
            "(worst case for a naive sync). 'random' shuffles all records."
        ),
    )
    model: str = Field("claude-sonnet-5-5", description="Anthropic model ID for the Claude review stage")


class RunSummary(BaseModel):
    seed: int
    arrival: str
    total_records: int
    ground_truth_issues: int
    naive_rounds: int
    naive_error_messages: int
    planned_rounds: int
    planned_error_messages: int
    pipeline_b_precision: float
    pipeline_b_recall: float
    pipeline_b_fpr: float
    claude_status: str


# ---------------------------------------------------------------- endpoints

@app.get("/health", summary="Health check")
def health():
    """Returns 200 if the service is up."""
    return {"status": "ok"}


@app.get("/preflight/catalog", summary="Error catalog")
def catalog():
    """Every check this project runs, with its error code, message, origin, and source URL."""
    return [
        {
            "code": code,
            "message": entry["message"],
            "applies_to": entry["applies_to"],
            "kind": entry["kind"],
            "origin": entry["origin"],
            "source": entry.get("source"),
            "note": entry.get("note"),
        }
        for code, entry in CATALOG.items()
    ]


@app.get("/preflight/batch", summary="Simulated batch records")
def batch(seed: int = 7, arrival: Literal["export", "random"] = "export"):
    """Returns the simulated Procore export batch and Vista target state for a given seed."""
    records, vista, truth = data_generator.generate(seed=seed, arrival=arrival)
    return {
        "seed": seed,
        "arrival": arrival,
        "record_count": len(records),
        "records": records,
        "vista_state": vista,
        "ground_truth_issue_count": len(truth),
        "ground_truth": truth,
    }


@app.post("/preflight/run", response_model=RunSummary, summary="Run pre-flight check")
def run(
    body: RunRequest,
    x_anthropic_key: Optional[str] = Header(
        None,
        alias="X-Anthropic-Key",
        description="Anthropic API key. If provided, Pipeline B runs the Claude review stage.",
    ),
):
    """
    Run both pipelines on the simulated batch and return a summary.

    - **Pipeline A** simulates a naive sync (records attempted in arrival order,
      errors surfaced one round at a time).
    - **Pipeline B** runs deterministic pre-flight rules, builds a dependency-ordered
      sync plan, and optionally sends free-text candidates to Claude for review.

    Pass your Anthropic API key in the `X-Anthropic-Key` header to activate the
    Claude review stage. Without a key, Pipeline B runs its rule stage only.
    """
    use_claude = bool(x_anthropic_key)
    try:
        result = pipeline.run_all(
            seed=body.seed,
            arrival=body.arrival,
            api_key=x_anthropic_key or None,
            model=body.model,
            use_claude=use_claude,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    scores_b = result["scores"].get("B_claude") or result["scores"]["B_rules"]
    return RunSummary(
        seed=body.seed,
        arrival=body.arrival,
        total_records=len(result["records"]),
        ground_truth_issues=len(result["truth"]),
        naive_rounds=result["baseline"]["round_count"],
        naive_error_messages=result["baseline"]["total_error_messages"],
        planned_rounds=result["plan_check"]["round_count"],
        planned_error_messages=result["plan_check"]["total_error_messages"],
        pipeline_b_precision=round(scores_b["precision"], 4),
        pipeline_b_recall=round(scores_b["recall"], 4),
        pipeline_b_fpr=round(scores_b["fpr"], 4),
        claude_status=result["claude_status"],
    )


@app.get("/preflight/issues", summary="Pre-flight issues for a batch")
def issues(seed: int = 7, arrival: Literal["export", "random"] = "export"):
    """
    Returns every issue found by the pre-flight rule stage, the blocked records,
    and the dependency-ordered sync plan — without running the naive sync or Claude.
    """
    from preflight import preflight as pf
    records, vista, _ = data_generator.generate(seed=seed, arrival=arrival)
    result = pf.run(records, vista)
    return {
        "seed": seed,
        "arrival": arrival,
        "issues": result["issues"],
        "blocked": result["blocked"],
        "sync_plan": result["sync_plan"],
        "unplanned": result["unplanned"],
        "candidates_for_review": result["candidates"],
    }
