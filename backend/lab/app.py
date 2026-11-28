"""FastAPI application for the workflow research lab.

The API is deliberately thin: every endpoint is a view onto the SQLite store or a
one-shot call into an existing module.  No endpoint holds research state in memory, so a
browser refresh, a crashed tab, or a second window all see the same thing — which matters
because an experiment outlives the page that started it.

Run with::

    uvicorn lab.app:app --reload --port 8100     # from backend/

or ``python -m lab.serve`` from the repository root.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from . import candidates as candidate_mod
from . import experiments as exp_mod
from . import export as export_mod
from . import fidelity, registry, security, taskset
from . import llm as llm_mod
from . import llm_mutation as llm_mutation_mod
from . import selector as selector_mod
from .config import settings
from .store import Store

app = FastAPI(
    title="Workflow Research Lab",
    description="M (instrument) + F (fidelity) studies over the main system's task set.",
    version="0.1.0",
)

# CORS is converged to the origins the frontend actually serves from.  When a deployment
# needs a different origin, set WRL_CORS_ORIGINS (comma-separated); the wildcard is gone
# because a token-protected API must not answer browsers from arbitrary origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(security.config.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

_settings = settings
_settings.ensure()
_store = Store(_settings.db_path)


def store() -> Store:
    return _store


# Wire the audit sink so security.audit() lands in the database.  Done here (not in
# security's module body) so tests can build their own store before audit is used.
security.bind_audit(
    lambda entry: _store.append_audit(
        method=entry["method"],
        path=entry["path"],
        client_ip=entry.get("client_ip"),
        auth=entry["auth"],
        outcome=entry["outcome"],
        detail=entry.get("detail"),
    )
)


class _SecurityMiddleware(BaseHTTPMiddleware):
    """Auth + rate limit + audit, applied before routing.

    ``/api/health`` is exempt from auth (load balancers probe it) but still rate-limited.
    Every mutating request is audited; refusals are audited too, because "who kept trying
    the wrong token" is exactly the record an incident review needs.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        client_ip = request.client.host if request.client else None
        path = request.url.path
        method = request.method

        if not path.startswith("/api/"):
            return await call_next(request)

        # Rate limit first: an unauthenticated burst should be stopped before it reaches
        # anything expensive, and the refusal itself is audited.
        if not security.limiter.allow(client_ip or "unknown"):
            security.audit(
                {
                    "method": method,
                    "path": path,
                    "client_ip": client_ip,
                    "auth": "open" if not security.config.auth_enabled else "token",
                    "outcome": "rate_limited",
                }
            )
            return JSONResponse(
                status_code=429,
                content={"detail": "请求过于频繁，请稍后再试。"},
            )

        provided = request.headers.get("Authorization", "")
        if provided.lower().startswith("bearer "):
            provided = provided[7:].strip()

        if path != "/api/health" and not security.check_token(provided):
            security.audit(
                {
                    "method": method,
                    "path": path,
                    "client_ip": client_ip,
                    "auth": "denied",
                    "outcome": "denied",
                    "detail": "missing or invalid bearer token",
                }
            )
            return JSONResponse(
                status_code=401,
                content={"detail": "未授权：缺少或无效的访问令牌。"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        response = await call_next(request)

        # Audit mutating requests (and refusals), not reads: a read log would dominate the
        # table and carry no mutation risk.  ``outcome`` reflects the status we actually
        # returned so "denied" vs "failed" is recoverable.
        if method in ("POST", "PUT", "DELETE"):
            outcome = "ok" if response.status_code < 400 else "error"
            security.audit(
                {
                    "method": method,
                    "path": path,
                    "client_ip": client_ip,
                    "auth": "token" if security.config.auth_enabled else "open",
                    "outcome": outcome,
                }
            )
        return response


app.add_middleware(_SecurityMiddleware)


# --------------------------------------------------------------------------------------
# Readiness
# --------------------------------------------------------------------------------------


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "version": app.version}


@app.get("/api/status")
def status() -> Dict[str, Any]:
    """Data readiness, so the UI can explain *why* it cannot run instead of failing."""
    payload = _settings.status()
    payload["fidelity_ladder"] = fidelity.ladder_payload()
    payload["classifiers"] = {**payload["classifiers"], "detail": _classifier_detail()}
    try:
        ts = taskset.taskset()
        payload["taskset"] = {**payload["taskset"], **ts.describe()}
    except Exception as exc:  # noqa: BLE001 - the UI must show the error, not crash
        payload["taskset"]["error"] = str(exc)
    payload["registry"] = registry.registry().describe()
    # Model readiness without a network call: the status page must render instantly and
    # must not spend a token merely to tell the user whether a key is present.  A live
    # round trip lives behind POST /api/llm/ping, which the UI calls only on request.
    payload["llm"] = {
        key: value
        for key, value in llm_mod.client().describe().items()
        if key not in ("ledger",)
    }
    # Security posture (mode, CORS origins, rate limit) — never the token itself.
    payload["security"] = security.describe()
    return payload


def _classifier_detail() -> Any:
    from .classifiers import bank

    try:
        return bank().describe()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


@app.get("/api/catalog")
def catalog() -> Dict[str, Any]:
    """Everything the UI needs to populate its pickers on first paint."""
    from .kernel import catalog as capability_catalog

    return {
        "capabilities": capability_catalog(),
        "analysis_paths": [
            {"key": key, "steps": list(spec["steps"]), "feeds": spec.get("feeds")}
            for key, spec in candidate_mod.ANALYSIS_PATHS.items()
        ],
        "fidelity_ladder": fidelity.ladder_payload(),
        # ``describe_error`` is a module function, not a TaskSet method: it exists so a
        # broken task set can be reported without raising inside a render path.
        "taskset": taskset.describe_error(),
        # The bridge from lab capability names to main-system skill names.  The DAG view
        # colours nodes from this rather than from the raw name, because a node whose lab
        # name merely *looks* familiar (``envelope_spectrum_analysis``) is still not
        # exportable — the main system has no such skill.
        "export_map": {
            name: {
                "agent": spec.agent,
                "skill": spec.skill,
                "tools": list(spec.tools),
                "output_key": spec.output_key,
                "exportable": spec.skill is not None,
                "note": spec.note,
            }
            for name, spec in export_mod.CAPABILITY_EXPORT.items()
        },
    }


@app.get("/api/taskset")
def list_tasks(kind: Optional[str] = None, dataset: Optional[str] = None) -> Dict[str, Any]:
    ts = _load_taskset()
    tasks = ts.tasks
    if kind:
        tasks = [t for t in tasks if t.get("kind") == kind]
    if dataset:
        tasks = [t for t in tasks if t.get("dataset") == dataset]
    return {
        "describe": ts.describe(),
        "tasks": [
            {
                "task_id": t.get("task_id"),
                "kind": t.get("kind"),
                "dataset": t.get("dataset"),
                "label": (t.get("expected") or {}).get("label"),
                "query": t.get("query"),
                "checks": [c.get("kind") for c in (t.get("expected") or {}).get("checks") or []],
                "fs_hz": t.get("fs_hz"),
            }
            for t in tasks
        ],
    }


def _load_taskset():
    try:
        return taskset.taskset()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"task set unavailable: {exc}") from exc


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str) -> Dict[str, Any]:
    ts = _load_taskset()
    task = ts.by_id().get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail=f"unknown task {task_id}")
    return task


