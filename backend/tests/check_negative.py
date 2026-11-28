"""Negative control: a validator that only ever says OK proves nothing.

Each case corrupts exactly one thing the main system rejects at create/publish, then asserts
that our own export validator reports it as an ``error`` — or that the main system itself
rejects the payload.  If a case passes here *and* the main system accepts it, a check is
missing.  Exits non-zero when any case goes undetected.
"""

from __future__ import annotations

import copy
import logging
import os

from tests._paths import BACKEND, MAIN_SYSTEM, add_to_path

add_to_path(MAIN_SYSTEM, BACKEND)

logging.disable(logging.CRITICAL)
os.chdir(MAIN_SYSTEM)

import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Callable, Dict, List, Optional  # noqa: E402

from core.runtime_initializer import initialize_runtime  # noqa: E402

if not initialize_runtime():
    raise SystemExit("main system runtime failed to initialise")

import taskkernel.workflows as mw  # noqa: E402

from lab import candidates, export, registry, taskset  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="wrl-neg-"))
mw._WORKFLOW_DIR = tmp
mw._HISTORY_DIR = tmp / ".history"

adapter = registry.registry()
service = mw.WorkflowCatalogService()

ts = taskset.taskset()
task = next(t for t in ts.tasks if t["kind"] == "diagnosis")
cand = max(candidates.enumerate_space(task["task_id"]), key=lambda c: len(c.graph.nodes))
base = export.export_candidate(
    cand.graph, profile="native", workflow_id="neg-base", name="neg", adapter=adapter
)
assert base.publishable, "baseline must be publishable, else the control is meaningless"


def our_errors(payload: Dict) -> List[str]:
    issues = export.validate_payload(payload)
    issues.extend(export.validate_capabilities(payload, adapter))
    return [i.code for i in issues if i.severity == "error"]


def main_rejects(payload: Dict) -> str:
    """Run the main system on the payload exactly as given.

    The id is part of what some cases test, so it must not be supplied from outside: an
    override would either repair a bad id or file the workflow under an id the later publish
    call cannot find.
    """
    wid = str(payload.get("workflow_id") or "")
    try:
        service.create(payload)
    except Exception as exc:  # noqa: BLE001
        return f"create {type(exc).__name__}: {str(exc)[:70]}"
    try:
        service.publish(wid)
    except Exception as exc:  # noqa: BLE001
        return f"publish {type(exc).__name__}: {str(exc)[:70]}"
    return ""


cases: List[tuple[str, List[str], str]] = []


def case(code: str, mutate: Optional[Callable[[Dict], None]] = None) -> None:
    payload = copy.deepcopy(base.workflow)
    payload["workflow_id"] = f"neg-{code}"
    if mutate is not None:
        mutate(payload)
    ours = our_errors(payload)
    # Only importable payloads are worth handing to the main system; when our validator
    # already refuses it, the control has demonstrated what it needed to.
    if ours:
        theirs = "not attempted (we already reported errors)"
    else:
        theirs = main_rejects(payload) or "ACCEPTED (!!)"
    cases.append((code, ours, theirs))


case("unknown_skill", lambda p: p["nodes"][1].__setitem__("skill", "no_such_skill"))
case("unknown_agent", lambda p: p["nodes"][1].__setitem__("agent", "NoSuchAgent"))
case("bad_id", lambda p: p.__setitem__("workflow_id", "-bad-start"))
case("duplicate_node", lambda p: p["nodes"][1].__setitem__("id", p["nodes"][0]["id"]))
case("missing_skill", lambda p: p["nodes"][1].pop("skill", None))
case("bad_risk", lambda p: p["nodes"][0].__setitem__("riskLevel", "extreme"))
case("bad_failure_policy", lambda p: p["nodes"][0].__setitem__("onFailure", "explode"))


def add_cycle(p: Dict) -> None:
    p["nodes"][0]["dependsOn"] = [p["nodes"][-1]["id"]]


case("cycle", add_cycle)
case("dangling_dep", lambda p: p["nodes"][0]["dependsOn"].append("n999"))

print(f"{'case':20} {'our errors':46} main system")
print("-" * 120)
undetected = 0
for code, ours, theirs in cases:
    if not ours and "ACCEPTED" in theirs:
        undetected += 1
    print(f"{code:20} {str(ours)[:45]:46} {theirs}")

print(f"\ncases with no detection at all: {undetected} / {len(cases)}")
raise SystemExit(1 if undetected else 0)
