"""The S/A channel: search over the candidate space under a cost budget.

What the four arms actually differ in
-------------------------------------
Everything except two things is shared code: the candidate pool, the cost accounting, the
four-valued evaluator, the stopping rule's *shape*, and the persistence.  The two knobs are

1. **credit propagation** — does one observation inform the candidates that share its
   components (and with what weights), and
2. **candidate/rung selection** — which point of the space is worth the next unit of budget.

| arm | propagation | selection |
|---|---|---|
| ``anchored_sct`` | weighted by document frequency (prefix-heavy) | UCB + transfer bonus |
| ``sct_mfws`` | uniform across shared components (the ablation) | UCB + transfer bonus |
| ``independent_ucb`` | none | per-candidate UCB |
| ``hyperband`` | none | successive halving brackets |

That is the minimum that makes "anchored beats uniform" a statement about credit weights
rather than about two different search loops.

Why rung reliability is *measured*, not assumed
-----------------------------------------------
A search arm that "knows" the free-lunch rung is free would be smuggling in the F channel's
answer.  So every arm runs the same calibration up front: one anchor candidate at every rung,
compared against the reference rung's verdict.  The resulting agreement rate is what the
posterior update is shrunk by.  It costs a handful of executions, it is identical across arms,
and it is reported in the plan event so a reader can see the number the search believed.

Why an unscoreable observation updates nothing
----------------------------------------------
``correct is None`` (``blocked``/``undetermined``) means the evaluator had no verdict.  Folding
that in as "not correct" would teach every arm that broken plumbing means bad workflow — the
exact conflation the four-valued evaluator exists to prevent.  It still costs budget.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lab import evaluation as ev
from lab.candidates import enumerate_space, mutate
from lab.contracts import Candidate, StopReason, WorkflowGraph
from lab.credit import (
    CREDIT_MODES,
    PosteriorBook,
    component_credits,
    document_frequency,
    spillover_matrix,
)
from lab.executor import run_candidate
from lab.fidelity import LADDER, level_ctx

ARMS = ("anchored_sct", "sct_mfws", "independent_ucb", "hyperband")

#: Reliability below which a rung is treated as unusable rather than merely noisy.  0.5 is
#: the coin-flip line: a rung that agrees with the reference half the time carries no signal.
MIN_USABLE_RELIABILITY = 0.5


def rung_order() -> List[Any]:
    """Rungs cheapest-first.  Ties break by rank so the schedule is deterministic."""
    return sorted(LADDER, key=lambda level: (level.estimated_cost, level.rank))


def reference_level():
    for level in LADDER:
        if level.operator == "none":
            return level
    raise RuntimeError("fidelity ladder has no full-fidelity rung")


# --------------------------------------------------------------------------- rung profile


@dataclass
class RungProfile:
    """Measured agreement between each rung's verdict and the reference rung's verdict."""

    anchor_candidate_id: str
    agreement: Dict[str, float] = field(default_factory=dict)
    samples: Dict[str, int] = field(default_factory=dict)
    cost: float = 0.0

    def reliability(self, level_id: str) -> float:
        """Unknown rungs get 1.0: no evidence of damage is not evidence of damage."""
        return float(self.agreement.get(level_id, 1.0))

    def usable(self) -> List[Any]:
        return [lv for lv in rung_order() if self.reliability(lv.level_id) >= MIN_USABLE_RELIABILITY]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "anchor_candidate_id": self.anchor_candidate_id,
            "agreement": {k: round(v, 4) for k, v in self.agreement.items()},
            "samples": dict(self.samples),
            "cost": round(self.cost, 4),
            "usable": [lv.level_id for lv in self.usable()],
        }


def _anchor_candidates(candidates: Sequence[Candidate], k: int = 3) -> List[Candidate]:
    """Pick structurally distinct anchors, not the k biggest graphs.

    One anchor gives a reliability estimate with n=1 — a single flip moves it between 0 and 1,
    which is not a measurement.  Distinct shapes are what make the vote informative: if every
    anchor has the same graph, three runs are one run repeated.
    """

    by_shape: Dict[str, Candidate] = {}
    for candidate in sorted(candidates, key=lambda c: (-len(c.graph.nodes), c.candidate_id)):
        shape = ">".join(candidate.component_ids)
        by_shape.setdefault(shape, candidate)
    return list(by_shape.values())[:k]


def calibrate_rungs(runner, task: Dict[str, Any], candidates: Sequence[Candidate]) -> RungProfile:
    """Run structurally distinct anchors at every rung; compare each verdict to the reference.

    The measured quantity is *rung damage*: at rung r, how often does the label verdict agree
    with the same candidate's verdict at full fidelity.  It is a property of the ladder, not of
    the candidate, which is why every arm pays the same calibration cost and no arm can tune it
    in its favour.
    """

    anchors = _anchor_candidates(candidates, k=3)
    if not anchors:
        raise RuntimeError("cannot calibrate: no candidates")
    ref = reference_level()
    runner.emit(
        "search.calibration_started",
        anchors=[c.candidate_id for c in anchors],
        reference=ref.level_id,
    )

    profile = RungProfile(anchor_candidate_id=anchors[0].candidate_id)
    verdicts: Dict[Tuple[str, str], Optional[bool]] = {}
    agree: Dict[str, int] = {}
    total: Dict[str, int] = {}

    for level in rung_order():
        for anchor in anchors:
            outcome = run_candidate(
                anchor, task, level_ctx(level.level_id), experiment_id=runner.experiment_id, round_index=-1
            )
            label = ev.label_outcome(outcome["evaluation"])
            profile.cost += level.estimated_cost
            key = (anchor.candidate_id, level.level_id)
            verdicts[key] = None if label is None else (label == ev.PASS)
            runner.emit(
                "search.calibration_rung",
                anchor=anchor.candidate_id,
                level_id=level.level_id,
                cost=level.estimated_cost,
                label_outcome=label,
            )

    for level in rung_order():
        hits = 0
        seen = 0
        for anchor in anchors:
            mine = verdicts.get((anchor.candidate_id, level.level_id))
            base = verdicts.get((anchor.candidate_id, ref.level_id))
            if mine is None or base is None:
                continue
            seen += 1
            if mine == base:
                hits += 1
        total[level.level_id] = seen
        profile.samples[level.level_id] = seen
        # No comparable anchor means no evidence of damage; treat as intact (1.0) rather than
        # as broken (0.0), because a broken rung is a claim that needs evidence.
        profile.agreement[level.level_id] = (hits / seen) if seen else 1.0

    runner.emit("search.calibration_finished", profile=profile.to_dict())
    return profile


# --------------------------------------------------------------------------- space


class SearchSpace:
    """The enumerable pool plus lazily generated structural neighbours."""

    def __init__(self, task_id: str, *, max_candidates: int = 40):
        self.task_id = task_id
        self.max_candidates = max_candidates
        self._items: Dict[str, Candidate] = {}
        for candidate in enumerate_space(task_id, max_candidates=max_candidates):
            self._items[candidate.candidate_id] = candidate
        self.enumerated = len(self._items)
        self.expanded = 0

    def all(self) -> List[Candidate]:
        return list(self._items.values())

    def get(self, candidate_id: str) -> Optional[Candidate]:
        return self._items.get(candidate_id)

    def add(self, candidate: Candidate) -> bool:
        if candidate.candidate_id in self._items:
            return False
        self._items[candidate.candidate_id] = candidate
        self.expanded += 1
        return True

    def grow(self, base_ids: Sequence[str], *, seed: int, limit: int = 3) -> List[Candidate]:
        """Structural neighbours of the given candidates, or nothing once the cap is reached.

        Growth is bounded by ``max_candidates`` so that "the space ran out" is a fact about a
        declared budget rather than an accident of memory.  Neighbours come from
        ``candidates.mutate`` — deterministic, no model in the loop.
        """

        added: List[Candidate] = []
        if len(self._items) >= self.max_candidates:
            return added
        for index, base_id in enumerate(base_ids):
            base = self._items.get(base_id)
            if base is None:
                continue
            child = mutate(base, seed=seed + index)
            if child is not None and self.add(child):
                added.append(child)
            if len(self._items) >= self.max_candidates:
                break
        return added

    def stats(self) -> Dict[str, Any]:
        df = document_frequency(self.all())
        return {
            "size": len(self._items),
            "enumerated": self.enumerated,
            "expanded": self.expanded,
            "max_candidates": self.max_candidates,
            "components": len(df),
        }


def overlap_degree(candidates: Sequence[Candidate], *, mode: str = "anchored") -> float:
    """``s``: how much of the *space* one observation can reach, credit-weighted.

    For a component used by ``df`` of ``N`` candidates, one observation of it informs
    ``(df − 1) / (N − 1)`` of the other candidates.  ``s`` is that reach averaged over a
    candidate's credit weights, i.e. the fraction of the space an average run speaks for.
    ``s = 0`` means every component is private; ``s = 1`` means every candidate shares every
    component with every other — the case where a single run tells you about the whole space.

    Two earlier formulas were wrong and are worth recording:

    * summing the spillover matrix double-counted, because a prefix shared with 20 siblings
      contributes to 20 cells (measured ``s = 22.7``);
    * counting the *share of credit sitting on any shared component* saturated at exactly
      ``1.000`` on every task — true, but useless: the shared root is always present, so the
      number never varied and could not describe the ``s`` in ``(1 − s) + s/k``.

    The reach formula keeps ``s`` graded: a prefix used by 36 of 38 candidates contributes
    ~0.95 and a band resolution used by 9 of 38 contributes ~0.22.
    """

    from lab.credit import document_frequency, shares

    if len(candidates) < 2:
        return 0.0
    df = document_frequency(candidates)
    weights = shares(candidates, mode=mode, strength=1.0)
    n = len(candidates)
    total = 0.0
    for candidate in candidates:
        comp_weights = weights.get(candidate.candidate_id) or {}
        reach = sum(
            weight * ((df.get(comp, 1) - 1) / (n - 1))
            for comp, weight in comp_weights.items()
            if df.get(comp, 0) > 1
        )
        total += reach
    return round(total / n, 6)


# --------------------------------------------------------------------------- policies


@dataclass
class Decision:
    round_index: int
    candidate_id: str
    level_id: str
    acquisition: float
    posterior_mean: float
    posterior_std: float
    predicted_cost: float
    reason: str
    arm: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "round_index": self.round_index,
            "candidate_id": self.candidate_id,
            "level_id": self.level_id,
            "acquisition": round(self.acquisition, 6),
            "posterior_mean": round(self.posterior_mean, 6),
            "posterior_std": round(self.posterior_std, 6),
            "predicted_cost": round(self.predicted_cost, 4),
            "reason": self.reason,
            "arm": self.arm,
        }


class Policy:
    """Shared machinery.  Subclasses only decide *what to run next*."""

    name = "policy"
    mode = "independent"

    def __init__(self, space: SearchSpace, profile: RungProfile, *, seed: int = 41, exploration: float = 1.0):
        self.space = space
        self.profile = profile
        self.seed = seed
        self.rng = random.Random(seed)
        self.exploration = exploration
        self.book = PosteriorBook(space.all(), mode=self.mode, strength=1.0)
        self.observed: Dict[str, Dict[str, int]] = {}
        self.eliminated: Dict[str, str] = {}
        self.transfer_bonus_weight = 0.0

    # ---- helpers shared by every arm
    def usable_rungs(self) -> List[Any]:
        rungs = self.profile.usable()
        return rungs or [LV for LV in rung_order()]

    def cheapest_rung(self) -> Any:
        return self.usable_rungs()[0]

    def reference_rung(self) -> Any:
        return reference_level()

    def record(self, candidate_id: str, level_id: str) -> None:
        self.observed.setdefault(candidate_id, {})
        self.observed[candidate_id][level_id] = self.observed[candidate_id].get(level_id, 0) + 1

    def has_observed(self, candidate_id: str, level_id: Optional[str] = None) -> bool:
        levels = self.observed.get(candidate_id) or {}
        return bool(levels) if level_id is None else bool(levels.get(level_id))

    def next_rung(self, candidate_id: str) -> Optional[Any]:
        """Cheapest usable rung this candidate has not yet been run at, or None if done.

        Returning ``None`` (rather than the last rung again) is load-bearing: the previous
        version fell back to ``rungs[-1]``, so a fully-observed candidate was re-run at the
        reference rung round after round until the budget died.  Re-sampling is allowed, but
        only through ``resample_cap`` below, never as an accidental fallback.
        """

        rungs = self.usable_rungs()
        levels = self.observed.get(candidate_id) or {}
        for level in rungs:
            if not levels.get(level.level_id):
                return level
        return None

    def can_resample(self, candidate_id: str, level_id: str, *, cap: int = 2) -> bool:
        """Whether this (candidate, rung) pair may be run again after its first observation."""
        return (self.observed.get(candidate_id) or {}).get(level_id, 0) < cap

    def active(self) -> List[Candidate]:
        return [c for c in self.space.all() if c.candidate_id not in self.eliminated]

    def prune(self) -> List[Tuple[str, str]]:
        """Eliminate candidates that can no longer catch the leader.

        A candidate is only eliminated once it has been observed *and* even a perfect run at
        the reference rung would leave it behind.  Eliminating on the mean alone would throw
        away the high-uncertainty candidates the UCB term exists to keep alive.
        """

        ranked = self.book.ranked()
        if len(ranked) < 3:
            return []
        leader_mean = max(post.mean for _, post in ranked)
        dropped: List[Tuple[str, str]] = []
        for candidate_id, post in ranked:
            if candidate_id in self.eliminated or post.n < 1.0:
                continue
            optimistic = post.mean + 1.96 * post.std
            if optimistic < leader_mean - 0.15:
                self.eliminated[candidate_id] = (
                    f"乐观上界 {optimistic:.3f} 低于领先者 {leader_mean:.3f}（差距 > 0.15）"
                )
                dropped.append((candidate_id, self.eliminated[candidate_id]))
        return dropped

    # ---- to be overridden
    def propose(self, *, budget_left: float, round_index: int) -> Optional[Decision]:  # pragma: no cover
        raise NotImplementedError

    def converged(self) -> Optional[str]:
        """Return a reason string when the leader is safely ahead, else None."""

        ranked = self.book.ranked()
        if len(ranked) < 2:
            return None
        (lead_id, lead), (second_id, second) = ranked[0], ranked[1]
        if not self.has_observed(lead_id, self.reference_rung().level_id):
            return None
        if lead.n < 1.0:
            return None
        lower = lead.mean - 1.96 * lead.std
        upper = second.mean + 1.96 * second.std
        if lower > upper:
            return (
                f"领先者 {lead_id} 的后验下界 {lower:.3f} 高于次优 {second_id} 的上界 {upper:.3f}"
            )
        return None


class UCBPolicy(Policy):
    """UCB over candidates with optional structural transfer bonus."""

    name = "ucb"

    def _transfer_bonus(self, candidate_id: str) -> float:
        if self.transfer_bonus_weight <= 0.0:
            return 0.0
        row = self.book.matrix.get(candidate_id, {})
        active = {c.candidate_id for c in self.active()}
        shared = sum(weight for target, weight in row.items() if target in active)
        return self.transfer_bonus_weight * shared

    def _score(self, candidate_id: str) -> Tuple[float, float, float]:
        post = self.book.get(candidate_id)
        base = post.ucb(total_n=self.book.total_n, c=self.exploration)
        return base + self._transfer_bonus(candidate_id), post.mean, post.std

    def propose(self, *, budget_left: float, round_index: int) -> Optional[Decision]:
        active = self.active()
        if not active:
            return None
        rungs = self.usable_rungs()
        fitting = [lv for lv in rungs if lv.estimated_cost <= budget_left + 1e-9]
        if not fitting:
            return None

        scored = []
        for candidate in active:
            cid = candidate.candidate_id
            observed = self.observed.get(cid) or {}
            level = next((lv for lv in fitting if not observed.get(lv.level_id)), None)
            if level is None:
                # Fully observed at every rung this budget can still afford.  Re-running is
                # only for reducing variance on the *reference* rung, and only up to the cap:
                # an observation you already have twice is not worth a third purchase while
                # another candidate is still unexplored.
                ref = self.reference_rung()
                if ref.level_id in {lv.level_id for lv in fitting} and self.can_resample(cid, ref.level_id):
                    level = ref
                else:
                    continue
            score, mean, std = self._score(cid)
            scored.append((score, candidate, level, mean, std))
        if not scored:
            return None
        scored.sort(key=lambda item: (-item[0], item[1].candidate_id))
        score, candidate, level, mean, std = scored[0]
        unseen = not self.has_observed(candidate.candidate_id)
        reason = (
            f"{self.name}: 未观测，先在可用档 {level.level_id} 建立首点"
            if unseen
            else f"{self.name}: UCB {score:.3f} 最高（均值 {mean:.3f}，转移加成 {self._transfer_bonus(candidate.candidate_id):.3f}）"
        )
        return Decision(
            round_index=round_index,
            candidate_id=candidate.candidate_id,
            level_id=level.level_id,
            acquisition=score,
            posterior_mean=mean,
            posterior_std=std,
            predicted_cost=level.estimated_cost,
            reason=reason,
            arm=self.name,
        )


class AnchoredSCT(UCBPolicy):
    """C3 operationalised: credit flows to shared components, weighted by how shared they are."""

    name = "anchored_sct"
    mode = "anchored"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The bonus is what makes "anchored" a *search* policy and not just a weighting: a
        # candidate that informs many siblings is worth more than an equally uncertain one
        # that informs nobody.
        self.transfer_bonus_weight = 0.35


class SCTMFWS(UCBPolicy):
    """Ablation 1: identical loop, uniform credit across shared components."""

    name = "sct_mfws"
    mode = "uniform"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.transfer_bonus_weight = 0.35


class IndependentUCB(UCBPolicy):
    """Ablation 2: no structure at all — one bandit per candidate."""

    name = "independent_ucb"
    mode = "independent"


class Hyperband(Policy):
    """Successive halving brackets: sample wide at the cheapest rung, keep the best fraction."""

    name = "hyperband"
    mode = "independent"

    def __init__(self, *args, eta: int = 3, **kwargs):
        super().__init__(*args, **kwargs)
        self.eta = max(2, int(eta))
        self._queue: List[str] = []
        self._bracket: int = 0
        self._level_index: int = 0

    def _refill(self, *, budget_left: float) -> None:
        active = self.active()
        rungs = self.usable_rungs()
        if not active:
            return
        # Bracket 0 samples every active candidate; later brackets sample fewer, deeper.
        width = max(1, len(active) // (self.eta ** self._bracket))
        pool = sorted(active, key=lambda c: -self.book.get(c.candidate_id).mean)[:width]
        self._queue = [c.candidate_id for c in pool]
        self._level_index = min(self._bracket, max(len(rungs) - 1, 0))
        self._bracket += 1

    def propose(self, *, budget_left: float, round_index: int) -> Optional[Decision]:
        rungs = self.usable_rungs()
        while True:
            if not self._queue:
                self._refill(budget_left=budget_left)
                if not self._queue:
                    return None
            candidate_id = self._queue[0]
            level = rungs[min(self._level_index, len(rungs) - 1)]
            if level.estimated_cost <= budget_left + 1e-9:
                break
            # This bracket's rung no longer fits; drop to the cheapest and, if even that does
            # not fit, the arm has nothing left it can legally do.
            if self._level_index > 0:
                self._level_index -= 1
                continue
            self._queue.pop(0)
            if not self._queue:
                return None

        post = self.book.get(candidate_id)
        return Decision(
            round_index=round_index,
            candidate_id=candidate_id,
            level_id=level.level_id,
            acquisition=post.ucb(total_n=self.book.total_n, c=self.exploration),
            posterior_mean=post.mean,
            posterior_std=post.std,
            predicted_cost=level.estimated_cost,
            reason=(
                f"hyperband: 第 {self._bracket} 个 bracket，宽度 {len(self._queue)}，"
                f"档位 {level.level_id}（η={self.eta}）"
            ),
            arm=self.name,
        )

    def note_result(self, candidate_id: str, *, correct: Optional[bool]) -> None:
        if not self._queue or self._queue[0] != candidate_id:
            return
        self._queue.pop(0)
        if self._queue:
            return
        # Bracket done: halve into the next rung for the survivors.
        survivors = [
            cid for cid in sorted(
                (c.candidate_id for c in self.active()),
                key=lambda cid: -self.book.get(cid).mean,
            )
            if self.book.get(cid).n > 0
        ]
        keep = max(1, len(survivors) // self.eta)
        rungs = self.usable_rungs()
        if self._level_index + 1 < len(rungs):
            self._level_index += 1
            self._queue = survivors[:keep]
        else:
            self._queue = []


POLICIES = {
    "anchored_sct": AnchoredSCT,
    "sct_mfws": SCTMFWS,
    "independent_ucb": IndependentUCB,
    "hyperband": Hyperband,
}


def make_policy(arm: str, space: SearchSpace, profile: RungProfile, *, seed: int = 41, exploration: float = 1.0) -> Policy:
    if arm not in POLICIES:
        raise ValueError(f"unknown arm {arm!r}; known {ARMS}")
    return POLICIES[arm](space, profile, seed=seed, exploration=exploration)


# --------------------------------------------------------------------------- driver


def run_search(
    runner,
    *,
    task: Dict[str, Any],
    arm: str = "anchored_sct",
    budget: float = 60.0,
    max_rounds: int = 400,
    seed: int = 41,
    max_candidates: int = 40,
    exploration: float = 1.0,
    confirm_at_reference: bool = True,
    profile: Optional[RungProfile] = None,
) -> Dict[str, Any]:
    """Run one arm on one task and return a ``SelectionResult``-shaped dict.

    Ordering of the work is deliberate: calibrate (measure rung damage), search (spend the
    budget), then *confirm* the leader at the reference rung.  The confirmation is part of the
    budget, not a free epilogue — an arm that spends its last unit on exploration and never
    confirms has not actually made a verifiable choice, and hiding that would flatter it.

    Calibration is the exception, and it is passed in by the caller when comparing arms.  It
    measures *how much each rung damages the answer* — a property of the ladder and the
    classifier, not of the search algorithm.  Charging it to every arm would make each arm pay
    8.85 of a 30-unit budget to re-measure the same constant, and (worse) a four-arm table would
    then spend 4× on setup and 4× less on the thing being compared.  It is reported separately
    as ``calibration_cost`` so the accounting stays visible.
    """

    if arm not in POLICIES:
        raise ValueError(f"unknown arm {arm!r}; known {ARMS}")
    if budget <= 0:
        raise ValueError("budget must be positive")

    space = SearchSpace(task["task_id"], max_candidates=max_candidates)
    if not space.all():
        raise RuntimeError(f"task {task['task_id']} has no candidates")
    runner.store.add_candidates(runner.experiment_id, space.all())

    runner.emit(
        "search.plan",
        arm=arm,
        task_id=task["task_id"],
        budget=budget,
        max_rounds=max_rounds,
        seed=seed,
        space=space.stats(),
        overlap=overlap_degree(space.all()),
        arms=list(ARMS),
    )

    if profile is None:
        profile = calibrate_rungs(runner, task, space.all())
        calibration_shared = False
    else:
        calibration_shared = True
    calibration_cost = profile.cost
    spent = 0.0
    runner.emit(
        "search.budget",
        spent=0.0,
        remaining=round(budget, 4),
        phase="calibration",
        calibration_cost=round(calibration_cost, 4),
        calibration_shared=calibration_shared,
    )

    policy = make_policy(arm, space, profile, seed=seed, exploration=exploration)
    rounds: List[Dict[str, Any]] = []
    stop_reason: Optional[str] = None
    confirmations: List[Dict[str, Any]] = []

    round_index = 0
    while round_index < max_rounds:
        remaining = budget - spent
        if remaining <= 1e-9:
            stop_reason = StopReason.BUDGET_EXHAUSTED.value
            break

        reason = policy.converged()
        if reason:
            stop_reason = StopReason.CONVERGED.value
            runner.emit("search.converged", reason=reason, round_index=round_index)
            break

        decision = policy.propose(budget_left=remaining, round_index=round_index)
        if decision is None:
            # Nothing legal left: the candidates are either all observed at every usable rung
            # or all priced out.  Both mean the space is done for this budget.
            grown = space.grow([c.candidate_id for c in policy.active()][:4], seed=seed + round_index)
            if grown:
                policy.book = PosteriorBook(space.all(), mode=policy.mode, strength=1.0)
                runner.emit("search.expanded", added=[c.candidate_id for c in grown], size=space.stats()["size"])
                continue
            stop_reason = StopReason.SEARCH_SPACE_EXHAUSTED.value
            break

        level = next((lv for lv in LADDER if lv.level_id == decision.level_id), None)
        if level is None:
            raise RuntimeError(f"policy proposed unknown rung {decision.level_id!r}")
        if level.estimated_cost > remaining + 1e-9:
            stop_reason = StopReason.BUDGET_EXHAUSTED.value
            break

        candidate = space.get(decision.candidate_id)
        if candidate is None:
            raise RuntimeError(f"policy proposed unknown candidate {decision.candidate_id!r}")

        runner.emit(
            "search.round_started",
            round_index=round_index,
            arm=arm,
            decision=decision.to_dict(),
            remaining=round(remaining, 4),
        )
        outcome = run_candidate(
            candidate,
            task,
            level_ctx(level.level_id),
            experiment_id=runner.experiment_id,
            round_index=round_index,
        )
        spent += level.estimated_cost
        decision_actual_cost = level.estimated_cost

        label_status = ev.label_outcome(outcome["evaluation"])
        correct = None if label_status is None else (label_status == ev.PASS)
        reliability = profile.reliability(level.level_id)
        touched = policy.book.update(decision.candidate_id, correct=correct, reliability=reliability)
        policy.record(decision.candidate_id, level.level_id)
        if isinstance(policy, Hyperband):
            policy.note_result(decision.candidate_id, correct=correct)
        eliminated = policy.prune()

        runner.store.add_observation(
            experiment_id=runner.experiment_id,
            candidate_id=candidate.candidate_id,
            task_id=task["task_id"],
            level_id=level.level_id,
            fidelity_rank=level.rank,
            round_index=round_index,
            observation={
                "level_id": level.level_id,
                "evaluation": outcome["evaluation"].to_dict(),
                "wall_seconds": outcome["wall_seconds"],
                "trace": outcome["trace"],
                "failure": outcome["failure"],
                "failed_node": outcome["failed_node"],
                "arm": arm,
                "decision": decision.to_dict(),
                "spent_after": round(spent, 6),
            },
            label_outcome=label_status,
        )

        record = {
            **decision.to_dict(),
            "label_outcome": label_status,
            "correct": correct,
            "rung_reliability": round(reliability, 4),
            "actual_cost": round(decision_actual_cost, 4),
            "spent_after": round(spent, 6),
            "wall_seconds": round(outcome["wall_seconds"], 4),
            "posterior_after": policy.book.get(candidate.candidate_id).to_dict(),
            "touched": touched,
            "failed_node": outcome["failed_node"],
        }
        rounds.append(record)
        runner.emit(
            "search.round_finished",
            round_index=round_index,
            arm=arm,
            label_outcome=label_status,
            correct=correct,
            spent=round(spent, 6),
            remaining=round(budget - spent, 6),
            eliminated=[{"candidate_id": cid, "reason": why} for cid, why in eliminated],
            posterior=policy.book.get(candidate.candidate_id).to_dict(),
        )
        round_index += 1

    if stop_reason is None:
        stop_reason = StopReason.MAX_ROUNDS_EXHAUSTED.value

    # ---- confirmation at the reference rung
    # The leader is captured *before* the confirmation run and remembered: confirming adds an
    # observation, which can reorder the posteriors, and reporting the post-confirmation top
    # would mean the "selected" candidate and the "confirmed" candidate were two different
    # graphs — the one number the A channel exists to produce would be about neither.
    ranked_before = policy.book.ranked()
    leader_id = ranked_before[0][0] if ranked_before else None
    if confirm_at_reference and leader_id:
        ref = reference_level()
        already = policy.has_observed(leader_id, ref.level_id)
        remaining = budget - spent
        if not already and ref.estimated_cost <= remaining + 1e-9:
            candidate = space.get(leader_id)
            if candidate is not None:
                runner.emit("search.confirmation_started", candidate_id=leader_id, level_id=ref.level_id)
                outcome = run_candidate(
                    candidate,
                    task,
                    level_ctx(ref.level_id),
                    experiment_id=runner.experiment_id,
                    round_index=round_index,
                )
                spent += ref.estimated_cost
                label_status = ev.label_outcome(outcome["evaluation"])
                correct = None if label_status is None else (label_status == ev.PASS)
                policy.book.update(leader_id, correct=correct, reliability=profile.reliability(ref.level_id))
                policy.record(leader_id, ref.level_id)
                runner.store.add_observation(
                    experiment_id=runner.experiment_id,
                    candidate_id=leader_id,
                    task_id=task["task_id"],
                    level_id=ref.level_id,
                    fidelity_rank=ref.rank,
                    round_index=round_index,
                    observation={
                        "level_id": ref.level_id,
                        "evaluation": outcome["evaluation"].to_dict(),
                        "wall_seconds": outcome["wall_seconds"],
                        "trace": outcome["trace"],
                        "failure": outcome["failure"],
                        "failed_node": outcome["failed_node"],
                        "arm": arm,
                        "confirmation": True,
                        "spent_after": round(spent, 6),
                    },
                    label_outcome=label_status,
                )
                confirmations.append(
                    {
                        "candidate_id": leader_id,
                        "level_id": ref.level_id,
                        "label_outcome": label_status,
                        "correct": correct,
                        "actual_cost": round(ref.estimated_cost, 4),
                        "spent_after": round(spent, 6),
                    }
                )
                runner.emit(
                    "search.confirmation_finished",
                    candidate_id=leader_id,
                    label_outcome=label_status,
                    correct=correct,
                    spent=round(spent, 6),
                )
                round_index += 1
        elif not already:
            runner.emit(
                "search.confirmation_skipped",
                candidate_id=leader_id,
                reason="budget_exhausted",
                remaining=round(remaining, 4),
                cost=ref.estimated_cost,
            )

    # ---- result
    posteriors = [
        {"candidate_id": cid, **post.to_dict()}
        for cid, post in policy.book.ranked()
    ]
    confirmed = {row["candidate_id"]: row for row in confirmations}

    # The selected candidate is the pre-confirmation leader.  Its verdict is taken from the
    # dedicated confirmation run when one happened, otherwise from any reference-rung round the
    # search itself already bought: "confirmed" means *we hold a full-fidelity verdict for the
    # candidate we are reporting*, not "a special confirm phase executed".  Reading it the
    # narrow way would report an unconfirmed selection for a run that did confirm it.
    selected_id = leader_id
    confirmation = confirmed.get(selected_id) if selected_id else None
    if selected_id and confirmation is None:
        for row in reversed(rounds):
            if row.get("candidate_id") == selected_id and row.get("level_id") == reference_level().level_id:
                confirmation = {
                    "candidate_id": selected_id,
                    "level_id": row["level_id"],
                    "label_outcome": row.get("label_outcome"),
                    "correct": row.get("correct"),
                    "actual_cost": row.get("actual_cost"),
                    "spent_after": row.get("spent_after"),
                    "source": "search_round",
                }
                break

    result = {
        "arm": arm,
        "task_id": task["task_id"],
        "budget": budget,
        "spent": round(spent, 6),
        "calibration_cost": round(calibration_cost, 6),
        "stop_reason": stop_reason,
        "rounds": rounds,
        "posteriors": posteriors,
        "selected_candidate_id": selected_id,
        "selected_confirmed": confirmation is not None,
        "confirmation": confirmation,
        "eliminated_candidates": [
            {"candidate_id": cid, "reason": why} for cid, why in policy.eliminated.items()
        ],
        "component_credits": component_credits(space.all(), policy.book),
        "rung_profile": profile.to_dict(),
        "space": space.stats(),
        "overlap": overlap_degree(space.all()),
        "observations": len(rounds) + len(confirmations),
        "seed": seed,
        "exploration": exploration,
        "credit_mode": policy.mode,
    }
    result["score"] = _score_result(result)
    result["learning_curve"] = _learning_curve(rounds, ref_id=reference_level().level_id)
    runner.emit("search.report", result=result)
    return result


def _score_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """The numbers a four-arm table needs: did it find a correct candidate, and at what cost.

    ``quality`` is read off the *label channel only*, and only from the reference rung: the
    claim under test is which algorithm finds a correct workflow cheaply, and a "correct" from
    a damaged rung would be the measurement, not the answer.

    ``first_correct_cost`` is the headline, not ``cost``.  Every arm that keeps running until
    the space is exhausted spends the same total, so a table of final ``cost`` values compares
    four identical numbers — measured at budget 60: 59.40 / 59.60 / 59.90 / 59.95 with all
    four correct.  What actually differs is *when* each arm found the correct candidate, which
    is an anytime quantity: how much budget did it burn before its first verifiable success.
    An arm that never found one is reported with ``None``, never with the full budget, because
    "spent everything and failed" and "spent everything and succeeded late" are different
    results and averaging them would hide the difference behind one number.
    """

    rounds = result.get("rounds") or []
    confirmation = result.get("confirmation") or {}
    ref_id = reference_level().level_id
    ref_rounds = [r for r in rounds if r.get("level_id") == ref_id]
    best_correct = any(r.get("correct") is True for r in ref_rounds)
    if confirmation:
        best_correct = best_correct or confirmation.get("correct") is True

    first_correct_cost: Optional[float] = None
    first_correct_round: Optional[int] = None
    for row in rounds:
        if row.get("level_id") == ref_id and row.get("correct") is True:
            first_correct_cost = round(float(row.get("spent_after") or 0.0), 6)
            first_correct_round = int(row.get("round_index") or 0)
            break
    if first_correct_cost is None and confirmation and confirmation.get("correct") is True:
        first_correct_cost = round(float(confirmation.get("spent_after") or 0.0), 6)
        first_correct_round = int(result.get("observations") or 0)

    correct_rounds = [r for r in rounds if r.get("correct") is True]
    return {
        "selected_confirmed": bool(result.get("selected_confirmed")),
        "selected_correct": bool(confirmation.get("correct") is True) if confirmation else None,
        "any_correct_at_reference": best_correct,
        "first_correct_cost": first_correct_cost,
        "first_correct_round": first_correct_round,
        "cost": round(float(result.get("spent") or 0.0), 6),
        "rounds": len(rounds),
        "cost_per_correct_round": (
            round(float(result.get("spent") or 0.0) / max(1, len(correct_rounds)), 4)
        ),
    }


def _learning_curve(rounds: Sequence[Dict[str, Any]], *, ref_id: str) -> List[Dict[str, Any]]:
    """Best-so-far quality against budget spent — the curve the A-channel figure is drawn from.

    ``best_mean`` is the top posterior mean after each round (what the policy believed);
    ``found`` flips to true at the first verified correct answer and never goes back (what was
    actually true).  Both are needed: an arm whose belief rose while ``found`` stayed false is
    the failure mode worth seeing, and one number per arm cannot show it.
    """

    curve: List[Dict[str, Any]] = []
    best = 0.0
    found = False
    for row in rounds:
        post = row.get("posterior_after") or {}
        best = max(best, float(post.get("mean") or 0.0))
        if row.get("level_id") == ref_id and row.get("correct") is True:
            found = True
        curve.append(
            {
                "round": int(row.get("round_index") or 0),
                "spent": round(float(row.get("spent_after") or 0.0), 4),
                "best_mean": round(best, 6),
                "found": found,
                "correct": row.get("correct"),
            }
        )
    return curve