# --------------------------------------------------------------------------------------
# Candidate space
# --------------------------------------------------------------------------------------


@app.get("/api/candidates")
def list_candidates(task_id: str, limit: int = Query(40, ge=1, le=200)) -> Dict[str, Any]:
    ts = _load_taskset()
    if task_id not in ts.by_id():
        raise HTTPException(status_code=404, detail=f"unknown task {task_id}")
    space = candidate_mod.enumerate_space(task_id, max_candidates=limit)
    return {
        "task_id": task_id,
        "stats": candidate_mod.space_stats(task_id, max_candidates=limit),
        "candidates": [c.to_dict() for c in space],
    }


# --------------------------------------------------------------------------------------
# Model access (proposal only — never on the scoring path)
# --------------------------------------------------------------------------------------


class PingRequest(BaseModel):
    pass


class MutationRequest(BaseModel):
    task_id: str
    seed_candidate_id: Optional[str] = None
    max_tokens: int = Field(default=900, ge=llm_mod.MIN_COMPLETION_BUDGET, le=8000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


@app.get("/api/llm/status")
def llm_status() -> Dict[str, Any]:
    """Configuration + ledger.  Never returns the key, only a hint of it."""
    return llm_mod.client().describe()


@app.post("/api/llm/ping")
def llm_ping(_: Optional[PingRequest] = None) -> Dict[str, Any]:
    """One round trip.  Reported as data, including the not-configured case."""
    try:
        return {"ok": True, **llm_mod.ping()}
    except llm_mod.LLMError as exc:
        # 503 rather than 500: the client is fine, the dependency is not.  The UI uses this
        # to show "填 key" instead of a stack trace.
        return JSONResponse(
            status_code=503,
            content={"ok": False, "error": exc.kind, "detail": str(exc)},
        )


@app.get("/api/llm/actions")
def llm_actions(task_id: str, candidate_id: Optional[str] = None) -> Dict[str, Any]:
    """The closed menu the model would be offered — visible without spending a call.

    Exposed separately on purpose: when a proposal comes back rejected, the first question is
    always "was the menu empty or was the model wrong", and answering it should not cost
    tokens.
    """
    ts = _load_taskset()
    if task_id not in ts.by_id():
        raise HTTPException(status_code=404, detail=f"unknown task {task_id}")
    space = candidate_mod.enumerate_space(task_id)
    if not space:
        return {"task_id": task_id, "candidate_id": None, "actions": [], "node_count": 0}
    seed = next((c for c in space if c.candidate_id == candidate_id), None) if candidate_id else None
    if candidate_id and seed is None:
        raise HTTPException(status_code=404, detail=f"unknown candidate {candidate_id} for task {task_id}")
    seed = seed or max(space, key=lambda c: len(c.graph.nodes))
    actions = llm_mutation_mod.legal_actions(seed.graph)
    return {
        "task_id": task_id,
        "candidate_id": seed.candidate_id,
        "node_count": len(seed.graph.nodes),
        "actions": [
            {"name": a.name, "node_id": a.node_id, "label": a.label, "hint": a.rationale_hint}
            for a in actions
        ],
    }


@app.post("/api/llm/mutations")
def llm_mutations(req: MutationRequest) -> Dict[str, Any]:
    """Ask the model for one structural edit on a seed candidate.

    The proposal is *not* persisted as a candidate and *not* executed: this endpoint answers
    "what would the model do here", which is what a proposal-validity table needs.  Running
    the child is a separate, explicit step (``POST /api/export`` or an experiment), because
    silently spending execution budget on a model suggestion would make the cost accounting
    in the paper unattributable.
    """
    ts = _load_taskset()
    if req.task_id not in ts.by_id():
        raise HTTPException(status_code=404, detail=f"unknown task {req.task_id}")

    try:
        payload = llm_mutation_mod.propose_for_task(
            req.task_id,
            seed_candidate_id=req.seed_candidate_id,
            max_tokens=req.max_tokens,
            temperature=req.temperature,
        )
    except llm_mod.LLMError as exc:
        return JSONResponse(
            status_code=503,
            content={"ok": False, "error": exc.kind, "detail": str(exc)},
        )
    if payload.get("error") == "no_candidates":
        raise HTTPException(status_code=409, detail=f"task {req.task_id} has no candidates")
    return {"ok": True, **payload}


# --------------------------------------------------------------------------------------
# Experiments
# --------------------------------------------------------------------------------------


class InstrumentRequest(BaseModel):
    name: str = Field(default="instrument")
    task_limit: Optional[int] = Field(default=None, ge=1, le=400)
    dataset: Optional[str] = None
    analysis_path: str = "fft_envelope"


class FidelityRequest(BaseModel):
    name: str = Field(default="fidelity")
    task_limit: Optional[int] = Field(default=None, ge=1, le=400)
    dataset: Optional[str] = None
    analysis_path: str = "fft_envelope"
    level_ids: Optional[List[str]] = None


class SearchRequest(BaseModel):
    name: str = Field(default="search")
    #: One task, or (when omitted) a slice of the labelled set.  Single-task is the roadmap's
    #: first stage; the multi-task path exists because a per-task cost table needs n>1.
    task_id: Optional[str] = None
    #: An explicit task list.  The publishable comparison runs on the tasks whose search space is
    #: non-flat, which is not "the first N labelled tasks", so naming them has to be possible.
    task_ids: Optional[List[str]] = None
    task_limit: Optional[int] = Field(default=None, ge=1, le=400)
    dataset: Optional[str] = None
    algorithm: str = Field(default="anchored_sct")
    #: The budget is the envelope for *search* rounds only; calibration is measured once per
    #: task and reported separately (``calibration_cost``).  60 with up to 400 rounds is the
    #: default because at 30/20 the round cap bound first on every task and all four arms
    #: stopped at exactly the same spend — a table of four identical costs compares nothing.
    budget: float = Field(default=60.0, gt=0, le=2000)
    max_rounds: int = Field(default=400, ge=1, le=2000)
    seed: int = 41
    max_candidates: int = Field(default=40, ge=8, le=200)
    exploration: float = Field(default=1.0, ge=0.0, le=5.0)
    compare_arms: bool = False
    confirm_at_reference: bool = True


def _run_experiment(kind: str, name: str, target, config: Dict[str, Any]) -> Dict[str, Any]:
    experiment_id = _store.create_experiment(name=name, kind=kind, config=config)
    runner = exp_mod.ExperimentRunner(_store, experiment_id)
    # ``start`` returns immediately; the client follows the run through the event stream.
    # The thread's exception is captured into the experiment row by ``_guarded``.
    runner.start(target)
    return {"experiment_id": experiment_id, "status": "queued"}


@app.post("/api/experiments/instrument")
def create_instrument_experiment(req: InstrumentRequest) -> Dict[str, Any]:
    ts = _load_taskset()
    if req.dataset and req.dataset not in ts.datasets():
        raise HTTPException(status_code=400, detail=f"unknown dataset {req.dataset}")

    def target(runner):
        return exp_mod.run_instrument_experiment(
            runner,
            task_limit=req.task_limit,
            dataset=req.dataset,
            analysis_path=req.analysis_path,
        )

    return _run_experiment("instrument", req.name, target, req.model_dump())


@app.post("/api/experiments/fidelity")
def create_fidelity_experiment(req: FidelityRequest) -> Dict[str, Any]:
    ts = _load_taskset()
    if req.dataset and req.dataset not in ts.datasets():
        raise HTTPException(status_code=400, detail=f"unknown dataset {req.dataset}")
    if req.level_ids:
        known = {lv.level_id for lv in fidelity.LADDER}
        unknown = [x for x in req.level_ids if x not in known]
        if unknown:
            raise HTTPException(status_code=400, detail=f"unknown fidelity level(s) {unknown}; known {sorted(known)}")
        ref = exp_mod.reference_level_id()
        if ref not in req.level_ids:
            # Caught here as a 400 rather than as a failed experiment: the reference rung is
            # the baseline every other rung is correlated against, so a run without it
            # cannot produce a single number anyone could interpret.
            raise HTTPException(
                status_code=400,
                detail=f"level_ids must include the reference rung {ref!r}; without it there is no baseline",
            )

    def target(runner):
        return exp_mod.run_fidelity_experiment(
            runner,
            task_limit=req.task_limit,
            dataset=req.dataset,
            analysis_path=req.analysis_path,
            level_ids=req.level_ids,
        )

    return _run_experiment("fidelity", req.name, target, req.model_dump())


@app.post("/api/experiments/search")
def create_search_experiment(req: SearchRequest) -> Dict[str, Any]:
    ts = _load_taskset()
    if req.dataset and req.dataset not in ts.datasets():
        raise HTTPException(status_code=400, detail=f"unknown dataset {req.dataset}")
    wanted: List[str] = list(req.task_ids or ([] if not req.task_id else [req.task_id]))
    for name in wanted:
        if name not in ts.by_id():
            raise HTTPException(status_code=404, detail=f"unknown task {name}")
        checks = (ts.by_id()[name].get("expected") or {}).get("checks") or []
        if not any(c.get("kind") == "label" for c in checks):
            # A task with no label check cannot say whether a search found a good workflow,
            # so accepting it would produce a run whose "score" is structurally meaningless.
            raise HTTPException(
                status_code=400,
                detail=f"task {name} carries no label check; the S/A channel scores on the label channel",
            )
    if req.algorithm not in selector_mod.ARMS:
        raise HTTPException(
            status_code=400, detail=f"unknown algorithm {req.algorithm!r}; known {list(selector_mod.ARMS)}"
        )

    def target(runner):
        return exp_mod.run_search_experiment(
            runner,
            task_id=req.task_id,
            algorithm=req.algorithm,
            budget=req.budget,
            max_rounds=req.max_rounds,
            seed=req.seed,
            task_limit=req.task_limit,
            task_ids=req.task_ids,
            dataset=req.dataset,
            max_candidates=req.max_candidates,
            exploration=req.exploration,
            compare_arms=req.compare_arms,
            confirm_at_reference=req.confirm_at_reference,
        )

    return _run_experiment("search", req.name, target, req.model_dump())


@app.get("/api/experiments")
def list_experiments(limit: int = Query(50, ge=1, le=200)) -> Dict[str, Any]:
    return {"experiments": _store.list_experiments(limit=limit)}


@app.get("/api/experiments/{experiment_id}")
def get_experiment(experiment_id: str) -> Dict[str, Any]:
    experiment = _store.get_experiment(experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail=f"unknown experiment {experiment_id}")
    return experiment


@app.get("/api/experiments/{experiment_id}/observations")
def get_observations(
    experiment_id: str, candidate_id: Optional[str] = None, level_id: Optional[str] = None
) -> Dict[str, Any]:
    _require_experiment(experiment_id)
    rows = _store.list_observations(experiment_id, candidate_id=candidate_id, level_id=level_id)
    return {"count": len(rows), "observations": rows}


@app.get("/api/experiments/{experiment_id}/candidates")
def get_experiment_candidates(experiment_id: str) -> Dict[str, Any]:
    _require_experiment(experiment_id)
    return {"candidates": _store.list_candidates(experiment_id)}


@app.get("/api/experiments/{experiment_id}/events")
def get_events(experiment_id: str, after: int = 0, limit: int = Query(5000, ge=1, le=20000)) -> Dict[str, Any]:
    _require_experiment(experiment_id)
    return {"events": _store.list_events(experiment_id, after=after, limit=limit)}


@app.get("/api/experiments/{experiment_id}/stream")
async def stream_events(experiment_id: str, after: int = 0) -> StreamingResponse:
    """Server-sent events, replayed from the database then followed live.

    Reading from the store instead of an in-process queue means a client that connects
    late — or reconnects after a crash — still receives every event from the beginning.
    """
    _require_experiment(experiment_id)

    async def generate():
        cursor = after
        idle = 0
        while True:
            events = _store.list_events(experiment_id, after=cursor, limit=500)
            for event in events:
                cursor = max(cursor, int(event["seq"]))
                yield f"id: {cursor}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                idle = 0
            if not events:
                idle += 1
                experiment = _store.get_experiment(experiment_id) or {}
                if experiment.get("status") in ("completed", "failed", "cancelled"):
                    # One final drain, then close: a terminal experiment will never emit again.
                    tail = _store.list_events(experiment_id, after=cursor, limit=500)
                    for event in tail:
                        cursor = max(cursor, int(event["seq"]))
                        yield f"id: {cursor}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                    yield f"event: done\ndata: {json.dumps({'status': experiment.get('status')})}\n\n"
                    return
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.4 if events else 1.0)
            if idle > 900:
                return

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _require_experiment(experiment_id: str) -> Dict[str, Any]:
    experiment = _store.get_experiment(experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail=f"unknown experiment {experiment_id}")
    return experiment


