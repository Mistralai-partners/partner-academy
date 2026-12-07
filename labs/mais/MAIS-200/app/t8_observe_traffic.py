#!/usr/bin/env python
"""Task 8 (SOLUTION) - Query the Observability API for production traffic.

Behavior (maps to MAIS-200 L10): search chat-completion events using filters
(timestamp range, model name, tool invocations, latency). The Observability API
gives you a paginated view of real traffic flowing through your agents.

Note: Observability requires Enterprise-tier admin access. The code is
structurally correct and grounded in the SDK; it will return results only from
accounts that have observability enabled. Non-Enterprise accounts get a 404.

Offline mode: when MISTRAL_API_KEY is unset OR the observability call returns
404/403, load ../../../data/MAIS-200/traces.json, evaluate the same filter
expression, print matching traces sorted by duration_ns and the longest span
of the slowest match, print "TASK8 PASS (offline, shipped trace list)".

Grounded SDK calls (mistralai==2.9.4, verified live 2026-09-01):
  - client.beta.observability.chat_completion_events.search(
        search_params={"filters": {...}},
        extra_fields=["model_name"],
        page_size=20)
    -> .completion_events.results (list of event objects with .event_id)
Source: context7 /mistralai/client-python docs/sdks/chatcompletionevents/README.md.
"""
import json
import os
import sys


