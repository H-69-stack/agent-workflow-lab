"""Does the assembled pipeline reproduce the standalone probe's fidelity numbers?

The probe (``_probe_ladder.py``, root of the parent workspace) computed the six rungs
directly on the classifier.  This script drives the same rungs through the *real* path —
taskset → candidate graph → executor → kernel → evaluator → classifier bank — and prints
the table.  Agreement is what makes the module trustworthy; disagreement would mean the
pipeline, not the science, was being measured.

Run from ``backend/``::

    python -m tests.check_ladder
"""

from __future__ import annotations

from tests._paths import BACKEND, add_to_path

add_to_path(BACKEND)

from lab import fidelity  # noqa: E402
from lab.config import settings  # noqa: E402
from lab.experiments import ExperimentRunner, reference_level_id, run_fidelity_experiment  # noqa: E402
from lab.store import Store  # noqa: E402
from lab.taskset import taskset  # noqa: E402

REFERENCE = reference_level_id()


def fmt(value: object) -> str:
    return "n/a" if value is None else f"{float(value):.3f}"


def main() -> int:
    ts = taskset()
    print(f"tasks: {len(ts.tasks)} total, {len(ts.labelled())} carry a label check")
    print(f"reference rung: {REFERENCE}\n")

    store = Store(settings.workspace / "ladder-check.db")
    level_ids = [lv.level_id for lv in fidelity.LADDER]
    experiment_id = store.create_experiment(
        name="ladder-check",
        kind="fidelity",
        config={"analysis_path": "fft_envelope", "levels": level_ids, "task_limit": None},
    )
    runner = ExperimentRunner(store, experiment_id)
    summary = runner.run_sync(
        run_fidelity_experiment,
        task_limit=None,
        analysis_path="fft_envelope",
        level_ids=level_ids,
    )

    header = (
        f"{'rung':5} {'operator':20} {'cost':>5} {'acc':>8} {'rho':>8} {'kendall':>8} "
        f"{'flip':>7} {'regr':>7} {'CR':>7}  gate"
    )
    print("\n" + header)
    print("-" * len(header))
    for rung in summary["rungs"]:
        verdict = rung.get("verdict") or {}
        gate = "pass" if verdict.get("usable_as_proxy") else "fail"
        print(
            f"{rung['level_id']:5} {rung['operator']:20} {rung['estimated_cost']:5.2f} "
            f"{fmt(rung.get('accuracy')):>8} {fmt(rung.get('spearman')):>8} "
            f"{fmt(rung.get('kendall')):>8} {fmt(rung.get('flip_rate')):>7} "
            f"{fmt(rung.get('regression_rate')):>7} {fmt(rung.get('calibration_ratio')):>7}  {gate}"
        )

    matrix = summary["flip_matrix"]
    print("\nflip matrix (fraction of tasks whose label prediction changes between rungs):")
    print("      " + " ".join(f"{lv:>7}" for lv in matrix["levels"]))
    for level, row in zip(matrix["levels"], matrix["matrix"]):
        cells = " ".join(f"{('-' if v is None else f'{v:.3f}'):>7}" for v in row)
        print(f"{level:5} {cells}")

    rows = summary["rungs"]
    reference = next(r for r in rows if r.get("is_reference"))
    by_cost: dict[float, list[dict]] = {}
    for rung in rows:
        if rung.get("is_reference"):
            continue
        by_cost.setdefault(round(float(rung["estimated_cost"]), 6), []).append(rung)

    print()
    for cost, group in sorted(by_cost.items()):
        if len(group) < 2:
            continue
        best = max(group, key=lambda r: r.get("accuracy") or 0)
        worst = min(group, key=lambda r: r.get("accuracy") or 0)
        gap = (best.get("accuracy") or 0) - (worst.get("accuracy") or 0)
        print(
            f"same cost {cost:.2f}x — " + ", ".join(f"{r['level_id']}/{r['operator']}" for r in group)
            + f"\n  best {best['level_id']} acc={fmt(best.get('accuracy'))}, "
            f"worst {worst['level_id']} acc={fmt(worst.get('accuracy'))}, gap={gap:.3f}"
        )

    free = [
        r
        for r in rows
        if not r.get("is_reference")
        and (r.get("flip_rate") or 0) == 0
        and (r.get("regression_rate") or 0) == 0
        and r["estimated_cost"] < 1.0
    ]
    print(
        "\nfree lunch (zero label flips, zero regressions, cheaper than reference): "
        + (", ".join(f"{r['level_id']}({r['operator']}, {r['estimated_cost']:.2f}x, acc={fmt(r.get('accuracy'))})" for r in free) or "none")
    )
    print(
        f"reference: {reference['level_id']}/{reference['operator']} cost={reference['estimated_cost']:.2f} "
        f"acc={fmt(reference.get('accuracy'))}"
    )
    print(f"\nstored experiment: {experiment_id}  wall={summary.get('wall_seconds')}s  db={store.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
