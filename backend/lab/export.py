"""Export a studied candidate as a workflow the main system can import and publish.

The lab and the main system do not use the same vocabulary for the same computation, and
pretending otherwise produces a file that imports cleanly and then fails at publish time
(``taskkernel.workflows._validate_runtime_dependencies`` only checks capability names when
someone hits *publish*, not on create).  So this module does three things separately and
visibly:

1. **Translate** structure into the main system's API payload
   (``{workflow_id, name, version, config, inputs, nodes, outputs, metadata}``).
2. **Resolve** every capability name through the main registry, so a name that will not
   publish is caught here rather than by a user clicking a button later.
3. **Report** the semantic drift it could not remove, as ``error`` / ``warning`` / ``info``
   issues, instead of silently emitting a workflow that means something different.

Two export profiles exist because the two systems factor the same physics differently:

``structural``
    One node in, one node out, same edges.  Preserves the graph that was actually
    measured — this is the right choice when the export is *evidence about a structure*.
    Nodes with no main-system counterpart are kept as ``unmapped`` issues, so the file is
    honestly incomplete rather than quietly different.

``native``
    Regrouped into the main system's own capability granularity.  The main system has no
    ``envelope_spectrum_analysis`` skill and no standalone envelope step at all: envelope
    features plus SVM classification live inside one capability
    (``svm_fault_diagnosis`` skill / ``bearing_envelope_svm`` tool).  So the lab's
    envelope+diagnosis pair fuses into a single node here.  This is the right choice when
    the export is meant to *run*, and the fusion is recorded in ``evidence.fusions``.

Neither profile invents capability names.  ``CAPABILITY_EXPORT`` is the whole map; a
missing entry is an error, not a guess.
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .contracts import WorkflowArtifact, WorkflowGraph

# --------------------------------------------------------------------------------------
# Capability map
# --------------------------------------------------------------------------------------

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


@dataclass(frozen=True)
class ExportSpec:
    """How one lab capability appears in the main system.

    ``skill`` is the name that must satisfy ``SkillRegistry.exists``.  ``tools`` must each
    satisfy ``ToolRegistry.exists``.  ``output_key`` is the node's declared output name in
    the main system, which matters because main-system references are always
    ``{{node_id.output_key.field}}`` while the lab writes ``{{node_id.field}}``.
    """

    agent: str
    skill: Optional[str]
    tools: Tuple[str, ...] = ()
    output_key: str = "result"
    #: lab field name -> (main output_key, field) if it differs from the node's own key.
    output_fields: Dict[str, str] = field(default_factory=dict)
    note: str = ""


CAPABILITY_EXPORT: Dict[str, ExportSpec] = {
    "equipment_data_query": ExportSpec(
        agent="DataAgent",
        skill="equipment_data_query",
        tools=("read_signal_file",),
        output_key="validated_signal",
        note="main skill returns {validated_signal: {signal, sample_rate, signal_length}}",
    ),
    "fft_spectrum_analysis": ExportSpec(
        agent="SignalProcessingAgent",
        skill="fft_spectrum_analysis",
        tools=("fft_analysis_tool",),
        output_key="fft_result",
        note="field names match the main skill's declared outputs",
    ),
    # The main system splits no envelope step out: it has no skill that takes a waveform
    # and returns envelope features.  The capability exists only as a tool
    # (phm.tool.bearing-envelope-svm), fused with classification.  Exporting it as a
    # standalone skill would be an invented name, so it is unmapped here and only
    # representable through the ``native`` profile's fusion.
    "envelope_spectrum_analysis": ExportSpec(
        agent="SignalProcessingAgent",
        skill=None,
        note="no main-system skill computes envelope features; it is fused into "
        "svm_fault_diagnosis + the bearing_envelope_svm tool",
    ),
    "bearing_characteristic_frequencies": ExportSpec(
        agent="SignalProcessingAgent",
        skill=None,
        tools=("bearing_characteristic_frequencies_tool",),
        note="a PHM method and a tool in the main system, not a skill",
    ),
    "spectral_peak_pick": ExportSpec(
        agent="SignalProcessingAgent",
        skill="peak-spectrum-analysis",
        tools=("phm.tool.peak-spectrum-analysis",),
        output_key="peak_result",
        note="nearest true counterpart: the v2 peak-spectrum-analysis skill returns "
        "{data, success, message, image, error}",
    ),
    "fault_diagnosis": ExportSpec(
        agent="FaultDiagnosisAgent",
        skill="fault_diagnosis",
        tools=("fault_pattern_match_tool",),
        output_key="diagnosis_result",
        note="main skill requires fft_result, not features_74; see binding warnings",
    ),
    "maintenance_recommendation": ExportSpec(
        agent="KnowledgeAgent",
        skill="maintenance_recommendation",
        tools=("knowledge_search_tool",),
        output_key="maintenance_result",
    ),
    "diagnostic_report_generation": ExportSpec(
        agent="ReportAgent",
        skill="diagnostic_report_generation",
        tools=(),
        output_key="report",
    ),
    "svm_fault_diagnosis": ExportSpec(
        agent="FaultDiagnosisAgent",
        skill="svm_fault_diagnosis",
        tools=("bearing_envelope_svm",),
        output_key="diagnosis_result",
        note="fused replacement for envelope_spectrum_analysis + fault_diagnosis",
    ),
}

#: The fused node used by the ``native`` profile.  The lab measures envelope extraction
#: and classification as two nodes because that is where fidelity can be injected
#: between them; the main system does both inside one capability.
FUSED_ENVELOPE_DIAGNOSIS = "svm_fault_diagnosis"


# --------------------------------------------------------------------------------------
# Issues
# --------------------------------------------------------------------------------------


@dataclass
class Issue:
    severity: str  # "error" | "warning" | "info"
    code: str
    message: str
    node_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "node_id": self.node_id,
        }


@dataclass
class ExportReport:
    """Everything a reader needs to decide whether to trust the exported file."""

    profile: str
    workflow: Dict[str, Any]
    issues: List[Issue] = field(default_factory=list)
    mapped: List[Dict[str, str]] = field(default_factory=list)
    unmapped: List[Dict[str, str]] = field(default_factory=list)
    fusions: List[Dict[str, Any]] = field(default_factory=list)
    dropped_bindings: List[Dict[str, str]] = field(default_factory=list)

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def publishable(self) -> bool:
        """True when nothing blocks publish.

        Warnings do not block: a warning is drift the reader is told about, and the main
        system explicitly allows publishing with binding caveats.  Errors do block.
        """
        return not self.errors

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile": self.profile,
            "publishable": self.publishable,
            "workflow": self.workflow,
            "issues": [i.to_dict() for i in self.issues],
            "mapped": self.mapped,
            "unmapped": self.unmapped,
            "fusions": self.fusions,
            "dropped_bindings": self.dropped_bindings,
            "counts": {
                "error": len(self.errors),
                "warning": len(self.warnings),
                "info": len([i for i in self.issues if i.severity == "info"]),
            },
        }


# --------------------------------------------------------------------------------------
# Reference rewriting
# --------------------------------------------------------------------------------------

_PLACEHOLDER = re.compile(r"^\{\{\s*([^{}]+?)\s*\}\}$")


def _rewrite_reference(value: str, node_output_keys: Dict[str, str]) -> str:
    """Turn ``{{n3.features_74}}`` into ``{{n3.envelope_result.features_74}}``.

    The main system resolves ``{{node_id.output_key.field}}`` — it looks the output up by
    the node's *declared output_key* and then walks the remaining path
    (``core/workflow_manager_v2.py: _resolve_node_reference``).  The lab resolve only ever
    wants ``{{node_id.field}}``, because in the lab a node's outputs are a flat dict.  So
    every node reference needs the output_key spliced in, or the import resolves to None
    and the node silently receives nothing.

    ``{{inputs.x}}`` is left alone: both systems read it from the run inputs.
    """
    match = _PLACEHOLDER.match(value.strip())
    if not match:
        return value
    reference = match.group(1).strip()
    if reference.startswith(("inputs.", "user.", "metadata.", "artifacts.")):
        return value
    parts = reference.split(".")
    if len(parts) < 2:
        return value
    node_id, rest = parts[0], parts[1:]
    output_key = node_output_keys.get(node_id)
    if not output_key:
        return value
    return "{{" + ".".join([node_id, output_key, *rest]) + "}}"


# --------------------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------------------


def _filter_nodes(
    graph: WorkflowGraph, keep: Iterable[str]
) -> Tuple[WorkflowGraph, List[str]]:
    """Sub-graph induced by ``keep``, with dependencies remapped to surviving ancestors.

    Dropping a node must not leave its children pointing at a node that no longer exists —
    the main system rejects ``depends_on`` naming an unknown id, so a remap is not a
    nicety.  Children are re-attached to the nearest surviving ancestor.
    """
    keep_set = set(keep)
    nodes = {n.node_id: n for n in graph.nodes}
    survivors = [n for n in graph.nodes if n.node_id in keep_set]
    dropped = [n.node_id for n in graph.nodes if n.node_id not in keep_set]

    def nearest_surviving(node_id: str, seen: Optional[set] = None) -> List[str]:
        seen = seen or set()
        if node_id in seen:
            return []
        seen.add(node_id)
        node = nodes[node_id]
        out: List[str] = []
        for parent in node.depends_on:
            if parent in keep_set:
                out.append(parent)
            elif parent in nodes:
                out.extend(nearest_surviving(parent, seen))
        # Preserve declaration order and drop duplicates without sorting, because the
        # lab's graph is written in intended execution order.
        return list(dict.fromkeys(out))

    rebuilt = []
    for node in survivors:
        clone = copy.deepcopy(node)
        clone.depends_on = nearest_surviving(node.node_id)
        rebuilt.append(clone)
    return WorkflowGraph(nodes=rebuilt), dropped


def _strip_dangling_references(
    graph: WorkflowGraph, dropped: Sequence[str]
) -> Tuple[WorkflowGraph, List[Dict[str, str]]]:
    """Remove input bindings that point at nodes the profile deleted.

    ``_filter_nodes`` re-attaches ``depends_on``, but an input like
    ``{{n2.dominant_frequency}}`` names the dropped node directly.  Leaving it produces a
    reference the main system resolves to ``None`` at runtime — the node runs with a
    missing argument and the failure surfaces far from the export.  Dropping the binding
    instead makes the loss visible here, in the report, where a reader can still act.
    """
    dropped_set = set(dropped)
    removed: List[Dict[str, str]] = []
    rebuilt: List[GraphNode] = []
    for node in graph.nodes:
        clone = copy.deepcopy(node)
        kept: Dict[str, Any] = {}
        for key, value in clone.inputs.items():
            reference = ""
            if isinstance(value, str):
                match = _PLACEHOLDER.match(value.strip())
                if match:
                    reference = match.group(1).strip()
            target = reference.split(".")[0] if reference else ""
            if target and target in dropped_set:
                removed.append(
                    {
                        "node_id": clone.node_id,
                        "input": key,
                        "reference": value if isinstance(value, str) else str(value),
                    }
                )
                continue
            kept[key] = value
        clone.inputs = kept
        rebuilt.append(clone)
    return WorkflowGraph(nodes=rebuilt), removed


def _fuse_envelope_diagnosis(graph: WorkflowGraph) -> Tuple[WorkflowGraph, List[Dict[str, Any]], List[str]]:
    """Collapse ``envelope_spectrum_analysis`` + ``fault_diagnosis`` into one node.

    Returns the new graph, a record of what was fused (for the evidence block), and the
    dropped node ids.  The envelope node's *inputs* are what the fused node needs: it has
    to see the waveform, which is what the envelope step consumed.  The diagnosis node's
    consumer edges must be re-pointed at the fused node, or the maintenance/report steps
    lose their producer.
    """
    nodes = {n.node_id: n for n in graph.nodes}
    envelope = next(
        (n for n in graph.nodes if n.skill == "envelope_spectrum_analysis"), None
    )
    diagnosis = next((n for n in graph.nodes if n.skill == "fault_diagnosis"), None)
    if envelope is None or diagnosis is None:
        return graph, [], []

    fused_id = diagnosis.node_id  # keep the id consumers already reference
    fused = copy.deepcopy(diagnosis)
    fused.skill = FUSED_ENVELOPE_DIAGNOSIS
    fused.agent = CAPABILITY_EXPORT[FUSED_ENVELOPE_DIAGNOSIS].agent
    fused.tools = list(CAPABILITY_EXPORT[FUSED_ENVELOPE_DIAGNOSIS].tools)
    fused.task_name = "包络谱 SVM 故障诊断"
    # Inputs come from the envelope node: the fused capability does demodulation itself,
    # so what it needs is the signal, not the envelope features.
    fused.inputs = copy.deepcopy(envelope.inputs)
    fused.depends_on = list(envelope.depends_on)
    fused.output_key = CAPABILITY_EXPORT[FUSED_ENVELOPE_DIAGNOSIS].output_key

    rebuilt = []
    for node in graph.nodes:
        if node.node_id == envelope.node_id:
            continue
        if node.node_id == fused_id:
            rebuilt.append(fused)
            continue
        clone = copy.deepcopy(node)
        # Anything that depended on the removed envelope step now depends on the fusion
        # that absorbed it.
        clone.depends_on = [
            fused_id if parent == envelope.node_id else parent for parent in clone.depends_on
        ]
        rebuilt.append(clone)

    fusion = {
        "fused_node_id": fused_id,
        "absorbed": [envelope.node_id],
        "capability": fused.skill,
        "tools": list(fused.tools),
        "reason": "the main system computes envelope features and SVM classification "
        "inside one capability, so a standalone envelope node has no counterpart",
        "fidelity_note": "fidelity that was injected between the envelope and "
        "classification steps cannot be reproduced by the fused node",
    }
    return WorkflowGraph(nodes=rebuilt), [fusion], [envelope.node_id]


# --------------------------------------------------------------------------------------
# Main payload
# --------------------------------------------------------------------------------------


def _default_inputs(graph: WorkflowGraph) -> List[Dict[str, Any]]:
    """Declare the run-time inputs the graph actually references.

    Derived from the bindings rather than hard-coded, so a candidate with no diagnosis
    node does not advertise a ``dataset`` input nothing reads.
    """
    referenced: List[str] = []
    for node in graph.nodes:
        for value in node.inputs.values():
            if not isinstance(value, str):
                continue
            for match in re.findall(r"\{\{\s*inputs\.([A-Za-z0-9_]+)\s*\}\}", value):
                if match not in referenced:
                    referenced.append(match)

    declared = {
        "signal": {
            "name": "signal",
            "type": "array",
            "description": "振动波形（实验室运行期注入，主系统由设备数据节点自行读取）",
            "required": False,
        },
        "sample_rate": {
            "name": "sample_rate",
            "type": "number",
            "description": "采样率 Hz",
            "required": False,
        },
        "dataset": {
            "name": "dataset",
            "type": "string",
            "description": "数据集标识，用于选择生产模型（cwru / hust / pu）",
            "required": False,
        },
        "equipment_id": {
            "name": "equipment_id",
            "type": "string",
            "description": "设备标识",
            "required": True,
        },
        "equipment_type": {
            "name": "equipment_type",
            "type": "string",
            "description": "设备类型",
            "required": False,
            "default": "bearing",
            "enum": ["bearing", "gearbox", "pump", "fan", "motor"],
        },
        "shaft_hz": {
            "name": "shaft_hz",
            "type": "number",
            "description": "转轴频率 Hz",
            "required": False,
        },
    }
    out = []
    for name in referenced:
        out.append(
            declared.get(
                name,
                {
                    "name": name,
                    "type": "string",
                    "description": f"未在实验室内核中登记的输入 {name}",
                    "required": False,
                },
            )
        )
    return out


def to_main_workflow(
    graph: WorkflowGraph,
    *,
    workflow_id: str,
    name: str,
    description: str = "",
    category: str = "diagnosis",
    version: str = "1.0.0",
    profile: str = "native",
    metadata: Optional[Dict[str, Any]] = None,
    max_parallel: int = 1,
    timeout: int = 600,
    retry_policy: str = "continue",
) -> Dict[str, Any]:
    """Build the payload ``POST /api/v1/workflows`` accepts.

    Status is always ``draft``: the main system forces that on create anyway, and an
    experiment result should never be able to publish itself.
    """
    node_output_keys: Dict[str, str] = {}
    nodes_payload: List[Dict[str, Any]] = []
    for index, node in enumerate(graph.topological_order(), start=1):
        spec = CAPABILITY_EXPORT.get(node.skill)
        output_key = (spec.output_key if spec else None) or node.output_key or "result"
        node_output_keys[node.node_id] = output_key

    for index, node in enumerate(graph.topological_order(), start=1):
        spec = CAPABILITY_EXPORT.get(node.skill)
        skill = (spec.skill if spec else None) or node.skill
        agent = (spec.agent if spec else None) or node.agent
        tools = list((spec.tools if spec else ()) or node.tools or ())
        inputs = {
            key: _rewrite_reference(value, node_output_keys) if isinstance(value, str) else value
            for key, value in node.inputs.items()
        }
        nodes_payload.append(
            {
                "id": node.node_id,
                "name": node.task_name or node.skill,
                "agent": agent,
                "skill": skill,
                "tools": tools,
                "dependsOn": list(node.depends_on),
                "inputs": inputs,
                "outputKey": node_output_keys[node.node_id],
                "riskLevel": node.risk_level if node.risk_level in ("low", "medium", "high") else "low",
                "timeoutSeconds": 120,
                "onFailure": node.on_failure if node.on_failure in ("stop", "continue", "retry") else "stop",
            }
        )

    # Expose the terminal artifacts as workflow outputs, deduplicated by source.
    # Reverse topological order puts consumers before producers, so the first time a
    # node's output appears it is the deepest one that consumes it.
    by_id = graph.by_id()
    outputs: List[Dict[str, Any]] = []
    seen_sources = set()
    for node_id in reversed(graph.topo_sort_ids()):
        source = f"{node_id}.{node_output_keys[node_id]}"
        if source in seen_sources:
            continue
        seen_sources.add(source)
        node = by_id[node_id]
        outputs.append(
            {
                "name": f"{node_id}_{node_output_keys[node_id]}",
                "from": source,
                "description": f"{node.skill} 产物",
            }
        )

    payload: Dict[str, Any] = {
        "workflow_id": workflow_id,
        "name": name,
        "version": version,
        "status": "draft",
        "category": category,
        "description": description,
        "config": {
            "maxParallel": max_parallel,
            "timeoutSeconds": timeout,
            "retryPolicy": retry_policy,
        },
        "inputs": _default_inputs(graph),
        "nodes": nodes_payload,
        "outputs": outputs,
        "metadata": {
            "author": "workflow-research-lab",
            "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tags": ["workflow-research-lab", "experiment-export", profile],
            **dict(metadata or {}),
        },
    }
    return payload


# --------------------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------------------


def validate_payload(payload: Dict[str, Any]) -> List[Issue]:
    """Re-apply the main system's own rules here, before anyone clicks publish.

    Mirrors ``taskkernel.workflows._validate_payload``.  Duplicating the rules is
    deliberate: this validator must run without the main system on the path (the lab is
    standalone), and a divergence shows up as a failing publish rather than a silent pass.
    """
    issues: List[Issue] = []
    workflow_id = str(payload.get("workflow_id") or payload.get("id") or "")
    if not ID_PATTERN.match(workflow_id):
        issues.append(
            Issue("error", "invalid_workflow_id",
                  f"workflow_id {workflow_id!r} must match {ID_PATTERN.pattern}")
        )
    if not str(payload.get("name") or "").strip():
        issues.append(Issue("error", "missing_name", "name is required"))
    if not str(payload.get("version") or "").strip():
        issues.append(Issue("error", "missing_version", "version is required"))

    config = payload.get("config") or {}
    for key in ("maxParallel", "timeoutSeconds"):
        value = config.get(key)
        if value is not None and (not isinstance(value, int) or value <= 0):
            issues.append(
                Issue("error", "invalid_config", f"config.{key} must be a positive int, got {value!r}")
            )

    input_names = [str(i.get("name") or "") for i in payload.get("inputs") or []]
    if any(not n for n in input_names):
        issues.append(Issue("error", "empty_input_name", "input names must not be empty"))
    if len(set(input_names)) != len(input_names):
        issues.append(Issue("error", "duplicate_input_name", "input names must be unique"))

    nodes = payload.get("nodes") or []
    if not nodes:
        issues.append(Issue("error", "no_nodes", "workflow must declare at least one node"))

    node_ids = [str(n.get("id") or "") for n in nodes]
    if len(set(node_ids)) != len(node_ids):
        issues.append(Issue("error", "duplicate_node_id", "node ids must be unique"))
    known = set(node_ids)
    for node in nodes:
        node_id = str(node.get("id") or "")
        for field_name in ("name", "agent", "skill"):
            if not str(node.get(field_name) or "").strip():
                issues.append(
                    Issue("error", "missing_node_field",
                          f"node {node_id} is missing {field_name}", node_id)
                )
        if node.get("riskLevel") not in ("low", "medium", "high"):
            issues.append(
                Issue("error", "invalid_risk_level",
                      f"node {node_id} riskLevel must be low/medium/high", node_id)
            )
        if node.get("onFailure") not in ("stop", "continue", "retry"):
            issues.append(
                Issue("error", "invalid_on_failure",
                      f"node {node_id} onFailure must be stop/continue/retry", node_id)
            )
        for parent in node.get("dependsOn") or []:
            if parent == node_id:
                issues.append(
                    Issue("error", "self_dependency", f"node {node_id} depends on itself", node_id)
                )
            elif parent not in known:
                issues.append(
                    Issue("error", "unknown_dependency",
                          f"node {node_id} depends on unknown node {parent}", node_id)
                )
    if not issues:
        issues.extend(_cycle_issues(nodes))
    return issues


def _cycle_issues(nodes: Sequence[Dict[str, Any]]) -> List[Issue]:
    """Kahn's algorithm; a residue means a cycle the main system will reject."""
    indegree = {str(n.get("id")): 0 for n in nodes}
    children: Dict[str, List[str]] = {node_id: [] for node_id in indegree}
    for node in nodes:
        node_id = str(node.get("id"))
        for parent in node.get("dependsOn") or []:
            if parent in indegree:
                indegree[node_id] += 1
                children[parent].append(node_id)
    queue = [node_id for node_id, degree in indegree.items() if degree == 0]
    visited = 0
    while queue:
        current = queue.pop()
        visited += 1
        for child in children[current]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if visited == len(indegree):
        return []
    residue = sorted(node_id for node_id, degree in indegree.items() if degree > 0)
    return [Issue("error", "cycle", f"dependency cycle among nodes {residue}")]


