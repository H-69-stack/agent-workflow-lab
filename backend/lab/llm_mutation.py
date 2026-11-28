"""Let the model propose structural edits — without letting it author the graph.

Why the model is fenced in
--------------------------
A workflow-optimisation study has to report how many *proposals* came back valid, because a
search policy that receives 90% unusable proposals is not the same algorithm as one that
receives 90% usable ones, even if both end up picking the same candidate.  So the model's job
here is deliberately narrow:

* It sees the current DAG and a **closed list of legal actions computed from that DAG**.
* It returns ``{"action": ..., "node_id": ..., "rationale": ...}``.
* The action is then executed by a **deterministic Python function** in :data:`ACTIONS`.

The model never writes a graph, never names a skill, never invents a node id.  Anything it
returns that is not in the closed list is recorded as a *rejection* with a reason — that
rejection rate is itself a measurable result, and pretending the proposal was fine would
destroy it.

This is the same discipline the main system applies to its own LLM mutation
(``research/workflow_selection/llm_mutation.py``: the model picks a target capability
*sequence*, and a deterministic compiler turns it into a legal DAG), and it is the reason
neither system has to trust generated code.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .contracts import Candidate, GraphNode, WorkflowGraph
from .llm import LLMClient, LLMError, LLMResult, client as default_client
from . import candidates as candidate_mod

SYSTEM_PROMPT = """你是 Agent 工作流结构编辑建议器，服务对象是一位研究 Agent 工作流优化的科研人员。

你的任务：在给定工作流 DAG 上，从【合法动作清单】中挑选**一个**动作，说明理由。

严格约束：
1. 只能从动作清单里选，不得发明动作名、技能名或节点名。
2. 只能使用 DAG 里真实存在的 node_id。
3. 只输出一个 JSON 对象，不要任何解释性文字、不要 markdown 代码块。

