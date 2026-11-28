"""Does a real candidate translate into a payload the main system's shape rules accept?

Translates the richest candidate under both export profiles and prints the report: which
capabilities map, which cannot, what got fused, and which bindings had to be dropped.  The
point is to make the losses *visible* — a silent shrink of the graph is the failure mode.
"""

from __future__ import annotations

import json

from tests._paths import BACKEND, add_to_path

add_to_path(BACKEND)

from lab import candidates, export, registry  # noqa: E402
from lab.taskset import taskset  # noqa: E402


def main() -> int:
    ts = taskset()
    task = ts.labelled()[0]
    print(f"task: {task['task_id']}  kind={task['kind']}  dataset={task['dataset']}")

    space = candidates.enumerate_space(task["task_id"], max_candidates=40)
    print(f"candidates in space: {len(space)}")

    richest = max(space, key=lambda c: len(c.graph.nodes))
    print(f"\npicked {richest.candidate_id}  ({len(richest.graph.nodes)} nodes)")
    for node in richest.graph.topological_order():
        print(f"  {node.node_id:4} {node.skill:34} <- {node.depends_on or ['(root)']}")

    adapter = registry.registry()
    print(f"\nregistry: {adapter.describe()['skill_count']} skills, {adapter.describe()['tool_count']} tools")

    for profile in ("native", "structural"):
        print("\n" + "=" * 78)
        report = export.export_candidate(
            richest.graph,
            profile=profile,
            workflow_id="wrl-check-" + profile,
            name=f"检查用导出 ({profile})",
            description="exported by tests/check_export.py",
            adapter=adapter,
            evidence={"note": "check_export"},
            provenance={"candidate_id": richest.candidate_id},
        )
        counts = report.to_dict()["counts"]
        print(f"PROFILE {profile}: publishable={report.publishable}  counts={counts}")

        for issue in report.issues:
            print(f"  [{issue.severity:7}] {issue.code:28} {issue.node_id or '-':5} {issue.message[:100]}")

        print("\n  nodes after translation:")
        for node in report.workflow["nodes"]:
            print(f"    {node['id']:4} {node['agent']:21} {node['skill']:24} tools={node['tools']}")
            for key, value in node["inputs"].items():
                print(f"         {key} = {value}")

        print("\n  declared inputs :", [i["name"] for i in report.workflow["inputs"]])
        print("  declared outputs:", [o["from"] for o in report.workflow["outputs"]])
        if report.dropped_bindings:
            print("  dropped bindings (dangling after node removal):")
            for item in report.dropped_bindings:
                print(f"    {item['node_id']}.{item['input']} was {item['reference']}")

        artifact = export.build_artifact(
            report,
            evidence={"check": True},
            provenance={"candidate_id": richest.candidate_id},
        )
        text = export.dumps(artifact)
        roundtrip = json.loads(text)["workflow"]["workflow_id"] == report.workflow["workflow_id"]
        print(f"\n  artifact: {len(text.encode('utf-8'))} bytes, roundtrip ok={roundtrip}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
