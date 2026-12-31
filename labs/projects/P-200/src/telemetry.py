"""Small helpers around the SDK's tracing, for a notebook.

You switch tracing on yourself with `configure_telemetry(client)` (Part 2, TODO 6). These helpers
cover the parts a notebook needs on top of that:

- `tracer(client)`: a tracer for your own spans. If tracing isn't switched on for the client, it
  says so and returns a tracer that records nothing, so the rest of the notebook still runs. When
  tracing is on, it also keeps a local record of every `cra.*` span the client's tracer provider
  ends (name and attributes, by trace ID), in this Python process.
- `recorded_spans(trace_id)`: the `cra.*` spans your tracer recorded locally for one trace. This is
  what checkpoint C2 counts: it doesn't depend on how fast Studio shows the trace.
- `current_trace_id()`: the trace ID of the span you're in, as 32 hex characters.
- `flush(client)`: send buffered spans now. The SDK exports spans in batches, so a notebook flushes
  before it looks for its trace.
- `read_spans(client, trace_id, required=...)`: read a trace's spans back from Studio through the
  traces API, polling until they appear (traces take a few seconds, sometimes minutes). With
  `required`, it also waits (bounded) until those span names are all there. If they aren't there in
  time, it says so and returns what it found: rerun the cell in a minute. A rate limit (HTTP 429) is
  retried with a growing pause. This stays raw for the diagnostic cells, so permission failures keep
  their readable guidance; operational batch code catches its failures and records
  `trace_readable=False` instead.
- `deadline(seconds)` and `seconds_left(deadline)`: one shared time budget, so the batch's Studio
  read-back is bounded as a whole, not per trace.
- `cra_span_names(spans)`: the names of your own spans (the ones that start with "cra.").
- `trace_is_readable(trace_id, spans, contract_id, supplier_tier)`: the trace gate. True only for a
  32-lowercase-hex trace ID with exactly one `cra.review` and one `cra.supplier_lookup` span, whose
  `cra.contract_id` and `cra.risk_tier` attributes match the contract and the supplier tier.
"""

from __future__ import annotations

import re
import threading
import time
from types import SimpleNamespace

from opentelemetry import trace as otel_trace

from . import config
from .retry import with_backoff

TRACER_NAME = "kesterwold-cra"

_MISSING = object()  # sentinel: an absent value, distinct from None


# The local span record: trace ID -> the cra.* spans that ended in that trace, in this process.
_RECORDED: dict[str, list] = {}
_RECORDED_LOCK = threading.Lock()
_RECORDER_FLAG = "_cra_local_record"  # set on a tracer provider once the recorder is attached
_RECORDER_CLASS = None


def _recorder_class():
    """A span processor that keeps each ended cra.* span's name and attributes, by trace ID.

    It runs inside the tracer provider, beside the SDK's exporter, as each span ends: it never
    waits for an export or for Studio. Built on first use, so importing this module doesn't need
    the OpenTelemetry SDK.
    """
    global _RECORDER_CLASS
    if _RECORDER_CLASS is None:
        from opentelemetry.sdk.trace import SpanProcessor

        class LocalSpanRecord(SpanProcessor):
            def on_end(self, span) -> None:
                try:
                    name = span.name
                    context = span.context
                    if not (isinstance(name, str) and name.startswith("cra.")) or context is None or not context.is_valid:
                        return
                    recorded = SimpleNamespace(span_name=name, span_attributes=dict(span.attributes or {}))
                    with _RECORDED_LOCK:
                        _RECORDED.setdefault(format(context.trace_id, "032x"), []).append(recorded)
                except Exception:
                    pass  # recording must never break the traced code

        _RECORDER_CLASS = LocalSpanRecord
    return _RECORDER_CLASS


def _attach_recorder(client) -> bool:
    """Add the local span record to the tracer provider tracing is switched on with, once.

    configure_telemetry(client) puts the provider on the client's tracing hook; get_telemetry_tracer
    takes its tracers from the same provider (mistralai 3.8.0), so every span your tracer ends
    passes through the record. The SDK has no public getter for the provider, so this reaches it
    the way flush() does.
    """
    try:
        from mistralai.extra.observability.telemetry import _get_tracing_hook

        hook = _get_tracing_hook(client.sdk_configuration._hooks)
        provider = hook.tracer_provider
        if provider is None and getattr(hook, "_telemetry_use_global_provider", False):
            provider = otel_trace.get_tracer_provider()
        if provider is None or not hasattr(provider, "add_span_processor"):
            return False
        if not getattr(provider, _RECORDER_FLAG, False):
            provider.add_span_processor(_recorder_class()())
            setattr(provider, _RECORDER_FLAG, True)
        return True
    except Exception:
        return False


def tracer(client):
    from mistralai.extra.observability import TelemetryConfigurationError, get_telemetry_tracer

    try:
        result = get_telemetry_tracer(client, TRACER_NAME)
    except TelemetryConfigurationError:
        print("Tracing is off for this client: your spans won't be recorded or reach Studio. "
              "Call configure_telemetry(client) first.")
        return otel_trace.NoOpTracer()
    if not _attach_recorder(client):
        print("Tracing is on, but the local span record couldn't attach to the client's tracer "
              "provider: checkpoint C2 will count no spans. Use configure_telemetry(client).")
    return result