def validate_capabilities(
    payload: Dict[str, Any], adapter: Any
) -> List[Issue]:
    """Check every agent/skill/tool name against the main system's registry adapter.

    This is the check that catches the failure mode which made this module necessary:
    ``envelope_spectrum_analysis`` is a lab capability with no main-system skill, so an
    export naming it creates fine and then cannot publish.
    """
    issues: List[Issue] = []
    agents = set(adapter.agent_names())
    for node in payload.get("nodes") or []:
        node_id = str(node.get("id") or "")
        agent = str(node.get("agent") or "")
        skill = str(node.get("skill") or "")
        if agent and agent not in agents:
            issues.append(
                Issue("error", "unknown_agent", f"agent {agent!r} is not registered", node_id)
            )
        if skill and adapter.resolve_skill(skill) is None:
            issues.append(
                Issue("error", "unknown_skill",
                      f"skill {skill!r} does not resolve to a registered main-system skill",
                      node_id)
            )
        for tool in node.get("tools") or []:
            known = getattr(adapter, "tool_names", None)
            if callable(known) and str(tool) not in set(known()):
                issues.append(
                    Issue("warning", "unknown_tool",
                          f"tool {tool!r} is not in the declarative tool manifests; "
                          "confirm it exists in config/tools or tools/imported_phm before publishing",
                          node_id)
                )
    return issues


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


