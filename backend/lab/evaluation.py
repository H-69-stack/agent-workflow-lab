"""The M channel: a measuring instrument that reports its own blind spots.

This mirrors the main system's evaluator vocabulary exactly (four-valued verdicts, a
``blocked`` distinct from ``fail``), because the whole point of an M-channel is that the
number it produces travels back to a system that already speaks that language.

Two things are added, both of which the v3 plan asks for and the main system does not yet
report:

``coverage``
    Fraction of declared checks that produced a verdict rather than ``blocked``.  A suite
    that blocks everything has 100% "accuracy" and zero information; the plan's M-gate is
    explicitly ``coverage >= 0.8`` *and* ``accuracy >= 0.6``, and it is the coverage half
    that catches the failure mode the main system actually exhibited (37/37 diagnosis
    tasks blocked on ``MODEL_REQUIRED``).

``per_check_kind``
    Verdicts broken down by check kind.  This is what makes the fidelity analysis honest:
    a decimated signal fails ``fs_recorded`` because the rate genuinely changed, which is
    a *contract* failure, not a *label* failure.  Aggregating them into one number would
    conflate the two — the same mistake as merging ``blocked`` into ``fail``.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from lab.contracts import CheckOutcome, CheckStatus, EvaluationResult

PASS = CheckStatus.PASS.value
FAIL = CheckStatus.FAIL.value
BLOCKED = CheckStatus.BLOCKED.value
UNDETERMINED = CheckStatus.UNDETERMINED.value


# --------------------------------------------------------------------------- label normalisation

def normalise_label(value: Any) -> str:
    """Identical to the main system's ``_normalise_label``.

    Duplicated on purpose: it is part of the contract, and the lab must be able to score
    a main-system result without importing the main system.
    """
    text = str(value).strip().lower()
    for old in (" ", "-", "/", "\\"):
        text = text.replace(old, "_")
    while "__" in text:
        text = text.replace("__", "_")
    return text.strip("_")


# --------------------------------------------------------------------------- checks

def _missing(kind: str, expected: Any, failure: str, reason: str) -> CheckOutcome:
    status = BLOCKED if failure else UNDETERMINED
    detail = reason if not failure else f"{reason} ({failure})"
    return CheckOutcome(kind=kind, status=status, detail=detail, observed=None, expected=expected)


def _check_fs(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    expected = spec["expected"]
    features = artifacts.get("frequency_features") or {}
    observed = features.get("sample_rate")
    if observed is None:
        observed = artifacts.get("sample_rate")
    if observed is None:
        return _missing("fs_recorded", expected, failure, "no sample_rate in artifacts")
    try:
        value = float(observed)
    except (TypeError, ValueError):
        return CheckOutcome("fs_recorded", UNDETERMINED, f"non-numeric sample_rate {observed!r}", observed, expected)
    ok = math.isclose(value, float(expected), rel_tol=1e-9)
    return CheckOutcome(
        kind="fs_recorded",
        status=PASS if ok else FAIL,
        detail=f"sample_rate={value:g}, expected {float(expected):g}",
        observed=value,
        expected=expected,
    )


def _check_duration(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    expected = spec.get("seconds")
    tolerance = float(spec.get("tolerance_s", 0.01))
    features = artifacts.get("frequency_features") or {}
    observed = features.get("observation_duration_seconds")
    detail = "frequency_features.observation_duration_seconds"
    if observed is None and features.get("signal_length") and features.get("sample_rate"):
        observed = float(features["signal_length"]) / float(features["sample_rate"])
        detail = "signal_length / sample_rate"
    if observed is None:
        return _missing("duration_s", expected, failure, "no duration in artifacts")
    ok = abs(float(observed) - float(expected)) <= tolerance
    return CheckOutcome(
        kind="duration_s",
        status=PASS if ok else FAIL,
        detail=f"{float(observed):.4f}s from {detail}, expected {float(expected):.4f}+-{tolerance:g}",
        observed=round(float(observed), 6),
        expected=expected,
    )


def _check_band_edge(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    features = artifacts.get("frequency_features") or {}
    freqs = _as_float_list(features.get("frequencies"))
    expected_hz = float(spec.get("reference_edge_hz") or spec.get("expected_hz") or 0.0)
    tolerance = float(spec.get("tolerance_hz", 2.0))
    if not freqs:
        return _missing("spectrum_band_edge", expected_hz, failure, "frequency_features.frequencies missing")
    if expected_hz <= 0:
        return CheckOutcome(
            "spectrum_band_edge", UNDETERMINED, "no reference band edge recorded", None, expected_hz
        )
    observed = max(freqs)
    ok = abs(observed - expected_hz) <= tolerance
    return CheckOutcome(
        kind="spectrum_band_edge",
        status=PASS if ok else FAIL,
        detail=f"spectrum ends at {observed:g} Hz, expected {expected_hz:g} +- {tolerance:g} Hz",
        observed=round(observed, 4),
        expected=expected_hz,
    )


def _check_dominant_peak(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    features = artifacts.get("frequency_features") or {}
    observed = features.get("dominant_frequency")
    references = [float(v) for v in spec.get("reference_hz") or []]
    relative = [float(v) for v in spec.get("reference_relative_magnitude") or []]
    tolerance = float(spec.get("tolerance_hz", 2.0))
    min_relative = float(spec.get("min_relative_magnitude", 0.5))
    expected = {"reference_hz": references, "tolerance_hz": tolerance}
    if observed is None:
        return _missing("spectrum_dominant_peak", expected, failure, "frequency_features.dominant_frequency missing")
    if not references:
        return CheckOutcome("spectrum_dominant_peak", UNDETERMINED, "no reference peaks recorded", observed, expected)
    try:
        value = float(observed)
    except (TypeError, ValueError):
        return CheckOutcome("spectrum_dominant_peak", UNDETERMINED, f"non-numeric dominant_frequency {observed!r}")
    distances = [abs(value - hz) for hz in references]
    best = min(range(len(references)), key=distances.__getitem__)
    matched_relative = relative[best] if best < len(relative) else 1.0
    ok = distances[best] <= tolerance and matched_relative >= min_relative
    return CheckOutcome(
        kind="spectrum_dominant_peak",
        status=PASS if ok else FAIL,
        detail=(
            f"dominant {value:g} Hz vs reference {references[best]:g} Hz "
            f"(off {distances[best]:.2f} Hz, relative {matched_relative:.2f})"
        ),
        observed={
            "dominant_hz": round(value, 4),
            "reference_hz": round(references[best], 4),
            "distance_hz": round(distances[best], 4),
            "relative_magnitude": matched_relative,
        },
        expected=expected,
    )


def _check_label(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    expected = spec.get("expected")
    accept = {normalise_label(v) for v in spec.get("accept", [expected])}
    diagnosis = artifacts.get("diagnosis_result") or {}
    raw = diagnosis.get("label")
    if raw is None and diagnosis.get("reason"):
        # The step refused to answer (no model).  That is a blocked artifact, not a wrong
        # answer — insisting otherwise would reward a workflow for guessing.
        return _missing("label", expected, failure, f"diagnosis_result unavailable: {diagnosis.get('reason')}")
    if raw is None:
        return _missing("label", expected, failure, "diagnosis_result carries no class field")
    value = normalise_label(raw)
    ok = value in accept
    return CheckOutcome(
        kind="label",
        status=PASS if ok else FAIL,
        detail=f"label={raw!r} (accept {sorted(accept)})",
        observed=raw,
        expected=expected,
    )


def _check_shaft_harmonics(spec: Dict[str, Any], artifacts: Dict[str, Any], failure: str) -> CheckOutcome:
    features = artifacts.get("frequency_features") or {}
    freqs = _as_float_list(features.get("frequencies"))
    mags = _as_float_list(features.get("magnitudes"))
    expected = {"frequencies_hz": spec.get("frequencies_hz"), "min_prominence": spec.get("min_prominence", 3.0)}
    if not freqs or not mags or len(freqs) != len(mags):
        return _missing("shaft_harmonic_prominence", expected, failure, "frequencies/magnitudes missing or ragged")
    tolerance = float(spec.get("tolerance_hz", 2.0))

    probes = []
    for target in spec.get("frequencies_hz", []):
        window = [(f, m) for f, m in zip(freqs, mags) if abs(f - float(target)) <= tolerance]
        band = [m for f, m in zip(freqs, mags) if 0.6 * float(target) <= f <= 1.4 * float(target) and abs(f - float(target)) > tolerance]
        if not window or len(band) < 3:
            probes.append({"harmonic_hz": float(target), "measurable": False})
            continue
        peak_hz, peak_mag = max(window, key=lambda pair: pair[1])
        floor = float(np.median(band))
        prominence = float("inf") if floor <= 0 else peak_mag / floor
        probes.append(
            {
                "harmonic_hz": float(target),
                "measurable": True,
                "peak_hz": round(peak_hz, 4),
                "prominence": round(prominence, 4) if math.isfinite(prominence) else None,
            }
        )
    measurable = [p for p in probes if p.get("measurable")]
    if not measurable:
        return CheckOutcome(
            "shaft_harmonic_prominence",
            UNDETERMINED,
            "returned spectrum too coarse to test any shaft harmonic",
            {"harmonics": probes},
            expected,
        )
    best = max(measurable, key=lambda p: p["prominence"] or 0.0)
    ok = (best["prominence"] or 0.0) >= expected["min_prominence"]
    return CheckOutcome(
        kind="shaft_harmonic_prominence",
        status=PASS if ok else FAIL,
        detail=f"{best['harmonic_hz']:g} Hz: {best['prominence']:.2f}x local floor",
        observed={"harmonics": probes},
        expected=expected,
    )


_DISPATCH = {
    "fs_recorded": _check_fs,
    "duration_s": _check_duration,
    "shaft_harmonic_prominence": _check_shaft_harmonics,
    "spectrum_band_edge": _check_band_edge,
    "spectrum_dominant_peak": _check_dominant_peak,
    "label": _check_label,
}


def _as_float_list(value: Any) -> List[float]:
    if value is None:
        return []
    if isinstance(value, np.ndarray):
        return [float(v) for v in value.tolist()]
    try:
        return [float(v) for v in value]
    except (TypeError, ValueError):
        return []


def _failure_context(artifacts: Dict[str, Any], failure: Optional[str]) -> str:
    if failure:
        return failure
    step = artifacts.get("_failed_node")
    error = artifacts.get("_error")
    if step or error:
        return f"failed_node={step}: {str(error)[:200]}"
    return ""


# --------------------------------------------------------------------------- scoring

def score_task(
    task: Dict[str, Any],
    artifacts: Dict[str, Any],
    *,
    failure: Optional[str] = None,
) -> EvaluationResult:
    """Score one execution against the task's declared checks."""

    context = _failure_context(artifacts, failure)
    checks: List[CheckOutcome] = []
    for spec in task.get("expected", {}).get("checks", []):
        kind = str(spec.get("kind"))
        handler = _DISPATCH.get(kind)
        if handler is None:
            checks.append(CheckOutcome(kind=kind, status=UNDETERMINED, detail="unknown check kind"))
            continue
        try:
            checks.append(handler(spec, artifacts, context))
        except Exception as exc:  # a broken check must not take down the batch
            checks.append(CheckOutcome(kind=kind, status=UNDETERMINED, detail=f"check raised {exc!r}"))

    counts = {status: 0 for status in (PASS, FAIL, BLOCKED, UNDETERMINED)}
    for check in checks:
        counts[check.status] = counts.get(check.status, 0) + 1

    scored = counts[PASS] + counts[FAIL]
    # Utility: pass share among checks that could be scored at all, minus a penalty for
    # checks that blocked.  A workflow that silently drops a step should not score the
    # same as one that runs it and is wrong — hence the two different denominators.
    utility = (counts[PASS] / scored) if scored else 0.0
    blocked_penalty = 0.10 * counts[BLOCKED]
    raw_utility = max(0.0, utility - blocked_penalty)

    violations: List[str] = []
    if counts[BLOCKED]:
        violations.append(f"{counts[BLOCKED]} check(s) blocked")

    per_kind: Dict[str, Dict[str, int]] = {}
    for check in checks:
        bucket = per_kind.setdefault(check.kind, {PASS: 0, FAIL: 0, BLOCKED: 0, UNDETERMINED: 0})
        bucket[check.status] = bucket.get(check.status, 0) + 1

    return EvaluationResult(
        valid=counts[FAIL] == 0 and counts[BLOCKED] == 0 and counts[PASS] > 0,
        raw_utility=raw_utility,
        checks=checks,
        metric_scores={
            "pass_rate": (counts[PASS] / len(checks)) if checks else 0.0,
            "scored_pass_rate": utility,
            "blocked_rate": (counts[BLOCKED] / len(checks)) if checks else 0.0,
            "check_count": float(len(checks)),
        },
        constraint_violations=violations,
        cost_penalty=blocked_penalty,
        details={
            "counts": counts,
            "per_check_kind": per_kind,
            "failure": context,
            "check_kinds": [c.kind for c in checks],
        },
    )