def recorded_spans(trace_id) -> list:
    """The cra.* spans your tracer recorded locally for one trace, in the order they ended.

    Each has `span_name` and `span_attributes`, like a span read back from Studio, so
    `cra_span_names` and `trace_is_readable` work on both. An empty list when tracing was off (no
    trace ID) or nothing was recorded for this trace.
    """
    if not isinstance(trace_id, str) or _TRACE_ID.fullmatch(trace_id) is None:
        return []
    with _RECORDED_LOCK:
        return list(_RECORDED.get(trace_id, []))


def deadline(seconds: float) -> float:
    """A point in time `seconds` from now, for a time budget shared by several reads."""
    return time.monotonic() + seconds


def seconds_left(until: float) -> float:
    """Seconds left before `until` (from deadline()), never below 0."""
    return max(0.0, until - time.monotonic())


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


def read_spans(client, trace_id: str | None, timeout_s: float | None = None, every_s: float = 3.0,
               required=None, settle_s: float | None = None, quiet: bool = False) -> list:
    """The spans of one trace, read back from Studio. An empty list if none appear in time.

    Studio can store a trace's spans in more than one batch, a few seconds apart, and sometimes
    takes minutes to show a trace at all. Without `required`, this returns once two reads agree
    (the diagnostic cells show these raw spans). With `required` (span names, such as cra.review
    and cra.supplier_lookup), it returns once every required name is there and two reads agree. If
    one is still missing `settle_s` after the first span appeared, it returns what is there, so a
    span that never comes stops the wait quickly. Never past `timeout_s` from the start. When it
    stops without everything, it says so (unless `quiet`): Studio is slow, rerun the cell in a minute.
    """
    if not trace_id:
        return []
    traces_cfg = None
    if timeout_s is None or (required and settle_s is None):
        traces_cfg = config.load()["traces"]
    if timeout_s is None:
        timeout_s = traces_cfg["poll_timeout_s"]
    if required and settle_s is None:
        settle_s = traces_cfg["settle_s"]
    required = set(required or ())
    until = time.monotonic() + timeout_s
    first_seen = None  # when the first span of this trace was read
    last: list = []
    while True:
        try:
            page = with_backoff(client.beta.observability.traces.get_trace_spans, trace_id=trace_id)
            spans = list(page.spans.results or [])
            if spans and first_seen is None:
                first_seen = time.monotonic()
            # Spans can arrive in more than one batch: return once two reads agree, and (when
            # required names are given) once every one of them is there.
            names = {getattr(s, "span_name", None) for s in spans}
            if spans and len(spans) == len(last) and required <= names:
                return spans
            last = spans
        except Exception as e:  # not ingested yet (404), or a passing error
            if getattr(e, "status_code", None) in (401, 403):
                raise RuntimeError(
                    "Studio refused to show the trace: reading traces needs the Workspace Admin or "
                    "Observability Viewer role in this workspace."
                ) from None
        now = time.monotonic()
        if now >= until or (required and first_seen is not None and now >= first_seen + settle_s):
            # out of time, or a required span is still missing after the settle window
            last_names = {getattr(x, "span_name", None) for x in last}
            if not quiet and (not last or not required <= last_names):
                found = ", ".join(cra_span_names(last)) or "no cra. spans"
                print(f"Studio hasn't shown all of trace {trace_id} yet (found: {found}). Traces can take "
                      "a few minutes to arrive: rerun this cell in a minute.")
            return last
        time.sleep(every_s)


def cra_span_names(spans: list) -> list[str]:
    """The names of your own spans in a trace (those named cra.*), sorted."""
    return sorted(s.span_name for s in spans if str(getattr(s, "span_name", "")).startswith("cra."))


_TRACE_ID = re.compile(r"[0-9a-f]{32}")  # used with fullmatch: no trailing-newline acceptance


def trace_is_readable(trace_id, spans, contract_id, supplier_tier) -> bool:
    """The trace gate: a readable, well-formed trace that explains one contract's review.

    True only when the trace ID is 32 lowercase hex characters (full string) and the spans hold
    exactly one `cra.review` span and one `cra.supplier_lookup` span, with the `cra.contract_id`
    attribute matching the contract and the `cra.risk_tier` attribute matching the supplier tier.
    Never raises: wrong-type or missing inputs, non-mapping attributes and null values all give
    False. `_MISSING` marks an absent value so null attributes are not confused with matches.
    """
    if not isinstance(trace_id, str) or _TRACE_ID.fullmatch(trace_id) is None:
        return False
    if not isinstance(contract_id, str) or not contract_id:
        return False
    if not isinstance(supplier_tier, str) or not supplier_tier:
        return False
    if not isinstance(spans, (list, tuple)):
        return False
    names = [getattr(s, "span_name", _MISSING) for s in spans]
    names = [n if isinstance(n, str) else _MISSING for n in names]
    if names.count("cra.review") != 1 or names.count("cra.supplier_lookup") != 1:
        return False

    def attribute(span_name: str, key: str):
        values = []
        for s, name in zip(spans, names):
            if name == span_name:
                attrs = getattr(s, "span_attributes", _MISSING)
                if not isinstance(attrs, dict):  # non-mapping attributes
                    return _MISSING
                if key in attrs:
                    values.append(attrs[key])
        if len(values) != 1:  # missing, or duplicate, attribute
            return _MISSING
        return values[0]

    review_attr = attribute("cra.review", "cra.contract_id")
    lookup_attr = attribute("cra.supplier_lookup", "cra.risk_tier")
    return (
        review_attr is not _MISSING
        and review_attr == contract_id
        and lookup_attr is not _MISSING
        and lookup_attr == supplier_tier
    )