def export_candidate(
    graph: WorkflowGraph,
    *,
    profile: str = "native",
    workflow_id: str,
    name: str,
    description: str = "",
    adapter: Any = None,
    evidence: Optional[Dict[str, Any]] = None,
    provenance: Optional[Dict[str, Any]] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> ExportReport:
    """Translate one studied graph and report honestly on what survived translation.

    ``adapter`` is a :class:`lab.registry.RegistryAdapter`; when given, capability names
    are resolved against the real main-system registry instead of being taken on trust.
    """
    if profile not in ("native", "structural"):
        raise ValueError(f"unknown export profile {profile!r}; expected native or structural")

    working = graph
    fusions: List[Dict[str, Any]] = []
    if profile == "native":
        working, fusions, _ = _fuse_envelope_diagnosis(graph)

    # The main system requires every node to declare BOTH an agent and a skill
    # (``taskkernel/workflows.py:231`` — "节点 X 必须指定 Agent 和 Skill").  A capability
    # that exists only as a tool therefore cannot be a node at all; leaving it in produces
    # a file that is rejected before any registry check runs.  Remove those nodes and
    # re-attach their children, and report the removal as an explicit issue rather than
    # letting the graph shrink silently.
    tool_only = [
        n.node_id
        for n in working.nodes
        if n.skill in CAPABILITY_EXPORT and CAPABILITY_EXPORT[n.skill].skill is None
    ]
    unknown = [
        n.node_id
        for n in working.nodes
        if n.skill not in CAPABILITY_EXPORT
    ]
    removable = tool_only + unknown
    if removable:
        working, _ = _filter_nodes(
            working, {n.node_id for n in working.nodes} - set(removable)
        )

    # Nodes can disappear for two different reasons — a profile fusion absorbed them, or
    # they had no exportable skill — and both leave the same damage: an input like
    # ``{{n2.dominant_frequency}}`` still naming a node that is no longer in the graph.
    # Compare against the original rather than tracking each cause separately, so a new
    # reason to drop a node cannot reintroduce a dangling reference.
    working_ids = {n.node_id for n in working.nodes}
    removed_nodes = [n.node_id for n in graph.nodes if n.node_id not in working_ids]
    dropped_bindings: List[Dict[str, str]] = []
    if removed_nodes:
        working, dropped_bindings = _strip_dangling_references(working, removed_nodes)

    payload = to_main_workflow(
        working,
        workflow_id=workflow_id,
        name=name,
        description=description,
        profile=profile,
        metadata=extra_metadata,
    )

    issues = validate_payload(payload)
    if adapter is not None:
        issues.extend(validate_capabilities(payload, adapter))

    mapped: List[Dict[str, str]] = []
    unmapped: List[Dict[str, str]] = []

    # Capabilities that could not survive translation.  They are reported from the
    # *original* graph, not the filtered one: a node that was dropped is exactly the thing
    # a reader needs told about, and once it is gone from ``working`` nothing else would
    # mention it.
    for node in graph.nodes:
        spec = CAPABILITY_EXPORT.get(node.skill)
        if spec is not None and spec.skill is not None:
            continue
        if spec is None:
            reason = "not in CAPABILITY_EXPORT; add a mapping before exporting"
            code = "unmapped_capability"
            severity = "error"
        else:
            reason = spec.note or "no main-system skill counterpart"
            code = "capability_not_exportable"
            severity = "warning"
        unmapped.append(
            {"node_id": node.node_id, "capability": node.skill, "reason": reason}
        )
        issues.append(
            Issue(
                severity,
                code,
                f"{node.skill!r} cannot be an exported node: the main system requires every "
                f"node to declare both agent and skill (taskkernel/workflows.py:231), and "
                f"none exists for this capability. {reason}",
                node.node_id,
            )
        )

    for node in working.nodes:
        spec = CAPABILITY_EXPORT[node.skill]
        mapped.append(
            {
                "node_id": node.node_id,
                "lab_capability": node.skill,
                "main_skill": spec.skill,
                "main_agent": spec.agent,
                "note": spec.note,
            }
        )
        if spec.skill != node.skill:
            issues.append(
                Issue("warning", "skill_renamed",
                      f"{node.skill!r} exports as {spec.skill!r}: {spec.note}", node.node_id)
            )

    # Binding drift: an input that existed in the lab but has no field in the main
    # capability's declared outputs is a place where the imported workflow will receive
    # None.  Report it per-node instead of letting it fail at runtime.
    if adapter is not None:
        for node in working.nodes:
            spec = CAPABILITY_EXPORT.get(node.skill)
            if spec is None or spec.skill is None:
                continue
            resolved = adapter.resolve_skill(spec.skill)
            known_outputs = set(getattr(resolved, "outputs", []) or [])
            if not known_outputs:
                continue
            for key, value in node.inputs.items():
                if not isinstance(value, str):
                    continue
                match = _PLACEHOLDER.match(value.strip())
                if not match:
                    continue
                reference = match.group(1).strip()
                if reference.startswith(("inputs.", "user.", "metadata.")):
                    continue
                parts = reference.split(".")
                if len(parts) < 3:
                    continue
                upstream_key, field_name = parts[1], parts[2]
                if upstream_key not in known_outputs and field_name not in known_outputs:
                    issues.append(
                        Issue(
                            "warning",
                            "binding_field_unknown",
                            f"input {key!r} reads {reference!r}, but {spec.skill!r} declares "
                            f"outputs {sorted(known_outputs)}; rebind before publishing",
                            node.node_id,
                        )
                    )

    if removed_nodes:
        issues.append(
            Issue("info", "profile_removed_nodes",
                  f"profile {profile!r} removed nodes {removed_nodes} from the exported graph")
        )
    if dropped_bindings:
        issues.append(
            Issue(
                "warning",
                "dropped_bindings",
                f"{len(dropped_bindings)} input binding(s) removed because they referenced "
                f"nodes the profile deleted: {dropped_bindings}. Those arguments will be "
                "absent at runtime; rebind them in the main system if the node needs them.",
            )
        )
    # ``evidence``/``provenance`` are accepted but intentionally not folded into the
    # workflow payload: the POST body must contain only fields the main system knows, or
    # its schema validation rejects the import.  They belong in the artifact wrapper
    # (see :func:`build_artifact`).
    return ExportReport(
        profile=profile,
        workflow=payload,
        issues=issues,
        mapped=mapped,
        unmapped=unmapped,
        fusions=fusions,
        dropped_bindings=dropped_bindings,
    )


def build_artifact(
    report: ExportReport,
    *,
    evidence: Optional[Dict[str, Any]] = None,
    provenance: Optional[Dict[str, Any]] = None,
) -> WorkflowArtifact:
    """Wrap the translated workflow with the evidence that justifies it."""
    evidence_block = dict(evidence or {})
    evidence_block.update(
        {
            "export_profile": report.profile,
            "publishable": report.publishable,
            "issues": [i.to_dict() for i in report.issues],
            "mapped": report.mapped,
            "unmapped": report.unmapped,
            "fusions": report.fusions,
            # Travels with the artifact because it is the one loss the workflow body cannot
            # show: the binding is gone, so nothing in ``workflow`` records that the
            # original graph fed that input.  A reviewer needs it to judge the import.
            "dropped_bindings": report.dropped_bindings,
        }
    )
    now = datetime.now(timezone.utc)
    return WorkflowArtifact(
        artifact_id=f"wf-{uuid.uuid4().hex[:12]}",
        created_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        workflow=report.workflow,
        evidence=evidence_block,
        provenance=dict(provenance or {}),
    )


def dumps(artifact: WorkflowArtifact) -> str:
    """Serialise an artifact for download; UTF-8 with readable Chinese, not \\u escapes."""
    return json.dumps(artifact.to_dict(), ensure_ascii=False, indent=2)