# --------------------------------------------------------------------------------------
# Visualisation payloads (computed on read, so the UI holds no derived state)
# --------------------------------------------------------------------------------------


@app.get("/api/experiments/{experiment_id}/fidelity")
def get_fidelity_table(experiment_id: str) -> Dict[str, Any]:
    """The ladder table plus the per-task flip matrix, for the fidelity tab."""
    experiment = _require_experiment(experiment_id)
    summary = experiment.get("summary") or {}
    if experiment.get("kind") != "fidelity":
        raise HTTPException(status_code=400, detail=f"experiment {experiment_id} is not a fidelity experiment")
    observations = _store.list_observations(experiment_id)

    # Per-task outcome grid: the flip matrix on the client is drawn from this, so it is
    # computed once here rather than re-derived in two places.
    tasks: Dict[str, Dict[str, Optional[str]]] = {}
    for obs in observations:
        task_id = obs.get("task_id")
        level_id = obs.get("level_id")
        if task_id is None or level_id is None:
            continue
        tasks.setdefault(task_id, {})[level_id] = obs.get("label_outcome")

    return {
        "experiment_id": experiment_id,
        "level_id_order": [r["level_id"] for r in summary.get("rungs") or []],
        "rungs": summary.get("rungs") or [],
        "flip_matrix": summary.get("flip_matrix"),
        "task_outcomes": tasks,
        "reference_level": summary.get("reference_level"),
    }


