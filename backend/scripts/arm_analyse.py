"""Aggregate ``arm_sweep.json`` into the A-channel table.

Reports, per arm: hit rate (found a correct candidate at all), mean cost-to-first-correct over
the tasks it hit, and the paired delta against anchored_sct with a bootstrap CI.

Pairing rule: a pair exists only when *both* arms hit on that task.  An arm that never hit is
counted in the hit rate and excluded from the cost mean — entering the full budget as its
"cost of succeeding" would make failing look like a normal outcome and pull the mean down.

Run from ``backend/`` after ``scripts.arm_sweep``:

    python -m scripts.arm_analyse
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.config import settings  # noqa: E402
from lab.selector import ARMS  # noqa: E402

SEED = 41


def boot(values: List[float], *, resamples: int = 5000) -> Optional[Tuple[float, float]]:
    """Percentile bootstrap over the mean.  Seeded, so a rerun reports the same interval."""
    if len(values) < 2:
        return None
    rng = random.Random(SEED)
    means = []
    for _ in range(resamples):
        means.append(sum(rng.choice(values) for _ in values) / len(values))
    means.sort()
    return (round(means[int(0.025 * len(means))], 3), round(means[int(0.975 * len(means)) - 1], 3))


def _fmt(value: Optional[float], width: int = 7) -> str:
    return f"{'--' if value is None else f'{value:.1f}':>{width}s}"


def main() -> int:
    src = settings.workspace / "research" / "arm_sweep.json"
    if not src.exists():
        raise SystemExit(f"missing {src}\nrun `python -m scripts.arm_sweep` first")

    payload = json.loads(src.read_text(encoding="utf-8"))
    rows = payload["rows"]
    task_ids = payload["tasks"]

    per_arm: Dict[str, Dict[str, Optional[float]]] = {arm: {} for arm in ARMS}
    for task_id in task_ids:
        for result in rows[task_id]["results"]:
            per_arm[result["arm"]][task_id] = result["score"]["first_correct_cost"]

    print(
        f"tasks={len(task_ids)} budget={payload['budget']} max_rounds={payload['max_rounds']} "
        f"space={payload['max_candidates']} seed={payload['seed']} wall={payload['wall_seconds']}s\n"
    )

    header = f"{'arm':16s} {'hit':>5s} {'hit%':>6s} {'meanC':>7s} {'medC':>7s} {'ci95':>18s}"
    print(header)
    print("-" * len(header))
    summary: Dict[str, Dict[str, object]] = {}
    for arm in ARMS:
        costs = [c for c in per_arm[arm].values() if c is not None]
        mean = round(statistics.mean(costs), 3) if costs else None
        median = round(statistics.median(costs), 3) if costs else None
        ci = boot(costs)
        summary[arm] = {"hit": len(costs), "mean": mean, "median": median, "ci95": ci}
        ci_txt = f"[{ci[0]:.1f}, {ci[1]:.1f}]" if ci else "--"
        print(
            f"{arm:16s} {len(costs):>3d}/{len(task_ids):<2d} "
            f"{100 * len(costs) / len(task_ids):>5.0f}% "
            f"{_fmt(mean)} {_fmt(median)} {ci_txt:>18s}"
        )

    print("\npaired vs anchored_sct (other - anchored; negative = other is cheaper)")
    print(f"{'arm':16s} {'n':>3s} {'meanDelta':>10s} {'ci95':>20s}   verdict")
    paired: Dict[str, Dict[str, object]] = {}
    for arm in ARMS:
        if arm == "anchored_sct":
            continue
        deltas = []
        for task_id in task_ids:
            mine = per_arm["anchored_sct"].get(task_id)
            other = per_arm[arm].get(task_id)
            if mine is None or other is None:
                continue
            deltas.append(round(other - mine, 4))
        if not deltas:
            print(f"{arm:16s} {0:>3d} {'--':>10s} {'--':>20s}   没有可配对的任务")
            paired[arm] = {"n": 0, "mean_delta": None, "ci95": None}
            continue
        mean_delta = round(statistics.mean(deltas), 3)
        ci = boot(deltas)
        ci_txt = f"[{ci[0]:.1f}, {ci[1]:.1f}]" if ci else "--"
        if ci and ci[1] < 0:
            verdict = "显著更省"
        elif ci and ci[0] > 0:
            verdict = "显著更贵"
        else:
            verdict = "无显著差异"
        paired[arm] = {"n": len(deltas), "mean_delta": mean_delta, "ci95": ci}
        print(f"{arm:16s} {len(deltas):>3d} {mean_delta:>10.2f} {ci_txt:>20s}   {verdict}")

    print("\nper-task detail (cost to first correct; -- = never found one)")
    print(f"{'task':34s} {'truth':12s} " + " ".join(f"{a[:9]:>9s}" for a in ARMS))
    for task_id in task_ids:
        cells = [("--" if per_arm[arm].get(task_id) is None else f"{per_arm[arm][task_id]:.1f}")
                 for arm in ARMS]
        print(f"{task_id:34s} {str(rows[task_id]['truth']):12s} " + " ".join(f"{c:>9s}" for c in cells))

    # The ablation question, counted: does anchoring ever beat spending the credit evenly?
    print("\nablation counts (anchored_sct vs sct_mfws)")
    same = anchored_better = mfws_better = 0
    for task_id in task_ids:
        a = per_arm["anchored_sct"].get(task_id)
        b = per_arm["sct_mfws"].get(task_id)
        if a is None or b is None:
            continue
        if abs(a - b) < 1e-9:
            same += 1
        elif a < b:
            anchored_better += 1
        else:
            mfws_better += 1
    print(f"  identical cost: {same}   anchored cheaper: {anchored_better}   sct_mfws cheaper: {mfws_better}")

    out = src.with_name("arm_sweep_summary.json")
    out.write_text(
        json.dumps(
            {
                "tasks": len(task_ids),
                "budget": payload["budget"],
                "seed": payload["seed"],
                "by_arm": summary,
                "paired_vs_anchored": paired,
                "ablation": {"identical": same, "anchored_cheaper": anchored_better,
                             "sct_mfws_cheaper": mfws_better},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
