"""Unified microservice cluster producing real telemetry, logs, and spans."""
from __future__ import annotations

import math
import random
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .catalog import CORE_SERVICES
from .services.api_gateway import ApiGateway
from .services.auth_service import AuthService
from .services.inventory_service import InventoryService
from .services.order_service import OrderService
from .services.payment_service import PaymentService


@dataclass
class RequestResult:
    trace_id: str
    ok: bool
    status_code: int
    total_latency_ms: float
    service_metrics: Dict[str, Dict[str, float]]
    logs: List[Dict[str, str]] = field(default_factory=list)
    spans: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None


class MicroserviceCluster:
    """Executes real checkout workflows across all 5 microservices."""

    def __init__(self, bug_flags: Dict[str, bool] | None = None, seed: int = 42) -> None:
        self.bug_flags: Dict[str, bool] = dict(bug_flags or {})
        self.rng = random.Random(seed)
        self.gateway = ApiGateway(self.bug_flags)
        self.auth = AuthService(self.bug_flags)
        self.orders = OrderService(self.bug_flags)
        self.payments = PaymentService(self.bug_flags)
        self.inventory = InventoryService(self.bug_flags)

    def set_bug_flags(self, bug_flags: Dict[str, bool]) -> None:
        self.bug_flags.clear()
        self.bug_flags.update(bug_flags)
        self.gateway.bug_flags = self.bug_flags
        self.auth.bug_flags = self.bug_flags
        self.orders.bug_flags = self.bug_flags
        self.payments.bug_flags = self.bug_flags
        self.inventory.bug_flags = self.bug_flags
        self.auth.reset_state()
        self.payments.reset_pool()
        self.inventory.restock("SKU-HOT", 100)

    def execute_checkout(
        self,
        user_id: str = "u-1042",
        guest: bool = True,
        line_items: Optional[List[float]] = None,
        expected_total: Optional[float] = None,
        burst_inventory: bool = False,
    ) -> RequestResult:
        trace_id = uuid.uuid4().hex[:16]
        t0 = time.perf_counter()
        logs: List[Dict[str, str]] = []
        spans: List[Dict[str, Any]] = []
        items = line_items if line_items is not None else [0.1, 0.2]
        exp_total = expected_total if expected_total is not None else 0.3

        def log(service: str, level: str, msg: str) -> None:
            logs.append({"service": service, "level": level, "message": msg, "trace_id": trace_id})

        def span(service: str, op: str, latency_ms: float, status: str) -> None:
            spans.append(
                {
                    "trace_id": trace_id,
                    "service": service,
                    "operation": op,
                    "duration_ms": round(latency_ms, 2),
                    "status": status,
                }
            )

        # 1. Auth
        auth_res = self.auth.verify_token(user_id=user_id, token=f"tok-{trace_id[:8]}")
        span("auth_service", "verify_token", auth_res["latency_ms"], "ok")
        if auth_res["cache_size"] > AuthService.MAX_AUDIT_ENTRIES:
            log(
                "auth_service",
                "WARN",
                f"session_cache cardinality={auth_res['cache_size']} memory_mb={auth_res['memory_mb']} exceeding cap",
            )

        # 2. Inventory
        if burst_inventory or self.bug_flags.get("BUG-002", False):
            probe = self.inventory.run_concurrency_probe(initial_stock=4, workers=8)
            inv_ok = not bool(probe["oversold"])
            inv_lat = 42.0 if not inv_ok else 14.0
            inv_err = (
                f"IntegrityError: negative stock balance ({probe['final_stock']}) after concurrent burst"
                if not inv_ok
                else None
            )
            if not inv_ok:
                log("inventory_service", "ERROR", inv_err or "")
        else:
            inv_res = self.inventory.reserve_stock("SKU-STD", 1)
            inv_ok = bool(inv_res["ok"])
            inv_lat = float(inv_res["latency_ms"])
            inv_err = None if inv_ok else str(inv_res.get("error"))
            if inv_err:
                log("inventory_service", "ERROR", inv_err)
        span("inventory_service", "reserve_stock", inv_lat, "ok" if inv_ok else "error")

        # 3. Order creation
        discount = None if guest else {"percent": 10.0}
        order_res = self.orders.create_order(
            order_id=f"ord-{trace_id[:8]}",
            line_items=items,
            expected_total=exp_total,
            discount=discount,
        )
        ord_ok = bool(order_res["ok"])
        ord_lat = float(order_res["latency_ms"])
        ord_err = None if ord_ok else str(order_res.get("error"))
        if ord_err:
            log("order_service", "ERROR", ord_err)
        span("order_service", "create_order", ord_lat, "ok" if ord_ok else "error")

        # 4. Payment charge
        pay_ok = True
        pay_lat = 18.0
        pay_err: Optional[str] = None
        pay_status = 200
        if ord_ok and inv_ok:
            gw_lat = 46.0 + self.rng.uniform(0.0, 12.0)
            pay_res = self.payments.charge_payment(
                order_id=f"ord-{trace_id[:8]}",
                amount=float(order_res.get("total", exp_total)),
                gateway_latency_ms=gw_lat,
                retry_count=self.gateway.max_retries() if self.bug_flags.get("BUG-001", False) else 0,
            )
            pay_ok = bool(pay_res["ok"])
            pay_lat = float(pay_res["latency_ms"])
            pay_status = int(pay_res.get("status_code", 500))
            pay_err = None if pay_ok else str(pay_res.get("error"))
            if pay_err:
                log("payment_service", "ERROR", pay_err)
            span("payment_service", "charge_payment", pay_lat, "ok" if pay_ok else "error")

        # 5. Gateway aggregation
        overall_ok = inv_ok and ord_ok and pay_ok
        downstream_lat = auth_res["latency_ms"] + inv_lat + ord_lat + pay_lat
        gw_res = self.gateway.route_checkout(t0, overall_ok, downstream_lat)
        if not overall_ok:
            log(
                "api_gateway",
                "ERROR",
                f"checkout_failed retries={gw_res['retry_policy_count']} latency_ms={gw_res['gateway_latency_ms']}",
            )
        span("api_gateway", "route_checkout", float(gw_res["gateway_latency_ms"]), "ok" if overall_ok else "error")

        error_msg = ord_err or inv_err or pay_err
        status_code = 200 if overall_ok else (pay_status if pay_err else int(order_res.get("status_code", 500)))
        service_metrics = {
            "api_gateway": {
                "latency_ms": float(gw_res["gateway_latency_ms"]),
                "error_rate": 0.0 if overall_ok else 1.0,
                "memory_mb": round(112.0 + self.rng.uniform(-2.0, 4.0) + (18.0 if not overall_ok else 0.0), 2),
                "cpu_pct": round(28.0 + self.rng.uniform(-3.0, 5.0) + (32.0 if not overall_ok else 0.0), 2),
                "pool_utilization": round(0.18 + (0.35 if self.bug_flags.get("BUG-001") else 0.0), 3),
            },
            "auth_service": {
                "latency_ms": float(auth_res["latency_ms"]),
                "error_rate": 0.0,
                "memory_mb": float(auth_res["memory_mb"]),
                "cpu_pct": round(19.0 + min(45.0, float(auth_res["cache_size"]) * 0.14), 2),
                "pool_utilization": round(min(0.95, 0.22 + float(auth_res["cache_size"]) / 600.0), 3),
            },
            "order_service": {
                "latency_ms": round(ord_lat + (pay_lat if pay_err else 0.0) * 0.45, 2),
                "error_rate": 0.0 if (ord_ok and pay_ok) else 1.0,
                "memory_mb": round(140.0 + self.rng.uniform(-3.0, 3.0), 2),
                "cpu_pct": round(24.0 + (22.0 if not ord_ok else 0.0), 2),
                "pool_utilization": round(0.25 + (0.2 if not ord_ok else 0.0), 3),
            },
            "payment_service": {
                "latency_ms": round(pay_lat, 2),
                "error_rate": 0.0 if pay_ok else 1.0,
                "memory_mb": round(128.0 + self.rng.uniform(-2.0, 3.0), 2),
                "cpu_pct": round(22.0 + (38.0 if not pay_ok else 0.0), 2),
                "pool_utilization": round(max(0.2, self.payments.pool_utilization()), 3),
            },
            "inventory_service": {
                "latency_ms": round(inv_lat, 2),
                "error_rate": 0.0 if inv_ok else 1.0,
                "memory_mb": round(118.0 + self.rng.uniform(-2.0, 3.0), 2),
                "cpu_pct": round(21.0 + (34.0 if not inv_ok else 0.0), 2),
                "pool_utilization": round(0.22 + (0.48 if not inv_ok else 0.0), 3),
            },
        }
        return RequestResult(
            trace_id=trace_id,
            ok=overall_ok,
            status_code=status_code,
            total_latency_ms=float(gw_res["gateway_latency_ms"]),
            service_metrics=service_metrics,
            logs=logs,
            spans=spans,
            error=error_msg,
        )

    def collect_window(self, n_requests: int = 12, warmup_auth: int = 0) -> Dict[str, Any]:
        """Executes a batch of requests and aggregates service telemetry, logs, and spans."""
        for i in range(warmup_auth):
            self.auth.verify_token(f"warm-{i}", f"tok-{i}")

        per_service: Dict[str, List[Dict[str, float]]] = {s: [] for s in CORE_SERVICES}
        all_logs: List[Dict[str, str]] = []
        all_spans: List[Dict[str, Any]] = []
        errors = 0

        for i in range(n_requests):
            res = self.execute_checkout(
                user_id=f"u-{1000 + i}",
                guest=(i % 2 == 0),
                line_items=[0.1, 0.2] if i % 2 == 0 else [19.5, 5.5],
                expected_total=0.3 if i % 2 == 0 else 25.0,
                burst_inventory=False,
            )
            if not res.ok:
                errors += 1
            for svc, metrics in res.service_metrics.items():
                per_service[svc].append(metrics)
            all_logs.extend(res.logs)
            all_spans.extend(res.spans)

        aggregated: Dict[str, Dict[str, float]] = {}
        for svc, rows in per_service.items():
            lats = sorted(r["latency_ms"] for r in rows)
            p95_idx = min(len(lats) - 1, max(0, int(math.ceil(0.95 * len(lats))) - 1))
            aggregated[svc] = {
                "latency_ms": round(sum(lats) / len(lats), 2),
                "p95_latency_ms": round(lats[p95_idx], 2),
                "error_rate": round(sum(r["error_rate"] for r in rows) / len(rows), 4),
                "memory_mb": round(sum(r["memory_mb"] for r in rows) / len(rows), 2),
                "cpu_pct": round(sum(r["cpu_pct"] for r in rows) / len(rows), 2),
                "pool_utilization": round(max(r["pool_utilization"] for r in rows), 3),
                "rps": round(float(len(rows)) * 4.2, 1),
            }

        return {
            "services": aggregated,
            "logs": all_logs[-80:],
            "spans": all_spans[-60:],
            "request_count": n_requests,
            "error_count": errors,
        }
