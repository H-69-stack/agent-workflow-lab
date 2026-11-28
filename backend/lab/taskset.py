"""The frozen task set, read without trusting its encoding.

The 74 tasks come from the main system's prepared task set.  Two traps, both real:

* The JSON stores Windows paths with non-UTF-8-escaped Chinese segments; loading it with
  the wrong codec yields mojibake paths that are nonetheless *valid strings*, so the error
  surfaces later as a ``FileNotFoundError`` pointing at a path that looks fine in a
  terminal.  Read as UTF-8 and verify the file exists at load time.
* ``kind`` decides which checks apply.  ``spectrum`` tasks deliberately carry no ``label``
  check, so mixing them into a label-accuracy figure silently inflates the denominator.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from lab.config import settings


@dataclass
class TaskSet:
    tasks: List[Dict[str, Any]]
    summary: Dict[str, Any]
    seed: Optional[int]
    schema_version: Optional[int]
    path: str

    def by_id(self) -> Dict[str, Dict[str, Any]]:
        return {t["task_id"]: t for t in self.tasks}

    def of_kind(self, kind: str) -> List[Dict[str, Any]]:
        return [t for t in self.tasks if t.get("kind") == kind]

    def labelled(self) -> List[Dict[str, Any]]:
        """Only the tasks that actually carry a label check — the study's real denominator."""
        out = []
        for task in self.tasks:
            checks = task.get("expected", {}).get("checks", [])
            if any(c.get("kind") == "label" for c in checks):
                out.append(task)
        return out

    def kinds(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for task in self.tasks:
            counts[task.get("kind", "?")] = counts.get(task.get("kind", "?"), 0) + 1
        return counts

    def datasets(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for task in self.tasks:
            counts[task.get("dataset", "?")] = counts.get(task.get("dataset", "?"), 0) + 1
        return counts

    def describe(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "loaded": True,
            "count": len(self.tasks),
            "kinds": self.kinds(),
            "datasets": self.datasets(),
            "labelled_count": len(self.labelled()),
            "seed": self.seed,
            "schema_version": self.schema_version,
            "summary": self.summary,
        }


class TasksetMissing(RuntimeError):
    pass


@lru_cache(maxsize=1)
def taskset() -> TaskSet:
    path = Path(settings.taskset)
    if not path.is_file():
        raise TasksetMissing(f"task set not found: {path}")

    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = list(payload.get("tasks") or [])

    missing = []
    for task in tasks:
        signal = task.get("signal_file")
        if not signal or not Path(signal).is_file():
            missing.append(task.get("task_id"))
            continue
        # The prepared file's own fs is authoritative: the cached array is already
        # resampled if the source needed it, and a stale metadata.sample_rate would make
        # every fs check fail for a reason that has nothing to do with the workflow.
        task.setdefault("fs_hz", (task.get("metadata") or {}).get("sample_rate"))

    if missing:
        raise TasksetMissing(
            f"{len(missing)} task signal(s) missing, first: {missing[0]} — regenerate the cache"
        )

    return TaskSet(
        tasks=tasks,
        summary=dict(payload.get("summary") or {}),
        seed=payload.get("seed"),
        schema_version=payload.get("schema_version"),
        path=str(path),
    )


def task(task_id: str) -> Optional[Dict[str, Any]]:
    return taskset().by_id().get(task_id)


def describe_error() -> Dict[str, Any]:
    """Non-throwing status for the UI, so a missing task set is visible instead of fatal."""

    path = Path(settings.taskset)
    if not path.is_file():
        return {"path": str(path), "loaded": False, "reason": "文件不存在"}
    try:
        return taskset().describe()
    except TasksetMissing as exc:
        return {"path": str(path), "loaded": False, "reason": str(exc)}
    except Exception as exc:
        return {"path": str(path), "loaded": False, "reason": repr(exc)}
