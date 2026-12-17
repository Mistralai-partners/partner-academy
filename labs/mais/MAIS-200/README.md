<!-- course-ref -->
**Course:** Mistral AI Studio Intermediate (MAIS-200)

# MAIS-200 Lab - Mistral AI Studio Intermediate

> **Before you start:** see the repository root `README.md` -> **Running the labs**
> for prerequisites (uv, Python, `MISTRAL_API_KEY`, required models), the pinned
> SDK versions, and a troubleshooting table.

Working reference code for **Mistral AI Studio Intermediate (MAIS-200)**, the L200
(Apply) tier. Eight production-ready SDK scripts you read and run, each
demonstrating a core Studio capability: agents, tool calling, Document AI,
RAG, guardrails, audio transcription, text-to-speech, and observability.
This is **working code you read and run**, not a broken starter you repair.

Read the scripts before you run anything:

- `app/t1_reliable_agent.py` - define a reliable agent with the Agents SDK (`agents.Agent`
  with `instructions`, `temperature=0` and `max_iterations`) and run one turn.
- `app/t2_tools_function_result.py` - close a tool round trip by hand on Chat Completions
  (a `"role": "tool"` message with the matching `tool_call_id`), then with an `@agents.tool`
  function, then a subagent section: one session whose refund turn goes to a specialist
  subagent declared on the orchestrator.
- `app/t3_document_to_structured.py` - extract structured data from a document
  (`ocr.process` + a JSON schema in `document_annotation_format`).
- `app/t4_rag_knowledge_base.py` - build a small RAG knowledge base
  (`mistral-embed` + cosine retrieval + grounded answer).
- `app/t5_guardrails_moderation.py` - guardrails at build time (a `moderation_llm_v2`
  guardrail sent on every Chat Completions request through one helper; a blocked input fails
  with a 403). Offline mode included.
- `app/t6_transcribe_audio.py` - transcribe audio with Voxtral
  (`audio.transcriptions.complete` + diarization + context bias).
- `app/t7_text_to_speech.py` - convert text to speech with Voxtral TTS
  (`voxtral-mini-tts-3-0`, preset voice `gb_jane_neutral`, base64 decode, check the file is no longer base64 text).
- `app/t8_observe_traffic.py` - search traces with the Trace Explorer's search expression
  language (`beta.observability.traces.search(search_expression=...)`). Enterprise tier;
  offline mode on the shipped trace list included.

## Get the lab files

```bash
git clone https://github.com/Mistralai-partners/partner-academy.git
cd partner-academy/labs/mais/MAIS-200/app
```

Set `MISTRAL_API_KEY` in your environment, or in a `.env` in this folder, for the
live run steps. The scripts read only this folder's `.env`, never one in a parent folder. Already cloned the repo for another lab? Just `cd` into this
folder instead.

## Read it, run it, check it

Every script runs in one environment: Python 3.12 or later with the Agents SDK,
`mistralai-agents>=1.2.1,<1.3`, and `python-dotenv`. The Agents SDK brings the Mistral
Python SDK (`mistralai` 3.x) and the OpenTelemetry packages t8 needs, so there are no other
packages to add.

```bash
# 1. Read the working scripts (start with t1), then run one against the live API:
uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' --with python-dotenv python t1_reliable_agent.py

# 2. Run all eight live (each hits the real Mistral API):
for f in t[1-8]_*.py; do
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' --with python-dotenv python "$f"
done

# 3. Confirm the end state (offline, no API key needed):
python3 verify.py                        # RESULT: PASS
```

**Live or offline.** t1, t2, t3, t4, t6 and t7 are live only: without a key they stop with a
`KeyError`, they never fake a pass. t5 and t8 run live when a key is set and offline when it
isn't; add `--offline` to force offline on the shipped data even when a key is set:

```bash
python3 t5_guardrails_moderation.py --offline   # TASK5 PASS (offline)
python3 t8_observe_traffic.py --offline         # TASK8 PASS (offline, shipped trace list)
```

`verify.py` is offline and deterministic: it confirms the correct SDK imports,
function signatures, and API constructor patterns are in place. A green result
never depends on a live model call.

## What it covers (course behaviors)

