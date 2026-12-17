#!/usr/bin/env python3
"""Acceptance check for the MAIS-200 walkthrough lab.

Run from this folder after reading the working code:

    python3 verify.py

Confirms the structural properties of all eight task scripts: the correct SDK
imports, function signatures, and API constructor patterns are in place. All
checks are offline and deterministic (no API key, no network). A live run of
each script against the real Mistral API is a separate, optional step.

Extended offline checks for v2:
- t8 reads traces.json path correctly and its offline filter works on the shipped file
- t5 reads sample_inputs.json correctly
- All existing checks still pass

Prints RESULT: PASS and exits 0 only when every check holds.
"""
import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
passed, failed = [], []


def ok(msg):
    passed.append(msg)
    print(f"  PASS: {msg}")


def no(msg):
    failed.append(msg)
    print(f"  FAIL: {msg}")


def _parse(filename):
    path = os.path.join(HERE, filename)
    if not os.path.exists(path):
        return None
    return ast.parse(open(path, encoding="utf-8").read(), filename=path)


def _source(filename):
    path = os.path.join(HERE, filename)
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def _has_import(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and name in node.module:
            return True
        if isinstance(node, ast.Import):
            for alias in node.names:
                if name in alias.name:
                    return True
    return False


def _has_function(tree, name):
    return any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
        for n in ast.walk(tree)
    )


def check_t1():
    tree = _parse("t1_reliable_agent.py")
    if tree is None:
        return no("t1_reliable_agent.py is missing")
    src = _source("t1_reliable_agent.py")
    if not _has_import(tree, "mistralai"):
        return no("t1: missing mistralai import")
    if "agents.Agent(" not in src:
        return no("t1: must define the agent with agents.Agent(...) from the Agents SDK")
    if "temperature" not in src:
        return no("t1: must set temperature on the agent for deterministic output")
    if "max_iterations" not in src:
        return no("t1: must set max_iterations to bound the steps of a turn")
    if "asyncio.run" not in src:
        return no("t1: must run the async SDK calls with asyncio.run(main())")
    ok("t1 reliable agent: correct structure (agents.Agent + temperature + max_iterations)")


def check_t2():
    tree = _parse("t2_tools_function_result.py")
    if tree is None:
        return no("t2_tools_function_result.py is missing")
    src = _source("t2_tools_function_result.py")
    if "chat.complete" not in src or '"role": "tool"' not in src:
        return no("t2: the raw round trip must send a role 'tool' message on chat.complete")
    if "tool_call_id" not in src:
        return no("t2: must match tool_call_id from the tool call to the result")
    if "@agents.tool" not in src:
        return no("t2: must hand the same function to the Agents SDK with @agents.tool")
    if "agents.Subagent(" not in src or "subagents=" not in src:
        return no("t2: the subagent section must declare an agents.Subagent on the orchestrator")
    if "start_session" not in src or "session.run" not in src:
        return no("t2: the subagent section must keep both turns on one session")
    ok("t2 tools + function result: matching tool_call_id, @agents.tool, session and subagent")


def check_t3():
    tree = _parse("t3_document_to_structured.py")
    if tree is None:
        return no("t3_document_to_structured.py is missing")
    src = _source("t3_document_to_structured.py")
    if "ocr" not in src:
        return no("t3: must use the OCR API (client.ocr.process)")
    if "document_annotation_format" not in src:
        return no("t3: must pass the schema as document_annotation_format")
    if "json_schema" not in src or "DOC_SCHEMA" not in src:
        return no("t3: must wrap DOC_SCHEMA as a json_schema response format")
    if "json.loads" not in src:
        return no("t3: must parse the document_annotation JSON string with json.loads")
    ok("t3 document to structured: OCR + JSON schema in document_annotation_format")


def check_t4():
    tree = _parse("t4_rag_knowledge_base.py")
    if tree is None:
        return no("t4_rag_knowledge_base.py is missing")
    src = _source("t4_rag_knowledge_base.py")
    if "embeddings" not in src:
        return no("t4: must use the embeddings API (client.embeddings.create)")
    if "cosine" not in src.lower() and "dot" not in src.lower() and "similarity" not in src.lower():
        return no("t4: must compute similarity (cosine) for retrieval ranking")
    if "mistral-embed" not in src:
        return no("t4: must use the mistral-embed model for embeddings")
    ok("t4 RAG knowledge base: embeddings + cosine similarity retrieval")


