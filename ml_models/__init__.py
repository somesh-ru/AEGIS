"""Shared ML utilities: text embeddings, entropy, and statistical helpers."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Dict, List, Sequence

import numpy as np


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def shannon_entropy(probs: Sequence[float]) -> float:
    """Computes Shannon entropy H(P) in nats."""
    total = 0.0
    for p in probs:
        if p > 1e-12:
            total -= float(p) * math.log(float(p))
    return total


def normalized_entropy(probs: Sequence[float]) -> float:
    """Returns epistemic uncertainty in [0, 1] where 1 is uniform ignorance."""
    n = len(probs)
    if n <= 1:
        return 0.0
    return max(0.0, min(1.0, shannon_entropy(probs) / math.log(float(n))))


def softmax(values: Sequence[float], temperature: float = 1.0) -> List[float]:
    arr = np.asarray(values, dtype=np.float64) / max(1e-6, temperature)
    arr = arr - np.max(arr)
    exps = np.exp(arr)
    denom = np.sum(exps)
    if denom <= 0:
        return [1.0 / max(1, len(values))] * len(values)
    return (exps / denom).tolist()


def hashed_text_embedding(text: str, dim: int = 128) -> np.ndarray:
    """Deterministic L2-normalized signed hashing embedding for logs/symptoms.

    Avoids external model downloads while preserving lexical and bigram similarity
    so retrieval works identically in local research and serverless deployments.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = [t.lower() for t in TOKEN_RE.findall(text)]
    if not tokens:
        return vec
    features: List[str] = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i + 1]}")
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na < 1e-8 or nb < 1e-8:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def feature_stats(values: Sequence[float]) -> Dict[str, float]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return {"mean": 0.0, "std": 0.0, "median": 0.0, "mad": 0.0}
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    return {
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr)),
        "median": med,
        "mad": max(mad, 1e-6),
    }
