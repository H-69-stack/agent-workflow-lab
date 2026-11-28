"""The interchange contract.

This module is the *only* thing the main system and this lab must agree on.  It is
deliberately free of behaviour: pure data definitions plus their JSON form, so that a
workflow produced here can be validated there without importing anything.

Three artefacts cross the boundary:

``WorkflowGraph``
    The searchable object.  Nodes are ``(agent, skill)`` pairs, edges are artifact
    dependencies.  This is what a candidate *is*.

``FidelityLevel`` / ``FidelityObservation``
    What a candidate was evaluated *at*, and what came back.  The main system does not
    need this to run a workflow, but it needs it to know whether to trust the number
    attached to one.

``EvaluationResult``
    The verdict, four-valued on purpose (``pass``/``fail``/``blocked``/``undetermined``),
    because collapsing the last two into "fail" is how measurement starts lying.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


# --------------------------------------------------------------------------- enums

class CheckStatus(str, Enum):
    """Four-valued verdict.  Mirrors the main system's evaluator vocabulary verbatim."""

    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"
    UNDETERMINED = "undetermined"


class CandidateStatus(str, Enum):
    ACTIVE = "active"
    ELIMINATED = "eliminated"
    SELECTED = "selected"
    FAILED = "failed"


class StopReason(str, Enum):
    BUDGET_EXHAUSTED = "budget_exhausted"
    MAX_ROUNDS_EXHAUSTED = "max_rounds_exhausted"
    SEARCH_SPACE_EXHAUSTED = "search_space_exhausted"
    CONVERGED = "converged"


# --------------------------------------------------------------------------- graph

@dataclass
class GraphNode:
    node_id: str
    agent: str
    skill: str
    tools: List[str] = field(default_factory=list)
    depends_on: List[str] = field(default_factory=list)
    #: Input bindings.  Only whole-string references (``{{n1.signal}}`` / ``{{inputs.rpm}}``)
    #: are resolved, by design — see ``executor._resolve`` for why an expression language
    #: would make the search space unbounded.
    inputs: Dict[str, Any] = field(default_factory=dict)
    output_key: str = ""
    risk_level: str = "low"
    on_failure: str = "stop"
    task_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "agent": self.agent,
            "skill": self.skill,
            "tools": list(self.tools),
            "depends_on": list(self.depends_on),
            "inputs": dict(self.inputs),
            "output_key": self.output_key,
            "risk_level": self.risk_level,
            "on_failure": self.on_failure,
            "task_name": self.task_name or f"{self.agent}:{self.skill}",
        }


@dataclass
class WorkflowGraph:
    """A candidate workflow.  Topological order is derived, never stored."""

    nodes: List[GraphNode] = field(default_factory=list)

    # ---- structure helpers
    def node_ids(self) -> List[str]:
        return [n.node_id for n in self.nodes]

    def by_id(self) -> Dict[str, GraphNode]:
        return {n.node_id: n for n in self.nodes}

    def component_ids(self) -> List[str]:
        """The canonical ordered ``(agent, skill)`` chain — ids embed nonces, this does not."""
        return [f"{n.agent}:{n.skill}" for n in self.topological_order()]

    def topological_order(self) -> List[GraphNode]:
        order = self.topo_sort_ids()
        index = self.by_id()
        return [index[i] for i in order]

    def topo_sort_ids(self) -> List[str]:
        """Kahn's algorithm.  Ties broken by declaration order so results are stable."""
        known = self.by_id()
        indegree = {nid: 0 for nid in known}
        children: Dict[str, List[str]] = {nid: [] for nid in known}
        for node in self.nodes:
            for parent in node.depends_on:
                if parent in known:
                    indegree[node.node_id] += 1
                    children[parent].append(node.node_id)
        ready = [nid for nid in self.node_ids() if indegree[nid] == 0]
        out: List[str] = []
        while ready:
            nid = ready.pop(0)
            out.append(nid)
            for child in children[nid]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
        if len(out) != len(known):
            raise ValueError("workflow graph contains a cycle")
        return out

    def depth(self) -> int:
        """Longest path length.  The v3 plan uses this as a hard search-space budget."""
        order = self.topo_sort_ids()
        index = self.by_id()
        best: Dict[str, int] = {}
        for nid in order:
            parents = [p for p in index[nid].depends_on if p in index]
            best[nid] = 1 + max((best[p] for p in parents), default=0)
        return max(best.values(), default=0)

    def fingerprint(self) -> str:
        """Stable hash of the *structure*, independent of node ids and ordering.

        Node ids are canonicalised away (they embed nonces upstream); parameter bindings
        are kept, but with each node reference replaced by the referenced node's
        ``Agent:skill``, so two graphs that differ only in *what they compute* hash
        differently while two graphs that differ only in node naming do not.
        """
        index = self.by_id()

        def ref(value: Any) -> Any:
            if isinstance(value, str) and value.startswith("{{") and value.endswith("}}"):
                inner = value[2:-2].strip()
                node_ref, _, field_name = inner.partition(".")
                node = index.get(node_ref)
                if node is not None:
                    return f"{{{{{node.agent}:{node.skill}.{field_name}}}}}"
                return f"{{{{{inner}}}}}"
            if isinstance(value, dict):
                return {k: ref(v) for k, v in sorted(value.items())}
            if isinstance(value, (list, tuple)):
                return [ref(v) for v in value]
            return value

        canonical = json.dumps(
            sorted(
                [
                    {
                        "agent": n.agent,
                        "skill": n.skill,
                        "tools": sorted(n.tools),
                        "inputs": ref(n.inputs),
                        "output_key": n.output_key,
                        "parents": sorted(
                            f"{index[p].agent}:{index[p].skill}" for p in n.depends_on if p in index
                        ),
                    }
                    for n in self.nodes
                ],
                key=lambda item: (item["agent"], item["skill"], tuple(item["parents"])),
            ),
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nodes": [n.to_dict() for n in self.nodes],
            "ordered_components": self.component_ids(),
            "depth": self.depth(),
            "fingerprint": self.fingerprint(),
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "WorkflowGraph":
        nodes = []
        for item in payload.get("nodes") or []:
            nodes.append(
                GraphNode(
                    node_id=str(item.get("node_id") or item.get("id") or ""),
                    agent=str(item.get("agent") or ""),
                    skill=str(item.get("skill") or ""),
                    tools=[str(t) for t in item.get("tools") or []],
                    depends_on=[str(d) for d in (item.get("depends_on") or item.get("dependsOn") or [])],
                    inputs=dict(item.get("inputs") or {}),
                    output_key=str(item.get("output_key") or item.get("outputKey") or ""),
                    risk_level=str(item.get("risk_level") or item.get("riskLevel") or "low"),
                    on_failure=str(item.get("on_failure") or item.get("onFailure") or "stop"),
                    task_name=str(item.get("task_name") or item.get("name") or ""),
                )
            )
        return cls(nodes=nodes)


# --------------------------------------------------------------------------- fidelity

@dataclass
class FidelityLevel:
    """A rung on the ladder.  ``operator`` names a registered reduction, not free text."""

    level_id: str
    name: str
    rank: int
    operator: str
    data_fraction: float = 1.0
    estimated_cost: float = 1.0
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.rank < 0:
            raise ValueError("fidelity rank must be non-negative")
        if not 0 < self.data_fraction <= 1:
            raise ValueError("data_fraction must be in (0, 1]")
        if self.estimated_cost <= 0:
            raise ValueError("estimated_cost must be positive")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- checks

@dataclass
class CheckOutcome:
    kind: str
    status: str
    detail: str = ""
    observed: Any = None
    expected: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "status": self.status,
            "detail": self.detail,
            "observed": self.observed,
            "expected": self.expected,
        }


