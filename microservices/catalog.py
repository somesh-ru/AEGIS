"""Catalog of deliberately injected bugs and static service dependency topology."""
from __future__ import annotations

from typing import Any, Dict, List

SERVICE_TOPOLOGY: Dict[str, Any] = {
    "nodes": [
        {"id": "edge_router", "label": "Edge Router", "type": "api", "tier": 0, "language": "python", "file": "microservices/services/api_gateway.py"},
        {"id": "api_gateway", "label": "API Gateway", "type": "service", "tier": 1, "language": "python", "file": "microservices/services/api_gateway.py"},
        {"id": "auth_service", "label": "Auth Service", "type": "service", "tier": 2, "language": "python", "file": "microservices/services/auth_service.py"},
        {"id": "order_service", "label": "Order Service", "type": "service", "tier": 2, "language": "python", "file": "microservices/services/order_service.py"},
        {"id": "payment_service", "label": "Payment Service", "type": "service", "tier": 3, "language": "python", "file": "microservices/services/payment_service.py"},
        {"id": "inventory_service", "label": "Inventory Service", "type": "service", "tier": 3, "language": "python", "file": "microservices/services/inventory_service.py"},
        {"id": "session_cache", "label": "Session Cache (Redis)", "type": "cache", "tier": 3, "language": "redis", "file": "microservices/services/auth_service.py"},
        {"id": "orders_db", "label": "Orders DB (Postgres)", "type": "database", "tier": 4, "language": "postgres", "file": "microservices/services/order_service.py"},
        {"id": "payment_pool", "label": "Payment Conn Pool", "type": "database", "tier": 4, "language": "postgres", "file": "microservices/services/payment_service.py"},
        {"id": "inventory_db", "label": "Inventory DB (Postgres)", "type": "database", "tier": 4, "language": "postgres", "file": "microservices/services/inventory_service.py"},
    ],
    "edges": [
        {"source": "edge_router", "target": "api_gateway", "kind": "http", "weight": 1.0},
        {"source": "api_gateway", "target": "auth_service", "kind": "grpc", "weight": 0.9},
        {"source": "api_gateway", "target": "order_service", "kind": "http", "weight": 1.0},
        {"source": "auth_service", "target": "session_cache", "kind": "cache", "weight": 0.85},
        {"source": "order_service", "target": "payment_service", "kind": "http", "weight": 0.95},
        {"source": "order_service", "target": "inventory_service", "kind": "grpc", "weight": 0.9},
        {"source": "order_service", "target": "orders_db", "kind": "sql", "weight": 0.8},
        {"source": "payment_service", "target": "auth_service", "kind": "grpc", "weight": 0.5},
        {"source": "payment_service", "target": "payment_pool", "kind": "pool", "weight": 0.95},
        {"source": "inventory_service", "target": "inventory_db", "kind": "sql", "weight": 0.9},
    ],
}

CORE_SERVICES: List[str] = [
    "api_gateway",
    "auth_service",
    "order_service",
    "payment_service",
    "inventory_service",
]

