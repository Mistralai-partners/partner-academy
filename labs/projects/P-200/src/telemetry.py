"""Small helpers around the SDK's tracing, for a notebook.

You switch tracing on yourself with `configure_telemetry(client)` (Part 2, TODO 6). These helpers
cover the parts a notebook needs on top of that:

- `tracer(client)`: a tracer for your own spans. If tracing isn't switched on for the client, it
  says so and returns a tracer that records nothing, so the rest of the notebook still runs.
- `current_trace_id()`: the trace ID of the span you're in, as 32 hex characters.
- `flush(client)`: send buffered spans now. The SDK exports spans in batches, so a notebook flushes
  before it looks for its trace.
- `read_spans(client, trace_id)`: read a trace's spans back through the traces API, polling until
  they appear (traces take a few seconds). A rate limit (HTTP 429) is retried with a growing pause.
- `cra_span_names(spans)`: the names of your own spans (the ones that start with "cra.").
"""

from __future__ import annotations

import time

from opentelemetry import trace as otel_trace

from . import config
from .retry import with_backoff

TRACER_NAME = "kesterwold-cra"


def tracer(client):
    from mistralai.extra.observability import TelemetryConfigurationError, get_telemetry_tracer

    try:
        return get_telemetry_tracer(client, TRACER_NAME)
    except TelemetryConfigurationError:
        print("Tracing is off for this client: your spans won't reach Studio. "
              "Call configure_telemetry(client) first.")
        return otel_trace.NoOpTracer()


def current_trace_id() -> str | None:
    """The current span's trace ID as 32 lowercase hex characters, or None outside a recorded span."""
    context = otel_trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")


def flush(client, timeout_ms: int = 10_000) -> bool:
    """Export buffered spans now. Returns False if tracing is off or the flush failed.

    The SDK (mistralai 3.8.0) has no public flush, so this reaches the provider the SDK attached to
    the client's tracing hook.
    """
    try:
        from mistralai.extra.observability.telemetry import _get_tracing_hook

        provider = _get_tracing_hook(client.sdk_configuration._hooks).tracer_provider
        return bool(provider and provider.force_flush(timeout_ms))
    except Exception:
        return False


def read_spans(client, trace_id: str | None, timeout_s: float | None = None, every_s: float = 3.0) -> list:
    """The spans of one trace, read back from Studio. An empty list if none appear in time."""
    if not trace_id:
        return []
    if timeout_s is None:
        timeout_s = config.load()["traces"]["poll_timeout_s"]
    deadline = time.monotonic() + timeout_s
    last: list = []
    while True:
        try:
            page = with_backoff(client.beta.observability.traces.get_trace_spans, trace_id=trace_id)
            spans = list(page.spans.results or [])
            # Spans can arrive in more than one batch: return once two reads agree.
            if spans and len(spans) == len(last):
                return spans
            last = spans
        except Exception as e:  # not ingested yet (404), or a passing error
            if getattr(e, "status_code", None) in (401, 403):
                raise RuntimeError(
                    "Studio refused to show the trace: reading traces needs the Workspace Admin or "
                    "Observability Viewer role in this workspace."
                ) from None
        if time.monotonic() >= deadline:
            return last
        time.sleep(every_s)


def cra_span_names(spans: list) -> list[str]:
    """The names of your own spans in a trace (those named cra.*), sorted."""
    return sorted(s.span_name for s in spans if str(getattr(s, "span_name", "")).startswith("cra."))