# --------------------------------------------------------------------------- instrument quality

def label_outcome(result: EvaluationResult) -> Optional[str]:
    """The verdict on the ``label`` check alone, or ``None`` if the task declares none.

    The fidelity channel must be read on this and not on ``raw_utility``.  Under a
    reduction, ``fs_recorded`` and ``spectrum_band_edge`` *legitimately* fail: the rate
    really did change and the band really was truncated.  Those are contracts the reduction
    is breaking on purpose, and folding them into one utility would report "this workflow
    got worse" when the honest statement is "we fed it worse data, and here is what
    survived".  Keeping the label channel separate is what lets a rung be compared to F5.
    """
    for check in result.checks:
        if check.kind == "label":
            return check.status
    return None


def predicted_label(artifacts: Dict[str, Any]) -> Optional[str]:
    """The label the workflow actually produced, for flip matrices and confusion views.

    Returns ``None`` when the workflow declined to answer (no model) — deliberately *not*
    a sentinel string, so that "no answer" can never be counted as a class prediction.
    """
    diagnosis = artifacts.get("diagnosis_result") or {}
    raw = diagnosis.get("label")
    return None if raw is None else str(raw)


def label_report(evaluations: Sequence[EvaluationResult]) -> Dict[str, Any]:
    """Accuracy on the label check, with the denominator it actually had.

    ``accuracy`` is ``None`` rather than 0.0 when nothing was scoreable: a rung that blocks
    every task has no accuracy, and printing 0.0 would make it indistinguishable from a
    rung that answered and got everything wrong.
    """
    statuses = [label_outcome(e) for e in evaluations]
    statuses = [s for s in statuses if s is not None]
    counts = {status: 0 for status in (PASS, FAIL, BLOCKED, UNDETERMINED)}
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    scored = counts[PASS] + counts[FAIL]
    return {
        "n": len(statuses),
        "counts": counts,
        "accuracy": round(counts[PASS] / scored, 6) if scored else None,
        "coverage": round(scored / len(statuses), 6) if statuses else None,
    }