BUG_CATALOG: List[Dict[str, Any]] = [
    {
        "bug_id": "BUG-001",
        "title": "Payment Timeout Mismatch & Retry Storm",
        "service": "payment_service",
        "root_cause_node": "payment_service",
        "affected_nodes": ["payment_service", "order_service", "api_gateway", "edge_router"],
        "category": "timeout_cascade",
        "severity": "critical",
        "target_file": "microservices/services/payment_service.py",
        "function_name": "charge_payment",
        "description": (
            "payment_service enforces an aggressive 20ms timeout while upstream api_gateway retries "
            "3x with zero backoff, causing cascading 504 timeouts and latency spikes across checkout."
        ),
        "expected_hypothesis_key": "payment_timeout_mismatch",
        "symptoms": [
            "p95 latency surge > 400ms on api_gateway and order_service",
            "HTTP 504 GatewayTimeout in payment_service",
            "retry_attempt=3 amplification in gateway logs",
        ],
    },
    {
        "bug_id": "BUG-002",
        "title": "Inventory Race Condition Causing Oversell",
        "service": "inventory_service",
        "root_cause_node": "inventory_service",
        "affected_nodes": ["inventory_service", "inventory_db", "order_service"],
        "category": "race_condition",
        "severity": "high",
        "target_file": "microservices/services/inventory_service.py",
        "function_name": "reserve_stock",
        "description": (
            "Non-atomic check-then-decrement without lock protection allows concurrent checkout "
            "threads to pass stock validation simultaneously and drive inventory negative."
        ),
        "expected_hypothesis_key": "inventory_missing_lock",
        "symptoms": [
            "IntegrityError: negative stock balance detected",
            "concurrent reservation conflict on hot SKU",
            "order rollback rate spike on inventory_service",
        ],
    },
    {
        "bug_id": "BUG-003",
        "title": "Unguarded Null Discount Dereference",
        "service": "order_service",
        "root_cause_node": "order_service",
        "affected_nodes": ["order_service", "api_gateway", "orders_db"],
        "category": "null_dereference",
        "severity": "high",
        "target_file": "microservices/services/order_service.py",
        "function_name": "compute_order_total",
        "description": (
            "Guest checkout requests omit coupon metadata (discount=None), causing TypeError when "
            "indexing discount['percent'] without a null guard."
        ),
        "expected_hypothesis_key": "order_null_discount",
        "symptoms": [
            "TypeError: 'NoneType' object is not subscriptable",
            "HTTP 500 on guest checkout endpoint",
            "zero-discount orders abort before payment capture",
        ],
    },
    {
        "bug_id": "BUG-004",
        "title": "Unbounded Session Audit Cache Memory Leak",
        "service": "auth_service",
        "root_cause_node": "session_cache",
        "affected_nodes": ["session_cache", "auth_service", "api_gateway"],
        "category": "memory_leak",
        "severity": "high",
        "target_file": "microservices/services/auth_service.py",
        "function_name": "record_session_audit",
        "description": (
            "auth_service appends raw token payloads to an unbounded audit list with no TTL or "
            "LRU eviction, causing monotonic RSS memory growth and GC latency pauses."
        ),
        "expected_hypothesis_key": "auth_unbounded_cache",
        "symptoms": [
            "monotonic memory_mb growth across auth_service ticks",
            "session_cache cardinality exceeds cap without eviction",
            "periodic GC stall latency spikes in token verification",
        ],
    },
    {
        "bug_id": "BUG-005",
        "title": "Payment Connection Pool Exhaustion on Error Path",
        "service": "payment_service",
        "root_cause_node": "payment_pool",
        "affected_nodes": ["payment_pool", "payment_service", "order_service"],
        "category": "resource_leak",
        "severity": "critical",
        "target_file": "microservices/services/payment_service.py",
        "function_name": "acquire_and_write_ledger",
        "description": (
            "Database connection release sits outside a try/finally block; whenever card validation "
            "raises a transient error, the connection leaks until payment_pool hits 100% exhaustion."
        ),
        "expected_hypothesis_key": "payment_pool_leak",
        "symptoms": [
            "pool_utilization reaches 1.0 (100%)",
            "PoolExhaustedError: no available connections in payment_pool",
            "cascading HTTP 503 across payment_service and order_service",
        ],
    },
    {
        "bug_id": "BUG-006",
        "title": "Floating-Point Ledger Checksum Drift",
        "service": "order_service",
        "root_cause_node": "orders_db",
        "affected_nodes": ["orders_db", "order_service", "payment_service"],
        "category": "precision_mismatch",
        "severity": "medium",
        "target_file": "microservices/services/order_service.py",
        "function_name": "verify_ledger_checksum",
        "description": (
            "Binary float addition (e.g., 0.1 + 0.2 != 0.3) fails strict equality comparison against "
            "the payment ledger checksum, triggering spurious idempotency rollbacks."
        ),
        "expected_hypothesis_key": "order_float_precision",
        "symptoms": [
            "ChecksumMismatchError: sum=0.30000000000000004 expected=0.3",
            "valid multi-item orders rejected as tampered",
            "orders_db write rollback counter elevated",
        ],
    },
]


def get_bug_spec(bug_id: str) -> Dict[str, Any] | None:
    for spec in BUG_CATALOG:
        if spec["bug_id"] == bug_id:
            return spec
    return None
