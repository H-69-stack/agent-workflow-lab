"""Read-only adapter onto the main system's declarative surface.

The lab deliberately does **not** import ``magent-main``.  Reaching into its Python would
couple two codebases at the level of implementation detail, and the first refactor there
would break experiments here silently.  What it does read is declarative: skill manifests
and schemas, workflow templates, agent profiles.  Those are contracts, and contracts are
stable enough to depend on.

One finding drove this module's shape: the main system's ``SkillRegistry`` is populated
from ``skills/*/skill_manifest.yaml``, **not** from ``schema.json``.  Only 2 of its 45
skill directories ship a schema at all.  An adapter that read schemas would therefore
report that a system with 22 registered capabilities has two — and worse, would happily
export a workflow naming skills that do not exist over there.  So manifests come first
and schemas refine them.

Everything is cached per-process and every read is guarded, because the main system is a
*moving* target: four of its schema files are not valid JSON at the time of writing, and
the two envelopes (``{input_schema, output_schema}`` vs bare JSON-Schema) both occur.
Problems are collected in ``self._problems`` and surfaced in :meth:`describe` instead of
raising — a registry view that silently shrinks is worse than one that admits why.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from lab.config import settings


@dataclass
class SkillSpec:
    name: str
    description: str = ""
    inputs: Dict[str, Any] = field(default_factory=dict)
    outputs: Dict[str, Any] = field(default_factory=dict)
    required: List[str] = field(default_factory=list)
    source: str = "magent-main"
    problem: str = ""
    agent: str = ""
    risk_level: str = ""
    #: "manifest" when the skill is registered by the main system's own loader,
    #: "schema-only" when a schema.json exists but no manifest registers it.  That
    #: distinction is load-bearing for export: publishing a workflow that names a
    #: schema-only skill fails the main system's runtime dependency check.
    registered: bool = False
    #: Which registry *track* declares this skill.  The main system has two:
    #: ``legacy`` (``skill_manifest.yaml``, loaded by ``SkillManifestLoader``) and
    #: ``v2`` (``manifest.yaml`` with ``apiVersion: magent.dev/v1alpha1``, loaded by
    #: ``CapabilityDiscovery`` and addressable as ``phm.skill.<kebab>``).  Both resolve
    #: at runtime, so both are publishable — but they are addressed differently, and an
    #: export that confuses the two gets a "skill does not exist" at publish time.
    track: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "required": list(self.required),
            "inputs": self.inputs,
            "outputs": self.outputs,
            "source": self.source,
            "problem": self.problem,
            "agent": self.agent,
            "risk_level": self.risk_level,
            "registered": self.registered,
            "track": self.track,
        }


def _manifest_to_spec(payload: Dict[str, Any], path: Path, problems: List[str]) -> SkillSpec:
    """Normalise either manifest track into properties.

    The main system has **two** live registries over the same ``skills/`` tree, and a
    workflow can name skills from either:

    * ``legacy`` — ``skill_manifest.yaml``, read by ``SkillManifestLoader``.  Shape::

          name / display_name / version / agent / category / description
          trigger_keywords: [..]
          required_inputs: [{name, type, description, default, enum}]
          optional_inputs: [{name, type, ...}]
          outputs: [..string or {name}..]
          risk_level / tool_chain

    * ``v2`` — ``manifest.yaml`` with ``apiVersion: magent.dev/v1alpha1`` and
      ``kind: Skill``, read by ``CapabilityDiscovery`` and addressable as
      ``phm.skill.<kebab-name>``.  ``SkillManifestLoader`` deliberately skips these.

    An adapter that only knew about one track would report half the system.  Note that
    only a couple of directories ship a ``schema.json`` at all, so schemas can refine an
    entry but must never be the primary source.
    """

    def entries(value: Any, *, optional: bool) -> Tuple[Dict[str, Any], List[str]]:
        props: Dict[str, Any] = {}
        required: List[str] = []
        for item in value or []:
            if isinstance(item, str):
                props[item] = {"type": "string", "x-optional": optional}
                continue
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("id") or item.get("key")
            if not name:
                continue
            spec: Dict[str, Any] = {"type": item.get("type") or "string"}
            for extra in ("description", "default", "enum"):
                if item.get(extra) is not None:
                    spec[extra] = item[extra]
            if optional:
                spec["x-optional"] = True
            else:
                required.append(str(name))
            props[str(name)] = spec
        return props, required

    is_v2 = str(payload.get("apiVersion") or "").startswith("magent.dev/") or (
        str(payload.get("kind") or "") == "Skill"
    )

    # v2 manifests carry their I/O under `spec:`; legacy puts it at the top level.
    spec_block = payload.get("spec") if isinstance(payload.get("spec"), dict) else payload
    assert isinstance(spec_block, dict)
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    body: Dict[str, Any] = {**payload, **meta, **spec_block}

    inputs, required = entries(body.get("required_inputs") or body.get("inputs"), optional=False)
    optional_props, _ = entries(body.get("optional_inputs"), optional=True)
    inputs.update(optional_props)

    # v2 often declares a JSON-Schema `inputSchema`/`outputSchema` under spec.
    for key in ("inputSchema", "input_schema"):
        schema = body.get(key)
        if isinstance(schema, dict):
            inputs.update(schema.get("properties") or {})
            required = sorted(set(required) | {str(v) for v in (schema.get("required") or [])})
            break

    # ... or points at a schema file via `spec.interface.input_schema`, which is a path
    # relative to the skill directory.  Without following it the exported workflow would
    # claim the skill takes no inputs at all — which is exactly the kind of quiet lie
    # that only surfaces at publish time.
    interface = body.get("interface") if isinstance(body.get("interface"), dict) else {}
    for key, target, is_input in (
        ("input_schema", "inputs", True),
        ("output_schema", "outputs", False),
    ):
        ref = interface.get(key) or body.get(f"{key}_path")
        if not isinstance(ref, str) or not ref:
            continue
        path_ref = (path.parent / ref).resolve()
        try:
            schema = json.loads(path_ref.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - report, never raise
            problems.append(f"{path.parent.name}/{ref}: {exc}")
            continue
        if not isinstance(schema, dict):
            continue
        props = schema.get("properties") or {}
        if is_input:
            inputs.update(props)
            required = sorted(set(required) | {str(v) for v in (schema.get("required") or [])})
        else:
            body.setdefault("_outputs_from_schema", props)

    outputs: Dict[str, Any] = {}
    declared_outputs = body.get("outputs")
    if declared_outputs is None:
        # `output_schema` is a *schema object*, not a list of names.  Iterating it would
        # yield its keys ("type", "properties") and file them as output names, which is
        # how a previous revision ended up claiming every skill outputs `type`.
        candidate = body.get("output_schema")
        declared_outputs = (
            candidate.get("properties", {}) if isinstance(candidate, dict) else candidate
        )
    if isinstance(declared_outputs, dict):
        declared_outputs = [{"name": k, "type": (v or {}).get("type") if isinstance(v, dict) else "object"}
                            for k, v in declared_outputs.items()]
    for item in declared_outputs or []:
        if isinstance(item, str):
            outputs[item] = {"type": "object"}
        elif isinstance(item, dict) and (item.get("name") or item.get("id")):
            outputs[str(item.get("name") or item.get("id"))] = {"type": item.get("type") or "object"}
    for name_, prop in (body.get("_outputs_from_schema") or {}).items():
        outputs.setdefault(str(name_), prop if isinstance(prop, dict) else {"type": "object"})

    governance = body.get("governance") if isinstance(body.get("governance"), dict) else {}
    capabilities = body.get("capabilities") or []
    # The v2 capability id is the name other parts of the system address it by
    # (`phm.skill.peak-spectrum-analysis`); `metadata.name` is the kebab directory name.
    declared = str(body.get("name") or "")
    if is_v2:
        name = declared or (capabilities[0] if capabilities else "") or path.parent.name
    else:
        name = declared or path.parent.name

    return SkillSpec(
        name=name,
        description=str(body.get("description") or "").strip(),
        inputs=inputs,
        outputs=outputs,
        required=required,
        agent=str(body.get("agent") or ""),
        risk_level=str(body.get("risk_level") or governance.get("risk_level") or ""),
        source=f"magent-main/skills/{path.parent.name}/{path.name}",
        registered=True,
        track="v2" if is_v2 else "legacy",
    )


def _load_skill(path: Path) -> Tuple[Optional[SkillSpec], str]:
    """Tolerate both schema envelopes, and report rather than raise on broken JSON."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, f"invalid JSON: {exc}"

    if not isinstance(payload, dict):
        return None, "schema root is not an object"

    name = str(payload.get("name") or payload.get("skill_name") or path.parent.name)
    description = str(payload.get("description") or "")

    # A schema file is a *schema*, so its `properties` are the fields.  Copying the whole
    # object would file "type"/"required"/"properties"/"additionalProperties" as if they
    # were input names — harmless-looking, and fatal to any export that iterates them.
    if "input_schema" in payload or "output_schema" in payload:
        in_schema = payload.get("input_schema") or {}
        out_schema = payload.get("output_schema") or {}
    elif payload.get("type") == "object" or "properties" in payload:
        # bare JSON-Schema: it describes the *input* object
        in_schema, out_schema = payload, {}
    else:
        in_schema, out_schema = {}, {}

    inputs = dict(in_schema.get("properties") or {}) if isinstance(in_schema, dict) else {}
    outputs = dict(out_schema.get("properties") or {}) if isinstance(out_schema, dict) else {}
    required = [str(v) for v in (in_schema.get("required") or []) if isinstance(v, str)]
    return (
        SkillSpec(
            name=name,
            description=description,
            inputs=inputs,
            outputs=outputs if isinstance(outputs, dict) else {},
            required=required,
        ),
        "",
    )


