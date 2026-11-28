"""Experiment orchestration — the M and F channels of the v3 plan.

Two things this module is careful about:

**Events are the only progress channel.**  Every stage, task and rung appends a row to
the event log *before* doing work and again when it finishes, and the log is the same
source the replay/visualisation UI reads.  Nothing is kept only in memory, so a refresh
mid-run shows the same picture, and a finished run can be replayed second by second.

**Reference rung is looked up, never named.**  The full-fidelity rung is
``the one whose operator is 'none'``.  Hard-coding ``"F5"`` would break the moment the
ladder is renumbered, and a silently wrong baseline is worse than a crash.

The S and A channels are declared as explicit, registered-but-unimplemented stages rather
than omitted: the plan's own order is M -> F -> S -> A, and the UI shows what is next.
"""

from __future__ import annotations

import threading
import time
import traceback
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from lab import evaluation as ev
from lab.candidates import enumerate_space
from lab.contracts import Candidate, WorkflowGraph
from lab.executor import run_candidate
from lab.fidelity import LADDER, analyse_rung, level_ctx, verdict
from lab.store import Store

REFERENCE_OPERATOR = "none"


def reference_level_id() -> str:
    for level in LADDER:
        if level.operator == REFERENCE_OPERATOR:
            return level.level_id
    raise RuntimeError("fidelity ladder has no full-fidelity rung (operator='none')")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- runners