@dataclass
class EvaluationResult:
    """What one execution produced, and how it was judged."""

    valid: bool
    raw_utility: float
    checks: List[CheckOutcome] = field(default_factory=list)
    metric_scores: Dict[str, float] = field(default_factory=dict)
    constraint_violations: List[str] = field(default_factory=list)
    cost_penalty: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    @property
    def counts(self) -> Dict[str, int]:
        out = {s.value: 0 for s in CheckStatus}
        for check in self.checks:
            out[check.status] = out.get(check.status, 0) + 1
        return out

    @property
    def checked(self) -> int:
        return len(self.checks)

    @property
    def coverage(self) -> float:
        """Fraction of checks that produced a verdict rather than ``blocked``.

        This is the M-channel's second pillar: an evaluator that returns ``blocked``
        for everything has *high* accuracy and *zero* information.
        """
        if not self.checks:
            return 0.0
        return sum(1 for c in self.checks if c.status != CheckStatus.BLOCKED.value) / len(self.checks)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "raw_utility": round(float(self.raw_utility), 6),
            "counts": self.counts,
            "coverage": round(self.coverage, 6),
            "checks": [c.to_dict() for c in self.checks],
            "metric_scores": {k: round(float(v), 6) for k, v in self.metric_scores.items()},
            "constraint_violations": list(self.constraint_violations),
            "cost_penalty": round(float(self.cost_penalty), 6),
            "details": self.details,
        }


# --------------------------------------------------------------------------- records

@dataclass
class Candidate:
    candidate_id: str
    task_id: str
    graph: WorkflowGraph
    strategy: str
    parent_candidate_id: Optional[str] = None
    reason: str = ""
    status: str = CandidateStatus.ACTIVE.value
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def component_ids(self) -> List[str]:
        return self.graph.component_ids()

    @property
    def fingerprint(self) -> str:
        return self.graph.fingerprint()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "task_id": self.task_id,
            "strategy": self.strategy,
            "parent_candidate_id": self.parent_candidate_id,
            "reason": self.reason,
            "status": self.status,
            "component_ids": self.component_ids,
            "fingerprint": self.fingerprint,
            "depth": self.graph.depth(),
            "graph": self.graph.to_dict(),
            "metadata": self.metadata,
        }


@dataclass
class Observation:
    """One (candidate, fidelity) datapoint.  The atom of the whole study."""

    observation_id: str
    experiment_id: str
    candidate_id: str
    level_id: str
    fidelity_rank: int
    evaluation: EvaluationResult
    actual_cost: float
    wall_seconds: float
    round_index: int = 0
    trace: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "experiment_id": self.experiment_id,
            "candidate_id": self.candidate_id,
            "level_id": self.level_id,
            "fidelity_rank": self.fidelity_rank,
            "evaluation": self.evaluation.to_dict(),
            "actual_cost": round(float(self.actual_cost), 6),
            "wall_seconds": round(float(self.wall_seconds), 4),
            "round_index": self.round_index,
            "trace": self.trace,
        }


# --------------------------------------------------------------------------- export

EXPORT_SCHEMA_VERSION = 1


@dataclass
class WorkflowArtifact:
    """The thing that gets imported back into the main system.

    It is a *superset* of the main system's workflow YAML: the ``workflow`` field is
    exactly what ``POST /api/v1/workflows`` accepts, and everything else is evidence
    that travels with it but is ignored on import.
    """

    artifact_id: str
    created_at: str
    workflow: Dict[str, Any]
    evidence: Dict[str, Any]
    provenance: Dict[str, Any]
    schema_version: int = EXPORT_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "artifact_id": self.artifact_id,
            "created_at": self.created_at,
            "workflow": self.workflow,
            "evidence": self.evidence,
            "provenance": self.provenance,
        }