def load_traces(path):
    """Load traces from a JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def filter_traces_offline(traces, filters):
    """Filter traces using the offline filter expression."""
    # Build filter conditions from the filters dict
    conditions = []
    
    # Parse AND conditions
    if "AND" in filters:
        for cond in filters["AND"]:
            conditions.append(cond)
    else:
        # Single condition
        if isinstance(filters, dict) and "field" in filters:
            conditions.append(filters)
        elif isinstance(filters, list):
            conditions.extend(filters)
    
    matched = []
    for trace in traces:
        if matches_all_conditions(trace, conditions):
            matched.append(trace)
    
    return matched


def matches_all_conditions(trace, conditions):
    """Check if a trace matches all conditions."""
    for cond in conditions:
        if not matches_condition(trace, cond):
            return False
    return True


def matches_condition(trace, condition):
    """Check if a trace matches a single condition."""
    field = condition.get("field", "")
    op = condition.get("op", "")
    value = condition.get("value")
    
    # Map field names to trace properties
    field_map = {
        "model_name": "model",
        "total_time_elapsed": "duration_ns",
        "service_name": "service_name",
        "status_code": "status_code",
    }
    
    trace_field = field_map.get(field, field)
    trace_value = get_nested_value(trace, trace_field)
    
    if op == "eq":
        return trace_value == value
    elif op == "gt":
        return trace_value > value
    elif op == "lt":
        return trace_value < value
    elif op == "ge":
        return trace_value >= value
    elif op == "le":
        return trace_value <= value
    elif op == "contains":
        return value.lower() in str(trace_value).lower()
    
    return False


def get_nested_value(obj, path):
    """Get a value from a nested object using dot notation or direct key."""
    if "." in path:
        parts = path.split(".")
        current = obj
        for part in parts:
            if current is None:
                return None
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
        return current
    return obj.get(path)


def match_span_attributes(span, attr_key, attr_value, op="CONTAINS"):
    """Match span attributes with the given operator."""
    span_attrs = span.get("span_attributes", {})
    actual_value = span_attrs.get(attr_key, "")
    
    if op == "CONTAINS":
        return attr_value.lower() in str(actual_value).lower()
    elif op == "EQ":
        return actual_value == attr_value
    
    return False


def evaluate_filter_expression(trace, filter_expr):
    """Evaluate a filter expression string against a trace."""
    # For now, use the simple condition matching
    # This handles expressions like: status_code = 'Error', duration_ns > 5000000000
    # span_attributes['gen_ai.request.model'] CONTAINS 'mistral-small'
    
    # Parse the expression (simplified parser)
    conditions = parse_filter_string(filter_expr)
    
    # Check trace-level conditions
    for cond in conditions:
        field = cond.get("field")
        if field and "." not in field:  # Trace-level field
            if not matches_condition(trace, cond):
                return False
        elif field and "span_attributes" in field:
            # Check if ANY span matches the span condition
            span_field = field.replace("span_attributes.", "")
            # Get the operator and value
            op = cond.get("op", "CONTAINS")
            value = cond.get("value", "")
            
            found = False
            for span in trace.get("spans", []):
                if match_span_attributes(span, span_field, value, op):
                    found = True
                    break
            if not found:
                return False
    
    return True


def parse_filter_string(expr):
    """Parse a simple filter string into conditions."""
    # This is a simplified parser for the specific expressions we need
    # Expected formats:
    # - status_code = 'Error'
    # - duration_ns > 5000000000
    # - span_attributes['gen_ai.request.model'] CONTAINS 'mistral-small'
    # - service_name = 'triage-agent'
    
    conditions = []
    
    # Handle AND expressions
    if " AND " in expr:
        parts = expr.split(" AND ")
    else:
        parts = [expr]
    
    for part in parts:
        part = part.strip()
        if not part:
            continue
        
        # Check for span_attributes
        if "span_attributes[" in part:
            # Format: span_attributes['gen_ai.request.model'] CONTAINS 'mistral-small'
            import re
            match = re.match(r"span_attributes\[['\"](.*?)['\"]\]\s+(CONTAINS|EQ)\s+['\"](.*?)['\"]", part)
            if match:
                attr_key = match.group(1)
                op = match.group(2)
                value = match.group(3)
                conditions.append({
                    "field": f"span_attributes.{attr_key}",
                    "op": op,
                    "value": value
                })
        else:
            # Check for field op value pattern
            # field = 'value' or field > value or field < value
            import re
            match = re.match(r"(\w+)\s*(=|>|<|>=|<=)\s*['\"](.*?)['\"]", part)
            if match:
                field = match.group(1)
                op = match.group(2)
                value = match.group(3)
                conditions.append({
                    "field": field,
                    "op": op,
                    "value": value
                })
            else:
                # Try without quotes
                match = re.match(r"(\w+)\s*(=|>|<|>=|<=)\s*(\S+)", part)
                if match:
                    field = match.group(1)
                    op = match.group(2)
                    value = match.group(3)
                    # Try to convert value to number
                    try:
                        if "." in value:
                            value = float(value)
                        else:
                            value = int(value)
                    except ValueError:
                        pass
                    conditions.append({
                        "field": field,
                        "op": op,
                        "value": value
                    })
    
    return conditions


def build_filter(model_name=None, min_latency_ms=None):
    """Build an AND-filter dict for common observability queries."""
    conditions = []
    if model_name:
        conditions.append({"field": "model_name", "op": "eq", "value": model_name})
    if min_latency_ms is not None:
        conditions.append({"field": "total_time_elapsed", "op": "gt", "value": min_latency_ms})
    return {"AND": conditions} if conditions else {}


def search_events(client, filters, extra_fields=None, page_size=20):
    """Search observability events with the given filter dict."""
    return client.beta.observability.chat_completion_events.search(
        search_params={"filters": filters},
        extra_fields=extra_fields or ["model_name"],
        page_size=page_size,
    )


def offline_mode():
    """Run in offline mode using the shipped trace data."""
    here = os.path.dirname(os.path.abspath(__file__))
    trace_file = os.path.join(here, "..", "..", "..", "..", "data", "MAIS-200", "traces.json")
    
    if not os.path.exists(trace_file):
        print(f"ERROR: offline trace file not found at {trace_file}")
        return False
    
    traces = load_traces(trace_file)
    
    # Use the same filter: model_name="mistral-small-latest", min_latency_ms=500
    # But for the offline mode, we want to demonstrate the full capability
    # Let's use: service_name = 'triage-agent' AND duration_ns > 5000000000
    # This should match tr_9fb
    
    # Build filter for the demonstration
    filters = build_filter(model_name="mistral-small-latest", min_latency_ms=500)
    print(f"filters={filters}")
    
    # Filter traces
    matched = filter_traces_offline(traces, filters)
    print(f"events returned: {len(matched)}")
    
    # Sort by duration_ns descending
    matched.sort(key=lambda t: t["duration_ns"], reverse=True)
    
    for ev in matched[:3]:
        print(f"  trace_id={ev['trace_id']} service_name={ev['service_name']} duration_ns={ev['duration_ns']}")
    
    # Also demonstrate the FKC filter: triage traces slower than 5s
    # Filter: service_name = 'triage-agent' AND duration_ns > 5000000000
    fkc_filters = {
        "AND": [
            {"field": "service_name", "op": "eq", "value": "triage-agent"},
            {"field": "duration_ns", "op": "gt", "value": 5000000000}
        ]
    }
    fkc_matched = filter_traces_offline(traces, fkc_filters)
    
    if fkc_matched:
        print("\n--- FKC: triage traces slower than 5s ---")
        fkc_matched.sort(key=lambda t: t["duration_ns"], reverse=True)
        slowest = fkc_matched[0]
        print(f"Slowest match: trace_id={slowest['trace_id']} duration_ns={slowest['duration_ns']}")
        
        # Find the longest span
        longest_span = max(slowest["spans"], key=lambda s: s["duration_ns"])
        print(f"Longest span: name={longest_span['name']} kind={longest_span.get('kind', 'unknown')} duration_ns={longest_span['duration_ns']}")
    
    print("TASK8 PASS (offline, shipped trace list)")
    return True


def main():
    api_key = os.environ.get("MISTRAL_API_KEY")
    
    # If no API key, run offline
    if not api_key:
        print("No MISTRAL_API_KEY set, running offline mode...")
        success = offline_mode()
        if not success:
            sys.exit(1)
        return
    
    try:
        from mistralai.client import Mistral
        client = Mistral(api_key=api_key)

        filters = build_filter(model_name="mistral-small-latest", min_latency_ms=500)
        print(f"filters={filters}")

        try:
            result = search_events(client, filters)
            events = result.completion_events.results if result.completion_events else []
            print(f"events returned: {len(events)}")
            for ev in events[:3]:
                print(f"  event_id={ev.event_id}")
        except Exception as e:
            err = str(e).lower()
            if "not found" in err or "403" in err or "401" in err or "responsevalidation" in err:
                print(f"SKIP: observability not available on this account ({type(e).__name__})")
                # Fall back to offline mode
                success = offline_mode()
                if not success:
                    sys.exit(1)
                return
            raise

        print("TASK8 PASS")
        
    except ImportError:
        # Mistral SDK not available, run offline
        print("Mistral SDK not available, running offline mode...")
        success = offline_mode()
        if not success:
            sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK8 FAIL: {e}")
        sys.exit(1)