class ExperimentRunner:
    """Runs one experiment on a background thread, journaling every step.

    A single runner per experiment, and the store is the only shared state.  The HTTP
    layer never blocks on execution; it subscribes to the journal.
    """

    def __init__(self, store: Store, experiment_id: str):
        self.store = store
        self.experiment_id = experiment_id
        self._thread: Optional[threading.Thread] = None

    # ---- event helpers
    def emit(self, event_type: str, **payload: Any) -> None:
        self.store.append_event(self.experiment_id, event_type, payload)

    def start(self, target, *args, **kwargs) -> None:
        """Run in the background — what the HTTP layer uses."""
        self._thread = threading.Thread(
            target=self._guarded, args=(target, args, kwargs), daemon=True, name=f"exp-{self.experiment_id}"
        )
        self._thread.start()

    def run_sync(self, target, *args, **kwargs) -> Dict[str, Any]:
        """Run on the calling thread, with the same journal and status handling.

        Exists so that scripts and tests exercise the *same* path as the server.  A
        separate "just call the function" path would drift, and the drift would only show
        up as an experiment stuck at ``queued`` — exactly the bug this method prevents.
        """
        return self._guarded(target, args, kwargs)

    def join(self, timeout: float = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _guarded(self, target, args, kwargs) -> Dict[str, Any]:
        self.store.set_status(self.experiment_id, "running")
        self.emit("experiment.started", at=_now())
        started = time.perf_counter()
        try:
            summary = target(self, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - the journal is the error channel
            self.emit(
                "experiment.failed",
                error=str(exc),
                traceback=traceback.format_exc(limit=6),
            )
            self.store.set_status(self.experiment_id, "failed", error=str(exc))
            raise
        elapsed = round(time.perf_counter() - started, 3)
        summary = dict(summary or {})
        summary["wall_seconds"] = elapsed
        self.emit("experiment.completed", summary=summary)
        self.store.set_status(self.experiment_id, "completed", summary=summary)
        # Bound the event journal once the run is terminal: the newest rows are the only
        # ones a replay UI reads, and an unbounded journal is a disk-exhaustion bug (the
        # main system produced multi-GB logs this way).
        self.store.prune_events(self.experiment_id, keep=20000)
        return summary


# --------------------------------------------------------------------------- M channel

def run_instrument_experiment(
    runner: ExperimentRunner,
    *,
    task_limit: Optional[int] = None,
    dataset: Optional[str] = None,
    analysis_path: str = "fft_envelope",
) -> Dict[str, Any]:
    """M channel: can the instrument (evaluator) actually measure anything?

    Runs one fixed candidate at full fidelity over a slice of the labelled task set and
    reports coverage and accuracy.  The point is not the accuracy number — it is whether
    ``blocked`` swallows the run.  A workflow that fails every node still produces a
    perfectly consistent evaluation; coverage is what exposes it.
    """

    from lab.taskset import taskset

    ts = taskset()
    tasks = ts.labelled()
    if dataset:
        tasks = [t for t in tasks if t.get("dataset") == dataset]
    if task_limit:
        tasks = tasks[:task_limit]
    if not tasks:
        raise RuntimeError("no labelled tasks matched the filter")

    store = runner.store
    candidates: Dict[str, Candidate] = {}
    for task in tasks:
        space = [c for c in enumerate_space(task["task_id"]) if c.metadata.get("analysis_path") == analysis_path]
        if not space:
            raise RuntimeError(f"analysis path {analysis_path!r} not available for task {task['task_id']}")
        candidates[task["task_id"]] = max(space, key=lambda c: len(c.graph.nodes))

    store.add_candidates(runner.experiment_id, candidates.values())
    runner.emit(
        "instrument.plan",
        tasks=len(tasks),
        dataset=dataset,
        analysis_path=analysis_path,
        candidate_id=next(iter(candidates.values())).candidate_id,
        components=next(iter(candidates.values())).component_ids,
        reference_level=reference_level_id(),
    )

    ref_level = reference_level_id()
    evaluations = []
    for index, task in enumerate(tasks, start=1):
        candidate = candidates[task["task_id"]]
        runner.emit("task.started", task_id=task["task_id"], index=index, total=len(tasks), level_id=ref_level)
        outcome = run_candidate(
            candidate, task, level_ctx(ref_level), experiment_id=runner.experiment_id
        )
        store.add_observation(
            experiment_id=runner.experiment_id,
            candidate_id=candidate.candidate_id,
            task_id=task["task_id"],
            level_id=ref_level,
            fidelity_rank=next(lv.rank for lv in LADDER if lv.level_id == ref_level),
            round_index=0,
            observation=_observation_payload(outcome, ref_level),
            label_outcome=ev.label_outcome(outcome["evaluation"]),
        )
        evaluations.append(outcome["evaluation"])
        runner.emit(
            "task.completed",
            task_id=task["task_id"],
            index=index,
            total=len(tasks),
            level_id=ref_level,
            raw_utility=round(outcome["evaluation"].raw_utility, 6),
            label_outcome=ev.label_outcome(outcome["evaluation"]),
            counts=outcome["evaluation"].counts,
            wall_seconds=round(outcome["wall_seconds"], 4),
            failed_node=outcome["failed_node"],
        )

    report = ev.instrument_report(evaluations)
    label_stats = ev.label_report(evaluations)
    runner.emit("instrument.report", report=report, label=label_stats)
    return {"instrument": report, "label": label_stats, "tasks": len(tasks), "level_id": ref_level}


def _observation_payload(outcome: Dict[str, Any], level_id: str) -> Dict[str, Any]:
    return {
        "level_id": level_id,
        "evaluation": outcome["evaluation"].to_dict(),
        "wall_seconds": outcome["wall_seconds"],
        "trace": outcome["trace"],
        "failure": outcome["failure"],
        "failed_node": outcome["failed_node"],
    }


# --------------------------------------------------------------------------- F channel

def run_fidelity_experiment(
    runner: ExperimentRunner,
    *,
    task_limit: Optional[int] = None,
    dataset: Optional[str] = None,
    analysis_path: str = "fft_envelope",
    level_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """F channel: how far can fidelity be reduced before the ranking stops being true?

    For every rung, every labelled task is executed and scored, then the rung is compared
    against the full-fidelity run *per task*.  The statistics that matter are on the label
    channel, because the contract checks are *supposed* to fail under reduction — reading
    them would report our own deliberate damage as a workflow-quality verdict.
    """

    from lab.taskset import taskset

    ts = taskset()
    tasks = ts.labelled()
    if dataset:
        tasks = [t for t in tasks if t.get("dataset") == dataset]
    if task_limit:
        tasks = tasks[:task_limit]
    if not tasks:
        raise RuntimeError("no labelled tasks matched the filter")

    levels = [lv for lv in LADDER if level_ids is None or lv.level_id in set(level_ids)]
    if not levels:
        raise RuntimeError(f"no ladder rungs matched {level_ids!r}")

    store = runner.store
    candidates: Dict[str, Candidate] = {}
    for task in tasks:
        space = [c for c in enumerate_space(task["task_id"]) if c.metadata.get("analysis_path") == analysis_path]
        if not space:
            raise RuntimeError(f"analysis path {analysis_path!r} not available for task {task['task_id']}")
        candidates[task["task_id"]] = max(space, key=lambda c: len(c.graph.nodes))
    store.add_candidates(runner.experiment_id, candidates.values())

    ref_id = reference_level_id()
    if ref_id not in {lv.level_id for lv in levels}:
        raise RuntimeError(
            f"reference rung {ref_id} must be included in the ladder run (it is the baseline), "
            f"got {[lv.level_id for lv in levels]}"
        )

    runner.emit(
        "fidelity.plan",
        tasks=len(tasks),
        dataset=dataset,
        analysis_path=analysis_path,
        levels=[lv.to_dict() for lv in levels],
        reference_level=ref_id,
        components=next(iter(candidates.values())).component_ids,
    )

    # per-level per-task records
    table: Dict[str, Dict[str, Dict[str, Any]]] = {lv.level_id: {} for lv in levels}
    task_order = [t["task_id"] for t in tasks]

    for level in levels:
        runner.emit("rung.started", level_id=level.level_id, rank=level.rank, cost=level.estimated_cost)
        for index, task in enumerate(tasks, start=1):
            candidate = candidates[task["task_id"]]
            outcome = run_candidate(
                candidate, task, level_ctx(level.level_id), experiment_id=runner.experiment_id
            )
            evaluation = outcome["evaluation"]
            store.add_observation(
                experiment_id=runner.experiment_id,
                candidate_id=candidate.candidate_id,
                task_id=task["task_id"],
                level_id=level.level_id,
                fidelity_rank=level.rank,
                round_index=0,
                observation=_observation_payload(outcome, level.level_id),
                label_outcome=ev.label_outcome(evaluation),
            )
            truth = task["expected"].get("label")
            predicted = ev.predicted_label(outcome["artifacts"])
            label_status = ev.label_outcome(evaluation)
            table[level.level_id][task["task_id"]] = {
                "raw_utility": evaluation.raw_utility,
                "label_outcome": label_status,
                "label": predicted,
                "truth": truth,
                # Correctness comes from the evaluator's own verdict, not from a second
                # comparison here: the task declares an ``accept`` set (["outer",
                # "outer_race"]), and re-deriving equality would disagree with the score.
                "correct": label_status == ev.PASS,
                "coverage": evaluation.coverage,
                "counts": evaluation.counts,
                "wall_seconds": outcome["wall_seconds"],
                "failed_node": outcome["failed_node"],
            }
            runner.emit(
                "task.completed",
                level_id=level.level_id,
                task_id=task["task_id"],
                index=index,
                total=len(tasks),
                label_outcome=table[level.level_id][task["task_id"]]["label_outcome"],
                correct=table[level.level_id][task["task_id"]]["correct"],
            )
        runner.emit("rung.finished", level_id=level.level_id)

    # ---- analysis
    reference_rows = table[ref_id]
    rung_reports = []
    for level in levels:
        rows = table[level.level_id]
        report = analyse_rung(
            [reference_rows[t]["raw_utility"] for t in task_order],
            [rows[t]["raw_utility"] for t in task_order],
            [reference_rows[t]["label"] for t in task_order],
            [rows[t]["label"] for t in task_order],
            [reference_rows[t]["correct"] for t in task_order],
            [rows[t]["correct"] for t in task_order],
        )
        report.update(
            {
                "level_id": level.level_id,
                "name": level.name,
                "operator": level.operator,
                "rank": level.rank,
                "estimated_cost": level.estimated_cost,
                "data_fraction": level.data_fraction,
                "description": level.description,
                "is_reference": level.level_id == ref_id,
                "verdict": verdict(report),
            }
        )
        rung_reports.append(report)
        runner.emit("rung.report", report=report)

    rung_reports.sort(key=lambda r: r["rank"])
    flips = _flip_matrix(table, task_order)
    summary = {
        "tasks": len(tasks),
        "reference_level": ref_id,
        "rungs": rung_reports,
        "flip_matrix": flips,
        "task_order": task_order,
    }
    runner.emit("fidelity.report", summary=summary)
    return summary


def _flip_matrix(table: Dict[str, Dict[str, Dict[str, Any]]], task_order: List[str]) -> Dict[str, Any]:
    """How often two rungs disagree, pairwise.

    The F channel's headline is not "reduced fidelity is worse" but "two rungs at the
    *same* cost are not interchangeable".  A flip matrix is the smallest object that
    shows that without asking the reader to hold six accuracy numbers in their head.
    """

    level_ids = list(table.keys())
    matrix = []
    for a in level_ids:
        row = []
        for b in level_ids:
            comparable = flips = 0
            for task_id in task_order:
                la, lb = table[a][task_id]["label"], table[b][task_id]["label"]
                if la is None or lb is None:
                    continue
                comparable += 1
                if la != lb:
                    flips += 1
            row.append(round(flips / comparable, 6) if comparable else None)
        matrix.append(row)
    return {"levels": level_ids, "matrix": matrix}


# --------------------------------------------------------------------------- S/A stubs

def run_search_experiment(runner: ExperimentRunner, *, policy: str = "sct_mfws", budget: float = 30.0) -> Dict[str, Any]:
    """S/A channel — deliberately not implemented in this milestone.

    The interface is fixed so the UI can show it, and so the next milestone is a drop-in
    rather than a refactor: a policy needs ``(candidate space, fidelity ladder, cost
    budget) -> (chosen candidate, observations, decisions)``.  Shipping it as a stub that
    says so is more honest than shipping a placeholder that looks like a result.
    """

    raise NotImplementedError(
        "S/A 通道（工作流搜索与信用分配）尚未实现：本轮范围是 M+F。"
        f" 已注册的接口：policy={policy!r}, budget={budget}，"
        " 需要 (候选空间, 保真阶梯, 成本预算) -> (选中候选, 观测, 决策序列)。"
    )
