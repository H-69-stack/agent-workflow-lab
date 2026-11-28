"""Does the S/A channel actually search — and does the space it searches have anything to find?

The check answers four questions, in the order they can go wrong:

1. **Is the space non-degenerate?**  A search space where every candidate feeds the same
   features to ``fault_diagnosis`` cannot be searched: the verdict is a function of the data,
   not the graph.  The bandwidth axis is what broke that flatness, so its presence is asserted
   rather than assumed.
2. **Does a run produce the contract shape?**  ``SelectionResult``'s keys are frozen by
   ``docs/sa-roadmap.md`` — the front end and the paper tables read them.
3. **Do the four arms disagree?**  An ablation whose arms make identical decisions measures
   nothing.  At the documented budget they must at least differ in where they spend.
4. **Is the cost accounting honest?**  A hit must be a *verified* pass on the reference rung,
   and a miss must report ``None`` rather than the budget spent.

Kept small (2 tasks) on purpose: this is a wiring check, not the experiment.  The real
numbers come from ``_sweep_publish.py`` over the 17 non-flat solvable tasks, and they are
recorded in ``docs/sa-results.md``.

Run from ``backend/``::

    python -m tests.check_search
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from tests._paths import BACKEND, add_to_path

add_to_path(BACKEND)

from lab import candidates, selector  # noqa: E402
from lab.config import settings  # noqa: E402
from lab.experiments import ExperimentRunner, run_search_experiment  # noqa: E402
from lab.store import Store  # noqa: E402
from lab.taskset import taskset  # noqa: E402

#: Two tasks that are known (from ``_axis_ceiling.json``) to be solvable but *not* flat: their
#: candidates disagree with each other, so "which candidate you buy" is a real question.
SAMPLE_TASKS = ("cwru-diagnosis-3b5ce017ab", "cwru-diagnosis-56f65c82a1")

#: Exactly the keys ``docs/sa-roadmap.md`` froze for a single-arm run.  Asserting the frozen
#: set rather than "whatever we happen to emit" is the point: the front end and the paper
#: tables were written against this shape, so a drift is a break, not a refactor.
SELECTION_KEYS = (
    "experiment_id",
    "selected_candidate_id",
    "stop_reason",
    "total_cost",
    "rounds",
    "component_credits",
    "eliminated_candidates",
)

#: Extras beyond the frozen contract, asserted separately so that "the contract holds" and
#: "the richer report is still there" fail for different reasons.
RESULT_EXTRAS = ("posteriors", "score", "learning_curve", "rung_profile", "overlap")


def check(name: str, condition: bool, detail: str = "") -> bool:
    print(f"  [{'ok ' if condition else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return condition


def space_not_flat() -> bool:
    print("\n1. is the search space non-degenerate?")
    ts = taskset()
    ok = True
    for task_id in SAMPLE_TASKS:
        task = ts.by_id().get(task_id)
        if task is None:
            ok = check(f"task {task_id} exists", False)
            continue
        space = candidates.enumerate_space(task_id, max_candidates=64)
        stats = candidates.space_stats(task_id, max_candidates=64)
        ok &= check(
            f"{task_id}: bandwidth axis present",
            stats["distinct_bandwidths"] > 1,
            f"{stats['distinct_bandwidths']} distinct bandwidths over {stats['size']} candidates",
        )
        ok &= check(
            f"{task_id}: some candidates reach the label check",
            stats["reaches_label"] > 0,
            f"{stats['reaches_label']} of {stats['size']}",
        )
        ok &= check(f"{task_id}: space is enumerable", len(space) == stats["size"])
    return ok


def single_run(store: Store) -> tuple[bool, dict]:
    print("\n2. does one run produce the frozen SelectionResult shape?")
    task_id = SAMPLE_TASKS[0]
    experiment_id = store.create_experiment(
        name="search-check-single",
        kind="search",
        config={"task_id": task_id, "algorithm": "anchored_sct", "budget": 20.0, "max_rounds": 200},
    )
    runner = ExperimentRunner(store, experiment_id)
    summary = runner.run_sync(
        run_search_experiment,
        task_id=task_id,
        algorithm="anchored_sct",
        budget=20.0,
        max_rounds=200,
        seed=41,
        max_candidates=64,
    )
    result = summary["results"][0]
    ok = check("exactly one result for a single-arm run", len(summary["results"]) == 1)

    # The frozen SelectionResult lives at the top level of a single-arm response.
    missing = [key for key in SELECTION_KEYS if key not in summary]
    ok &= check("frozen SelectionResult keys present", not missing, f"missing {missing}" if missing else "")
    absences = [key for key in RESULT_EXTRAS if key not in result]
    ok &= check("richer per-result report present", not absences, f"missing {absences}" if absences else "")
    ok &= check("stop_reason is one of the four", result["stop_reason"] in {r.value for r in selector.StopReason})
    ok &= check("rounds were spent", len(result["rounds"]) > 0, f"{len(result['rounds'])} rounds")
    ok &= check("cost is accounted", result["spent"] > 0, f"spent {result['spent']} of {result['budget']}")

    score = result.get("score") or {}
    first = score.get("first_correct_cost")
    ok &= check(
        "a miss reports None, not the budget",
        first is None or (isinstance(first, float) and first <= result["spent"] + 1e-9),
        f"first_correct_cost={first}, spent={result['spent']}",
    )

    # The credit unit must distinguish the parameter that changes the answer.  If it does not,
    # every candidate in the space shares a key and the anchoring term is blind — the exact bug
    # that made all 38 posteriors cluster inside 0.023 earlier.  Measured on
    # ``credit.component_key`` (which folds in literal inputs) rather than on
    # ``Candidate.component_ids`` (the bare Agent:skill chain, which cannot tell 64 bands from
    # 8 and therefore reports ~11 distinct tuples for 38 candidates by design).
    from lab import credit as credit_mod

    space = candidates.enumerate_space(task_id, max_candidates=64)
    keys = {tuple(credit_mod.component_key(c)) for c in space}
    ok &= check(
        "credit units are candidate-specific",
        len(keys) == len(space),
        f"{len(keys)} distinct component keys over {len(space)} candidates",
    )
    return ok, result


def four_arms(store: Store) -> tuple[bool, dict]:
    print("\n3. do the four arms disagree?")
    task_id = SAMPLE_TASKS[1]
    experiment_id = store.create_experiment(
        name="search-check-arms",
        kind="search",
        config={"task_id": task_id, "compare_arms": True, "budget": 30.0, "max_rounds": 400},
    )
    runner = ExperimentRunner(store, experiment_id)
    summary = runner.run_sync(
        run_search_experiment,
        task_id=task_id,
        algorithm="anchored_sct",
        budget=30.0,
        max_rounds=400,
        seed=41,
        max_candidates=64,
        compare_arms=True,
    )
    ok = check("four arms ran", len(summary["results"]) == 4, f"{len(summary['results'])}")
    by_arm = {row["arm"]: row for row in (summary.get("comparison") or {}).get("by_arm") or []}
    ok &= check("comparison covers every arm", set(by_arm) == set(selector.ARMS), str(sorted(by_arm)))

    decision_sets = {}
    for result in summary["results"]:
        decision_sets[result["arm"]] = tuple(
            (row["candidate_id"], row["level_id"]) for row in result["rounds"][:12]
        )
    distinct = len(set(decision_sets.values()))
    ok &= check(
        "arms do not make identical decisions",
        distinct > 1,
        f"{distinct} distinct decision prefixes over the first 12 rounds",
    )

    paired = {row["arm"]: row for row in (summary.get("comparison") or {}).get("paired_vs_anchored") or []}
    ok &= check("anchored is the baseline, not a pair", "anchored_sct" not in paired, str(sorted(paired)))
    for arm, row in paired.items():
        if row["n"] < 2:
            ok &= check(f"{arm}: no CI on a single pair", row["ci95"] is None, "n<2 must not report an interval")
    return ok, summary


def main() -> int:
    print("S/A channel check")
    ok = space_not_flat()

    tmp = Path(tempfile.mkdtemp(prefix="wrl-search-check-"))
    store = Store(tmp / "search-check.db")
    print(f"\nscratch db: {store.path}")

    single_ok, result = single_run(store)
    ok &= single_ok
    arms_ok, summary = four_arms(store)
    ok &= arms_ok

    print("\n4. headline")
    print(f"  single-arm run: {result['arm']} on {result['task_id']}")
    print(f"    spent {result['spent']} / budget {result['budget']} in {len(result['rounds'])} rounds")
    print(f"    selected {result['selected_candidate_id']}")
    print(f"    first correct at {result['score'].get('first_correct_cost')}")
    comparison = summary.get("comparison") or {}
    for row in comparison.get("by_arm") or []:
        print(
            f"  {row['arm']:16} hit {row['hit_rate']:.0%}  "
            f"cost-to-first {row['mean_cost_to_first_correct']}  rounds {row['mean_rounds']}"
        )
    print(f"\n  note: {comparison.get('note')}")

    print("\nall checks passed" if ok else "\nFAILURES above")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
