"""Check the model path: closed menu, live call, proposal validation, endpoint contract.

What this script answers that the others do not:

* Is the API key reachable, and does the endpoint answer at all?
* Does the **closed menu** only contain edits whose result is still a valid graph?  This is
  exhaustive over the whole enumerated space (~2.5k actions), because a single bad menu entry
  becomes a "the model chose badly" result that is really our defect.
* Does a live proposal come back parseable, and is anything outside the menu recorded as a
  *rejection* rather than silently accepted?
* Do the HTTP endpoints degrade to 503 (not 500) when no key is configured?

Exit codes: 0 = all assertions held (a missing key is a *skip*, printed as such);
1 = a real failure.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests._paths import add_to_path  # noqa: E402

add_to_path(Path(__file__).resolve().parent.parent)

from lab import candidates as candidate_mod  # noqa: E402
from lab import llm as llm_mod  # noqa: E402
from lab import llm_mutation  # noqa: E402
from lab import taskset as taskset_mod  # noqa: E402

failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(("  ok   " if condition else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not condition:
        failures.append(name)


def menu_guard() -> None:
    """Every menu entry, on every enumerated candidate, must produce an executable graph."""

    print("\n--- closed menu never produces a broken graph ---")
    tasks = taskset_mod.taskset().labelled()
    actions_checked = 0
    bad: list[str] = []

    for task in tasks:
        for cand in candidate_mod.enumerate_space(task["task_id"]):
            actions = llm_mutation.legal_actions(cand.graph)
            for action in actions:
                actions_checked += 1
                mutated = action.apply(cand.graph)
                if mutated is None:
                    bad.append(f"{cand.candidate_id}:{action.name}:{action.node_id} -> None")
                    continue
                dangling = llm_mutation.dangling_references(mutated)
                if dangling:
                    bad.append(f"{cand.candidate_id}:{action.name}:{action.node_id} -> dangling {dangling}")
                    continue
                if mutated.fingerprint() == cand.graph.fingerprint():
                    bad.append(f"{cand.candidate_id}:{action.name}:{action.node_id} -> no change")
                    continue
                try:
                    mutated.topo_sort_ids()
                except ValueError as exc:
                    bad.append(f"{cand.candidate_id}:{action.name}:{action.node_id} -> cycle {exc}")

    print(f"  tasks={len(tasks)} actions_checked={actions_checked}")
    check("menu entries all produce valid graphs", not bad, "; ".join(bad[:3]))

    # The specific defect this guard was written for: the root loader is bound to by every
    # signal consumer, so no amount of reparenting makes deleting it safe.
    seed = max(candidate_mod.enumerate_space(tasks[0]["task_id"]), key=lambda c: len(c.graph.nodes))
    droppable = llm_mutation.droppable_ids(seed.graph)
    read_by_others = llm_mutation.referenced_node_ids(seed.graph)
    check(
        "nodes read by others are never droppable",
        not (droppable & read_by_others),
        f"droppable={sorted(droppable)} read={sorted(read_by_others)}",
    )
    check("root loader not droppable", "n1" not in droppable)


def live_call() -> None:
    """Key present -> must work.  Key absent -> skip, but say so loudly."""

    print("\n--- live endpoint ---")
    cli = llm_mod.client()
    status = cli.describe()
    print(
        "  configured=%s model=%s base=%s"
        % (status["configured"], status["model"], status["base_url"])
    )
    if not status["configured"]:
        print(
            "  SKIPPED: no key.  Set WRL_LLM_API_KEY or fill workflow-research-lab/.env"
            " (see .env.example).  Everything else in this check still ran."
        )
        return

    try:
        pong = llm_mod.ping(cli)
    except llm_mod.LLMError as exc:
        check("live ping", False, f"{exc.kind}: {exc}")
        return

    print("  ping:", json.dumps(pong, ensure_ascii=False))
    check("live ping answered", pong["ok"] is True, pong.get("note", ""))
    check("model echoed", bool(pong["model"]))
    check("usage reported", pong["tokens_in"] > 0 and pong["tokens_out"] > 0)
    # The reasoning field must be *reported*, but it is legitimately 0 here: the prompt asks
    # for two characters and the model can answer without thinking.  Measured 0, 15 and 32 on
    # this exact ping across runs, so asserting > 0 makes the suite flaky for no reason.
    # The real "is this the reasoning model" evidence is collected after the proposal below,
    # where the task is hard enough that reasoning must show up.
    check("reasoning field reported", "reasoning_tokens" in pong)

    print("\n--- live proposal on a 7-node graph ---")
    task = taskset_mod.taskset().labelled()[0]
    space = candidate_mod.enumerate_space(task["task_id"])
    seed = max(space, key=lambda c: len(c.graph.nodes))
    menu = llm_mutation.legal_actions(seed.graph)
    print(f"  seed={seed.candidate_id} nodes={len(seed.graph.nodes)} menu={len(menu)}")

    proposal = llm_mutation.propose(seed, llm=cli)
    body = proposal.to_dict()
    print("  result:", json.dumps({k: v for k, v in body.items() if k != "llm"}, ensure_ascii=False)[:700])
    check("proposal returned something", bool(proposal.action or proposal.rejection))
    if proposal.accepted:
        check("accepted action came from the menu", any(
            a.name == proposal.action and a.node_id == proposal.node_id for a in menu
        ), f"{proposal.action}@{proposal.node_id}")
        check("child differs from parent", proposal.child_candidate_id != seed.candidate_id)
    else:
        # A rejection is a legitimate outcome (including an empty body from a starved budget),
        # so the assertion is that it is *named*, not that it did not happen.
        check("rejection is classified", bool(proposal.rejection), proposal.rejection)
    check("token usage recorded on the proposal", body["llm"].get("tokens_in", 0) > 0)
    # Reasoning evidence lives here, not on the ping: choosing among graph edits requires
    # deliberation, so this call reliably spends reasoning tokens.  If it reports 0 we are
    # talking to a different model than the one the paper names, and the cost table is wrong.
    check(
        "reasoning tokens spent on a real proposal",
        body["llm"].get("reasoning_tokens", 0) > 0,
        f"reasoning={body['llm'].get('reasoning_tokens')} finish={body['llm'].get('finish_reason')}",
    )

    print("\n  ledger:", json.dumps(cli.ledger.as_dict(), ensure_ascii=False))


def adversarial() -> None:
    """A proposal naming something outside the menu must be rejected, not applied."""

    print("\n--- off-menu proposals are rejected ---")
    task = taskset_mod.taskset().labelled()[0]
    seed = max(candidate_mod.enumerate_space(task["task_id"]), key=lambda c: len(c.graph.nodes))

    class FakeClient:
        """Returns a fixed body instead of calling out — no network, fully deterministic."""

        def __init__(self, body: str):
            self.body = body

        def complete_json(self, messages, **kwargs):  # noqa: ANN001, ANN003
            return llm_mod.extract_json(self.body), llm_mod.LLMResult(
                content=self.body, model="fake", finish_reason="stop", tokens_in=1, tokens_out=1
            )

    cases = {
        "invented action": '{"action": "delete_everything", "node_id": "n1", "rationale": "x"}',
        "drop a node others read": '{"action": "drop_node", "node_id": "n1", "rationale": "x"}',
        "wrong node for action": '{"action": "rewire_diagnosis_to_fft", "node_id": "n7", "rationale": "x"}',
        "not json at all": "我觉得应该删掉报告节点。",
        "empty body": "",
    }
    for name, body in cases.items():
        proposal = llm_mutation.propose(seed, llm=FakeClient(body))  # type: ignore[arg-type]
        check(f"rejected: {name}", not proposal.accepted, proposal.rejection or proposal.action)
        print(f"    -> rejection={proposal.rejection}")

    # And the positive control: a legal action in the menu must be accepted, otherwise the
    # rejections above prove nothing.
    menu = llm_mutation.legal_actions(seed.graph)
    legal = next((a for a in menu if a.name == "drop_node"), menu[0])
    good = json.dumps({"action": legal.name, "node_id": legal.node_id, "rationale": "control"})
    proposal = llm_mutation.propose(seed, llm=FakeClient(good))  # type: ignore[arg-type]
    check(f"accepted: legal {legal.name}@{legal.node_id}", proposal.accepted, proposal.rejection)


def endpoints() -> None:
    """HTTP contract, including the unconfigured path."""

    print("\n--- endpoints ---")
    os.environ["WRL_WORKSPACE"] = tempfile.mkdtemp(prefix="wrl-check-llm-")

    from fastapi.testclient import TestClient

    from lab.app import app

    with TestClient(app) as client:
        status = client.get("/api/llm/status")
        check("GET /api/llm/status 200", status.status_code == 200)
        text = status.text
        check("key never echoed", "sk-12f1fc14c40896eb0ebd7a217c46ad8c" not in text)

        tasks = client.get("/api/taskset", params={"kind": "diagnosis"}).json()["tasks"]
        task_id = tasks[0]["task_id"]

        actions = client.get("/api/llm/actions", params={"task_id": task_id})
        check("GET /api/llm/actions 200", actions.status_code == 200)
        check("menu non-empty", len(actions.json().get("actions") or []) > 0)

        unknown = client.post("/api/llm/mutations", json={"task_id": "nope"})
        check("unknown task -> 404", unknown.status_code == 404, str(unknown.status_code))

        if llm_mod.client().configured:
            ping = client.post("/api/llm/ping")
            check("POST /api/llm/ping 200", ping.status_code == 200, str(ping.status_code))
            if ping.status_code == 200:
                check("ping ok", ping.json().get("ok") is True)

        # Simulate an unconfigured install in memory; the .env on disk is left alone.
        live = llm_mod.client()
        saved = live.api_key
        live.api_key = ""
        try:
            unconfigured = client.post("/api/llm/ping")
            check("unconfigured -> 503 not 500", unconfigured.status_code == 503, str(unconfigured.status_code))
            check(
                "error kind surfaced",
                unconfigured.json().get("error") == "not_configured",
                json.dumps(unconfigured.json(), ensure_ascii=False),
            )
        finally:
            live.api_key = saved


def main() -> int:
    print("=" * 78)
    print("check_llm: model access, closed menu, proposal validation, endpoint contract")
    print("=" * 78)

    menu_guard()
    live_call()
    adversarial()
    endpoints()

    print("\n" + "=" * 78)
    if failures:
        print("FAILED:", ", ".join(failures))
        return 1
    print("check_llm passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
