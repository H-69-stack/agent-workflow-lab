"""Hand the exported payload to the REAL main system: create() then publish().

This is the only check that proves the export contract, because ``publish()`` is where the
main system validates that every agent/skill/tool name actually resolves
(``taskkernel/workflows.py: _validate_runtime_dependencies``).  A payload that imports but
will not publish is precisely the failure mode this module exists to prevent, so asserting
on our own validator alone would prove nothing.

``_WORKFLOW_DIR`` is redirected to a temp directory so the check does not leave a draft
workflow inside ``magent-main/config/workflows/``.
"""

from __future__ import annotations

import logging
import os

from tests._paths import BACKEND, MAIN_SYSTEM, add_to_path

add_to_path(MAIN_SYSTEM, BACKEND)

logging.disable(logging.CRITICAL)
os.chdir(MAIN_SYSTEM)

import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

from core.runtime_initializer import initialize_runtime  # noqa: E402

# Both calls are required: get_runtime_components() alone returns None for all three
# registries, which would make every name look unregistered and the check look catastrophic.
if not initialize_runtime():
    raise SystemExit("main system runtime failed to initialise")

import taskkernel.workflows as mw  # noqa: E402

from lab import candidates, export, registry, taskset  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="wrl-import-"))
mw._WORKFLOW_DIR = tmp
mw._HISTORY_DIR = tmp / ".history"

ts = taskset.taskset()
task = next(t for t in ts.tasks if t["kind"] == "diagnosis")
space = candidates.enumerate_space(task["task_id"])
# The richest candidate exercises both fusion and node removal, which is where the export
# contract actually breaks.  Testing only a 3-node graph would prove the easy case.
cand = max(space, key=lambda c: len(c.graph.nodes))
print(f"task {task['task_id']}  candidate {cand.candidate_id}  nodes {len(cand.graph.nodes)}")

adapter = registry.registry()
service = mw.WorkflowCatalogService()
failures = 0

for profile in ("native", "structural"):
    wid = f"wrl-import-{profile}"
    report = export.export_candidate(
        cand.graph,
        profile=profile,
        workflow_id=wid,
        name=f"实验室导出 ({profile})",
        description="exported by workflow-research-lab",
        adapter=adapter,
    )
    print(f"\n=== {profile}: publishable={report.publishable} counts={report.to_dict()['counts']}")

    if not report.publishable:
        failures += 1
        print("  refusing to import: errors present")
        for issue in report.errors:
            print("   ", issue.message[:160])
        continue

    try:
        created = service.create(report.workflow)
        print(f"  create OK  status={created.get('status')}  nodes={len(created.get('nodes') or [])}")
    except Exception as exc:  # noqa: BLE001
        failures += 1
        print(f"  create FAILED: {type(exc).__name__}: {exc}")
        details = getattr(exc, "details", None)
        if details:
            print(f"    details={details}")
        continue

    try:
        published = service.publish(wid)
        print(f"  publish OK status={published.get('status')}")
    except Exception as exc:  # noqa: BLE001
        failures += 1
        print(f"  publish FAILED: {type(exc).__name__}: {exc}")
        details = getattr(exc, "details", None)
        if details:
            print(f"    details={details}")

print(f"\ntemp dir: {tmp}")
print("workflow files written:", sorted(p.name for p in tmp.glob("*.yaml")))
print("\nRESULT:", "all profiles imported and published" if failures == 0 else f"{failures} profile(s) failed")
return_code = 1 if failures else 0
raise SystemExit(return_code)