@app.get("/api/experiments/{experiment_id}/search")
def get_search_report(experiment_id: str) -> Dict[str, Any]:
    """The S/A run: per-arm aggregates, posteriors, credits and the comparison table.

    Read from the stored summary rather than recomputed.  A search run is expensive (17 tasks
    x 4 arms took ~12 minutes), so the answer to "what did it decide" must be the same bytes
    the run itself wrote — recomputing on read would let the UI disagree with the record.

    Per-round rows are **not** included here: a 17-task four-arm run carries ~11k rounds, and
    shipping them all would make the page unusable and the payload tens of megabytes.  They are
    served per (task, arm) by ``/search/rounds``.
    """
    experiment = _require_experiment(experiment_id)
    if experiment.get("kind") != "search":
        raise HTTPException(status_code=400, detail=f"experiment {experiment_id} is not a search experiment")
    summary = dict(experiment.get("summary") or {})
    results = []
    for result in summary.get("results") or []:
        trimmed = {k: v for k, v in result.items() if k not in ("rounds", "learning_curve")}
        trimmed["round_count"] = len(result.get("rounds") or [])
        results.append(trimmed)
    summary["results"] = results
    return {
        **summary,
        "experiment_id": experiment_id,
        "observation_count": _store.list_observations(experiment_id).__len__(),
        "candidates": _store.list_candidates(experiment_id),
    }