输出格式：
{"action": "<动作名>", "node_id": "<node_id 或空串>", "rationale": "<一句话理由>", "expected_effect": "<你预测对判定结果的影响>"}"""


# --------------------------------------------------------------------------- actions

@dataclass(frozen=True)
class Action:
    """One legal edit, pre-computed for a specific graph.

    ``apply`` is a pure function ``(graph) -> graph``; it is the *only* thing that ever
    mutates structure, which is what keeps the model out of the write path.
    """

    name: str
    node_id: str
    label: str
    rationale_hint: str
    apply: Callable[[WorkflowGraph], Optional[WorkflowGraph]] = field(repr=False)


def _clone(graph: WorkflowGraph) -> WorkflowGraph:
    return WorkflowGraph.from_dict(graph.to_dict())


_REF_PATTERN = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\.")


def referenced_node_ids(graph: WorkflowGraph) -> set:
    """Node ids that some node's ``inputs`` actually read.

    Two different things point at a node, and conflating them was a real bug here:
    ``depends_on`` is *ordering*, while an ``inputs`` binding like ``{{n1.signal}}`` is a
    *data read*.  Reparenting repairs the first and does nothing for the second — so a node
    whose waveform other nodes read cannot simply be deleted, no matter how the edges are
    rewired.  Measured consequence when I ignored this: ``drop_node n1`` was offered as
    legal, and n2/n3/n4 kept ``{{n1.signal}}`` bindings that would resolve to None, i.e. a
    graph that looks structurally valid and silently executes with empty inputs.
    """

    seen = set()
    for node in graph.nodes:
        for value in (node.inputs or {}).values():
            if isinstance(value, str):
                seen.update(_REF_PATTERN.findall(value))
    # ``{{inputs.x}}`` is the experiment's own payload, not a node reference; keeping it in
    # the set would only ever matter for a node literally named "inputs".
    seen.discard("inputs")
    return seen


def dangling_references(graph: WorkflowGraph) -> List[Dict[str, str]]:
    """Input bindings pointing at nodes that do not exist in this graph."""

    ids = {n.node_id for n in graph.nodes}
    problems: List[Dict[str, str]] = []
    for node in graph.nodes:
        for key, value in (node.inputs or {}).items():
            if not isinstance(value, str):
                continue
            for ref in _REF_PATTERN.findall(value):
                if ref not in ids and ref != "inputs":
                    problems.append({"node_id": node.node_id, "input": key, "reference": value})
    return problems


def _drop_node_factory(target_id: str) -> Callable[[WorkflowGraph], Optional[WorkflowGraph]]:
    def apply(graph: WorkflowGraph) -> Optional[WorkflowGraph]:
        nodes = [n for n in _clone(graph).nodes if n.node_id != target_id]
        if not nodes:
            return None
        victim = next((n for n in graph.nodes if n.node_id == target_id), None)
        if victim is None:
            return None
        for node in nodes:
            if target_id in node.depends_on:
                # Re-attach to the victim's parents.  Leaving the edge would point at a
                # node that no longer exists, which the main system rejects outright.
                node.depends_on = sorted(
                    {d for d in node.depends_on if d != target_id} | set(victim.depends_on)
                )
        candidate = WorkflowGraph(nodes=nodes)
        # Refuse rather than emit a graph with bindings into thin air.  The legality filter
        # in :func:`legal_actions` already excludes this case; this is the second lock, on
        # the same door, because a menu entry that computes as legal but applies to a broken
        # graph is exactly the failure this guard exists to catch.
        return None if dangling_references(candidate) else candidate

    return apply


def _insert_peak_after_factory(after_id: str) -> Callable[[WorkflowGraph], Optional[WorkflowGraph]]:
    def apply(graph: WorkflowGraph) -> Optional[WorkflowGraph]:
        nodes = _clone(graph).nodes
        source = next((n for n in nodes if n.node_id == after_id), None)
        if source is None or "frequencies" not in source.output_key:
            return None
        new_id = f"n{max(int(n.node_id.lstrip('n') or 0) for n in nodes) + 1}"
        insertion = GraphNode(
            node_id=new_id,
            agent="SignalProcessingAgent",
            skill="spectral_peak_pick",
            depends_on=[after_id],
            inputs={
                "frequencies": f"{{{{{after_id}.frequencies}}}}",
                "magnitudes": f"{{{{{after_id}.magnitudes}}}}",
                "top_k": 5,
            },
            output_key="peak_result",
            task_name="频谱峰值提取",
        )
        return WorkflowGraph(nodes=nodes + [insertion])

    return apply


def _rewire_diagnosis_to_fft_factory(diagnosis_id: str, spectrum_id: str) -> Callable[[WorkflowGraph], Optional[WorkflowGraph]]:
    def apply(graph: WorkflowGraph) -> Optional[WorkflowGraph]:
        nodes = _clone(graph).nodes
        diagnosis = next((n for n in nodes if n.node_id == diagnosis_id), None)
        if diagnosis is None:
            return None
        diagnosis.depends_on = sorted({spectrum_id})
        diagnosis.inputs = {"features_74": f"{{{{{spectrum_id}.features_74}}}}", "dataset": "{{inputs.dataset}}"}
        return WorkflowGraph(nodes=nodes)

    return apply


def _add_envelope_factory(feed_id: str) -> Callable[[WorkflowGraph], Optional[WorkflowGraph]]:
    def apply(graph: WorkflowGraph) -> Optional[WorkflowGraph]:
        nodes = _clone(graph).nodes
        if any(n.skill == "envelope_spectrum_analysis" for n in nodes):
            return None
        loader = next((n for n in nodes if n.skill == "equipment_data_query"), None)
        if loader is None:
            return None
        new_id = f"n{max(int(n.node_id.lstrip('n') or 0) for n in nodes) + 1}"
        envelope = GraphNode(
            node_id=new_id,
            agent="SignalProcessingAgent",
            skill="envelope_spectrum_analysis",
            depends_on=[loader.node_id],
            inputs={
                "signal": f"{{{{{loader.node_id}.signal}}}}",
                "sample_rate": f"{{{{{loader.node_id}.sample_rate}}}}",
            },
            output_key="envelope_result",
            task_name="包络谱分析",
        )
        # The consumer has to be re-pointed, otherwise the new node feeds nothing and the
        # edit looks like a no-op in the results — which would read as "the model's idea was
        # worthless" when the truth is "we inserted it and forgot to connect it".
        consumer = next((n for n in nodes if n.node_id == feed_id), None)
        if consumer is not None:
            consumer.depends_on = sorted(set(consumer.depends_on) | {new_id})
            if "features_74" in consumer.inputs:
                consumer.inputs["features_74"] = f"{{{{{new_id}.features_74}}}}"
        return WorkflowGraph(nodes=nodes + [envelope])

    return apply


def droppable_ids(graph: WorkflowGraph) -> set:
    """Nodes whose removal leaves a graph with no dangling input bindings.

    A node that some other node reads from (``{{n1.signal}}``) cannot go, no matter how many
    children get reparented — reparenting only rewrites ``depends_on``.  The root loader is
    the typical case: every signal consumer binds to it, so it is never droppable, and
    offering it was a defect in the first version of this menu.
    """

    read_by_others = referenced_node_ids(graph)
    droppable = set()
    for node in graph.nodes:
        # A node nobody reads can go, whether it is a branch point (children get reparented
        # to its parents) or a dead-end leaf (removal just stops paying for it).  A node
        # somebody reads cannot go at all.
        if node.node_id not in read_by_others:
            droppable.add(node.node_id)
    return droppable


def legal_actions(graph: WorkflowGraph) -> List[Action]:
    """Every edit that is legal *for this graph*, computed rather than remembered.

    Pre-computing matters: it is what lets us tell "the model proposed something illegal"
    apart from "the model proposed something we forgot to implement".  The prompt and the
    executor both read this same list, so they cannot disagree.

    "Legal" here means *applies to a graph that still works*, not merely "is a known verb".
    A menu of verbs that can only produce broken graphs is worse than a short menu: it makes
    the model look incompetent for choosing what we told it was allowed.
    """

    actions: List[Action] = []
    droppable = droppable_ids(graph)

    for node in graph.nodes:
        if node.node_id in droppable:
            actions.append(
                Action(
                    name="drop_node",
                    node_id=node.node_id,
                    label=f"删除节点 {node.node_id}（{node.skill}）",
                    rationale_hint="该节点的产物没有下游读取，删除可省一轮执行成本",
                    apply=_drop_node_factory(node.node_id),
                )
            )
        if "frequencies" in (node.output_key or "") and node.skill == "fft_spectrum_analysis":
            actions.append(
                Action(
                    name="insert_peak_pick",
                    node_id=node.node_id,
                    label=f"在 {node.node_id} 之后插入峰值提取",
                    rationale_hint="峰值提取能给出主频与边带位置，作为判定证据",
                    apply=_insert_peak_after_factory(node.node_id),
                )
            )

    diagnosis = next((n for n in graph.nodes if n.skill == "fault_diagnosis"), None)
    spectrum = next((n for n in graph.nodes if n.skill == "fft_spectrum_analysis"), None)
    if diagnosis is not None and spectrum is not None:
        actions.append(
            Action(
                name="rewire_diagnosis_to_fft",
                node_id=diagnosis.node_id,
                label=f"把 {diagnosis.node_id} 改为直接消费 {spectrum.node_id} 的 FFT 输出",
                rationale_hint="跳过包络解调可省一步，但会失去包络谱特征",
                apply=_rewire_diagnosis_to_fft_factory(diagnosis.node_id, spectrum.node_id),
            )
        )
    if diagnosis is not None and not any(n.skill == "envelope_spectrum_analysis" for n in graph.nodes):
        actions.append(
            Action(
                name="add_envelope_for_diagnosis",
                node_id=diagnosis.node_id,
                label=f"在 {diagnosis.node_id} 上游补一个包络谱节点",
                rationale_hint="包络谱是故障判定唯一可靠的输入，补上它才能产出 label",
                apply=_add_envelope_factory(diagnosis.node_id),
            )
        )

    # Deterministic order so two runs on the same graph offer the same menu.
    actions.sort(key=lambda a: (a.name, a.node_id))
    return actions


# --------------------------------------------------------------------------- prompting

def _describe_graph(graph: WorkflowGraph) -> str:
    lines = []
    for node in graph.nodes:
        deps = ",".join(node.depends_on) or "-"
        lines.append(
            f"- {node.node_id}: {node.agent}:{node.skill} "
            f"(depends_on=[{deps}], output_key={node.output_key or '-'})"
        )
    return "\n".join(lines)


def build_messages(candidate: Candidate, actions: List[Action]) -> List[Dict[str, str]]:
    menu = "\n".join(f"- {a.name} | node_id={a.node_id} | {a.label} | 提示：{a.rationale_hint}" for a in actions)
    user = (
        f"当前工作流（候选 {candidate.candidate_id}，任务 {candidate.task_id}）：\n"
        f"{_describe_graph(candidate.graph)}\n\n"
        f"合法动作清单（共 {len(actions)} 个）：\n{menu}\n\n"
        "请选一个动作并输出 JSON。"
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


# --------------------------------------------------------------------------- result

@dataclass
class Proposal:
    """One model proposal and what became of it.

    ``accepted`` is False for every reason a proposal can fail, and the reason is kept:
    aggregating "why proposals were rejected" is how the study reports proposal validity
    rather than quietly discarding bad ones.
    """

    candidate_id: str
    task_id: str
    accepted: bool
    action: str = ""
    node_id: str = ""
    rationale: str = ""
    expected_effect: str = ""
    rejection: str = ""
    child_candidate_id: Optional[str] = None
    parent_candidate_id: Optional[str] = None
    llm: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "task_id": self.task_id,
            "accepted": self.accepted,
            "action": self.action,
            "node_id": self.node_id,
            "rationale": self.rationale,
            "expected_effect": self.expected_effect,
            "rejection": self.rejection,
            "child_candidate_id": self.child_candidate_id,
            "parent_candidate_id": self.parent_candidate_id,
            "llm": self.llm,
        }


def _child(candidate: Candidate, graph: WorkflowGraph, action: Action, rationale: str) -> Optional[Candidate]:
    try:
        graph.topo_sort_ids()
    except ValueError:
        return None
    return Candidate(
        candidate_id=f"c-{graph.fingerprint()}",
        task_id=candidate.task_id,
        graph=graph,
        strategy="llm_mutation",
        parent_candidate_id=candidate.candidate_id,
        reason=f"{action.name}: {rationale}"[:400],
        metadata={
            **candidate.metadata,
            "mutation_source": "llm",
            "llm_action": action.name,
            "llm_target": action.node_id,
        },
    )


def propose(
    candidate: Candidate,
    *,
    llm: Optional[LLMClient] = None,
    max_tokens: int = 900,
    temperature: float = 0.0,
) -> Proposal:
    """Ask the model for one edit and validate it against the pre-computed menu."""

    llm = llm or default_client()
    actions = legal_actions(candidate.graph)
    if not actions:
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            rejection="no_legal_action",
            rationale="该图上没有任何合法结构编辑可供选择",
        )

    messages = build_messages(candidate, actions)
    try:
        parsed, result = llm.complete_json(messages, max_tokens=max_tokens, temperature=temperature)
    except LLMError as exc:
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            rejection=f"llm_error:{exc.kind}",
            rationale=str(exc)[:300],
        )

    meta = {
        "model": result.model,
        "finish_reason": result.finish_reason,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "reasoning_tokens": result.reasoning_tokens,
        "latency_s": round(result.latency_s, 3),
        "cost": result.cost,
        "raw": result.content[:600],
    }

    if parsed is None:
        # With a reasoning model an empty body is a *legitimate* observation: the budget was
        # consumed by reasoning before any JSON could be emitted.  Recording it as a
        # rejection keeps the proposal-validity rate honest.
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            rejection="no_json" if result.content.strip() else "empty_content",
            rationale=(
                "响应不是可解析的 JSON"
                if result.content.strip()
                else f"content 为空（finish_reason={result.finish_reason}）：推理 token 占满了 max_tokens 预算"
            ),
            llm=meta,
        )

    action_name = str(parsed.get("action") or "").strip()
    node_id = str(parsed.get("node_id") or "").strip()
    rationale = str(parsed.get("rationale") or "").strip()
    expected = str(parsed.get("expected_effect") or "").strip()

    named = [a for a in actions if a.name == action_name]
    if not node_id:
        # Without a node_id the action is only usable if it names exactly one target.
        # Silently taking the first of several would make "which node did the model mean"
        # unanswerable from the record, and the proposal table would attribute an edit the
        # model never asked for.
        chosen = named[0] if len(named) == 1 else None
        if chosen is None and len(named) > 1:
            return Proposal(
                candidate_id=candidate.candidate_id,
                task_id=candidate.task_id,
                accepted=False,
                action=action_name,
                node_id="",
                rationale=rationale,
                expected_effect=expected,
                rejection="ambiguous_action:node_id_required",
                llm=meta,
            )
    else:
        chosen = next((a for a in named if a.node_id == node_id), None)

    if chosen is None:
        valid_names = sorted({a.name for a in actions})
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            action=action_name,
            node_id=node_id,
            rationale=rationale,
            expected_effect=expected,
            rejection=f"unknown_action:{action_name}" if action_name not in valid_names else "node_mismatch",
            llm=meta,
        )

    mutated = chosen.apply(candidate.graph)
    if mutated is None:
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            action=action_name,
            node_id=node_id,
            rationale=rationale,
            expected_effect=expected,
            rejection="action_not_applicable",
            llm=meta,
        )

    child = _child(candidate, mutated, chosen, rationale)
    if child is None:
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            action=action_name,
            node_id=node_id,
            rationale=rationale,
            expected_effect=expected,
            rejection="cycle_or_invalid_graph",
            llm=meta,
        )

    if child.candidate_id == candidate.candidate_id:
        return Proposal(
            candidate_id=candidate.candidate_id,
            task_id=candidate.task_id,
            accepted=False,
            action=action_name,
            node_id=node_id,
            rationale=rationale,
            expected_effect=expected,
            rejection="no_structural_change",
            llm=meta,
        )

    return Proposal(
        candidate_id=candidate.candidate_id,
        task_id=candidate.task_id,
        accepted=True,
        action=action_name,
        node_id=chosen.node_id,
        rationale=rationale,
        expected_effect=expected,
        child_candidate_id=child.candidate_id,
        parent_candidate_id=candidate.candidate_id,
        llm=meta,
    )


def propose_for_task(task_id: str, *, seed_candidate_id: Optional[str] = None,
                     llm: Optional[LLMClient] = None, max_candidates: int = 40,
                     max_tokens: int = 900, temperature: float = 0.0) -> Dict[str, Any]:
    """Convenience wrapper for the API: pick a seed candidate, propose one edit on it."""

    space = candidate_mod.enumerate_space(task_id, max_candidates=max_candidates)
    if not space:
        return {"error": "no_candidates", "task_id": task_id}
    seed = next((c for c in space if c.candidate_id == seed_candidate_id), None) if seed_candidate_id else None
    # Default seed: the richest graph, because a degenerate 2-node DAG offers no interesting
    # edit and would make the model look useless for a reason that is our choice, not its.
    seed = seed or max(space, key=lambda c: len(c.graph.nodes))

    proposal = propose(seed, llm=llm, max_tokens=max_tokens, temperature=temperature)
    payload = proposal.to_dict()
    payload["seed_node_count"] = len(seed.graph.nodes)
    payload["legal_action_count"] = len(legal_actions(seed.graph))
    payload["seed_graph"] = seed.graph.to_dict()
    if proposal.accepted:
        actions = {a.name: a for a in legal_actions(seed.graph)}
        action = actions.get(proposal.action)
        mutated = action.apply(seed.graph) if action else None
        payload["child_graph"] = mutated.to_dict() if mutated else None
    return payload
