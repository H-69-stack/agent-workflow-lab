"""How much of the label channel is searchable, task by task.

Reports, per labelled task, at full fidelity: how many candidates exist, how many reach a
label, how many of those are *correct*, and how many distinct labels the space can produce.
A task with ``distinct_labels == 1`` is one where no search strategy can beat any other; a task
with ``correct == 0`` is one where the space contains no right answer at all.  Both are
reported so that an A-channel average cannot quietly average classifier error into algorithm
difference.

This is the step that decides *which* tasks the arm sweep is allowed to run on, so it runs
first and writes ``workspace/research/space_ceiling.json``.  Run from ``backend/``:

    python -m scripts.space_ceiling
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab import candidates as cand_mod  # noqa: E402
from lab import executor, taskset  # noqa: E402
from lab.config import settings  # noqa: E402
from lab.fidelity import LADDER, level_ctx  # noqa: E402

REF = next(lv for lv in LADDER if lv.operator == "none")


def main() -> int:
    settings.ensure()
    out_path = settings.workspace / "research" / "space_ceiling.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ts = taskset.taskset()
    rows = []
    for task in ts.labelled():
        space = cand_mod.enumerate_space(task["task_id"], max_candidates=200)
        reaching = [c for c in space if c.metadata.get("reaches_label")]
        preds: dict[str, int] = {}
        correct = 0
        for candidate in reaching:
            out = executor.run_candidate(candidate, task, level_ctx(REF.level_id))
            evaluation = out["evaluation"]
            status = next((k.status for k in evaluation.checks if k.kind == "label"), "missing")
            pred = (out["artifacts"].get("diagnosis_result") or {}).get("label")
            preds[str(pred)] = preds.get(str(pred), 0) + 1
            if status == "pass":
                correct += 1
        rows.append(
            {
                "task_id": task["task_id"],
                "dataset": task["dataset"],
                "truth": task["expected"]["label"],
                "space": len(space),
                "reaching": len(reaching),
                "correct": correct,
                "distinct_labels": len(preds),
                "predictions": preds,
            }
        )
        print(
            f"{task['task_id']:32s} truth={task['expected']['label']:12s} "
            f"reach={len(reaching):3d} correct={correct:3d} distinct={len(preds)} {preds}",
            flush=True,
        )

    solvable = [r for r in rows if r["correct"] > 0]
    nonflat = [r for r in rows if r["distinct_labels"] > 1]
    comparable = [r for r in rows if r["distinct_labels"] > 1 and r["correct"] > 0]
    summary = {
        "tasks": len(rows),
        "solvable": len(solvable),
        "unsolvable": len(rows) - len(solvable),
        "structurally_flat": len(rows) - len(nonflat),
        "nonflat": len(nonflat),
        # The arm sweep may only run on these: non-flat (so structure can change the answer)
        # AND containing at least one correct candidate (so a hit is possible at all).
        "comparable": len(comparable),
        "comparable_task_ids": [r["task_id"] for r in comparable],
        "by_dataset": {},
    }
    for row in rows:
        bucket = summary["by_dataset"].setdefault(row["dataset"], {"tasks": 0, "solvable": 0})
        bucket["tasks"] += 1
        bucket["solvable"] += 1 if row["correct"] > 0 else 0

    out_path.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n" + json.dumps({k: v for k, v in summary.items() if k != "comparable_task_ids"},
                            ensure_ascii=False, indent=2))
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