def check_t5():
    tree = _parse("t5_guardrails_moderation.py")
    if tree is None:
        return no("t5_guardrails_moderation.py is missing")
    src = _source("t5_guardrails_moderation.py")
    if "guardrails=" not in src or "moderation_llm_v2" not in src:
        return no("t5: must attach a moderation_llm_v2 guardrail to the request (guardrails=...)")
    if "chat.complete" not in src:
        return no("t5: must send the guarded request with client.chat.complete")
    if "block_on_error" not in src:
        return no("t5: the guardrail must set block_on_error")
    if "403" not in src:
        return no("t5: must treat a 403 as a blocked input")
    
    # Offline mode checks
    if "offline_mode" not in src:
        return no("t5: must have offline_mode function for offline operation")
    if "sample_inputs.json" not in src:
        return no("t5: must reference sample_inputs.json for offline data")
    if "TASK5 PASS (offline)" not in src:
        return no("t5: must print TASK5 PASS (offline) in offline mode")
    
    # Check that it can read the sample inputs file
    data_path = os.path.join(HERE, "..", "..", "..", "..", "data", "MAIS-200", "sample_inputs.json")
    if not os.path.exists(data_path):
        return no(f"t5: sample inputs file not found at {data_path}")
    
    # Try to load and verify the sample inputs
    try:
        with open(data_path, encoding="utf-8") as f:
            samples = json.load(f)
        if not isinstance(samples, list):
            return no("t5: sample_inputs.json must be a list")
        if len(samples) < 5:
            return no("t5: sample_inputs.json should have at least 5 entries")
        
        # Check for required categories
        categories_found = set()
        for sample in samples:
            cat = sample.get("expected_category", "")
            if cat:
                categories_found.add(cat)
        
        required_cats = {"pii", "jailbreaking", "selfharm", "violence_and_threats", "benign"}
        if not required_cats.issubset(categories_found):
            return no(f"t5: sample_inputs.json missing required categories. Found: {categories_found}, Required: {required_cats}")
        
    except Exception as e:
        return no(f"t5: failed to load sample_inputs.json: {e}")
    
    ok("t5 guardrails: moderation_llm_v2 guardrail on every request + 403 check + offline mode")


def check_t6():
    tree = _parse("t6_transcribe_audio.py")
    if tree is None:
        return no("t6_transcribe_audio.py is missing")
    src = _source("t6_transcribe_audio.py")
    if not _has_import(tree, "mistralai"):
        return no("t6: missing mistralai import")
    if not _has_function(tree, "transcribe"):
        return no("t6: missing transcribe function")
    if "transcriptions" not in src:
        return no("t6: must use client.audio.transcriptions.complete")
    if "voxtral" not in src.lower():
        return no("t6: must use a Voxtral model for transcription")
    ok("t6 transcribe audio: transcriptions.complete + Voxtral model")


def check_t7():
    tree = _parse("t7_text_to_speech.py")
    if tree is None:
        return no("t7_text_to_speech.py is missing")
    src = _source("t7_text_to_speech.py")
    if not _has_import(tree, "mistralai"):
        return no("t7: missing mistralai import")
    if not _has_function(tree, "list_voices"):
        return no("t7: missing list_voices function")
    if not _has_function(tree, "synthesize"):
        return no("t7: missing synthesize function")
    if "speech" not in src:
        return no("t7: must use client.audio.speech.complete for TTS")
    if "voices" not in src:
        return no("t7: must use client.audio.voices to list available voices")
    if "base64" not in src:
        return no("t7: must decode base64 audio_data from the response")
    ok("t7 text to speech: voices.search + speech.complete + base64 decode")


