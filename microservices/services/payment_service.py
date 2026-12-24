"""Payment service with toggleable timeout cascade (BUG-001) and pool leak (BUG-005)."""
from __future__ import annotations

import time
from typing import Dict


class PaymentService:
    """Handles card authorization, gateway timeout budget, and DB connection pool."""

    POOL_CAPACITY = 8

    def __init__(self, bug_flags: Dict[str, bool] | None = None) -> None:
        self.bug_flags = bug_flags or {}
        self.pool_in_use = 0
        self.leaked_connections = 0

    def pool_utilization(self) -> float:
        return round(min(1.0, self.pool_in_use / float(self.POOL_CAPACITY)), 3)

    def reset_pool(self) -> None:
        self.pool_in_use = 0
        self.leaked_connections = 0

    def acquire_and_write_ledger(self, order_id: str, amount: float, simulate_card_error: bool = False) -> Dict[str, object]:
        started = time.perf_counter()
        if self.pool_in_use >= self.POOL_CAPACITY:
            return {
                "ok": False,
                "status_code": 503,
                "error": "PoolExhaustedError: no available connections in payment_pool",
                "pool_utilization": 1.0,
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 180.0, 2),
            }

        self.pool_in_use += 1
        if self.bug_flags.get("BUG-005", False):
            # BUG-005: release omitted from finally block so errors leak connections.
            if simulate_card_error or amount <= 0:
                self.leaked_connections += 1
                return {
                    "ok": False,
                    "status_code": 422,
                    "error": "CardDeclinedError: transient validation failure (connection leaked)",
                    "pool_utilization": self.pool_utilization(),
                    "latency_ms": round((time.perf_counter() - started) * 1000.0 + 62.0, 2),
                }
            self.pool_in_use = max(0, self.pool_in_use - 1)
            return {
                "ok": True,
                "status_code": 200,
                "order_id": order_id,
                "amount": round(amount, 2),
                "pool_utilization": self.pool_utilization(),
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 18.0, 2),
            }

        try:
            if simulate_card_error or amount <= 0:
                return {
                    "ok": False,
                    "status_code": 422,
                    "error": "CardDeclinedError: transient validation failure",
                    "pool_utilization": self.pool_utilization(),
                    "latency_ms": round((time.perf_counter() - started) * 1000.0 + 21.0, 2),
                }
            return {
                "ok": True,
                "status_code": 200,
                "order_id": order_id,
                "amount": round(amount, 2),
                "pool_utilization": self.pool_utilization(),
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 18.0, 2),
            }
        finally:
            self.pool_in_use = max(0, self.pool_in_use - 1)

    def charge_payment(
        self,
        order_id: str,
        amount: float,
        gateway_latency_ms: float = 48.0,
        timeout_budget_ms: float | None = None,
        retry_count: int = 0,
    ) -> Dict[str, object]:
        started = time.perf_counter()
        effective_timeout = (
            timeout_budget_ms
            if timeout_budget_ms is not None
            else (20.0 if self.bug_flags.get("BUG-001", False) else 250.0)
        )

        # Real timeout check against actual downstream processing budget.
        if gateway_latency_ms > effective_timeout:
            amplified_ms = effective_timeout * max(1, retry_count + 1) + 140.0 * retry_count
            return {
                "ok": False,
                "status_code": 504,
                "error": (
                    f"GatewayTimeout: downstream={gateway_latency_ms:.1f}ms "
                    f"exceeded timeout_budget={effective_timeout:.1f}ms (retries={retry_count})"
                ),
                "timeout_budget_ms": effective_timeout,
                "gateway_latency_ms": gateway_latency_ms,
                "retry_count": retry_count,
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + amplified_ms, 2),
            }

        ledger = self.acquire_and_write_ledger(
            order_id=order_id,
            amount=amount,
            simulate_card_error=self.bug_flags.get("BUG-005", False),
        )
        ledger["timeout_budget_ms"] = effective_timeout
        ledger["latency_ms"] = round(float(ledger["latency_ms"]) + gateway_latency_ms * 0.65, 2)
        return ledger
