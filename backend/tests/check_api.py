"""End-to-end HTTP check: drive the API exactly as the browser will.

Uses a temporary workspace so the check never pollutes the real lab database, and a small
task limit so it finishes in seconds.  Every step asserts, so a behavioural regression exits
non-zero instead of printing a warning nobody reads.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from tests._paths import BACKEND, add_to_path

WORKSPACE = Path(tempfile.mkdtemp(prefix="wrl-api-"))
os.environ["WRL_WORKSPACE"] = str(WORKSPACE)

add_to_path(BACKEND)

from fastapi.testclient import TestClient  # noqa: E402

from lab.app import app  # noqa: E402

TERMINAL = ("completed", "failed")


def wait(client: TestClient, experiment_id: str, limit: int = 600) -> dict:
    for _ in range(limit):
        payload = client.get(f"/api/experiments/{experiment_id}").json()
        if payload["status"] in TERMINAL:
            return payload
        time.sleep(0.25)
    raise AssertionError(f"experiment {experiment_id} did not finish within the deadline")


def main() -> int:
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200 and health.json()["ok"] is True, health.text
    print("health:", health.json())

    status = client.get("/api/status").json()
    taskset_info = status["taskset"]
    assert taskset_info["count"] == 74, taskset_info
    assert taskset_info["labelled_count"] == 37, taskset_info
    print("taskset:", {k: taskset_info[k] for k in ("count", "labelled_count", "kinds", "datasets")})

    registry_info = status["registry"]
    assert registry_info["skill_count"] == 44, registry_info
    print(f"registry: {registry_info['skill_count']} skills, {registry_info['tool_count']} tools, "
          f"{len(registry_info['problems'])} broken schema files")

    classifiers = status["classifiers"]["detail"]
    assert classifiers["available"] is True, classifiers
    print("classifiers:", [c.get("dataset") for c in classifiers.get("classifiers") or []])

    catalog = client.get("/api/catalog").json()
    assert len(catalog["capabilities"]) == 8, len(catalog["capabilities"])
    assert len(catalog["analysis_paths"]) == 5, len(catalog["analysis_paths"])
    print(f"catalog: {len(catalog['capabilities'])} capabilities, {len(catalog['analysis_paths'])} paths")

    tasks = client.get("/api/taskset", params={"kind": "diagnosis"}).json()["tasks"]
    assert len(tasks) == 37, len(tasks)
    task_id = tasks[0]["task_id"]

    space = client.get("/api/candidates", params={"task_id": task_id}).json()
    # The space carries a bandwidth axis (64/32/16/8 bands), so it is neither all-reaching nor
    # flat: 36 of 38 candidates reach the label check and four distinct bandwidths appear among
    # them.  Asserted as properties instead of exact counts, because the count depends on how
    # many tails and paths exist and that is a design choice, not a contract.
    assert len(space["candidates"]) >= 30, len(space["candidates"])
    assert space["stats"]["reaches_label"] >= 30, space["stats"]
    assert space["stats"]["distinct_bandwidths"] > 1, space["stats"]
    print(f"candidates: {len(space['candidates'])} in space, {space['stats']['reaches_label']} reach a "
          f"label, {space['stats']['distinct_bandwidths']} distinct bandwidths")

    # ---- M channel ---------------------------------------------------------------
    created = client.post("/api/experiments/instrument", json={"name": "check-instrument", "task_limit": 6})
    assert created.status_code == 200, created.text
    instrument_id = created.json()["experiment_id"]
    final = wait(client, instrument_id)
    assert final["status"] == "completed", final.get("error")
    detail = client.get(f"/api/experiments/{instrument_id}/instrument").json()
    assert detail["instrument"]["coverage"] == 1.0, detail["instrument"]
    assert len(detail["per_task"]) == 6, len(detail["per_task"])
    print(f"M channel: coverage={detail['instrument']['coverage']} "
          f"accuracy={detail['instrument']['accuracy']:.3f} tasks={len(detail['per_task'])}")

    # ---- F channel ---------------------------------------------------------------
    created = client.post("/api/experiments/fidelity", json={"name": "check-fidelity", "task_limit": 6})
    assert created.status_code == 200, created.text
    fidelity_id = created.json()["experiment_id"]
    final = wait(client, fidelity_id)
    assert final["status"] == "completed", final.get("error")
    table = client.get(f"/api/experiments/{fidelity_id}/fidelity").json()
    rungs = table["rungs"]
    assert len(rungs) == 6, len(rungs)
    assert sum(1 for r in rungs if r["is_reference"]) == 1, "exactly one rung is the baseline"
    reference = next(r for r in rungs if r["is_reference"])
    assert reference["spearman"] == 1.0, reference
    print("F channel rungs:")
    for rung in rungs:
        print(f"  {rung['level_id']:3} acc={rung.get('accuracy'):.3f} rho={rung.get('spearman')} "
              f"flip={rung.get('flip_rate'):.3f} ref={rung['is_reference']}")

    events = client.get(f"/api/experiments/{fidelity_id}/events").json()["events"]
    assert len(events) > 30, len(events)
    assert events[0]["type"] == "experiment.started", events[0]
    print(f"events: {len(events)}, first types {[e['type'] for e in events[:4]]}")

    # ---- export ------------------------------------------------------------------
    exported = client.post("/api/export", json={"task_id": task_id, "profile": "native"})
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert body["report"]["publishable"] is True, body["report"]
    artifact_id = body["artifact"]["artifact_id"]
    download = client.get(f"/api/artifacts/{artifact_id}/download")
    assert download.status_code == 200, download.status_code
    assert download.headers["content-type"].startswith("application/json"), download.headers
    print(f"export: publishable={body['report']['publishable']} counts={body['report']['counts']} "
          f"bytes={len(download.content)}")

    # ---- S/A channel ---------------------------------------------------------------
    # One task, one arm: this check is about the HTTP surface and the frozen response shape,
    # not about the science (which lives in tests/check_search.py and docs/sa-results.md).
    created = client.post(
        "/api/experiments/search",
        json={"name": "check-search", "task_id": task_id, "algorithm": "anchored_sct", "budget": 12.0, "max_rounds": 120},
    )
    assert created.status_code == 200, created.text
    search_id = created.json()["experiment_id"]
    final = wait(client, search_id)
    assert final["status"] == "completed", final.get("error")
    report = client.get(f"/api/experiments/{search_id}/search").json()
    assert report["tasks"] == [task_id], report.get("tasks")
    assert len(report["results"]) == 1, len(report["results"])
    result = report["results"][0]
    for key in ("arm", "task_id", "budget", "spent", "stop_reason", "selected_candidate_id",
                "component_credits", "rung_profile", "score", "round_count"):
        assert key in result, f"search result missing {key}: {sorted(result)}"
    assert result["round_count"] > 0, result
    assert "rounds" not in result, "per-round rows must stay out of the aggregate payload"
    rounds = client.get(
        f"/api/experiments/{search_id}/search/rounds", params={"task_id": task_id, "arm": result["arm"]}
    )
    assert rounds.status_code == 200, rounds.text
    rounds_body = rounds.json()
    assert len(rounds_body["rounds"]) == result["round_count"], (
        len(rounds_body["rounds"]), result["round_count"]
    )
    assert rounds_body["learning_curve"], "a run with rounds must have a learning curve"
    print(f"S/A channel: arm={result['arm']} spent={result['spent']}/{result['budget']} "
          f"rounds={result['round_count']} stop={result['stop_reason']}")

    # ---- refusals: each must refuse, and for the stated reason ----------------------
    unlabelled = [t for t in client.get("/api/taskset").json()["tasks"] if "label" not in t["checks"]]
    assert unlabelled, "the taskset is expected to contain spectrum tasks without a label check"
    no_label = client.post(
        "/api/experiments/search", json={"task_id": unlabelled[0]["task_id"], "budget": 5.0}
    )
    assert no_label.status_code == 400, no_label.status_code
    assert "label" in no_label.json()["detail"], no_label.json()

    bad_algorithm = client.post("/api/experiments/search", json={"task_id": task_id, "algorithm": "nope"})
    assert bad_algorithm.status_code == 400, bad_algorithm.status_code

    missing_reference = client.post("/api/experiments/fidelity", json={"name": "bad", "level_ids": ["F0"]})
    assert missing_reference.status_code == 400, missing_reference.status_code
    assert "reference rung" in missing_reference.json()["detail"], missing_reference.json()

    unknown = client.get("/api/experiments/does-not-exist")
    assert unknown.status_code == 404, unknown.status_code
    print("refusals: unlabelled-task=400, unknown-algorithm=400, "
          "missing-baseline=400, unknown-experiment=404 — all as designed")

    print(f"\nworkspace: {WORKSPACE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
