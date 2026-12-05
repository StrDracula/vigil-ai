"""Prometheus-compatible metrics registry and throughput tracker."""

import time
from collections import deque
from prometheus_client import Counter, Gauge, Histogram, CollectorRegistry, generate_latest


class MetricsRegistry:
    """Thread-safe / async-safe Prometheus metrics container for VIGIL AI."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry(auto_describe=True)

        self.evaluations_total = Counter(
            "vigil_evaluations_total",
            "Total completed voice conversation evaluations by outcome",
            ["status"],
            registry=self.registry,
        )
        self.violations_detected_total = Counter(
            "vigil_violations_detected_total",
            "Total safety and policy violations detected",
            ["category", "severity", "evaluator"],
            registry=self.registry,
        )
        self.evaluation_latency_seconds = Histogram(
            "vigil_evaluation_latency_seconds",
            "End-to-end safety evaluation pipeline latency in seconds",
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
            registry=self.registry,
        )
        self.evaluation_failures_total = Counter(
            "vigil_evaluation_failures_total",
            "Total pipeline failures tracked by processing stage",
            ["stage"],
            registry=self.registry,
        )
        self.persistence_failures_total = Counter(
            "vigil_persistence_failures_total",
            "Total failed audit persistence operations",
            ["operation"],
            registry=self.registry,
        )
        self.recovery_outcomes_total = Counter(
            "vigil_recovery_outcomes_total",
            "Audit recovery records by outcome",
            ["outcome"],
            registry=self.registry,
        )
        self.http_requests_total = Counter(
            "vigil_http_requests_total",
            "HTTP requests handled by bounded route, method, and status class",
            ["route", "method", "status_class"],
            registry=self.registry,
        )
        self.http_request_latency_seconds = Histogram(
            "vigil_http_request_latency_seconds",
            "HTTP request latency in seconds",
            ["route", "method"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
            registry=self.registry,
        )
        self.active_policies_count = Gauge(
            "vigil_active_policies_count",
            "Current number of enabled safety policies",
            registry=self.registry,
        )
        self.pipeline_queue_depth = Gauge(
            "vigil_pipeline_queue_depth",
            "Number of conversations currently queued for async background processing",
            registry=self.registry,
        )
        self.measured_throughput_cps = Gauge(
            "vigil_measured_throughput_cps",
            "Measured evaluation throughput in conversations per second",
            registry=self.registry,
        )

        self._recent_completions: deque[float] = deque(maxlen=5000)
        self._total_measured_evals: int = 0
        self._total_measured_time_s: float = 0.0

    def record_evaluation(
        self,
        status: str,
        latency_seconds: float,
        violations: list,
    ) -> None:
        """Record a completed evaluation and its violations."""
        allowed_statuses = {"SAFE", "WARNING", "FLAGGED", "CRITICAL", "FAILED"}
        self.evaluations_total.labels(status=status if status in allowed_statuses else "other").inc()
        self.evaluation_latency_seconds.observe(max(latency_seconds, 0.0))

        for violation in violations:
            self.violations_detected_total.labels(
                category=violation.category.value,
                severity=violation.severity.value,
                evaluator=violation.evaluator if violation.evaluator in {
                    "SafetyInvariantVerifier", "PolicyComplianceEvaluator",
                    "PrivacyLeakageDetector", "PromptInjectionDetector", "HallucinationDetector",
                } else "other",
            ).inc()

        now = time.monotonic()
        self._recent_completions.append(now)
        self._total_measured_evals += 1
        self._total_measured_time_s += max(latency_seconds, 0.0001)
        self.measured_throughput_cps.set(self.get_recent_throughput_cps())

    def record_failure(self, stage: str) -> None:
        """Increment failure metric for a given pipeline stage."""
        allowed_stages = {
            "ingestion_idempotency", "transcript_normalization", "policy_loading",
            "parallel_evaluators", "risk_aggregation", "invariant_verification",
            "result_persistence", "metrics_monitoring", "schema_validation", "other",
        }
        self.evaluation_failures_total.labels(stage=stage if stage in allowed_stages else "other").inc()

    def record_persistence_failure(self, operation: str) -> None:
        allowed = {"stage", "finalize", "failure_state", "other"}
        self.persistence_failures_total.labels(operation=operation if operation in allowed else "other").inc()

    def record_recovery(self, *, completed: int, skipped: int, failed: int, deferred: int) -> None:
        for outcome, count in (("completed", completed), ("skipped", skipped), ("failed", failed), ("deferred", deferred)):
            if count > 0:
                self.recovery_outcomes_total.labels(outcome=outcome).inc(count)

    def record_http_request(self, method: str, route: str, status_code: int, latency_seconds: float) -> None:
        methods = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
        method_label = method.upper() if method.upper() in methods else "OTHER"
        if route.startswith("/api/v1/"):
            route_label = "/api/v1"
        elif route in {"/health", "/readyz", "/livez", "/metrics", "/docs", "/openapi.json"}:
            route_label = route
        else:
            route_label = "other"
        status_class = f"{status_code // 100}xx" if 100 <= status_code < 600 else "other"
        self.http_requests_total.labels(route=route_label, method=method_label, status_class=status_class).inc()
        self.http_request_latency_seconds.labels(route=route_label, method=method_label).observe(max(latency_seconds, 0.0))

    def get_recent_throughput_cps(self, window_seconds: float = 10.0) -> float:
        """Compute measured recent throughput (conversations/second)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        recent = [ts for ts in self._recent_completions if ts >= cutoff]
        if len(recent) >= 2:
            span = max(recent[-1] - recent[0], 0.05)
            return round(len(recent) / span, 2)
        if self._total_measured_time_s > 0 and self._total_measured_evals > 0:
            return round(self._total_measured_evals / self._total_measured_time_s, 2)
        return 0.0

    def export_prometheus(self) -> bytes:
        """Serialize metrics in Prometheus text exposition format."""
        return generate_latest(self.registry)


metrics_registry = MetricsRegistry()
