"""The A-channel table: four arms x every comparable task, at one budget.

Only tasks where the candidate space both varies its answer (non-flat) and contains at least
one correct candidate are used.  On a flat task every arm "succeeds" by spending whatever it
spends, so including those would average classifier error into an algorithm comparison.

The task list comes from ``space_ceiling.py`` rather than being typed here, so the two cannot
drift apart — the number of comparable tasks *is* the denominator of the published table.

Writes ``workspace/research/arm_sweep.json``.  Run from ``backend/``:

    python -m scripts.arm_sweep            # full sweep, ~12 minutes
    python -m scripts.arm_sweep --limit 2  # wiring check
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab import taskset  # noqa: E402
from lab.config import settings  # noqa: E402
from lab.experiments import ExperimentRunner, run_search_experiment  # noqa: E402
from lab.store import Store  # noqa: E402

DEFAULT_BUDGET = 60.0
DEFAULT_MAX_ROUNDS = 400
DEFAULT_MAX_CANDIDATES = 64


def _comparable_task_ids(limit: int | None) -> List[str]:
    ceiling = settings.workspace / "research" / "space_ceiling.json"
    if not ceiling.exists():
        raise SystemExit(
            f"missing {ceiling}\n"
            "run `python -m scripts.space_ceiling` first — the sweep must not choose its own "
            "tasks, or the denominator of the published table is whatever happened to exist."
        )
    payload = json.loads(ceiling.read_text(encoding="utf-8"))
    task_ids = list(payload["summary"]["comparable_task_ids"])
    if not task_ids:
        raise SystemExit("the ceiling file lists no comparable tasks")
    return task_ids[:limit] if limit else task_ids


def _rows(out: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten one task's results into the shape the analysis needs.

    ``rounds`` is stored as a count, not the array: the whole sweep is ~11k rounds and the
    per-round detail is reproducible from the arms themselves, so keeping it here would make
    the result file unreadable without making the table any more true.
    """
    return [
        {
            "arm": result["arm"],
            "spent": result["spent"],
            "round_count": len(result["rounds"]),
            "stop_reason": result["stop_reason"],
            "selected_candidate_id": result["selected_candidate_id"],
            "score": result["score"],
            "overlap": result["overlap"],
        }
        for result in out["results"]
    ]


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="only the first N tasks")
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET)
    parser.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS)
    parser.add_argument("--max-candidates", type=int, default=DEFAULT_MAX_CANDIDATES)
    parser.add_argument("--out", default=None, help="override the output path")
    args = parser.parse_args(argv)

    settings.ensure()
    task_ids = _comparable_task_ids(args.limit)
    out_path = Path(args.out) if args.out else settings.workspace / "research" / "arm_sweep.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    store = Store(str(Path(tempfile.mkdtemp(prefix="wrl-sweep-")) / "lab.db"))
    ts = taskset.taskset()
    experiment_id = store.create_experiment(
        name="arm-sweep",
        kind="search",
        config={
            "budget": args.budget,
            "max_rounds": args.max_rounds,
            "max_candidates": args.max_candidates,
        },
    )
    runner = ExperimentRunner(store, experiment_id)

    rows: Dict[str, Any] = {}
    started = time.time()
    for index, task_id in enumerate(task_ids, start=1):
        task = ts.by_id().get(task_id)
        if task is None:
            raise SystemExit(f"ceiling file names a task that is not in the taskset: {task_id}")
        began = time.time()
        out = run_search_experiment(
            runner,
            task_id=task_id,
            compare_arms=True,
            budget=args.budget,
            max_rounds=args.max_rounds,
            max_candidates=args.max_candidates,
        )
        rows[task_id] = {
            "dataset": task.get("dataset"),
            "truth": task["expected"].get("label"),
            "calibration_cost": out["calibration_cost"],
            "comparison": out["comparison"],
            "results": _rows(out),
        }
        cells = []
        for row in out["comparison"]["by_arm"]:
            value = row["mean_cost_to_first_correct"]
            cells.append(f'{row["arm"]}=' + ("--" if value is None else f"{value:.1f}"))
        print(
            f"[{index:2d}/{len(task_ids)}] {task_id:32s} {cells}  ({time.time() - began:.0f}s)",
            flush=True,
        )

    payload = {
        "budget": args.budget,
        "max_rounds": args.max_rounds,
        "max_candidates": args.max_candidates,
        "seed": 41,
        "tasks": task_ids,
        "experiment_id": experiment_id,
        "wall_seconds": round(time.time() - started, 1),
        "rows": rows,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {out_path}  ({payload['wall_seconds']}s total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