@app.get("/api/experiments/{experiment_id}/search/rounds")
def get_search_rounds(experiment_id: str, task_id: str, arm: str) -> Dict[str, Any]:
    """One (task, arm) run's per-round decisions, with the learning curve.

    Served separately from the report so the page loads instantly and only fetches the detail
    for the arm the reader is actually looking at.
    """
    from lab.selector import _learning_curve, reference_level

    experiment = _require_experiment(experiment_id)
    if experiment.get("kind") != "search":
        raise HTTPException(status_code=400, detail=f"experiment {experiment_id} is not a search experiment")
    for result in (experiment.get("summary") or {}).get("results") or []:
        if result.get("task_id") == task_id and result.get("arm") == arm:
            rounds = result.get("rounds") or []
            return {
                "task_id": task_id,
                "arm": arm,
                "rounds": rounds,
                "learning_curve": result.get("learning_curve")
                or _learning_curve(rounds, ref_id=reference_level().level_id),
                "selected_candidate_id": result.get("selected_candidate_id"),
                "confirmation": result.get("confirmation"),
                "score": result.get("score"),
                "stop_reason": result.get("stop_reason"),
                "spent": result.get("spent"),
                "budget": result.get("budget"),
            }
    raise HTTPException(status_code=404, detail=f"no run for task {task_id!r} arm {arm!r} in {experiment_id}")


