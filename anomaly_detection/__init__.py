"""Real ML Anomaly Detection: IsolationForest (sklearn / pure-NumPy Liu et al. 2008) + MAD Z-Score + EWMA."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from microservices.catalog import CORE_SERVICES
from microservices.cluster import MicroserviceCluster

try:
    from sklearn.ensemble import IsolationForest as SklearnIsolationForest  # type: ignore

    HAS_SKLEARN = True
except Exception:
    HAS_SKLEARN = False

FEATURE_KEYS = ["latency_ms", "p95_latency_ms", "error_rate", "memory_mb", "cpu_pct", "pool_utilization"]


def _c_factor(n: int) -> float:
    """Average path length of unsuccessful search in a BST (Liu et al., 2008)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2.0 * (math.log(n - 1) + 0.5772156649) - (2.0 * (n - 1) / n)


class _PureNumpyIsolationTree:
    def __init__(self, max_depth: int, rng: np.random.Generator) -> None:
        self.max_depth = max_depth
        self.rng = rng
        self.root: Any = None

    def _build(self, x: np.ndarray, depth: int) -> Any:
        n, d = x.shape
        if depth >= self.max_depth or n <= 1:
            return ("leaf", n)
        col = int(self.rng.integers(0, d))
        lo, hi = float(np.min(x[:, col])), float(np.max(x[:, col]))
        if hi - lo <= 1e-12:
            return ("leaf", n)
        split = float(self.rng.uniform(lo, hi))
        mask = x[:, col] < split
        if not np.any(mask) or np.all(mask):
            return ("leaf", n)
        return ("node", col, split, self._build(x[mask], depth + 1), self._build(x[~mask], depth + 1))

    def fit(self, x: np.ndarray) -> None:
        self.root = self._build(x, 0)

    def path_length(self, row: np.ndarray) -> float:
        node = self.root
        depth = 0
        while node[0] == "node":
            _, col, split, left, right = node
            node = left if row[col] < split else right
            depth += 1
        return depth + _c_factor(int(node[1]))


class PureNumpyIsolationForest:
    """Exact pure-NumPy implementation of Isolation Forest (Liu, Ting & Zhou, 2008)."""

    def __init__(self, n_estimators: int = 80, max_samples: int = 64, random_state: int = 42) -> None:
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.rng = np.random.default_rng(random_state)
        self.trees: List[_PureNumpyIsolationTree] = []
        self.sample_size = 0

    def fit(self, x: np.ndarray) -> "PureNumpyIsolationForest":
        n = x.shape[0]
        self.sample_size = min(n, self.max_samples)
        max_depth = max(1, int(math.ceil(math.log2(max(2, self.sample_size)))))
        self.trees = []
        for _ in range(self.n_estimators):
            idxs = self.rng.choice(n, size=self.sample_size, replace=False)
            tree = _PureNumpyIsolationTree(max_depth=max_depth, rng=self.rng)
            tree.fit(x[idxs])
            self.trees.append(tree)
        return self

    def anomaly_score(self, row: np.ndarray) -> float:
        avg_h = sum(t.path_length(row) for t in self.trees) / max(1, len(self.trees))
        cn = max(1e-6, _c_factor(self.sample_size))
        return float(2.0 ** (-avg_h / cn))


@dataclass
class AnomalyResult:
    service: str
    is_anomaly: bool
    anomaly_score: float
    isolation_forest_score: float
    mad_z_score: float
    ewma_drift_score: float
    severity: str
    feature_contributions: Dict[str, float] = field(default_factory=dict)
    raw_metrics: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "is_anomaly": self.is_anomaly,
            "anomaly_score": round(self.anomaly_score, 4),
            "isolation_forest_score": round(self.isolation_forest_score, 4),
            "mad_z_score": round(self.mad_z_score, 3),
            "ewma_drift_score": round(self.ewma_drift_score, 4),
            "severity": self.severity,
            "feature_contributions": {k: round(v, 3) for k, v in self.feature_contributions.items()},
            "raw_metrics": self.raw_metrics,
        }


