"""Application metrics (ADR 0016).

Instruments are created against the global meter, which does nothing until
``setup_telemetry`` installs a provider, so recording costs almost nothing while export is off.
Attributes must stay low-cardinality and must never hold user IDs or text from a request.
"""

from opentelemetry import metrics
from opentelemetry.semconv._incubating.metrics import gen_ai_metrics

# Bucket boundaries recommended by the OpenTelemetry GenAI conventions.
_SECONDS = [0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.56, 5.12, 10.24, 20.48, 40.96, 81.92]
_TOKENS = [4**power for power in range(14)]


class Instruments:
    def __init__(self, meter: metrics.Meter) -> None:
        self.llm_duration = meter.create_histogram(
            gen_ai_metrics.GEN_AI_CLIENT_OPERATION_DURATION,
            unit="s",
            description="How long LLM calls take, from request to last token.",
            explicit_bucket_boundaries_advisory=_SECONDS,
        )
        self.llm_first_token = meter.create_histogram(
            gen_ai_metrics.GEN_AI_CLIENT_OPERATION_TIME_TO_FIRST_CHUNK,
            unit="s",
            description="How long until an LLM call produces its first text.",
            explicit_bucket_boundaries_advisory=_SECONDS,
        )
        self.llm_tokens = meter.create_histogram(
            gen_ai_metrics.GEN_AI_CLIENT_TOKEN_USAGE,
            unit="{token}",
            description="Input and output tokens per LLM call.",
            explicit_bucket_boundaries_advisory=_TOKENS,
        )
        self.llm_cost = meter.create_counter(
            "jobassist.llm.cost", unit="USD", description="Estimated LLM spend, as counted by the budget guard."
        )
        self.quota_refusals = meter.create_counter(
            "jobassist.quota.refusals", unit="{refusal}", description="Generations refused by a daily limit."
        )
        self.budget_refusals = meter.create_counter(
            "jobassist.budget.refusals", unit="{refusal}", description="Generations refused by the daily budget."
        )
        self.budget_spent = meter.create_gauge(
            "jobassist.budget.spent", unit="USD", description="Estimated spend so far this UTC day."
        )
        self.budget_limit = meter.create_gauge("jobassist.budget.limit", unit="USD", description="Daily LLM budget.")

    def start_counters(self) -> None:
        """Export zeros at once: Prometheus cannot see an increase that is a counter's first value."""
        self.llm_cost.add(0)
        self.budget_refusals.add(0)
        for scope in ("user", "guest"):
            self.quota_refusals.add(0, {"jobassist.scope": scope})


instruments = Instruments(metrics.get_meter("app"))