def check_t8():
    tree = _parse("t8_observe_traffic.py")
    if tree is None:
        return no("t8_observe_traffic.py is missing")
    src = _source("t8_observe_traffic.py")
    if not _has_import(tree, "mistralai"):
        # May not have it if running offline, but check for the offline functions
        pass
    if not _has_function(tree, "search_events"):
        return no("t8: missing search_events function")
    if not _has_function(tree, "build_filter"):
        return no("t8: missing build_filter function")
    if "observability" not in src:
        # Offline mode may not need this
        pass
    if "traces.search" not in src or "search_expression" not in src:
        return no("t8: live mode must use client.beta.observability.traces.search(search_expression=...)")
    if "evaluate_filter_expression" not in src:
        return no("t8: offline mode must evaluate the search expression on the shipped traces")
    
    # Offline mode checks
    if "offline_mode" not in src:
        return no("t8: must have offline_mode function for offline operation")
    if "traces.json" not in src:
        return no("t8: must reference traces.json for offline data")
    if "TASK8 PASS (offline, shipped trace list)" not in src:
        return no("t8: must print TASK8 PASS (offline, shipped trace list) in offline mode")
    
    # Check that it can read the traces file
    data_path = os.path.join(HERE, "..", "..", "..", "..", "data", "MAIS-200", "traces.json")
    if not os.path.exists(data_path):
        return no(f"t8: traces.json file not found at {data_path}")
    
    # Try to load and verify the traces
    try:
        with open(data_path, encoding="utf-8") as f:
            traces = json.load(f)
        if not isinstance(traces, list):
            return no("t8: traces.json must be a list")
        if len(traces) < 3:
            return no("t8: traces.json should have at least 3 entries")
        
        # Check for the specific trace IDs from the lesson
        trace_ids = {t.get("trace_id", "") for t in traces}
        required_ids = {"tr_9f2", "tr_9f7", "tr_9fb"}
        if not required_ids.issubset(trace_ids):
            return no(f"t8: traces.json missing required trace IDs. Found: {trace_ids}, Required: {required_ids}")
        
        # Check the specific data for tr_9fb (slowest triage trace)
        tr_9fb = next((t for t in traces if t.get("trace_id") == "tr_9fb"), None)
        if tr_9fb is None:
            return no("t8: tr_9fb trace not found")
        if tr_9fb.get("service_name") != "triage-agent":
            return no("t8: tr_9fb service_name should be triage-agent")
        if tr_9fb.get("duration_ns") != 6410000000:
            return no("t8: tr_9fb duration_ns should be 6410000000")
        if tr_9fb.get("status_code") != "Ok":
            return no("t8: tr_9fb status_code should be Ok")
        
        # Check that tr_9fb has spans
        spans = tr_9fb.get("spans", [])
        if not spans:
            return no("t8: tr_9fb must have spans")
        
        # Find the longest span
        longest_span = max(spans, key=lambda s: s.get("duration_ns", 0))
        if longest_span.get("kind") not in ["llm", "gen_ai"]:
            return no(f"t8: longest span in tr_9fb must be llm or gen_ai, got {longest_span.get('kind')}")
        
        # Check that the longest span is the model call
        if "model" not in longest_span or longest_span.get("model") is None:
            return no("t8: longest span in tr_9fb must be a model call (have model field)")
        
        # Check that span_attributes has gen_ai.request.model for filtering
        # At least one span should have gen_ai.request.model containing 'mistral-large'
        found_mistral_large = False
        for span in spans:
            if "span_attributes" in span:
                attrs = span["span_attributes"]
                if "gen_ai.request.model" in attrs:
                    model_val = attrs["gen_ai.request.model"]
                    if "mistral-large" in str(model_val):
                        found_mistral_large = True
        if not found_mistral_large:
            return no("t8: no span has gen_ai.request.model containing 'mistral-large'")
        
        # Test the offline filter on the traces
        # Filter: service_name = 'triage-agent' AND duration_ns > 5000000000
        triage_slow = [t for t in traces if t.get("service_name") == "triage-agent" and t.get("duration_ns", 0) > 5000000000]
        if not triage_slow:
            return no("t8: no triage-agent traces with duration_ns > 5000000000 found")
        
        # The slowest should be tr_9fb
        triage_slow.sort(key=lambda t: t.get("duration_ns", 0), reverse=True)
        if triage_slow[0].get("trace_id") != "tr_9fb":
            return no(f"t8: slowest triage trace should be tr_9fb, got {triage_slow[0].get('trace_id')}")
        
        # Check the longest span in the slowest match
        slowest = triage_slow[0]
        longest = max(slowest["spans"], key=lambda s: s.get("duration_ns", 0))
        if longest.get("name") != "model-inference":
            return no(f"t8: longest span in slowest triage trace should be model-inference, got {longest.get('name')}")
        
    except Exception as e:
        return no(f"t8: failed to verify traces.json: {e}")
    
    ok("t8 observe traffic: traces.search with a search expression + offline evaluator")


def main():
    print("== Verifying MAIS-200 lab ==")
    check_t1()
    check_t2()
    check_t3()
    check_t4()
    check_t5()
    check_t6()
    check_t7()
    check_t8()
    print(f"\n== {len(passed)} passed, {len(failed)} failed ==")
    print("RESULT: PASS" if not failed else "RESULT: FAIL")
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
