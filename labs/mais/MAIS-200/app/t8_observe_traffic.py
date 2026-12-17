#!/usr/bin/env python
"""Task 8 (SOLUTION) - Find slow requests with the Trace Explorer's search expression language.

Behavior (maps to MAIS-200 Lesson 10): every request is a trace of OpenTelemetry spans. You
search traces with one expression, such as
    service_name = 'mistralai_sdk' AND duration_ns > 5000000000
then open the slowest match and read which span took the time. The same expression works in
Studio (Observe, then Traces) and from code.

Live mode (Enterprise organization, and the Org Admin, Workspace Admin or Observability Viewer
role): the script searches your traces through the traces API. The course environment,
mistralai-agents>=1.2.1,<1.3, brings mistralai 3.x and the OpenTelemetry packages that
configure_telemetry needs, so no extra is installed. Traces from a client instrumented with
configure_telemetry(client) carry service_name 'mistralai_sdk' (the SDK hard-codes it, as
OTEL_SERVICE_NAME in mistralai 3.12.0), so the live expression searches that name.

Offline mode (--offline, no MISTRAL_API_KEY, or no access to traces): the script evaluates the same
expression language on the shipped synthetic trace list, data/MAIS-200/traces.json, whose
services set their own names (triage-agent, billing-agent, support-agent), prints the matches
sorted by duration_ns and the longest span of the slowest match, then prints
"TASK8 PASS (offline, shipped trace list)".

Grounded SDK calls (mistralai 3.x, checked against mistralai 3.12.0; run unchanged live on 2026-12-16):
  - from mistralai.extra.observability import configure_telemetry; configure_telemetry(client)
  - client.beta.observability.traces.search(search_expression=..., from_=..., to=..., page_size=...)
        -> GetTraces: .traces.results is a list of GetTrace (.trace_id, .service_name,
           .duration_ns, .status_code, .models_used)
  - client.beta.observability.traces.get_trace_spans(trace_id=..., from_=..., to=...)
        -> GetSpans: .spans.results is a list of GetSpan (.span_name, .span_kind, .duration_ns,
           .status_code, .request_model, .span_attributes)
Source: platform-docs-public explorer.mdx and traces.mdx (search expression language, fields,
roles, 30-day retention) + the installed mistralai 3.12.0 package.
Run from this folder (the course's one lab environment):
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t8_observe_traffic.py
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

# The expressions from Lesson 10. Durations are in nanoseconds: 5 s = 5000000000.
SLOW_SDK = "service_name = 'mistralai_sdk' AND duration_ns > 5000000000"
SLOW_TRIAGE = "service_name = 'triage-agent' AND duration_ns > 5000000000"
ONE_MODEL = "span_attributes['gen_ai.request.model'] = 'mistral-large-4'"

HERE = os.path.dirname(os.path.abspath(__file__))
TRACE_FILE = os.path.join(HERE, "..", "..", "..", "..", "data", "MAIS-200", "traces.json")


def build_filter(*conditions):
    """Join conditions with AND into one search expression."""
    return " AND ".join(c.strip() for c in conditions if c and c.strip())


# ---------------------------------------------------------------- offline evaluator
# A small evaluator for the subset of the search expression language this lab uses:
# conditions joined by AND or OR (no parentheses), on service_name, status_code, duration_ns,
# error_message, models_used and span_attributes['...'] (true when any span matches).

_COND = re.compile(
    r"""^\s*(?P<field>span_attributes\[['"](?P<attr>[^'"]+)['"]\]|\w+)\s*"""
    r"""(?P<op>>=|<=|!=|=|>|<|NOT\s+ILIKE|NOT\s+LIKE|ILIKE|LIKE|NOT\s+CONTAINS|CONTAINS)\s*"""
    r"""(?P<value>'[^']*'|"[^"]*"|-?\d+(?:\.\d+)?)\s*$""",
    re.IGNORECASE,
)


def parse_filter_string(expr):
    """Parse an expression into OR-groups of AND-ed conditions: [[cond, ...], ...]."""
    groups = []
    for part in re.split(r"\s+OR\s+", expr.strip(), flags=re.IGNORECASE):
        conds = []
        for piece in re.split(r"\s+AND\s+", part, flags=re.IGNORECASE):
            m = _COND.match(piece)
            if not m:
                raise ValueError(f"can't parse condition: {piece!r}")
            raw = m.group("value")
            value = raw[1:-1] if raw[0] in "'\"" else (float(raw) if "." in raw else int(raw))
            conds.append({"field": m.group("field"), "attr": m.group("attr"),
                          "op": re.sub(r"\s+", " ", m.group("op").upper()), "value": value})
        groups.append(conds)
    return groups


def _like(text, pattern, ignore_case):
    regex = "^" + ".*".join(re.escape(p) for p in pattern.split("%")) + "$"
    return re.match(regex, text, re.IGNORECASE if ignore_case else 0) is not None


