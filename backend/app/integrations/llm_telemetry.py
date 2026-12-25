"""One span and its metrics per LLM call, named after the OpenTelemetry GenAI conventions.

Records the model, settings, token counts, timing and outcome. Never the prompt, the output,
or an exception message (a provider error can quote the request). See ADR 0016.
"""

from contextlib import AbstractContextManager
from time import perf_counter
from typing import Any

from openai import APIStatusError
from opentelemetry import trace
from opentelemetry.semconv._incubating.attributes import gen_ai_attributes as gen_ai
from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from app.core import metrics
from app.core.telemetry import get_tracer
from app.domain.usage import LLMUsage

FEATURE = "jobassist.feature"
CLIENT_DISCONNECTED = "client_disconnected"


class LLMCall:
    def __init__(self, *, feature: str, provider: str, model: str, temperature: float, max_tokens: int) -> None:
        # Shared by the span and every metric, so all of these must stay low-cardinality.
        self._labels: dict[str, Any] = {
            gen_ai.GEN_AI_OPERATION_NAME: "chat",
            gen_ai.GEN_AI_PROVIDER_NAME: provider,
            gen_ai.GEN_AI_REQUEST_MODEL: model,
            FEATURE: feature,
        }
        self._started = perf_counter()
        self._got_text = False
        # Not made current: this code runs inside a generator, which may be closed from another context.
        self._span: Span = get_tracer(__name__).start_span(
            f"chat {model}",
            kind=SpanKind.CLIENT,
            attributes={
                **self._labels,
                gen_ai.GEN_AI_REQUEST_TEMPERATURE: temperature,
                gen_ai.GEN_AI_REQUEST_MAX_TOKENS: max_tokens,
            },
        )

    def as_parent(self) -> AbstractContextManager[Span]:
        """Nest the provider's HTTP span under this one. Never hold it across a ``yield``."""
        return trace.use_span(self._span, record_exception=False, set_status_on_exception=False)

    def text_received(self) -> None:
        if self._got_text:
            return
        self._got_text = True
        elapsed = perf_counter() - self._started
        self._span.set_attribute(gen_ai.GEN_AI_RESPONSE_TIME_TO_FIRST_CHUNK, elapsed)
        metrics.instruments.llm_first_token.record(elapsed, self._labels)

    def finish_reason(self, reason: str) -> None:
        self._span.set_attribute(gen_ai.GEN_AI_RESPONSE_FINISH_REASONS, [reason])

    def usage_received(self, usage: LLMUsage) -> None:
        self._span.set_attribute(gen_ai.GEN_AI_RESPONSE_MODEL, usage.model)
        for token_type, attribute, count in (
            ("input", gen_ai.GEN_AI_USAGE_INPUT_TOKENS, usage.input_tokens),
            ("output", gen_ai.GEN_AI_USAGE_OUTPUT_TOKENS, usage.output_tokens),
        ):
            self._span.set_attribute(attribute, count)
            metrics.instruments.llm_tokens.record(count, {**self._labels, gen_ai.GEN_AI_TOKEN_TYPE: token_type})

    def end(self, error: BaseException | None, *, disconnected: bool = False) -> None:
        labels = dict(self._labels)
        if error is not None:
            labels[ERROR_TYPE] = CLIENT_DISCONNECTED if disconnected else _error_type(error)
            self._span.set_attribute(ERROR_TYPE, labels[ERROR_TYPE])
            if not disconnected:
                self._span.set_status(Status(StatusCode.ERROR))
        metrics.instruments.llm_duration.record(perf_counter() - self._started, labels)
        self._span.end()


def _error_type(error: BaseException) -> str:
    cause = error.__cause__ or error
    return str(cause.status_code) if isinstance(cause, APIStatusError) else type(cause).__name__
