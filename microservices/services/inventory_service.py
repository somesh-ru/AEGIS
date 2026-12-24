"""Inventory service module with toggleable race-condition oversell (BUG-002)."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List


class InventoryService:
    """Manages SKU stock reservation under concurrent traffic."""

    def __init__(self, bug_flags: Dict[str, bool] | None = None) -> None:
        self.bug_flags = bug_flags or {}
        self._stock: Dict[str, int] = {"SKU-HOT": 100, "SKU-STD": 500}
        self._lock = threading.Lock()

    def get_stock(self, sku: str) -> int:
        return self._stock.get(sku, 0)

    def restock(self, sku: str, quantity: int) -> None:
        with self._lock:
            self._stock[sku] = quantity

    def reserve_stock(self, sku: str, quantity: int) -> Dict[str, object]:
        started = time.perf_counter()
        if quantity <= 0:
            raise ValueError("quantity must be positive")

        if self.bug_flags.get("BUG-002", False):
            # BUG-002: non-atomic check-then-decrement allows overselling.
            current = self._stock.get(sku, 0)
            if current < quantity:
                return {
                    "ok": False,
                    "error": "InsufficientStockError",
                    "remaining": current,
                    "latency_ms": round((time.perf_counter() - started) * 1000.0 + 9.0, 2),
                }
            time.sleep(0.002)  # widens race window authentically across threads
            self._stock[sku] = current - quantity
            new_balance = self._stock[sku]
            if new_balance < 0:
                return {
                    "ok": False,
                    "error": f"IntegrityError: negative stock balance ({new_balance}) for {sku}",
                    "remaining": new_balance,
                    "latency_ms": round((time.perf_counter() - started) * 1000.0 + 28.0, 2),
                }
            return {
                "ok": True,
                "remaining": new_balance,
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 8.5, 2),
            }

        with self._lock:
            current = self._stock.get(sku, 0)
            if current < quantity:
                return {
                    "ok": False,
                    "error": "InsufficientStockError",
                    "remaining": current,
                    "latency_ms": round((time.perf_counter() - started) * 1000.0 + 6.0, 2),
                }
            self._stock[sku] = current - quantity
            return {
                "ok": True,
                "remaining": self._stock[sku],
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 6.5, 2),
            }

    def run_concurrency_probe(self, initial_stock: int = 5, workers: int = 12) -> Dict[str, object]:
        """Executes a real multi-threaded reservation burst to detect race oversells."""
        probe_sku = "SKU-PROBE"
        self.restock(probe_sku, initial_stock)
        results: List[Dict[str, object]] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self.reserve_stock, probe_sku, 1) for _ in range(workers)]
            for fut in futures:
                results.append(fut.result())
        final_stock = self.get_stock(probe_sku)
        accepted = sum(1 for r in results if r.get("ok"))
        oversold = final_stock < 0 or accepted > initial_stock
        return {
            "initial_stock": initial_stock,
            "workers": workers,
            "accepted": accepted,
            "final_stock": final_stock,
            "oversold": oversold,
        }