def _compare(actual, op, value):
    if actual is None:
        return op.startswith("NOT") or op == "!="
    if op in ("=", "!="):
        return (actual == value) == (op == "=")
    if op in (">", "<", ">=", "<="):
        return {">": actual > value, "<": actual < value, ">=": actual >= value, "<=": actual <= value}[op]
    text = str(actual)
    if op.endswith("CONTAINS"):
        hit = str(value) in text
    else:
        hit = _like(text, str(value), ignore_case=op.endswith("ILIKE"))
    return not hit if op.startswith("NOT") else hit


def _matches(trace, cond):
    if cond["attr"]:  # span attribute: true when any span in the trace matches
        return any(_compare((s.get("span_attributes") or {}).get(cond["attr"]), cond["op"], cond["value"])
                   for s in trace.get("spans", []))
    field = cond["field"]
    if field == "models_used":
        models = {trace.get("model")} | {s.get("model") for s in trace.get("spans", [])}
        return any(_compare(m, cond["op"], cond["value"]) for m in models if m)
    return _compare(trace.get(field), cond["op"], cond["value"])


def evaluate_filter_expression(trace, expr):
    """True when the trace matches the expression."""
    return any(all(_matches(trace, c) for c in group) for group in parse_filter_string(expr))


def load_traces(path=TRACE_FILE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def offline_mode(expr=SLOW_TRIAGE):
    """Search the shipped trace list with the expression and read the slowest match."""
    if not os.path.exists(TRACE_FILE):
        print(f"ERROR: offline trace file not found at {TRACE_FILE}")
        return False
    traces = load_traces()
    matched = sorted((t for t in traces if evaluate_filter_expression(t, expr)),
                     key=lambda t: t["duration_ns"], reverse=True)
    print(f"expression: {expr}")
    print(f"traces matched: {len(matched)}")
    for t in matched:
        print(f"  trace_id={t['trace_id']} service_name={t['service_name']} "
              f"status_code={t['status_code']} duration_ns={t['duration_ns']}")
    if not matched:
        print("No trace matches. Widen the expression or check the service name.")
        return False
    slowest = matched[0]
    longest = max(slowest["spans"], key=lambda s: s["duration_ns"])
    print(f"slowest match: trace_id={slowest['trace_id']} duration_ns={slowest['duration_ns']}")
    print(f"longest span: name={longest['name']} kind={longest.get('kind')} "
          f"duration_ns={longest['duration_ns']} model={longest.get('model')}")
    print("TASK8 PASS (offline, shipped trace list)")
    return True


# ---------------------------------------------------------------- live mode
def search_events(client, expr, days=7, page_size=20):
    """Search traces with a search expression through the traces API (observability)."""
    to = datetime.now(timezone.utc)
    resp = client.beta.observability.traces.search(
        search_expression=expr, from_=to - timedelta(days=days), to=to, page_size=page_size,
    )
    return resp.traces.results or []


def longest_span(client, trace, days=7):
    to = datetime.now(timezone.utc)
    resp = client.beta.observability.traces.get_trace_spans(
        trace_id=trace.trace_id, from_=to - timedelta(days=days), to=to,
    )
    spans = resp.spans.results or []
    return max(spans, key=lambda s: s.duration_ns) if spans else None


def live_mode(client, expr=SLOW_SDK):
    traces = sorted(search_events(client, expr), key=lambda t: t.duration_ns, reverse=True)
    print(f"expression: {expr}")
    print(f"traces matched: {len(traces)}")
    for t in traces[:5]:
        print(f"  trace_id={t.trace_id} service_name={t.service_name} "
              f"status_code={t.status_code} duration_ns={t.duration_ns}")
    if traces:
        span = longest_span(client, traces[0])
        if span is not None:
            print(f"longest span: name={span.span_name} kind={span.span_kind} "
                  f"duration_ns={span.duration_ns} model={span.request_model}")
    else:
        print("No trace matches. Widen the time range, or run a few slow requests first.")
    print("TASK8 PASS")


def main():
    if "--offline" in sys.argv:
        sys.exit(0 if offline_mode() else 1)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(HERE, ".env"))  # this folder's .env only, never a parent folder's
    except ImportError:
        pass
    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        print("No MISTRAL_API_KEY set: running offline on the shipped trace list.")
        sys.exit(0 if offline_mode() else 1)

    from mistralai.client import Mistral

    client = Mistral(api_key=api_key)
    try:
        from mistralai.extra.observability import configure_telemetry
        configure_telemetry(client)  # requests from this client are now recorded as traces
    except (ImportError, RuntimeError) as e:  # TelemetryConfigurationError is a RuntimeError
        print(f"SKIP: telemetry isn't installed ({e}).")
        print("Run with the course's run command (mistralai-agents) for the live search. Running offline.")
        sys.exit(0 if offline_mode() else 1)
    try:
        live_mode(client)
    except Exception as e:  # noqa: BLE001
        err = str(e).lower()
        if any(s in err for s in ("401", "403", "404", "not found", "forbidden", "unauthorized")):
            print(f"SKIP: traces not available on this account ({type(e).__name__}); running offline.")
            sys.exit(0 if offline_mode() else 1)
        raise


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK8 FAIL: {e}")
        sys.exit(1)
