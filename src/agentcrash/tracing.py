"""Timing of every step as OpenTelemetry spans.

Without `use`, nothing is recorded and nothing costs time. Spans hold names, models and token
counts, never messages or prompts.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from functools import wraps

from opentelemetry import context, trace

_tracer: trace.Tracer = trace.NoOpTracer()


def use(provider: trace.TracerProvider | None) -> None:
    global _tracer
    _tracer = provider.get_tracer("agentcrash") if provider else trace.NoOpTracer()


def span(name: str, **attributes: str | int) -> AbstractContextManager[trace.Span]:
    """Time a block. An exception marks the span as failed and goes on."""
    return _tracer.start_as_current_span(name, attributes=attributes)


def model_span(model: str, operation: str = "chat") -> AbstractContextManager[trace.Span]:
    """Uses the attribute names that OpenTelemetry defines for generative AI."""
    return _tracer.start_as_current_span(
        f"{operation} {model}",
        attributes={"gen_ai.operation.name": operation, "gen_ai.request.model": model})


def count_tokens(tokens_in: int, tokens_out: int) -> None:
    trace.get_current_span().set_attributes(
        {"gen_ai.usage.input_tokens": tokens_in, "gen_ai.usage.output_tokens": tokens_out})


def carry[**P, R](work: Callable[P, R]) -> Callable[P, R]:
    """A new thread starts without a parent span. This hands over the one of today."""
    here = context.get_current()

    @wraps(work)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        token = context.attach(here)
        try:
            return work(*args, **kwargs)
        finally:
            context.detach(token)

    return run
