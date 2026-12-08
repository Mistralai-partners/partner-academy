<!-- course-ref -->
**Course:** Mistral Studio Advanced (MAIS-300)

# MAIS-300 Lab - Mistral Studio Advanced

> **Before you start:** see the repository root `README.md` -> **Running the labs**
> for prerequisites (uv, Python, `MISTRAL_API_KEY`, required models), the pinned
> SDK versions, and a troubleshooting table.

Working reference code for **Mistral Studio Advanced (MAIS-300)**, the L300
(Evaluate) tier. A Python package (`mais/`) with five fixed production bugs you
read, trace, and understand. This is **working code you read and run**, not a
broken starter you repair.

The `mais/` package contains the fixed implementations:

- `app/mais/streaming.py` - streaming event fold (accumulates all deltas,
  terminates on error, records tool calls).
- `app/mais/concurrency.py` - retry policy (exponential backoff, transient-only).
- `app/mais/rag.py` - RAG chunking with overlap + cosine similarity retrieval.
- `app/mais/entries.py` - restart from the correct conversation entry.
- `app/mais/embedding_cost.py` - embedding storage cost by quantization type.
- `app/tests/test_lab.py` - offline test suite (uses real SDK types, no network).
- `app/live_*.py` - optional live-API scripts that prove the same code paths.

Lesson 10 has its own scripts, which you read and run:

- `app/l10_validate.py` - builds a labelled Dataset, defines the Judge, and validates
  it with an offline evaluation (precision, recall and F1 on `fail`, goal F1 >= 0.8).
- `app/l10_live.py` - creates a live eval on billing replies, reads the span
  evaluations, and prints the label counts, fail share and failing trace IDs.
  `--clean-up` deletes the live eval and the Dataset afterwards.
- `app/l10_send_traffic.py` - plays Ostmere's billing assistant with telemetry on, so
  the live eval has spans to score.
- `app/tests/test_l10.py` - offline checks for the three scripts.

## Get the lab files

```bash
git clone https://github.com/Mistralai-partners/partner-academy.git
cd partner-academy/labs/mais/MAIS-300/app
```

Set `MISTRAL_API_KEY` in your environment, or copy `.env.example` to `.env` in this
`app/` folder and put your key there, for the optional live scripts. The scripts read only this folder's `.env`, never one
in a parent folder. Already cloned the repo for another lab? Just `cd` into this folder instead.

## Read it, run it, check it

```bash
# 1. Read the fixed code in mais/ (start with streaming.py), then run the suite:
uv run --no-project --with 'mistralai==3.8.0' --with pytest \
  python -m pytest tests -q

# 2. Confirm the end state (offline, no API key needed):
python3 verify.py                        # RESULT: PASS
```

## Lesson 10: evaluation lab

**Access.** For Lesson 10 only: an Enterprise organization, the Workspace Admin or
Observability Viewer role, and a user API key (service account keys can't create live
evals). Without that access, run the validation locally (`--local`, any plan), compare
it with the recorded Studio validation run in `data/MAIS-300/l10_validation_run.json`, and
read the live steps (`l10_live.py`, `l10_send_traffic.py`) as code. Lesson 10 is never
needed for the Final's Part 3.

**Second pin (Lesson 10 only).** `l10_validate.py` needs Python 3.12 or later and the
Evaluation SDK, `mistralai-evaluations==0.11.6`, next to `mistralai==3.8.0`:
`mistralai==3.8.0` reads evaluation runs but has no call that creates one. It also needs
`jinja2`, which neither package installs. Every other script stays on the course pin.

```bash
# 1. Validate the Judge (add --local to run without Studio on any plan):
uv run --no-project --python 3.12 --with 'mistralai==3.8.0' \
  --with 'mistralai-evaluations==0.11.6' --with jinja2 --with python-dotenv \
  python l10_validate.py

# 2. Create the live eval (it scores only spans that arrive after it exists):
uv run --no-project --with 'mistralai==3.8.0' --with python-dotenv python l10_live.py

# 3. Send billing traffic with telemetry on:
uv run --no-project --with 'mistralai[telemetry]==3.8.0' --with python-dotenv \
  python l10_send_traffic.py

# 4. Wait a few minutes, then read the results:
uv run --no-project --with 'mistralai==3.8.0' --with python-dotenv python l10_live.py

# 5. Clean up the live eval and the Dataset (Judges have no delete endpoint):
uv run --no-project --with 'mistralai==3.8.0' --with python-dotenv python l10_live.py --clean-up
```

`l10_validate.py` and `l10_live.py` keep the IDs of what they created in
`l10_resources.json` (gitignored), so a second run reuses the Judge and the live eval
instead of creating new ones. The data is synthetic: `data/MAIS-300/l10_*.jsonl`.

`verify.py` is offline and deterministic: it runs the test suite that exercises
every fixed bug using real SDK types without touching the network, then the Lesson 10
checks on Python 3.12 with `mistralai-evaluations==0.11.6`, with a stand-in for the
Judge's model. A green result never depends on a live model call.

## What it covers (course behaviors)

| Module | Bug fixed | Skill |
|---|---|---|
| streaming | fold only kept last delta | accumulate + terminate + record |
| concurrency | retried client errors (4xx) | transient-only + exponential backoff |
| rag | no chunk overlap + dot-product rank | overlap windows + cosine similarity |
| entries | picked wrong branch entry | occurrence-based entry selection |
| embedding_cost | wrong bytes-per-vector | float/int8/binary storage math |

## Notes

- This course uses `mistralai==3.8.0`. MAIS-200 runs on an earlier release; see the course
  Introduction's "Upgrading from MAIS-200" tip for what changes.
- Lesson 10's validation script adds a second pin, `mistralai-evaluations==0.11.6`, on
  Python 3.12 or later. No other script uses it.
- The test suite uses real `mistralai.client.models` event types (no mocks, no fakes).
- The `live_*.py` scripts are optional and need `MISTRAL_API_KEY`. The `l10_*.py` scripts
  need it too.
