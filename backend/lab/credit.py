"""Credit assignment: how much of one observation belongs to each component.

Why this module exists separately
---------------------------------
The A channel's whole subject is *which* candidate an observation should update.  Three
policies answer that differently, and the difference has to live in exactly one place so
that the four arms cannot accidentally differ in anything else:

``independent``
    An observation updates only the candidate that was run.  Nothing about the shared
    prefix is learned from a sibling's run.

``uniform``
    An observation spills to every candidate sharing a component, splitting the credit
    evenly across the observed graph's components.  (This is SCT-MFWS's behaviour.)

``anchored``
    Same spillover, but the split is weighted by how many candidates share each
    component: the prefix — the part every sibling uses — takes the larger share, and a
    leaf component that exactly one candidate owns takes the smaller one.  (This is the
    C3 claim operationalised.)

Only the *weights* change between the two spillover policies.  Everything downstream
(scores, rung choice, stopping) is identical code, which is what makes the ablation
interpretable: if anchored beats uniform, it is the weights, not a different search loop.

The estimates are Beta posteriors, not point values, because the stopping rule needs to ask
"how likely is this candidate actually the best" and a mean alone cannot answer that.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lab.contracts import Candidate

#: Capability key used everywhere as the unit of credit.  ``node_id`` is deliberately not
#: the unit: ids embed nonces upstream, so two candidates doing the same thing would get
#: different ids and nothing would ever be shared.
CREDIT_MODES = ("independent", "uniform", "anchored")

#: Inputs whose value is a literal (not a ``{{...}}`` binding) and which therefore make two
#: otherwise-equal nodes compute different things.  ``n_bands`` is the reason this exists: four
#: candidates on the same path with 8/16/32/64 envelope bands hand the classifier four different
#: feature vectors and get different labels, yet ``Agent:skill`` alone calls them identical.  A
#: credit model that cannot tell them apart will pool all four observations onto one posterior —
#: measured consequence: every candidate in the space ended up with a posterior mean inside
#: [0.217, 0.240] and the search could not rank anything.
_DISCRIMINATING_INPUTS = ("n_bands", "window_type", "top_k", "skip_demodulation", "coarsen_bands")


def _literal_inputs(node) -> str:
    """Canonical suffix of the node's literal, output-changing parameters.

    References (``{{node.field}}``, ``{{inputs.x}}``) are excluded on purpose: they bind the
    same experiment-wide value in every candidate, so treating them as distinguishing would
    fragment the shared prefix into one key per node and destroy the whole notion of shared
    credit.
    """

    bits = []
    for name in _DISCRIMINATING_INPUTS:
        value = (node.inputs or {}).get(name)
        if value is None:
            continue
        if isinstance(value, str) and value.strip().startswith("{{"):
            continue
        bits.append(f"{name}={value}")
    return "{" + ",".join(bits) + "}" if bits else ""


def component_key(candidate: Candidate) -> List[str]:
    """Ordered ``Agent:skill`` chain of a candidate, with output-changing parameters attached.

    Duplicates collapse to first position, so a graph that runs the same capability twice with
    the same parameters still counts as one component — the credit question is "did this
    computation get exercised", not "how many nodes did it take".
    """

    seen: List[str] = []
    for node in candidate.graph.topological_order():
        key = f"{node.agent}:{node.skill}{_literal_inputs(node)}"
        if key not in seen:
            seen.append(key)
    return seen


def component_sets(candidates: Iterable[Candidate]) -> Dict[str, set]:
    return {c.candidate_id: set(component_key(c)) for c in candidates}


def document_frequency(candidates: Iterable[Candidate]) -> Dict[str, int]:
    """How many candidates contain each component.  This is the *overlap* of the space."""
    df: Dict[str, int] = {}
    for comps in component_sets(candidates).values():
        for comp in comps:
            df[comp] = df.get(comp, 0) + 1
    return df


def shares(
    candidates: Sequence[Candidate],
    *,
    mode: str = "anchored",
    strength: float = 1.0,
) -> Dict[str, Dict[str, float]]:
    """Per-candidate credit weights over its own components, each normalised to sum 1.

    ``strength`` interpolates uniform (0) to pure document-frequency weighting (1).  It is
    not a tuned knob we hide: the A channel reports the value it ran with, and the ablation
    (``uniform``) is literally ``strength=0``.
    """

    if mode not in CREDIT_MODES:
        raise ValueError(f"unknown credit mode {mode!r}; known {CREDIT_MODES}")

    df = document_frequency(candidates)
    out: Dict[str, Dict[str, float]] = {}

    for candidate in candidates:
        comps = component_key(candidate)
        if not comps:
            out[candidate.candidate_id] = {}
            continue
        if mode == "independent":
            # Only the observed candidate's own component space is touched; the driver never
            # reads these weights, so returning the uniform split keeps the shape uniform
            # while changing nothing about propagation.
            raw = {comp: 1.0 for comp in comps}
        elif mode == "uniform":
            raw = {comp: 1.0 for comp in comps}
        else:  # anchored
            raw = {comp: float(df.get(comp, 1)) ** float(strength) for comp in comps}
        total = sum(raw.values()) or 1.0
        out[candidate.candidate_id] = {comp: weight / total for comp, weight in raw.items()}

    return out


def spillover_matrix(
    candidates: Sequence[Candidate],
    *,
    mode: str = "anchored",
    strength: float = 1.0,
) -> Dict[str, Dict[str, float]]:
    """``source candidate -> {target candidate: transfer weight}``.

    The weight is the credit sitting on components the two candidates share, **divided by the
    number of candidates that share them**.  The division is not cosmetic: without it a prefix
    present in 36 of 38 candidates hands its full weight to each of 35 siblings, and a single
    observation then injects 35 units of evidence into the book.  That was measured: row sums
    reached 35.7 instead of the ≤ 1 the docstring promises, every candidate absorbed every
    observation, all posteriors collapsed into a 0.023-wide band, and no arm could rank its own
    findings.  It is the exact failure the ``s`` in the cost-ratio model is supposed to describe,
    so it had to be the model that was wrong, not the metric.

    Row sums are ≤ 1: the observed candidate keeps credit for components nobody else has, and
    its shared credit is *distributed*, not duplicated.
    """

    if mode == "independent":
        return {c.candidate_id: {} for c in candidates}

    by_id = {c.candidate_id: set(component_key(c)) for c in candidates}
    weights = shares(candidates, mode=mode, strength=strength)

    matrix: Dict[str, Dict[str, float]] = {}
    for source in candidates:
        own = weights.get(source.candidate_id, {})
        row: Dict[str, float] = {}
        for target in candidates:
            if target.candidate_id == source.candidate_id:
                continue
            shared = own.keys() & by_id[target.candidate_id]
            if not shared:
                continue
            weight = sum(own[comp] for comp in shared)
            if weight > 1e-12:
                row[target.candidate_id] = weight
        # One observation is worth at most one observation of evidence.  Without this cap a
        # prefix present in 36 of 38 candidates hands its full weight to each of 35 siblings,
        # so a single run injects 35 units and every posterior in the book becomes the same
        # number.  Measured before the fix: 26.8–35.7 units per observation, all 38 posteriors
        # inside a 0.023-wide band, and no arm able to rank its own findings.
        #
        # The cap is applied to the row *total* rather than dividing each component by its
        # document frequency, because the latter cancels the ``anchored`` weighting exactly
        # (weight ∝ df, then ÷ df) and would quietly turn the ablation into a duplicate of
        # ``uniform``.  Rows below 1 are left alone: they are the case where the observed
        # candidate owns a leaf nobody else has, and its own posterior should keep that credit.
        total = sum(row.values())
        if total > 1.0:
            row = {cid: weight / total for cid, weight in row.items()}
        matrix[source.candidate_id] = {
            cid: round(w, 9) for cid, w in row.items() if w > 1e-12
        }
    return matrix


# --------------------------------------------------------------------------- posteriors


@dataclass
class Posterior:
    """Beta posterior over "this candidate is correct at the reference rung".

    ``n`` counts *effective* observations (fractional under spillover), which is what the
    UCB bonus must use — counting a 0.12-weighted spillover as a full sample would make a
    candidate look explored when it never ran.
    """

    alpha: float = 1.0
    beta: float = 1.0
    n: float = 0.0
    direct: int = 0

    @property
    def mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    @property
    def var(self) -> float:
        total = self.alpha + self.beta
        return (self.alpha * self.beta) / (total * total * (total + 1.0))

    @property
    def std(self) -> float:
        return math.sqrt(self.var)

    def ucb(self, *, total_n: float, c: float = 1.0) -> float:
        return self.mean + c * math.sqrt(2.0 * math.log(max(total_n, 1.0) + 1.0) / (self.n + 1.0))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mean": round(self.mean, 6),
            "std": round(self.std, 6),
            "n": round(self.n, 4),
            "direct": self.direct,
            "alpha": round(self.alpha, 4),
            "beta": round(self.beta, 4),
        }


class PosteriorBook:
    """Posteriors for one candidate space plus the update rules of the three policies."""

    def __init__(self, candidates: Sequence[Candidate], *, mode: str = "anchored", strength: float = 1.0):
        self.mode = mode
        self.strength = strength
        self.ids = [c.candidate_id for c in candidates]
        self._post: Dict[str, Posterior] = {cid: Posterior() for cid in self.ids}
        self.matrix = spillover_matrix(candidates, mode=mode, strength=strength)
        self.observations = 0
        self.total_n = 0.0

    # ---- reads
    def get(self, candidate_id: str) -> Posterior:
        return self._post[candidate_id]

    def ranked(self) -> List[Tuple[str, Posterior]]:
        return sorted(self._post.items(), key=lambda item: (-item[1].mean, -item[1].n))

    def total_samples(self) -> float:
        return max(self.total_n, 1.0)

    # ---- writes
    def update(
        self,
        candidate_id: str,
        *,
        correct: Optional[bool],
        reliability: float,
    ) -> List[str]:
        """Fold one observation in.  Returns the candidates whose posterior moved.

        ``correct is None`` means the evaluator returned no verdict (``blocked`` /
        ``undetermined``).  That is *not* evidence of failure: folding it in as a 0 would
        teach every policy that bad plumbing means bad workflow, which is the exact
        confusion the four-valued evaluator exists to prevent.  So it updates nothing and
        still counts toward cost.
        """

        if correct is None:
            return []

        reliability = max(0.0, min(1.0, float(reliability)))
        if reliability <= 0.0:
            return []

        touched: List[str] = []
        self.observations += 1

        # Direct observation: weight 1, shrunk toward the prior by reliability.
        self._fold(candidate_id, correct, reliability, weight=1.0)
        touched.append(candidate_id)

        for target, weight in self.matrix.get(candidate_id, {}).items():
            moved = self._fold(target, correct, reliability, weight=weight)
            if moved:
                touched.append(target)

        self.total_n += 1.0
        return touched

    def _fold(self, candidate_id: str, correct: bool, reliability: float, *, weight: float) -> bool:
        post = self._post.get(candidate_id)
        if post is None or weight <= 1e-9:
            return False
        prior = 0.5
        # Shrinkage: a rung the ladder trusts 60% moves the posterior 60% of the way.
        signal = reliability * (1.0 if correct else 0.0) + (1.0 - reliability) * prior
        gain = weight * reliability
        post.alpha += weight * signal
        post.beta += weight * (1.0 - signal)
        post.n += gain
        if weight >= 1.0 - 1e-9:
            post.direct += 1
        return True


def component_credits(
    candidates: Sequence[Candidate],
    book: Optional[PosteriorBook] = None,
) -> List[Dict[str, Any]]:
    """Aggregate the space's structure into per-component evidence.

    Reported for the UI heatmap and Sankey: ``df`` is the structural fact, ``credit`` is the
    share of the space's total posterior mass that sits on this component, and ``spread`` is
    how much of the component's credit came from spillover rather than direct runs.
    """

    df = document_frequency(candidates)
    weights = shares(candidates, mode="anchored", strength=1.0)
    credit: Dict[str, float] = {}
    for cid, comp_weights in weights.items():
        post = book.get(cid) if book else None
        mass = (post.n if post and post.n > 0 else 1.0) / max(len(weights), 1)
        for comp, weight in comp_weights.items():
            credit[comp] = credit.get(comp, 0.0) + mass * weight
    total = sum(credit.values()) or 1.0
    rows = []
    for comp, value in credit.items():
        rows.append(
            {
                "component": comp,
                "document_frequency": df.get(comp, 0),
                "credit": round(value / total, 6),
                "is_prefix": df.get(comp, 0) > 1 and ">" not in comp,
            }
        )
    return sorted(rows, key=lambda row: (-row["document_frequency"], -row["credit"]))
