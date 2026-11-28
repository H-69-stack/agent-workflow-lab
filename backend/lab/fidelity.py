"""The fidelity ladder: named reductions, and the analysis that judges them.

What the pilot experiment showed (37 labelled tasks, three datasets)
------------------------------------------------------------------
Reductions that cost the *same* (0.25x) land 0.54 apart in accuracy:

    F5 full rate, full length   label acc 0.838   rho vs full  1.000
    F4 shorter window, full rate 0.838               0.983   <- free lunch
    F2 decimate with anti-alias  0.459              -0.129
    F0 decimate naive            0.297              -0.332

The two cheap options differ only in *which axis* they reduce: F4 keeps the sample rate
and drops time; F0/F2 drop the sample rate.  Dropping the rate is what crosses the
Hilbert demodulation, and the 1-4 kHz resonance band that carries the fault folds down
into the envelope band.  Anti-aliasing does not rescue it (0.459), because the damage is
not aliasing: it is that the demodulation now runs on a signal whose carrier is gone.

That is why this module separates *cost* from *fidelity rank* and never assumes one
implies the other.  A ladder that assumes monotonicity would have declared F2 safe.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    from scipy.signal import butter, sosfiltfilt

    _SCIPY = True
except Exception:  # pragma: no cover
    _SCIPY = False

from lab.contracts import FidelityLevel

# --------------------------------------------------------------------------- operators

def op_none(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    return signal, fs


def op_time_window(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    """Keep a prefix of the recording at full rate.  Cheap and, empirically, safe.

    A shorter window has fewer averages, so the envelope spectrum is noisier — but every
    frequency that was resolvable is still resolvable.  Nothing crosses a nonlinearity.
    """
    keep = max(int(params.get("min_samples", 2048)), int(signal.size * fraction))
    keep = min(keep, signal.size)
    return signal[:keep], fs


def op_decimate_naive(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    """Take every N-th sample and declare a lower rate.  This is the common bug.

    It is included deliberately: it is the reduction a cost-conscious engineer reaches
    for first, and the ladder must be able to *show* that it is wrong rather than have
    the analyst assume it.
    """
    factor = int(params.get("factor", 4))
    return signal[::factor], fs / factor


def op_decimate_antialias(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    """Anti-aliased decimation — the *textbook-correct* version of the wrong thing.

    Measured accuracy 0.459 vs 0.838 at full rate.  This is the module's most important
    negative control: it proves the damage is not aliasing.  Doing the reduction
    properly still destroys the label, because the reduction is applied on the wrong
    side of the demodulation.
    """
    factor = int(params.get("factor", 4))
    new_fs = fs / factor
    if not _SCIPY:
        return signal[::factor], new_fs
    sos = butter(int(params.get("order", 8)), (new_fs / 2) / (fs / 2), btype="low", output="sos")
    filtered = sosfiltfilt(sos, signal, padlen=min(1500, max(1, signal.size - 1)))
    return filtered[::factor], new_fs


def op_coarsen_bands(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    """Keep every sample, but let downstream see a coarser spectral description.

    Encoded as a parameter rather than by mutating the waveform, so the *capability*
    decides how to degrade its own output.  Cost stays near full; fidelity drops.
    """
    return signal, fs


def op_skip_demodulation(signal: np.ndarray, fs: float, fraction: float, params: Dict[str, Any]) -> Tuple[np.ndarray, float]:
    """Skip the envelope step and classify on the raw spectrum.

    Cheap (one less FFT pair) and honest-looking, and it loses the fault line: the raw
    spectrum is dominated by shaft harmonics and structural resonance.
    """
    return signal, fs


OPERATORS = {
    "none": op_none,
    "time_window": op_time_window,
    "decimate_naive": op_decimate_naive,
    "decimate_antialias": op_decimate_antialias,
    "coarsen_bands": op_coarsen_bands,
    "skip_demodulation": op_skip_demodulation,
}


def apply_operator(
    name: str,
    signal: np.ndarray,
    fs: float,
    fraction: float = 1.0,
    params: Optional[Dict[str, Any]] = None,
) -> Tuple[np.ndarray, float]:
    fn = OPERATORS.get(name)
    if fn is None:
        raise KeyError(f"unknown fidelity operator: {name!r}")
    reduced, rate = fn(np.asarray(signal, dtype=np.float64), float(fs), float(fraction), dict(params or {}))
    return np.asarray(reduced), float(rate)


# --------------------------------------------------------------------------- the ladder

#: Ordered from cheapest/coarsest (rank 0) to full fidelity (rank 5).
#: ``estimated_cost`` is in units of the full-fidelity execution.
LADDER: List[FidelityLevel] = [
    FidelityLevel(
        level_id="F0",
        name="F0 朴素抽稀",
        rank=0,
        operator="decimate_naive",
        data_fraction=1.0,
        estimated_cost=0.25,
        description="每 4 点取 1 点并声称采样率降为 1/4，无抗混叠。最常见的成本削减做法。",
        parameters={"factor": 4},
    ),
    FidelityLevel(
        level_id="F1",
        name="F1 抗混叠抽稀",
        rank=1,
        operator="decimate_antialias",
        data_fraction=1.0,
        estimated_cost=0.30,
        description="先低通再抽取，教科书式正确，但与 F0 一样跨越了解调这一步。",
        parameters={"factor": 4, "order": 8},
    ),
    FidelityLevel(
        level_id="F2",
        name="F2 跳过包络解调",
        rank=2,
        operator="skip_demodulation",
        data_fraction=1.0,
        estimated_cost=0.45,
        description="省掉 Hilbert 包络，直接在原始频谱上分类；原始谱被轴频与结构共振主导。",
    ),
    FidelityLevel(
        level_id="F3",
        name="F3 粗化频带",
        rank=3,
        operator="coarsen_bands",
        data_fraction=1.0,
        estimated_cost=0.70,
        description="保留全部采样点，但下游只看到 8 个粗频带而非 64 个。",
        parameters={"bands": 8},
    ),
    FidelityLevel(
        level_id="F4",
        name="F4 缩短时间窗",
        rank=4,
        operator="time_window",
        data_fraction=0.25,
        estimated_cost=0.25,
        description="保持原始采样率、只保留 1/4 时长。成本与 F0/F1 相同，但不跨越任何非线性。",
        parameters={"min_samples": 2048},
    ),
    FidelityLevel(
        level_id="F5",
        name="F5 全保真",
        rank=5,
        operator="none",
        data_fraction=1.0,
        estimated_cost=1.00,
        description="原始采样率、全部时长、完整解调链路。",
    ),
]

LADDER_BY_ID: Dict[str, FidelityLevel] = {level.level_id: level for level in LADDER}


def level(level_id: str) -> FidelityLevel:
    try:
        return LADDER_BY_ID[level_id]
    except KeyError:
        raise KeyError(f"unknown fidelity level: {level_id!r}") from None


def level_ctx(level_id: str):
    """Fidelity context for one rung, so callers never hand-build it inconsistently."""

    from lab.kernel import FidelityContext

    lv = level(level_id)
    return FidelityContext(
        level_id=lv.level_id,
        rank=lv.rank,
        operator=lv.operator,
        data_fraction=lv.data_fraction,
        parameters=lv.parameters,
    )


def ladder_payload() -> List[Dict[str, Any]]:
    """What the UI renders as the ladder — cost and rank explicitly independent."""

    return [
        {
            **level_.to_dict(),
            "relative_cost": level_.estimated_cost,
            "assumed_monotone": False,
        }
        for level_ in LADDER
    ]


# --------------------------------------------------------------------------- analysis

def _rank(values: Sequence[float]) -> List[float]:
    """Average ranks, ties averaged (so Spearman survives a tie-heavy utility)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def spearman(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    if len(a) < 3 or len(a) != len(b):
        return None
    ra, rb = _rank(a), _rank(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return None if den == 0 else round(num / den, 6)


def kendall(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    if len(a) < 3 or len(a) != len(b):
        return None
    n = len(a)
    concordant = discordant = 0
    for i in range(n):
        for j in range(i + 1, n):
            da, db = a[i] - a[j], b[i] - b[j]
            product = da * db
            if product > 0:
                concordant += 1
            elif product < 0:
                discordant += 1
    total = concordant + discordant
    return None if total == 0 else round((concordant - discordant) / total, 6)


def analyse_rung(
    reference_utilities: Sequence[float],
    reduced_utilities: Sequence[float],
    reference_labels: Sequence[Optional[str]],
    reduced_labels: Sequence[Optional[str]],
    reference_correct: Sequence[bool],
    reduced_correct: Sequence[bool],
) -> Dict[str, Any]:
    """Judge one rung against full fidelity.

    Reports three things the v3 plan asks for, plus the one it does not and should:

    ``spearman``  rank correlation of per-task utility — does the rung preserve *ordering*?
    ``kendall``   the same, used for candidate-level comparison (C1's statistic).
    ``flip_rate`` how often the rung changes a label at all.
    ``regression_rate`` how often a *correct* full-fidelity answer becomes wrong here.
        This is the number that matters: it is the cost of the shortcut, not its noise.
    ``calibration_ratio`` mean |u_reduced - u_ref| / mean u_ref, the v3 ``CR``.
    """

    n = len(reference_utilities)
    if n == 0:
        return {
            "n": 0,
            "spearman": None,
            "kendall": None,
            "flip_rate": None,
            "regression_rate": None,
            "calibration_ratio": None,
            "accuracy": None,
            "reference_accuracy": None,
        }

    flips = sum(
        1 for a, b in zip(reference_labels, reduced_labels) if a is not None and b is not None and a != b
    )
    comparable = sum(1 for a, b in zip(reference_labels, reduced_labels) if a is not None and b is not None)
    regressions = sum(1 for ref, red in zip(reference_correct, reduced_correct) if ref and not red)
    mean_ref = sum(abs(u) for u in reference_utilities) / n or 1.0
    deviation = sum(abs(a - b) for a, b in zip(reference_utilities, reduced_utilities)) / n

    return {
        "n": n,
        "spearman": spearman(reference_utilities, reduced_utilities),
        "kendall": kendall(reference_utilities, reduced_utilities),
        "flip_rate": round(flips / comparable, 6) if comparable else None,
        "regression_rate": round(regressions / n, 6),
        "calibration_ratio": round(deviation / mean_ref, 6),
        "accuracy": round(sum(1 for c in reduced_correct if c) / n, 6),
        "reference_accuracy": round(sum(1 for c in reference_correct if c) / n, 6),
    }


def verdict(rung: Dict[str, Any], *, rho_threshold: float = 0.8, cr_threshold: float = 0.25) -> Dict[str, Any]:
    """The v3 plan's F-channel gate, applied with its own thresholds.

    ``rho_S(F5) >= 0.8`` and ``CR <= 0.25`` for a rung to be usable as a proxy.  The plan
    additionally wants ``flip(F1) > 0.3`` as evidence that fidelity *matters* at all; if
    the coarsest rung barely changes anything, the whole study is unmotivated and it is
    better to learn that on day 2 than day 20.
    """

    spearman_value = rung.get("spearman")
    cr = rung.get("calibration_ratio")
    usable = (
        spearman_value is not None
        and cr is not None
        and abs(spearman_value) >= rho_threshold
        and cr <= cr_threshold
    )
    reasons: List[str] = []
    if spearman_value is None:
        reasons.append("样本不足以计算秩相关")
    elif abs(spearman_value) < rho_threshold:
        reasons.append(f"秩相关 {spearman_value:.3f} 低于阈值 {rho_threshold}")
    if cr is None:
        reasons.append("无法计算标定比 CR")
    elif cr > cr_threshold:
        reasons.append(f"标定比 {cr:.3f} 高于阈值 {cr_threshold}")
    if usable:
        reasons.append(f"可作为全保真的代理：rho={spearman_value:.3f}, CR={cr:.3f}")
    return {"usable_as_proxy": usable, "reasons": reasons}
