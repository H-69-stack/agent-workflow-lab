"""A small, honest workflow executor.

It runs the DAG the candidate declares, in topological order, resolving each node's
inputs from the artifacts earlier nodes produced.  Three properties matter:

* **Fidelity is applied once, at the data-loading step.**  ``equipment_data_query`` is the
  only capability that touches the raw waveform through :class:`FidelityContext`.  A
  reduction is therefore a property of the *execution*, not of a skill's internals —
  which is what makes two candidates comparable.

* **A failed node stops its dependents, and only its dependents.**  Those dependents'
  artifacts are never produced, so their checks report ``blocked``, not ``fail``.  This is
  the distinction the whole M-channel rests on.

* **Every step is traced.**  The trace is what the UI replays and what makes a surprising
  number debuggable instead of mysterious.
"""

from __future__ import annotations

import time
import uuid
from functools import lru_cache
from typing import Any, Dict, List, Optional

import numpy as np

from lab.contracts import Candidate, EvaluationResult, WorkflowGraph
from lab.kernel import CAPABILITIES, FidelityContext, StepTrace
from lab import evaluation as evaluation_mod


class ExecutionError(RuntimeError):
    def __init__(self, node_id: str, message: str) -> None:
        super().__init__(message)
        self.node_id = node_id


# --------------------------------------------------------------------------- signal cache

@lru_cache(maxsize=128)
def _load_signal(path: str) -> np.ndarray:
    """Load a task's waveform once per process, keyed by path.

    The F channel runs 37 tasks x 6 rungs, and each execution previously re-read the same
    ``.npy`` from disk.  That is pure I/O waste: the waveform is immutable reference data,
    so a per-process LRU is correct (never stale) and cheap (~35 MB for the whole 74-task
    set).  ``np.load`` returns a memmap for arrays saved with ``allow_pickle=False``; we
    copy into a plain array so the cache owns the bytes rather than an open file handle.
    """
    loaded = np.load(path)
    return np.asarray(loaded, dtype=np.float64)


# --------------------------------------------------------------------------- input binding

def _resolve(value: Any, scope: Dict[str, Any]) -> Any:
    """Resolve ``{{node.key}}`` / ``{{inputs.key}}`` references, leaving literals alone.

    Deliberately shallow: only whole-string references and lists of them are resolved.
    A full Jinja engine would let a workflow template smuggle logic into the search space,
    and the search space has to stay finite and enumerable for the optimizer to mean
    anything.
    """
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{{") and text.endswith("}}"):
            return _lookup(text[2:-2].strip(), scope)
        return value
    if isinstance(value, list):
        return [_resolve(item, scope) for item in value]
    if isinstance(value, dict):
        return {key: _resolve(item, scope) for key, item in value.items()}
    return value


def _lookup(path: str, scope: Dict[str, Any]) -> Any:
    parts = path.split(".")
    if not parts:
        return None
    head = parts[0]
    if head in ("inputs", "outputs"):
        cursor: Any = scope.get(head, {})
    else:
        cursor = scope.get("nodes", {}).get(head, {})
    for part in parts[1:]:
        if isinstance(cursor, dict):
            cursor = cursor.get(part)
        else:
            return None
    return cursor


# --------------------------------------------------------------------------- execution

def execute(
    graph: WorkflowGraph,
    task: Dict[str, Any],
    fidelity: FidelityContext,
    *,
    candidate_id: str = "",
    experiment_id: str = "",
    round_index: int = 0,
) -> Dict[str, Any]:
    """Run the graph against one task.  Returns artifacts, trace and the failure, if any."""

    node_index = {node.node_id: node for node in graph.nodes}
    try:
        order = graph.topo_sort_ids()
    except ValueError as exc:
        return {
            "artifacts": {},
            "trace": [],
            "failure": f"invalid graph: {exc}",
            "failed_node": None,
            "wall_seconds": 0.0,
        }

    signal = _load_signal(task["signal_file"])
    scope: Dict[str, Any] = {
        "inputs": {
            "signal": signal,
            "sample_rate": float(task["fs_hz"]),
            "dataset": task.get("dataset"),
            "shaft_hz": float(task["expected"].get("shaft_hz") or 0.0),
            "rpm": task["expected"].get("rpm"),
            "equipment_id": (task.get("metadata") or {}).get("equipment_id"),
            "equipment_type": (task.get("metadata") or {}).get("equipment_type"),
        },
        "nodes": {},
    }
    outputs: Dict[str, Any] = {}
    artifacts: Dict[str, Any] = {}
    trace: List[StepTrace] = []
    failed_node: Optional[str] = None
    failure: Optional[str] = None
    dead: set[str] = set()

    started = time.perf_counter()
    for node_id in order:
        node = node_index[node_id]
        step = StepTrace(
            node_id=node_id,
            agent=node.agent,
            skill=node.skill,
            started_at=time.perf_counter(),
        )

        if node_id in dead or any(parent in dead for parent in node.depends_on):
            step.status = "blocked"
            step.error = "upstream node failed"
            step.finished_at = time.perf_counter()
            trace.append(step)
            dead.add(node_id)
            continue

        capability = CAPABILITIES.get(node.skill)
        if capability is None:
            step.status = "failed"
            step.error = f"unknown capability {node.skill!r}"
            step.finished_at = time.perf_counter()
            trace.append(step)
            dead.add(node_id)
            failed_node = failed_node or node_id
            failure = failure or f"unknown capability {node.skill!r}"
            if node.on_failure == "stop":
                break
            continue

        try:
            bound = {key: _resolve(value, scope) for key, value in (node.inputs or {}).items()}
            # Capabilities that need nothing declared still get the fidelity context so they
            # can honour *their own* reductions (skip_demodulation, coarsen_bands).
            result = capability.fn(bound, fidelity)
        except Exception as exc:
            step.status = "failed"
            step.error = f"{type(exc).__name__}: {exc}"
            step.finished_at = time.perf_counter()
            trace.append(step)
            dead.add(node_id)
            failed_node = failed_node or node_id
            failure = failure or f"{node_id} ({node.agent}:{node.skill}) {step.error}"
            if node.on_failure == "stop":
                break
            continue

        step.status = "succeeded"
        step.output_keys = sorted(result.keys())
        step.finished_at = time.perf_counter()
        trace.append(step)

        scope["nodes"][node_id] = result
        if node.output_key:
            outputs[node.output_key] = result
            if isinstance(result, dict):
                artifacts[node.output_key] = result
            # Flatten well-known artifact keys so checks can find them without knowing
            # which node produced them — the main system's evaluator reads a flat dict.
            if isinstance(result, dict):
                for key, value in result.items():
                    artifacts.setdefault(key, value)

    wall = time.perf_counter() - started

    # Project into the flat artifact vocabulary the checks consume.
    flat = _flatten_artifacts(artifacts, outputs)
    if failure:
        flat["_failed_node"] = failed_node
        flat["_error"] = failure

    return {
        "artifacts": flat,
        "trace": [step.to_dict() for step in trace],
        "failure": failure,
        "failed_node": failed_node,
        "wall_seconds": wall,
    }