def instrument_report(
    evaluations: Sequence[EvaluationResult],
) -> Dict[str, Any]:
    """How much information did this suite actually produce?

    Coverage is the headline; ``blocked_by_kind`` is the diagnosis.  The v3 plan's M-gate
    is ``coverage >= 0.8 and accuracy >= 0.6``, and the main system currently sits at
    coverage 0.375 on the 74-task set because all 37 diagnosis tasks block on
    ``MODEL_REQUIRED``.  Reporting that as "accuracy 1.0" would be the exact lie this
    module exists to prevent.
    """

    if not evaluations:
        return {"n": 0, "coverage": None, "accuracy": None, "verdict": {"passes_m_gate": False, "reasons": ["无观测"]}}

    total_checks = sum(e.checked for e in evaluations)
    blocked = sum(e.counts.get(BLOCKED, 0) for e in evaluations)
    passed = sum(e.counts.get(PASS, 0) for e in evaluations)
    failed = sum(e.counts.get(FAIL, 0) for e in evaluations)
    undetermined = sum(e.counts.get(UNDETERMINED, 0) for e in evaluations)
    coverage = (total_checks - blocked) / total_checks if total_checks else 0.0
    accuracy = passed / (passed + failed) if (passed + failed) else None

    by_kind: Dict[str, Dict[str, int]] = {}
    for evaluation in evaluations:
        for check in evaluation.checks:
            bucket = by_kind.setdefault(check.kind, {PASS: 0, FAIL: 0, BLOCKED: 0, UNDETERMINED: 0})
            bucket[check.status] = bucket.get(check.status, 0) + 1

    reasons: List[str] = []
    passes = coverage >= 0.8 and (accuracy or 0.0) >= 0.6
    if coverage < 0.8:
        reasons.append(f"检查覆盖率 {coverage:.3f} 低于阈值 0.8（{blocked}/{total_checks} 项 blocked）")
    if accuracy is None:
        reasons.append("没有任何检查能给出 pass/fail，无法计算准确率")
    elif accuracy < 0.6:
        reasons.append(f"准确率 {accuracy:.3f} 低于阈值 0.6")
    if passes:
        reasons.append(f"通过 M 通道闸门：覆盖率 {coverage:.3f}，准确率 {accuracy:.3f}")

    return {
        "n": len(evaluations),
        "total_checks": total_checks,
        "coverage": round(coverage, 6),
        "accuracy": round(accuracy, 6) if accuracy is not None else None,
        "counts": {PASS: passed, FAIL: failed, BLOCKED: blocked, UNDETERMINED: undetermined},
        "by_kind": by_kind,
        "blocked_by_kind": {kind: v.get(BLOCKED, 0) for kind, v in by_kind.items() if v.get(BLOCKED, 0)},
        "verdict": {"passes_m_gate": passes, "reasons": reasons},
    }