class RegistryAdapter:
    """Lazy, cached, read-only view of the main system's declarative registries."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root or settings.main_system)
        self._skills: Optional[List[SkillSpec]] = None
        self._workflows: Optional[List[Dict[str, Any]]] = None
        self._agents: Optional[List[Dict[str, Any]]] = None
        self._tools: Optional[List[Dict[str, Any]]] = None
        self._problems: List[str] = []

    # ---- skills
    @property
    def skills_dir(self) -> Path:
        return self.root / "skills"

    def skills(self) -> List[SkillSpec]:
        if self._skills is not None:
            return self._skills

        found: Dict[str, SkillSpec] = {}
        self._problems = []
        directory = self.skills_dir
        if not directory.is_dir():
            self._skills = []
            return self._skills

        # Pass 1: manifests.  This is the *authoritative* surface — the main system's
        # SkillRegistry is populated from skill_manifest.yaml, and only skills present
        # here can be named by a published workflow.
        for child in sorted(directory.iterdir()):
            if not child.is_dir() or child.name.startswith("__"):
                continue
            manifest = child / "skill_manifest.yaml"
            if not manifest.is_file():
                manifest = child / "manifest.yaml"
            if not manifest.is_file():
                continue
            try:
                payload = yaml.safe_load(manifest.read_text(encoding="utf-8"))
            except Exception as exc:
                self._problems.append(f"{child.name}/manifest: {exc}")
                continue
            if not isinstance(payload, dict):
                self._problems.append(f"{child.name}/manifest: not a mapping")
                continue
            spec = _manifest_to_spec(payload, manifest, self._problems)
            found[spec.name] = spec

        # Pass 2: schema.json.  Richer (real JSON-Schema with defaults/enums) but present
        # for only some skills.  It *refines* a manifest entry when both exist, and is
        # recorded as `registered=False` when it is the only declaration, so export can
        # refuse to claim the main system will accept it.
        #
        # The lookup is alias-aware on purpose: a v2 manifest names its skill
        # `peak-spectrum-analysis` while its sibling `schema.json` calls it
        # `peak_spectrum_analysis`.  Matching on the literal string would file the same
        # capability twice, once as registered and once as schema-only.
        by_alias: Dict[str, str] = {}
        for key in found:
            for alias in self._aliases(key):
                by_alias.setdefault(alias, key)

        for child in sorted(directory.iterdir()):
            if not child.is_dir() or child.name.startswith("__"):
                continue
            schema = child / "schema.json"
            if not schema.is_file():
                continue
            spec, problem = _load_skill(schema)
            if spec is None:
                self._problems.append(f"{child.name}/schema.json: {problem}")
                continue
            matched_key = None
            for alias in self._aliases(spec.name):
                if alias in by_alias:
                    matched_key = by_alias[alias]
                    break
            existing = found.get(matched_key) if matched_key else None
            if existing is not None:
                existing.inputs = {**existing.inputs, **spec.inputs}
                existing.required = sorted(set(existing.required) | set(spec.required))
                existing.outputs = existing.outputs or spec.outputs
                existing.description = existing.description or spec.description
                continue
            for alias in self._aliases(spec.name):
                by_alias.setdefault(alias, spec.name)
            found[spec.name] = spec

        self._skills = [found[k] for k in sorted(found)]
        return self._skills

    def skill_names(self) -> List[str]:
        return [s.name for s in self.skills()]

    def registered_skill_names(self) -> List[str]:
        """Only the skills the main system's own loaders will actually register."""
        return [s.name for s in self.skills() if s.registered]

    # ---- name resolution
    @staticmethod
    def _aliases(name: str) -> List[str]:
        """Every spelling under which the main system can address a skill.

        Three spellings are live: the raw declared name, the snake_case form the lab's
        kernel and its own capability table use, and the v2 capability id.  A workflow
        exported with the wrong one is *not* detected until publish time, so export
        resolves through this function rather than trusting the caller's spelling.
        """
        kebab = name.strip().replace("_", "-")
        snake = name.strip().replace("-", "_")
        out = [kebab, snake, f"phm.skill.{kebab}"]
        return list(dict.fromkeys(out))

    def resolve_skill(self, name: str) -> Optional[SkillSpec]:
        """Find a registered skill by any of its live spellings, or ``None``."""
        wanted = set(self._aliases(name))
        for spec in self.skills():
            if wanted & set(self._aliases(spec.name)):
                return spec
        return None

    def canonical_skill_name(self, name: str) -> Optional[str]:
        spec = self.resolve_skill(name)
        return spec.name if spec else None

    # ---- workflows
    def workflows(self) -> List[Dict[str, Any]]:
        if self._workflows is not None:
            return self._workflows

        found: List[Dict[str, Any]] = []
        directory = self.root / "config" / "workflows"
        if not directory.is_dir():
            self._workflows = found
            return found

        for path in sorted(directory.glob("*.y*ml")):
            try:
                payload = yaml.safe_load(path.read_text(encoding="utf-8"))
            except Exception as exc:
                self._problems.append(f"{path.name}: {exc}")
                continue
            if isinstance(payload, dict):
                payload["_source_file"] = path.name
                found.append(payload)
        self._workflows = found
        return found

    # ---- agents
    def agents(self) -> List[Dict[str, Any]]:
        if self._agents is not None:
            return self._agents

        # The main system's AgentRegistry is populated from config/agents/*.yaml (see
        # registries/agent_profile_loader.py).  agents/*/manifest.yaml is a different,
        # partly-populated tree, so prefer config/agents and fall back to it.
        found: List[Dict[str, Any]] = []
        for directory, pattern in (
            (self.root / "config" / "agents", "*.y*ml"),
            (self.root / "agents", "*/manifest.yaml"),
        ):
            if not directory.is_dir():
                continue
            for manifest in sorted(directory.glob(pattern)):
                try:
                    payload = yaml.safe_load(manifest.read_text(encoding="utf-8"))
                except Exception as exc:
                    self._problems.append(f"agent {manifest.name}: {exc}")
                    continue
                if not isinstance(payload, dict):
                    continue
                payload.setdefault("name", manifest.parent.name)
                payload.setdefault(
                    "_source_file", str(manifest.relative_to(self.root)).replace("\\", "/")
                )
                found.append(payload)
            if found:
                break
        self._agents = found
        return found

    def agent_names(self) -> List[str]:
        return [str(a.get("name")) for a in self.agents() if a.get("name")]

    # ---- tools
    def tools(self) -> List[Dict[str, Any]]:
        """Every tool the main system declares, from both of its two tool surfaces.

        ``config/tools/*.yaml`` holds the legacy ``- name: xxx_tool`` entries (registered
        into ToolRegistry at runtime), and ``tools/imported_phm/<pkg>/manifest.yaml`` holds
        the v2 ``kind: Tool`` packages whose id is ``phm.tool.<kebab>``.  Both are needed:
        ``bearing_envelope_svm`` — the only tool that can produce a real label — exists
        *only* in the v2 tree, so reading the legacy files alone would make an export look
        unexecutable when it is not.
        """
        if self._tools is not None:
            return self._tools

        found: List[Dict[str, Any]] = []
        config_dir = self.root / "config" / "tools"
        if config_dir.is_dir():
            for path in sorted(config_dir.glob("*.y*ml")):
                try:
                    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
                except Exception as exc:
                    self._problems.append(f"tools/{path.name}: {exc}")
                    continue
                entries = payload.get("tools") if isinstance(payload, dict) else None
                for entry in entries or []:
                    if not isinstance(entry, dict) or not entry.get("name"):
                        continue
                    found.append(
                        {
                            "name": str(entry["name"]),
                            "display_name": entry.get("display_name") or "",
                            "category": entry.get("category") or "",
                            "track": "legacy",
                            "source_file": path.name,
                        }
                    )

        imported_dir = self.root / "tools" / "imported_phm"
        if imported_dir.is_dir():
            for manifest in sorted(imported_dir.glob("*/manifest.yaml")):
                try:
                    payload = yaml.safe_load(manifest.read_text(encoding="utf-8"))
                except Exception as exc:
                    self._problems.append(f"tools/{manifest.parent.name}: {exc}")
                    continue
                if not isinstance(payload, dict):
                    continue
                meta = payload.get("metadata") or {}
                tool_id = str(meta.get("id") or "")
                if not tool_id:
                    continue
                kebab = tool_id.split(".")[-1]
                found.append(
                    {
                        "name": kebab,
                        "tool_id": tool_id,
                        "display_name": meta.get("display_name") or "",
                        "track": "v2",
                        "source_file": f"imported_phm/{manifest.parent.name}/manifest.yaml",
                    }
                )

        self._tools = found
        return found

    def tool_names(self) -> List[str]:
        """All spellings a workflow may use for a tool.

        ``phm.tool.bearing-envelope-svm``, ``bearing-envelope-svm`` and
        ``bearing_envelope_svm`` all resolve in the runtime ToolRegistry, and the main
        system's own workflow templates use the bare snake form — so a validator that
        knows only one spelling would produce false alarms.
        """
        names: List[str] = []
        for tool in self.tools():
            name = str(tool.get("name") or "")
            if not name:
                continue
            names.append(name)
            names.append(name.replace("-", "_"))
            names.append(name.replace("_", "-"))
            tool_id = str(tool.get("tool_id") or "")
            if tool_id:
                names.append(tool_id)
        return list(dict.fromkeys(names))

    # ---- wiring
    def agent_for_skill(self, skill: str) -> str:
        """Which agent owns a skill, according to the main system's own declarations.

        Order: the skill manifest (authoritative) → the main system's workflow templates
        → the capability kernel's declaration → a generic name.  This is how an exported
        workflow gets an ``agent`` field the main system recognises instead of one the
        lab invented.
        """
        from lab.kernel import capability

        for spec in self.skills():
            if spec.name == skill and spec.agent:
                return spec.agent

        for workflow in self.workflows():
            for node in workflow.get("nodes") or []:
                if isinstance(node, dict) and str(node.get("skill")) == skill:
                    agent = str(node.get("agent") or "")
                    if agent:
                        return agent
        cap = capability(skill)
        return cap.agent if cap else "SignalProcessingAgent"

    def describe(self) -> Dict[str, Any]:
        skills = self.skills()
        registered = [s for s in skills if s.registered]
        legacy = [s for s in skills if s.track == "legacy"]
        v2 = [s for s in skills if s.track == "v2"]
        return {
            "root": str(self.root),
            "available": self.root.is_dir(),
            "skill_count": len(skills),
            "registered_skill_count": len(registered),
            "schema_only_skill_count": len(skills) - len(registered),
            "legacy_track_count": len(legacy),
            "v2_track_count": len(v2),
            "skills_with_input_schema": sum(1 for s in skills if s.inputs),
            "skills_with_output_schema": sum(1 for s in skills if s.outputs),
            "workflow_count": len(self.workflows()),
            "agent_count": len(self.agents()),
            "tool_count": len(self.tools()),
            "legacy_tool_count": sum(1 for t in self.tools() if t.get("track") == "legacy"),
            "v2_tool_count": sum(1 for t in self.tools() if t.get("track") == "v2"),
            "problems": list(self._problems),
        }


_adapter = RegistryAdapter()


def registry() -> RegistryAdapter:
    return _adapter