| Script | Course behavior | Feature |
|---|---|---|
| t1 | B1 - reliable agent | `agents.Agent` with `instructions`, `temperature`, `max_iterations` |
| t2 | B1 - tools + state | raw tool round trip + `@agents.tool` + session + `agents.Subagent` |
| t3 | B2 - document extraction | `ocr.process` + `document_annotation_format` (JSON schema) |
| t4 | B3 - RAG knowledge base | `mistral-embed` + cosine retrieval + grounded/refuse |
| t5 | B5 - guardrail | `guardrails=[moderation_llm_v2]` on each request, 403 on block |
| t6 | B4 - transcribe audio | `audio.transcriptions.complete` + diarization |
| t7 | B4 - text to speech | `audio.speech.complete` + `voice_id` + base64 decode |
| t8 | B5 - observability | `beta.observability.traces.search(search_expression=...)` |

## Lab data (data/MAIS-200/)

This course ships with synthetic lab datasets in `data/MAIS-200/` to support
offline operation when Enterprise-tier access is unavailable.

### traces.json

A synthetic exported trace list for the Observability lab (t8). Each trace contains:

- `trace_id`: unique identifier
- `service_name`: the service/agent that generated the trace
- `status_code`: Ok or Error
- `duration_ns`: total duration in nanoseconds
- `model`: the model used
- `spans[]`: per-span data with:
  - `span_id`: unique span identifier
  - `name`: span name
  - `kind`: span kind (llm, gen_ai, tool, internal)
  - `duration_ns`: span duration in nanoseconds
  - `status_code`: span status
  - `model`: model used in this span (if applicable)
  - `span_attributes`: dictionary of span attributes including `gen_ai.request.model`

The dataset includes the lesson-excerpt rows (tr_9f2, tr_9f7, tr_9fb) plus additional
synthetic traces. The slowest triage trace (tr_9fb, 6.41s) has its longest span as the
model call itself (kind: llm/gen_ai), so the FKC expression 
`span_attributes['gen_ai.request.model'] CONTAINS 'mistral-large'` works correctly.

Offline, t8 evaluates the same search expression language as the Trace Explorer on this file:
conditions joined by `AND` or `OR` (no parentheses) on `service_name`, `status_code`, `duration_ns`,
`error_message`, `models_used` and `span_attributes['...']`, with `=`, `!=`, `<`, `<=`, `>`, `>=`,
`LIKE`, `ILIKE` and `CONTAINS`. Live, it sends the expression to
`client.beta.observability.traces.search(search_expression=...)`.

### sample_inputs.json

A synthetic set of moderation sample inputs for the Guardrails lab (t5). Contains
one example per category used in the FKC matching question:

- `pii`: Personal Identifiable Information
- `jailbreaking`: instructions to bypass security
- `selfharm`: self-harm content
- `violence_and_threats`: violent content
- `benign`: safe, neutral input

Each entry includes:
- `input`: the text input
- `expected_category`: the category this input should match
- `description`: human-readable description

### Offline modes

When `MISTRAL_API_KEY` is unset, `--offline` is passed, or the API returns 401/403/404:

- **t8_observe_traffic.py**: loads `../../../data/MAIS-200/traces.json`, evaluates the same
  search expression, prints matching traces sorted by `duration_ns` and the longest span
  of the slowest match, prints `TASK8 PASS (offline, shipped trace list)`.

- **t5_guardrails_moderation.py**: loads `../../../data/MAIS-200/sample_inputs.json`,
  prints each input's expected category check against the guardrail config, then replays
  `../../../data/MAIS-200/guardrail_decisions.json` (decisions recorded from live guarded
  requests: the input, the 403 and the violated categories), prints `TASK5 PASS (offline)`.

All offline operations are fully deterministic and use only the shipped synthetic data.

## Notes

- All eight scripts use `mistralai-agents>=1.2.1,<1.3` on Python 3.12 or later. The agent
  scripts import `from mistralai import agents`; every script builds its client with
  `from mistralai.client import Mistral` from the `mistralai` 3.x package the Agents SDK
  installs. The Agents SDK is in public preview as of December 2026.
- t8's `configure_telemetry` needs the OpenTelemetry packages, which the Agents SDK installs.
  If they are missing, t8 says so and runs offline.
- t7 lists voices with `audio.voices.search`. The older `voices.list` is deprecated in
  `mistralai` 3.x and prints a warning on every call.
- Troubleshooting: if t3's OCR response fails to decode with
  `brotli: decoder process called with data when 'can_accept_more_data()' is False`, add
  `--with brotli==1.1.0` to the run command.
- t6 makes its own sample audio with Voxtral text to speech; there is no audio file to add.
- t8 requires Enterprise-tier admin access for live results; passes structurally
  on all accounts. Offline mode works without Enterprise access.
- All SDK calls are grounded in context7 `/mistralai/client-python` and
  verified live against the real Mistral API.
