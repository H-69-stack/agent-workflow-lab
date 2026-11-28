"""A dependency-free capability kernel.

Why this exists instead of importing the main system's skills
-------------------------------------------------------------
The main system's executor costs ~113 s just to boot (capability discovery walks the
repository, registries load, the harness initialises).  An optimizer needs thousands of
workflow evaluations, so paying that per candidate is impossible, and *mocking* it would
make every number meaningless.

The resolution used here: re-implement the small set of *signal-processing* skills this
study needs, against the same input/output contracts the main system declares in
``skills/<name>/schema.json``.  They are real implementations (numpy/scipy), not stubs;
what they are *not* is backed by an LLM.  That is deliberate and it is the honest
framing: this lab measures **workflow structure and evaluation fidelity**, so the
capability layer must be deterministic and free, otherwise cost and variance from an
LLM would contaminate exactly the quantities being measured.

Fidelity reduction is applied *here*, at the point where a capability consumes data.
That is the whole point of the F channel: where you reduce matters more than how much.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import numpy as np

try:
    from scipy.signal import hilbert, butter, sosfiltfilt

    _SCIPY = True
except Exception:  # pragma: no cover - scipy is present in practice
    _SCIPY = False


# --------------------------------------------------------------------------- context

@dataclass
class FidelityContext:
    """The reduction currently in force for one execution.

    ``operator`` names a registered reduction in :mod:`lab.fidelity`.  Capabilities call
    :meth:`apply` rather than touching the raw waveform, so a reduction can never be
    silently skipped by one skill and honoured by another.
    """

    level_id: str = "F5_full"
    rank: int = 5
    operator: str = "none"
    data_fraction: float = 1.0
    parameters: Dict[str, Any] = field(default_factory=dict)

    def apply(self, signal: np.ndarray, fs: float) -> tuple[np.ndarray, float]:
        from lab.fidelity import apply_operator

        return apply_operator(self.operator, np.asarray(signal), float(fs), self.data_fraction, self.parameters)


@dataclass
class StepTrace:
    """Per-step record.  This is what the live-trace UI animates."""

    node_id: str
    agent: str
    skill: str
    started_at: float
    finished_at: float = 0.0
    status: str = "running"
    output_keys: List[str] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "agent": self.agent,
            "skill": self.skill,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": round((self.finished_at - self.started_at) * 1000, 2) if self.finished_at else None,
            "status": self.status,
            "output_keys": list(self.output_keys),
            "error": self.error,
        }


# --------------------------------------------------------------------------- helpers

def _as_1d(signal: Any) -> np.ndarray:
    arr = np.asarray(signal, dtype=np.float64)
    if arr.ndim == 2:
        arr = arr[:, 0]
    return np.squeeze(arr)


def _normalise(x: np.ndarray) -> np.ndarray:
    y = x - x.mean()
    std = y.std()
    return y / std if std > 0 else y


def _band_energies(spec: np.ndarray, freqs: np.ndarray, fs: float, n_bands: int) -> np.ndarray:
    edges = np.linspace(0.0, fs / 2.0, n_bands + 1)
    out = np.empty(n_bands, dtype=np.float64)
    for i in range(n_bands):
        mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
        out[i] = np.sqrt(np.mean(spec[mask] ** 2)) if mask.any() else 0.0
    return out


# --------------------------------------------------------------------------- skills

def equipment_data_query(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """DataAgent: load and validate a sampled signal, then apply the active fidelity."""

    signal = _as_1d(inputs["signal"])
    fs = float(inputs["sample_rate"])
    if fs <= 0:
        raise ValueError("sample_rate must be positive")
    if signal.size < 64:
        raise ValueError("signal too short to analyse")

    reduced, reduced_fs = ctx.apply(signal, fs)
    return {
        "signal": reduced,
        "sample_rate": reduced_fs,
        "source_sample_rate": fs,
        "source_length": int(signal.size),
        "length": int(reduced.size),
        "duration_s": float(reduced.size / reduced_fs),
        "fidelity_level": ctx.level_id,
    }


def fft_spectrum_analysis(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """SignalProcessingAgent: one-sided amplitude spectrum."""

    signal = _as_1d(inputs["signal"])
    fs = float(inputs["sample_rate"])
    window_type = str(inputs.get("window_type") or "hann")
    n = signal.size

    windows = {
        "hann": np.hanning,
        "hamming": np.hamming,
        "blackman": np.blackman,
        "rectangular": lambda m: np.ones(m),
    }
    win = windows.get(window_type, np.hanning)(n)

    spec = np.fft.rfft(signal * win)
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    magnitudes = np.abs(spec) * 2.0 / max(win.sum(), 1e-12)

    peak_index = int(np.argmax(magnitudes[1:]) + 1) if magnitudes.size > 2 else 0
    return {
        "frequencies": freqs,
        "magnitudes": magnitudes,
        "dominant_frequency": float(freqs[peak_index]),
        "frequency_resolution": float(fs / n),
        "sample_rate": fs,  # the fs_recorded check reads this
        "window_type": window_type,
        "n_fft": int(n),
    }


def envelope_spectrum_analysis(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """SignalProcessingAgent: Hilbert envelope spectrum — where bearing fault lines live.

    This capability is the reason the fidelity ladder is not monotone.  It is the *only*
    step that is irreducibly nonlinear: reduce the waveform before it and the 1-4 kHz
    resonance band folds into the envelope band and the fault line is destroyed; reduce
    after it and the line survives at a fraction of the cost.
    """

    signal = _as_1d(inputs["signal"])
    fs = float(inputs["sample_rate"])
    band_energies = int(inputs.get("n_bands") or 64)

    x = _normalise(signal)

    # Two reductions are *properties of this step*, not of the waveform, so they are
    # honoured here: skipping the demodulation, and coarsening the reported bands.
    skip_demod = ctx.operator == "skip_demodulation"
    if skip_demod:
        env = x  # classify on the raw spectrum instead of the envelope
    else:
        env = np.abs(hilbert(x)) if _SCIPY else np.abs(x)
        env = env - env.mean()

    if ctx.operator == "coarsen_bands":
        band_energies = int(ctx.parameters.get("bands", 8))

    n_fft = int(inputs.get("n_fft") or 4096)
    spec = np.abs(np.fft.rfft(env, n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)

    energies = _band_energies(spec, freqs, fs, band_energies)
    peak = energies.max()
    log_bands = np.log1p(energies / peak * 1e3) if peak > 0 else np.zeros(band_energies)

    # The classifier always wants 64 bands.  A coarsened step still has to hand it a
    # 64-dim vector — the information is simply gone, and repeating it is exactly what a
    # coarse-frequency pipeline would do downstream.  Keep the *feature width* fixed so
    # that any difference in accuracy is attributable to resolution, not to a shape error.
    feature_bands = log_bands
    if feature_bands.size != 64:
        factor = int(round(64 / feature_bands.size))
        feature_bands = np.repeat(feature_bands, max(factor, 1))[:64]
        if feature_bands.size < 64:
            feature_bands = np.pad(feature_bands, (0, 64 - feature_bands.size))

    peak_index = int(np.argmax(spec[1:]) + 1) if spec.size > 2 else 0
    return {
        "envelope_frequencies": freqs,
        "envelope_spectrum": spec,
        "band_energies": log_bands,
        "demodulated": not skip_demod,
        "dominant_envelope_frequency": float(freqs[peak_index]),
        "sample_rate": fs,
        "features_74": _bearing_features(x, env, feature_bands),
    }


def _bearing_features(x: np.ndarray, env: np.ndarray, log_bands: np.ndarray) -> np.ndarray:
    """The 74-dim vector the evaluation classifiers were trained on (64 bands + 10 scalars)."""

    abs_x = np.abs(x)
    rms = float(np.sqrt(np.mean(x**2)))
    scalars = np.array(
        [
            float(np.mean(x)),
            float(np.std(x)),
            float(np.mean(abs_x)),
            rms,
            float(np.mean(x**4) / (np.mean(x**2) ** 2 + 1e-12)),
            float(abs_x.max() / (rms + 1e-12)),
            float(abs_x.max() / (abs_x.mean() + 1e-12)),
            float(np.mean(np.abs(np.diff(x)))),
            float(env.mean()),
            float(env.std()),
        ]
    )
    return np.concatenate([log_bands, scalars]).astype(np.float32)


def fault_diagnosis(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """FaultDiagnosisAgent: classify using the envelope-spectrum features.

    The classifier is injected (see :mod:`lab.classifiers`) so the lab never hard-codes a
    model.  If none is available the step honestly reports ``model_unavailable`` rather
    than inventing a label — that is the same discipline as the main system's
    ``MODEL_REQUIRED`` gate, expressed as data instead of an exception.
    """

    from lab.classifiers import get_classifier

    features = inputs.get("features_74")
    dataset = str(inputs.get("dataset") or "")
    if features is None:
        raise ValueError("fault_diagnosis requires features_74 from an envelope-spectrum step")

    model = get_classifier(dataset)
    if model is None:
        return {
            "available": False,
            "reason": "model_unavailable",
            "dataset": dataset,
            "label": None,
            "confidence": 0.0,
            "probabilities": {},
        }

    proba = model.predict(np.asarray(features, dtype=np.float32).reshape(1, -1))[0]
    index = int(np.argmax(proba))
    return {
        "available": True,
        "dataset": dataset,
        "label": model.class_names[index],
        "confidence": float(proba[index]),
        "probabilities": {name: round(float(p), 6) for name, p in zip(model.class_names, proba)},
        "label_accepted": None,
    }


def bearing_characteristic_frequencies(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """SignalProcessingAgent: compute BPFO/BPFI/BSF/FTF from geometry and shaft speed."""

    shaft_hz = float(inputs["shaft_hz"])
    n_balls = int(inputs.get("n_balls") or 9)
    ball_diameter = float(inputs.get("ball_diameter") or 7.94)
    pitch_diameter = float(inputs.get("pitch_diameter") or 39.04)
    contact_angle = float(inputs.get("contact_angle") or 0.0)

    ratio = ball_diameter / pitch_diameter * np.cos(np.radians(contact_angle))
    return {
        "shaft_hz": shaft_hz,
        "BPFO": float(n_balls / 2 * shaft_hz * (1 - ratio)),
        "BPFI": float(n_balls / 2 * shaft_hz * (1 + ratio)),
        "BSF": float(pitch_diameter / (2 * ball_diameter) * shaft_hz * (1 - ratio**2)),
        "FTF": float(shaft_hz / 2 * (1 - ratio)),
    }


def spectral_peak_pick(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """SignalProcessingAgent: pick the strongest peaks in a spectrum."""

    freqs = np.asarray(inputs["frequencies"], dtype=np.float64)
    magnitudes = np.asarray(inputs["magnitudes"], dtype=np.float64)
    top_k = int(inputs.get("top_k") or 5)

    if freqs.size < 2:
        return {"top_peaks_hz": [], "band_edge_hz": 0.0}

    order = np.argsort(magnitudes[1:])[::-1][:top_k] + 1
    peaks = [float(freqs[i]) for i in order]
    return {
        "top_peaks_hz": peaks,
        "band_edge_hz": float(freqs[-1]),
        "dominant_frequency": peaks[0] if peaks else 0.0,
    }


def maintenance_recommendation(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """KnowledgeAgent: map a diagnosis to an action.  Deterministic lookup, no LLM."""

    label = inputs.get("label")
    confidence = float(inputs.get("confidence") or 0.0)

    table = {
        "healthy": ("continue_monitoring", "normal", "按既定周期继续监测"),
        "normal": ("continue_monitoring", "normal", "按既定周期继续监测"),
        "outer_race": ("schedule_replacement", "high", "外圈故障，安排计划性更换轴承"),
        "inner_race": ("schedule_replacement", "high", "内圈故障，安排计划性更换轴承"),
        "ball": ("inspect_and_plan", "medium", "滚动体故障，安排停机检查"),
        "combination": ("immediate_inspection", "critical", "复合故障，立即安排停机检查"),
        "real_damage": ("immediate_inspection", "critical", "真实损伤，立即停机检查"),
    }
    action, severity, text = table.get(str(label), ("manual_review", "unknown", "诊断不确定，转人工复核"))
    if label is not None and confidence < 0.4:
        action, severity, text = ("manual_review", "unknown", f"置信度不足({confidence:.2f})，转人工复核")

    return {
        "action": action,
        "severity": severity,
        "recommendation": text,
        "diagnosis_label": label,
        "diagnosis_confidence": confidence,
    }


def diagnostic_report_generation(inputs: Dict[str, Any], ctx: FidelityContext) -> Dict[str, Any]:
    """ReportAgent: assemble the narrative.  Records what it was given, invents nothing."""

    sections = []
    if inputs.get("label") is not None:
        sections.append(f"诊断结论：{inputs.get('label')}（置信度 {float(inputs.get('confidence') or 0):.2f}）")
    if inputs.get("recommendation"):
        sections.append(f"处置建议：{inputs.get('recommendation')}")
    if inputs.get("dominant_frequency"):
        sections.append(f"主频：{float(inputs['dominant_frequency']):.1f} Hz")
    return {
        "report": "\n".join(sections) or "无可用结论",
        "section_count": len(sections),
        "fidelity_level": ctx.level_id,
    }


# --------------------------------------------------------------------------- registry

@dataclass
class Capability:
    name: str
    agent: str
    fn: Callable[[Dict[str, Any], FidelityContext], Dict[str, Any]]
    produces: List[str]
    requires: List[str]
    description: str = ""
    #: true when the step's cost dominates (nonlinear analysis / model inference)
    expensive: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "agent": self.agent,
            "produces": list(self.produces),
            "requires": list(self.requires),
            "description": self.description,
            "expensive": self.expensive,
        }


CAPABILITIES: Dict[str, Capability] = {
    cap.name: cap
    for cap in [
        Capability(
            name="equipment_data_query",
            agent="DataAgent",
            fn=equipment_data_query,
            produces=["signal", "sample_rate", "duration_s"],
            requires=[],
            description="加载并校验振动信号；保真度在此刻施加（就地削减）",
        ),
        Capability(
            name="fft_spectrum_analysis",
            agent="SignalProcessingAgent",
            fn=fft_spectrum_analysis,
            produces=["frequencies", "magnitudes", "dominant_frequency", "frequency_resolution", "sample_rate"],
            requires=["signal", "sample_rate"],
            description="FFT 频谱分析，输出单边幅值谱与频率分辨率",
            expensive=True,
        ),
        Capability(
            name="envelope_spectrum_analysis",
            agent="SignalProcessingAgent",
            fn=envelope_spectrum_analysis,
            produces=["envelope_frequencies", "band_energies", "features_74", "sample_rate"],
            requires=["signal", "sample_rate"],
            description="Hilbert 包络谱；轴承故障特征所在，唯一的不可约非线性步骤",
            expensive=True,
        ),
        Capability(
            name="bearing_characteristic_frequencies",
            agent="SignalProcessingAgent",
            fn=bearing_characteristic_frequencies,
            produces=["BPFO", "BPFI", "BSF", "FTF"],
            requires=["shaft_hz"],
            description="按几何参数计算轴承故障特征频率",
        ),
        Capability(
            name="spectral_peak_pick",
            agent="SignalProcessingAgent",
            fn=spectral_peak_pick,
            produces=["top_peaks_hz", "band_edge_hz"],
            requires=["frequencies", "magnitudes"],
            description="频谱峰值提取，用于校验主频与带宽边界",
        ),
        Capability(
            name="fault_diagnosis",
            agent="FaultDiagnosisAgent",
            fn=fault_diagnosis,
            produces=["label", "confidence", "probabilities"],
            requires=["features_74"],
            description="基于包络谱特征的故障分类",
            expensive=True,
        ),
        Capability(
            name="maintenance_recommendation",
            agent="KnowledgeAgent",
            fn=maintenance_recommendation,
            produces=["action", "severity", "recommendation"],
            requires=["label"],
            description="由诊断结论映射处置动作（确定性查表，无 LLM）",
        ),
        Capability(
            name="diagnostic_report_generation",
            agent="ReportAgent",
            fn=diagnostic_report_generation,
            produces=["report"],
            requires=[],
            description="组装诊断报告，只记录被提供的内容",
        ),
    ]
}


def capability(name: str) -> Optional[Capability]:
    return CAPABILITIES.get(name)


def catalog() -> List[Dict[str, Any]]:
    return [cap.to_dict() for cap in CAPABILITIES.values()]
