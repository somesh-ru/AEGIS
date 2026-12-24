"""Software Dependency Graph & Dual-Backend Graph Convolutional Network (PyG + NumPy GCN)."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import networkx as nx
import numpy as np

from microservices.catalog import BUG_CATALOG, SERVICE_TOPOLOGY
from microservices.cluster import MicroserviceCluster

# Optional PyTorch Geometric detection
try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from torch_geometric.nn import GCNConv

    HAS_PYG = True
except Exception:  # pragma: no cover - slim serverless environments omit torch
    HAS_PYG = False

NODE_FEATURES = [
    "anomaly_score",
    "latency_norm",
    "error_rate",
    "memory_norm",
    "pool_util",
    "outbound_anomaly_diff",
    "log_error_ratio",
    "in_degree_norm",
]


def _build_graph() -> Tuple[nx.DiGraph, List[str], Dict[str, int]]:
    g = nx.DiGraph()
    node_ids: List[str] = []
    for node in SERVICE_TOPOLOGY["nodes"]:
        g.add_node(node["id"], **node)
        node_ids.append(node["id"])
    for edge in SERVICE_TOPOLOGY["edges"]:
        g.add_edge(edge["source"], edge["target"], kind=edge["kind"], weight=edge["weight"])
    idx_map = {nid: i for i, nid in enumerate(node_ids)}
    return g, node_ids, idx_map


def _normalized_adjacency(g: nx.DiGraph, node_ids: List[str], idx_map: Dict[str, int]) -> np.ndarray:
    """Computes symmetric normalized adjacency with self-loops (Kipf & Welling, 2017).

    Reverse edges are weighted strongly so fault signals propagate backward from leaf DB/pool
    nodes toward upstream callers while preserving downstream causal attribution.
    """
    n = len(node_ids)
    a = np.eye(n, dtype=np.float64)
    for u, v, data in g.edges(data=True):
        w = float(data.get("weight", 1.0))
        iu, iv = idx_map[u], idx_map[v]
        a[iu, iv] += w * 0.55
        a[iv, iu] += w * 0.85  # reverse causal message passing
    deg = np.sum(a, axis=1)
    d_inv_sqrt = np.power(np.maximum(deg, 1e-8), -0.5)
    return (d_inv_sqrt[:, None] * a) * d_inv_sqrt[None, :]


def build_node_feature_matrix(
    anomaly_scores: Dict[str, float],
    service_metrics: Dict[str, Dict[str, float]],
    logs: List[Dict[str, str]],
) -> np.ndarray:
    """Maps live multimodal telemetry and logs into graph node feature tensor X (N x 8)."""
    g, node_ids, _ = _build_graph()
    n = len(node_ids)
    x = np.zeros((n, len(NODE_FEATURES)), dtype=np.float64)

    # Log error counts per node
    log_counts: Dict[str, int] = {nid: 0 for nid in node_ids}
    log_errors: Dict[str, int] = {nid: 0 for nid in node_ids}
    for entry in logs:
        svc = entry.get("service", "")
        msg = entry.get("message", "").lower()
        lvl = entry.get("level", "").upper()
        matched = [svc] if svc in log_counts else []
        # Map resource keywords to infrastructure nodes
        if "session_cache" in msg or "cardinality" in msg:
            matched.append("session_cache")
        if "payment_pool" in msg or "poolexhausted" in msg:
            matched.append("payment_pool")
        if "orders_db" in msg or "checksum" in msg:
            matched.append("orders_db")
        if "inventory_db" in msg or "negative stock" in msg:
            matched.append("inventory_db")
        for m in matched:
            log_counts[m] += 1
            if lvl in ("ERROR", "WARN", "CRITICAL"):
                log_errors[m] += 1

    # Infer infrastructure node telemetry from owning service + keywords
    inferred_anom = dict(anomaly_scores)
    inferred_anom.setdefault("edge_router", anomaly_scores.get("api_gateway", 0.0) * 0.55)
    inferred_anom.setdefault(
        "session_cache",
        min(1.0, anomaly_scores.get("auth_service", 0.0) * (1.25 if log_errors["session_cache"] > 0 else 0.3)),
    )
    pay_pool = service_metrics.get("payment_service", {}).get("pool_utilization", 0.0)
    inferred_anom.setdefault(
        "payment_pool",
        min(1.0, pay_pool if log_errors["payment_pool"] > 0 or pay_pool >= 0.85 else anomaly_scores.get("payment_service", 0.0) * 0.35),
    )
    inferred_anom.setdefault(
        "orders_db",
        min(1.0, 0.92 if log_errors["orders_db"] > 0 else anomaly_scores.get("order_service", 0.0) * 0.3),
    )
    inferred_anom.setdefault(
        "inventory_db",
        min(1.0, 0.72 if log_errors["inventory_db"] > 0 else anomaly_scores.get("inventory_service", 0.0) * 0.35),
    )

    max_deg = max(1, max(g.in_degree(nid) + g.out_degree(nid) for nid in node_ids))
    for i, nid in enumerate(node_ids):
        m = service_metrics.get(nid, {})
        anom = float(np.clip(inferred_anom.get(nid, 0.0), 0.0, 1.0))
        lat_norm = float(np.clip(m.get("latency_ms", 20.0) / 500.0, 0.0, 1.0))
        err_rate = float(np.clip(m.get("error_rate", 0.0), 0.0, 1.0))
        mem_norm = float(np.clip(max(0.0, m.get("memory_mb", 100.0) - 95.0) / 140.0, 0.0, 1.0))
        pool_u = float(np.clip(m.get("pool_utilization", 0.2), 0.0, 1.0))
        if nid == "payment_pool":
            pool_u = float(np.clip(pay_pool, 0.0, 1.0))
        if nid == "session_cache":
            mem_norm = float(np.clip(max(0.0, service_metrics.get("auth_service", {}).get("memory_mb", 90.0) - 95.0) / 140.0, 0.0, 1.0))

        # Causal localization signal: root cause typically has high anomaly vs healthy downstream dependencies
        children = list(g.successors(nid))
        if children:
            max_child_anom = max(float(inferred_anom.get(c, 0.0)) for c in children)
            outbound_diff = float(np.clip(anom - max_child_anom * 0.75, -1.0, 1.0))
        else:
            outbound_diff = anom

        log_err_ratio = float(log_errors[nid] / max(1, log_counts[nid])) if log_counts[nid] > 0 else 0.0
        deg_norm = float((g.in_degree(nid) + g.out_degree(nid)) / max_deg)
        x[i] = [anom, lat_norm, err_rate, mem_norm, pool_u, outbound_diff, log_err_ratio, deg_norm]
    return x


if HAS_PYG:
    class _PyGGCN(nn.Module):  # pragma: no cover
        def __init__(self, in_dim: int, hidden_dim: int = 16) -> None:
            super().__init__()
            self.conv1 = GCNConv(in_dim, hidden_dim)
            self.conv2 = GCNConv(hidden_dim, 1)

        def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
            h = F.relu(self.conv1(x, edge_index))
            return self.conv2(h, edge_index).squeeze(-1)


class GraphRootCauseLocalizer:
    """2-layer GCN trained on real fault-injection cascades for root cause node ranking."""

    def __init__(self, hidden_dim: int = 16, seed: int = 42) -> None:
        self.graph, self.node_ids, self.idx_map = _build_graph()
        self.a_hat = _normalized_adjacency(self.graph, self.node_ids, self.idx_map)
        self.in_dim = len(NODE_FEATURES)
        self.hidden_dim = hidden_dim
        self.seed = seed
        self.backend = "pytorch_geometric" if HAS_PYG else "numpy_gcn"

        rng = np.random.default_rng(seed)
        self.w1 = rng.normal(0.0, np.sqrt(2.0 / self.in_dim), size=(self.in_dim, hidden_dim))
        self.b1 = np.zeros(hidden_dim, dtype=np.float64)
        self.w2 = rng.normal(0.0, np.sqrt(2.0 / hidden_dim), size=(hidden_dim, 1))
        self.b2 = np.zeros(1, dtype=np.float64)
        self._pyg_model: Any = None
        self._trained = False
        self.train_loss_history: List[float] = []

    def _generate_training_graphs(self) -> List[Tuple[np.ndarray, int]]:
        """Generates labeled graph snapshots by running the real microservice cluster under every bug."""
        from anomaly_detection import AnomalyDetector

        detector = AnomalyDetector(seed=self.seed)
        detector.fit_from_cluster(n_windows=18)

        dataset: List[Tuple[np.ndarray, int]] = []
        for bug in BUG_CATALOG:
            target_idx = self.idx_map[bug["root_cause_node"]]
            for trial in range(4):
                cluster = MicroserviceCluster(bug_flags={bug["bug_id"]: True}, seed=self.seed + trial * 17)
                warmup = 160 if bug["bug_id"] == "BUG-004" else 0
                window = cluster.collect_window(n_requests=10, warmup_auth=warmup)
                anoms = detector.score_window(window["services"])
                anom_map = {k: v.anomaly_score for k, v in anoms.items()}
                x = build_node_feature_matrix(anom_map, window["services"], window["logs"])
                dataset.append((x, target_idx))
        return dataset

    def train(self, epochs: int = 120, lr: float = 0.08) -> Dict[str, Any]:
        dataset = self._generate_training_graphs()
        if HAS_PYG:
            return self._train_pyg(dataset, epochs=epochs, lr=lr)
        return self._train_numpy(dataset, epochs=epochs, lr=lr)

    def _train_numpy(self, dataset: List[Tuple[np.ndarray, int]], epochs: int, lr: float) -> Dict[str, Any]:
        """Exact analytical gradient descent for 2-layer GCN with cross-entropy loss."""
        self.train_loss_history.clear()
        for epoch in range(epochs):
            dw1 = np.zeros_like(self.w1)
            db1 = np.zeros_like(self.b1)
            dw2 = np.zeros_like(self.w2)
            db2 = np.zeros_like(self.b2)
            total_loss = 0.0
            for x, target_idx in dataset:
                ax = self.a_hat @ x
                z1 = ax @ self.w1 + self.b1
                h1 = np.maximum(0.0, z1)
                ah1 = self.a_hat @ h1
                logits = (ah1 @ self.w2 + self.b2).reshape(-1)
                shifted = logits - np.max(logits)
                exps = np.exp(shifted)
                probs = exps / np.sum(exps)
                total_loss += -float(np.log(max(probs[target_idx], 1e-12)))

                dlogits = probs.copy()
                dlogits[target_idx] -= 1.0
                dlogits = dlogits.reshape(-1, 1)

                dw2 += ah1.T @ dlogits
                db2 += np.sum(dlogits, axis=0)
                dah1 = dlogits @ self.w2.T
                dh1 = self.a_hat.T @ dah1
                dz1 = dh1 * (z1 > 0.0)
                dw1 += ax.T @ dz1
                db1 += np.sum(dz1, axis=0)

            scale = 1.0 / len(dataset)
            reg = 1e-3
            self.w1 -= lr * (dw1 * scale + reg * self.w1)
            self.b1 -= lr * (db1 * scale)
            self.w2 -= lr * (dw2 * scale + reg * self.w2)
            self.b2 -= lr * (db2 * scale)
            if epoch % 15 == 0 or epoch == epochs - 1:
                self.train_loss_history.append(round(total_loss * scale, 4))

        self._trained = True
        correct = sum(1 for x, y in dataset if int(np.argmax(self._forward_numpy(x))) == y)
        return {
            "backend": self.backend,
            "epochs": epochs,
            "samples": len(dataset),
            "final_loss": self.train_loss_history[-1] if self.train_loss_history else 0.0,
            "train_accuracy": round(correct / max(1, len(dataset)), 4),
        }

    def _train_pyg(self, dataset: List[Tuple[np.ndarray, int]], epochs: int, lr: float) -> Dict[str, Any]:  # pragma: no cover
        torch.manual_seed(self.seed)
        edges = []
        for u, v in self.graph.edges():
            iu, iv = self.idx_map[u], self.idx_map[v]
            edges.append([iu, iv])
            edges.append([iv, iu])
        edge_index = torch.tensor(edges, dtype=torch.long).t().contiguous()
        model = _PyGGCN(self.in_dim, self.hidden_dim)
        opt = torch.optim.Adam(model.parameters(), lr=lr * 0.5, weight_decay=1e-3)
        self.train_loss_history.clear()
        for epoch in range(epochs):
            loss_acc = 0.0
            for x_np, y in dataset:
                opt.zero_grad()
                x_t = torch.tensor(x_np, dtype=torch.float32)
                logits = model(x_t, edge_index).unsqueeze(0)
                target = torch.tensor([y], dtype=torch.long)
                loss = F.cross_entropy(logits, target)
                loss.backward()
                opt.step()
                loss_acc += float(loss.item())
            if epoch % 15 == 0 or epoch == epochs - 1:
                self.train_loss_history.append(round(loss_acc / len(dataset), 4))
        self._pyg_model = model
        self._trained = True
        correct = 0
        with torch.no_grad():
            for x_np, y in dataset:
                logits = model(torch.tensor(x_np, dtype=torch.float32), edge_index)
                if int(torch.argmax(logits).item()) == y:
                    correct += 1
        return {
            "backend": self.backend,
            "epochs": epochs,
            "samples": len(dataset),
            "final_loss": self.train_loss_history[-1] if self.train_loss_history else 0.0,
            "train_accuracy": round(correct / max(1, len(dataset)), 4),
        }

    def _forward_numpy(self, x: np.ndarray) -> np.ndarray:
        h1 = np.maximum(0.0, (self.a_hat @ x) @ self.w1 + self.b1)
        return ((self.a_hat @ h1) @ self.w2 + self.b2).reshape(-1)

    def localize(
        self,
        anomaly_scores: Dict[str, float],
        service_metrics: Dict[str, Dict[str, float]],
        logs: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        if not self._trained:
            self.train()
        x = build_node_feature_matrix(anomaly_scores, service_metrics, logs)
        if HAS_PYG and self._pyg_model is not None:  # pragma: no cover
            edges = []
            for u, v in self.graph.edges():
                iu, iv = self.idx_map[u], self.idx_map[v]
                edges.append([iu, iv])
                edges.append([iv, iu])
            edge_index = torch.tensor(edges, dtype=torch.long).t().contiguous()
            with torch.no_grad():
                logits = self._pyg_model(torch.tensor(x, dtype=torch.float32), edge_index).numpy()
        else:
            logits = self._forward_numpy(x)

        shifted = logits - np.max(logits)
        exps = np.exp(shifted)
        probs = exps / np.sum(exps)

        rankings = []
        for i, nid in enumerate(self.node_ids):
            meta = self.graph.nodes[nid]
            rankings.append(
                {
                    "node_id": nid,
                    "label": meta["label"],
                    "type": meta["type"],
                    "tier": meta["tier"],
                    "gnn_score": round(float(probs[i]), 4),
                    "raw_logit": round(float(logits[i]), 3),
                    "anomaly_feature": round(float(x[i, 0]), 3),
                    "log_error_ratio": round(float(x[i, 6]), 3),
                    "outbound_causal_diff": round(float(x[i, 5]), 3),
                }
            )
        rankings.sort(key=lambda r: r["gnn_score"], reverse=True)
        return {
            "backend": self.backend,
            "top_node": rankings[0]["node_id"],
            "rankings": rankings,
            "loss_history": self.train_loss_history,
        }

    def get_graph_payload(
        self,
        anomaly_scores: Dict[str, float],
        gnn_scores: Dict[str, float] | None = None,
        root_cause_node: str | None = None,
    ) -> Dict[str, Any]:
        nodes = []
        for nid in self.node_ids:
            meta = self.graph.nodes[nid]
            anom = float(anomaly_scores.get(nid, 0.0))
            gnn = float((gnn_scores or {}).get(nid, 0.0))
            nodes.append(
                {
                    "id": nid,
                    "label": meta["label"],
                    "type": meta["type"],
                    "tier": meta["tier"],
                    "file": meta["file"],
                    "anomaly_score": round(anom, 3),
                    "gnn_score": round(gnn, 4),
                    "is_root_cause": nid == root_cause_node,
                }
            )
        edges = []
        for u, v, data in self.graph.edges(data=True):
            src_a = float(anomaly_scores.get(u, 0.0))
            dst_a = float(anomaly_scores.get(v, 0.0))
            edges.append(
                {
                    "source": u,
                    "target": v,
                    "kind": data.get("kind", "http"),
                    "weight": data.get("weight", 1.0),
                    "propagating": src_a >= 0.45 or dst_a >= 0.45,
                }
            )
        return {"nodes": nodes, "edges": edges, "backend": self.backend}
