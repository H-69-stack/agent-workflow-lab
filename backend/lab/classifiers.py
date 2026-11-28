"""Evaluation classifiers, loaded read-only from a frozen directory.

The lab does not train these.  They are the *measuring instrument*: trained on held-out
recordings that never appear in the task set (``held-out split is by recording``), so
using them to score the 74 evaluation tasks is not leakage.  Retraining them here would
break that property silently, which is why they are treated as immutable inputs and the
manifest — including the reported held-out accuracy — travels with every experiment.

A missing classifier is a refusal, never a guess: the diagnosis step returns
``model_unavailable`` and the corresponding check stays ``blocked``.  An evaluator that
substitutes a default label when its model is absent reports high accuracy and measures
nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from lab.config import settings


@dataclass
class Classifier:
    dataset: str
    model: Any
    class_names: List[str]
    heldout_accuracy: float
    heldout_macro_f1: Optional[float]
    n_train: int
    n_test: int
    note: str

    def predict(self, features: np.ndarray) -> np.ndarray:
        proba = self.model.predict_proba(features)
        # keep column order aligned with ``class_names`` whatever the estimator reports
        if hasattr(self.model, "classes_"):
            order = [str(c) for c in self.model.classes_]
            if order != self.class_names:
                index = [order.index(name) for name in self.class_names if name in order]
                proba = proba[:, index]
        return proba

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dataset": self.dataset,
            "class_names": list(self.class_names),
            "heldout_accuracy": self.heldout_accuracy,
            "heldout_macro_f1": self.heldout_macro_f1,
            "n_train": self.n_train,
            "n_test": self.n_test,
            "note": self.note,
        }


class ClassifierBank:
    """Lazy, cached, read-only."""

    def __init__(self, directory: Optional[Path] = None) -> None:
        self.directory = Path(directory or settings.classifiers)
        self._models: Optional[Dict[str, Classifier]] = None
        self._manifest: Dict[str, Any] = {}
        self._error: str = ""

    @property
    def available(self) -> bool:
        return (self.directory / "manifest.json").is_file()

    def _load(self) -> Dict[str, Classifier]:
        if self._models is not None:
            return self._models

        models: Dict[str, Classifier] = {}
        manifest_path = self.directory / "manifest.json"
        if not manifest_path.is_file():
            self._error = f"manifest not found: {manifest_path}"
            self._models = models
            return models

        try:
            self._manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            import joblib
        except Exception as exc:  # pragma: no cover - environment dependent
            self._error = f"cannot load classifiers: {exc}"
            self._models = models
            return models

        for dataset, info in (self._manifest.get("classifiers") or {}).items():
            path = self.directory / f"{dataset}.joblib"
            if not path.is_file():
                continue
            try:
                model = joblib.load(path)
            except Exception as exc:  # pragma: no cover
                self._error = f"failed to load {dataset}: {exc}"
                continue
            models[dataset] = Classifier(
                dataset=dataset,
                model=model,
                class_names=list(info.get("class_names") or []),
                heldout_accuracy=float(info.get("heldout_accuracy") or 0.0),
                heldout_macro_f1=(
                    float(info["heldout_macro_f1"]) if info.get("heldout_macro_f1") is not None else None
                ),
                n_train=int(info.get("n_train") or 0),
                n_test=int(info.get("n_test") or 0),
                note=str(info.get("note") or ""),
            )
        self._models = models
        return models

    def get(self, dataset: str) -> Optional[Classifier]:
        return self._load().get(str(dataset))

    def describe(self) -> Dict[str, Any]:
        models = self._load()
        return {
            "directory": str(self.directory),
            "available": bool(models),
            "error": self._error,
            "window": self._manifest.get("window"),
            "hop": self._manifest.get("hop"),
            "feature_dims": self._manifest.get("feature_dims"),
            "classifiers": [m.to_dict() for m in models.values()],
        }


_bank = ClassifierBank()


def get_classifier(dataset: str) -> Optional[Classifier]:
    return _bank.get(dataset)


def bank() -> ClassifierBank:
    return _bank