class AnomalyDetector:
    """Multi-model per-service telemetry anomaly detector calibrated on real healthy runs."""

    def __init__(self, contamination: float = 0.06, ewma_alpha: float = 0.35, seed: int = 42) -> None:
        self.contamination = contamination
        self.ewma_alpha = ewma_alpha
        self.seed = seed
        self.backend = "sklearn_isolation_forest" if HAS_SKLEARN else "numpy_isolation_forest"
        self._models: Dict[str, Any] = {}
        self._medians: Dict[str, np.ndarray] = {}
        self._mads: Dict[str, np.ndarray] = {}
        self._ewma_state: Dict[str, np.ndarray] = {}
        self._fitted = False

    def _vectorize(self, metrics: Dict[str, float]) -> np.ndarray:
        return np.array([float(metrics.get(k, 0.0)) for k in FEATURE_KEYS], dtype=np.float64)

    def fit_from_cluster(self, n_windows: int = 36) -> Dict[str, Any]:
        cluster = MicroserviceCluster(bug_flags={}, seed=self.seed)
        samples: Dict[str, List[np.ndarray]] = {s: [] for s in CORE_SERVICES}
        for _ in range(n_windows):
            window = cluster.collect_window(n_requests=6)
            for svc in CORE_SERVICES:
                samples[svc].append(self._vectorize(window["services"][svc]))

        for svc, vecs in samples.items():
            mat = np.vstack(vecs)
            med = np.median(mat, axis=0)
            mad = np.maximum(np.median(np.abs(mat - med), axis=0), np.array([2.5, 4.0, 0.03, 3.0, 3.5, 0.04]))
            rng = np.random.default_rng(self.seed + hash(svc) % 1000)
            noisy = mat + rng.normal(0.0, mad * 0.08, size=mat.shape)
            if HAS_SKLEARN:
                model = SklearnIsolationForest(n_estimators=100, contamination=self.contamination, random_state=self.seed).fit(noisy)
            else:
                model = PureNumpyIsolationForest(n_estimators=80, max_samples=min(64, len(noisy)), random_state=self.seed).fit(noisy)
            self._models[svc] = model
            self._medians[svc] = med
            self._mads[svc] = mad
            self._ewma_state[svc] = med.copy()

        self._fitted = True
        return {"backend": self.backend, "services_fitted": list(CORE_SERVICES), "baseline_windows": n_windows, "features": FEATURE_KEYS}

    def score_service(self, service: str, metrics: Dict[str, float]) -> AnomalyResult:
        if not self._fitted:
            self.fit_from_cluster()
        if service not in self._models:
            return AnomalyResult(service, False, 0.0, 0.0, 0.0, 0.0, "normal", raw_metrics=metrics)

        x, med, mad = self._vectorize(metrics), self._medians[service], self._mads[service]
        model = self._models[service]
        if HAS_SKLEARN:
            raw_df = float(model.decision_function(x.reshape(1, -1))[0])
            if_score = float(1.0 / (1.0 + np.exp(raw_df * 8.5)))
        else:
            if_score = float(model.anomaly_score(x))

        signed_delta = (x - med) / mad
        pos_z = np.maximum(0.0, 0.6745 * signed_delta)
        mad_z = float(np.max(pos_z))
        mad_norm = float(min(1.0, mad_z / 5.5))

        prev = self._ewma_state[service]
        ewma = self.ewma_alpha * x + (1.0 - self.ewma_alpha) * prev
        self._ewma_state[service] = ewma
        ewma_score = float(min(1.0, np.mean(np.maximum(0.0, (ewma - med) / mad)) / 3.0))

        fused = float(min(1.0, 0.40 * if_score + 0.42 * mad_norm + 0.18 * ewma_score))
        if metrics.get("error_rate", 0.0) >= 0.25:
            fused = max(fused, 0.82)
        if metrics.get("pool_utilization", 0.0) >= 0.88:
            fused = max(fused, 0.86)

        is_anomaly = fused >= 0.56 or mad_z >= 3.5 or metrics.get("error_rate", 0.0) >= 0.20
        severity = "critical" if fused >= 0.82 else "high" if fused >= 0.68 else "medium" if fused >= 0.56 else "normal"
        return AnomalyResult(
            service=service,
            is_anomaly=is_anomaly,
            anomaly_score=fused,
            isolation_forest_score=if_score,
            mad_z_score=mad_z,
            ewma_drift_score=ewma_score,
            severity=severity,
            feature_contributions={k: float(round(pos_z[i], 3)) for i, k in enumerate(FEATURE_KEYS)},
            raw_metrics=metrics,
        )

    def score_window(self, window_services: Dict[str, Dict[str, float]]) -> Dict[str, AnomalyResult]:
        if not self._fitted:
            self.fit_from_cluster()
        return {svc: self.score_service(svc, metrics) for svc, metrics in window_services.items()}