def _flatten_artifacts(artifacts: Dict[str, Any], outputs: Dict[str, Any]) -> Dict[str, Any]:
    """Build the artifact dict the checks expect.

    ``frequency_features`` is the main system's name for "whatever spectrum step ran", so
    the first spectrum-like node's output is folded into it.  This keeps the exported
    workflow compatible with the main system's evaluator, which reads that key.
    """
    flat: Dict[str, Any] = dict(artifacts)

    spectrum = None
    for key in ("fft_result", "spectrum", "fft", "frequency_features"):
        candidate = outputs.get(key)
        if isinstance(candidate, dict) and "frequencies" in candidate:
            spectrum = candidate
            break
    if spectrum is None:
        for value in outputs.values():
            if isinstance(value, dict) and "frequencies" in value and "magnitudes" in value:
                spectrum = value
                break

    if spectrum is not None:
        features = {
            "frequencies": _small(spectrum.get("frequencies")),
            "magnitudes": _small(spectrum.get("magnitudes")),
            "dominant_frequency": spectrum.get("dominant_frequency"),
            "sample_rate": spectrum.get("sample_rate"),
            "frequency_resolution": spectrum.get("frequency_resolution"),
        }
        duration = None
        for value in outputs.values():
            if isinstance(value, dict) and value.get("duration_s"):
                duration = float(value["duration_s"])
                break
        if duration is None and spectrum.get("n_fft") and spectrum.get("sample_rate"):
            duration = float(spectrum["n_fft"]) / float(spectrum["sample_rate"])
        if duration is not None:
            features["observation_duration_seconds"] = duration
            features["signal_length"] = int(spectrum.get("n_fft") or 0)
        flat["frequency_features"] = features

    diagnosis = None
    for key in ("diagnosis_result", "diagnosis"):
        candidate = outputs.get(key)
        if isinstance(candidate, dict) and ("label" in candidate or "reason" in candidate):
            diagnosis = candidate
            break
    if diagnosis is None:
        for value in outputs.values():
            if isinstance(value, dict) and ("label" in value or "reason" in value):
                diagnosis = value
                break
    if diagnosis is not None:
        flat["diagnosis_result"] = diagnosis

    return flat


def _small(values: Any, limit: int = 4096) -> Any:
    """Keep the payload small enough to persist, coarse enough to still be testable.

    Unlike the main system's ``compact`` this *does* keep the full frequency axis: the
    band-edge and peak checks are only falsifiable if the axis is intact.  It only
    downsamples the magnitude array, which no check reads quantitatively.
    """
    if values is None:
        return None
    array = np.asarray(values)
    if array.ndim != 1:
        return array.tolist() if array.size < limit else None
    if array.size <= limit:
        return np.round(array.astype(np.float64), 6).tolist()
    stride = int(np.ceil(array.size / limit))
    return np.round(array[::stride].astype(np.float64), 6).tolist()


# --------------------------------------------------------------------------- one evaluation

def run_candidate(
    candidate: Candidate,
    task: Dict[str, Any],
    fidelity: FidelityContext,
    *,
    experiment_id: str = "",
    round_index: int = 0,
) -> Dict[str, Any]:
    """Execute and score in one shot.  Returns observation-ready material."""

    outcome = execute(
        candidate.graph,
        task,
        fidelity,
        candidate_id=candidate.candidate_id,
        experiment_id=experiment_id,
        round_index=round_index,
    )
    result: EvaluationResult = evaluation_mod.score_task(
        task, outcome["artifacts"], failure=outcome["failure"]
    )
    return {
        "evaluation": result,
        "trace": outcome["trace"],
        "wall_seconds": outcome["wall_seconds"],
        "artifacts": outcome["artifacts"],
        "failure": outcome["failure"],
        "failed_node": outcome["failed_node"],
    }