@app.get("/api/experiments/{experiment_id}/instrument")
def get_instrument(experiment_id: str) -> Dict[str, Any]:
    experiment = _require_experiment(experiment_id)
    if experiment.get("kind") != "instrument":
        raise HTTPException(status_code=400, detail=f"experiment {experiment_id} is not an instrument experiment")
    summary = experiment.get("summary") or {}
    observations = _store.list_observations(experiment_id)
    per_task = [
        {
            "task_id": o.get("task_id"),
            "label_outcome": o.get("label_outcome"),
            "counts": (o.get("evaluation") or {}).get("counts"),
            "raw_utility": (o.get("evaluation") or {}).get("raw_utility"),
            "coverage": (o.get("evaluation") or {}).get("coverage"),
        }
        for o in observations
    ]
    return {**summary, "per_task": per_task, "task_count": len(per_task)}


# --------------------------------------------------------------------------------------
# Export / back-insertion
# --------------------------------------------------------------------------------------


class ExportRequest(BaseModel):
    task_id: str
    candidate_id: Optional[str] = None
    profile: str = "native"
    workflow_id: Optional[str] = None
    name: Optional[str] = None
    description: str = ""
    persist: bool = True


@app.post("/api/export")
def create_export(req: ExportRequest) -> Dict[str, Any]:
    """Translate a candidate into a main-system workflow and validate it."""
    graph, candidate_id = _resolve_graph(req.task_id, req.candidate_id)
    workflow_id = req.workflow_id or f"wrl-{req.task_id}".lower().replace("_", "-")
    if len(workflow_id) > 64 or len(workflow_id) < 2:
        raise HTTPException(
            status_code=400,
            detail=(
                f"workflow_id {workflow_id!r} has {len(workflow_id)} chars; the main system "
                "requires 2-64 (^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$)"
            ),
        )
    try:
        report = export_mod.export_candidate(
            graph,
            profile=req.profile,
            workflow_id=workflow_id,
            name=req.name or f"实验室研究候选 {candidate_id}",
            description=req.description,
            adapter=registry.registry(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    artifact = export_mod.build_artifact(
        report,
        evidence={"source": "workflow-research-lab", "task_id": req.task_id, "candidate_id": candidate_id},
        provenance={"lab_version": "0.1.0", "task_id": req.task_id, "candidate_id": candidate_id},
    )
    if req.persist:
        _store.add_artifact(
            artifact.to_dict(),
            experiment_id=None,
            candidate_id=candidate_id,
        )
    return {"artifact": artifact.to_dict(), "report": report.to_dict()}


def _resolve_graph(task_id: str, candidate_id: Optional[str]):
    ts = _load_taskset()
    if task_id not in ts.by_id():
        raise HTTPException(status_code=404, detail=f"unknown task {task_id}")
    space = candidate_mod.enumerate_space(task_id)
    if not space:
        raise HTTPException(status_code=409, detail=f"no candidates for task {task_id}")
    if candidate_id:
        match = next((c for c in space if c.candidate_id == candidate_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail=f"unknown candidate {candidate_id} for task {task_id}")
        return match.graph, match.candidate_id
    richest = max(space, key=lambda c: len(c.graph.nodes))
    return richest.graph, richest.candidate_id


@app.get("/api/artifacts")
def list_artifacts(experiment_id: Optional[str] = None, limit: int = Query(100, ge=1, le=500)) -> Dict[str, Any]:
    return {"artifacts": _store.list_artifacts(experiment_id=experiment_id, limit=limit)}


@app.get("/api/artifacts/{artifact_id}")
def get_artifact(artifact_id: str) -> Dict[str, Any]:
    artifact = _store.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail=f"unknown artifact {artifact_id}")
    return artifact


@app.get("/api/artifacts/{artifact_id}/download", response_class=PlainTextResponse)
def download_artifact(artifact_id: str) -> PlainTextResponse:
    """Download as JSON text — the exact body ``POST /api/v1/workflows`` accepts."""
    artifact = _store.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail=f"unknown artifact {artifact_id}")
    body = json.dumps(artifact.get("workflow") or {}, ensure_ascii=False, indent=2)
    return PlainTextResponse(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{artifact_id}.workflow.json"'},
    )


@app.delete("/api/artifacts/{artifact_id}")
def delete_artifact(artifact_id: str) -> Dict[str, Any]:
    if not _store.delete_artifact(artifact_id):
        raise HTTPException(status_code=404, detail=f"unknown artifact {artifact_id}")
    return {"deleted": artifact_id}


# --------------------------------------------------------------------------------------
# Audit (read-only; the security middleware writes these rows)
# --------------------------------------------------------------------------------------


@app.get("/api/audit")
def list_audit(limit: int = Query(200, ge=1, le=2000)) -> Dict[str, Any]:
    """Recent mutating requests and refusals, newest first."""
    return {"entries": _store.list_audit(limit=limit)}
