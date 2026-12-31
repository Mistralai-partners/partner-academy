# Contract Review Assistant (P-200)

A Partner Academy project. You build an assistant that reads a fictional client's supplier contracts with Document AI, reviews each one against the client's playbook held in a Mistral Studio library, looks up each supplier with a token kept out of code, traces every review, and routes each contract by the client's policy with an audit record behind it.

The guide course in Partner Academy holds the brief, the setup steps and the Final Project Check. This folder holds the notebook and everything it needs.

All data here is synthetic. Kesterwold Group, its suppliers, its contracts and its playbook are fictional, and the playbook isn't legal guidance. Checked with `mistralai==3.8.0` as of December 2026.

**A teaching prototype, not a production service.** Some parts are simplified on purpose:

- The supplier register is a local stub. The setup command generates a random value that stands in for an issuer-provided token, and the stub checks its shape only: no network call, no issuer verification, no real authentication.
- The supplier lookup goes through the model, as a tool it calls, not as a direct call from your code.
- The reviewed batch Part 3 routes, and its trace IDs, are synthetic fixtures.
- Every route is a proposal for a person to review. This isn't a legal workflow you can run unattended.

## What you need

- A sandbox organization on an Enterprise plan (traces need it), with the Developer role and Workspace Admin or Observability Viewer in its workspace.
- An API key for that workspace.
- Python 3.11 or later, and Jupyter (installed below), or a Google Colab account.

The notebook makes paid calls to the live Mistral API in your workspace.

## Set up

Read **1. The brief** and **2. The architecture** at the top of `project.ipynb` before you set anything up. Then pick one track, your own machine or Colab, and follow only its steps.

### On your own machine

```bash
git clone --depth 1 https://github.com/Mistralai-partners/partner-academy.git
cd partner-academy/labs/projects/P-200
uv sync --extra notebook
cp .env.example .env                  # then paste your API key after MISTRAL_API_KEY=
uv run python -m src.setup_token      # writes CRA_REGISTRY_TOKEN to .env, never prints it
```

Without `uv`:

```bash
python3 -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt jupyterlab
cp .env.example .env
python -m src.setup_token
```

`python -m src.setup_token --enter` lets you paste a token you already have, with the input hidden. `--replace` overwrites a token that's already in `.env`.

Then create the workspace secret in the console: open Studio › Secrets Manager (https://console.mistral.ai/secrets), select `Create secrets`, name it `cra_registry_token`, and paste the value of `CRA_REGISTRY_TOKEN` from your `.env`. You need the Developer role.

Never paste the token into a notebook cell, a prompt or a commit. `.env` is in `.gitignore`.

### In Colab

Open `project.ipynb` from this folder in Colab and add `MISTRAL_API_KEY` in Colab's Secrets panel. After the brief and the architecture, run the Colab setup cell: it clones the project, installs the dependencies and writes the register token to `.env`. Skip the local steps above. Copying `.env.example` again would overwrite that `.env`, and the token with it. Then create the workspace secret as above, with the token from `.env` (open it in Colab's file browser).

## Run it

```bash
uv run jupyter lab                    # or: jupyter lab, in the activated environment
```

Open `project.ipynb` and run the cells in order. Each part ends with a checkpoint cell that prints a code (C1, C2, C3); you enter the three codes in the guide course's Final Project Check.

## Supplier outcomes in Part 3

Each saved review carries the outcome of its supplier lookup. `not_found` and `unknown` are different outcomes:

| Saved outcome | Meaning | Route |
|---|---|---|
| `low`, `medium` | The register returned a known tier | Continue; approve only if no earlier step applies |
| `high` | The register returned a high tier | `legal`, `SUPPLIER_RISK`, after the rule steps |
| `not_found` | The lookup finished; the register doesn't know the supplier | `legal`, `UNKNOWN_SUPPLIER`, after the rule steps |
| `denied` | The token was missing or malformed | `legal`, `INCOMPLETE`, at step 1 |
| `unknown`, missing or anything else | No answer: no call, an error or an unexpected result | `legal`, `INCOMPLETE`, at step 1 |

## Before you enter your codes

Each checkpoint code is computed from that part's manifest, a short record of its results, and the project salt. The same manifest always gives the same code. The pinned versions and the seed reduce variation between runs; they don't make a model's answers identical.

Run the whole notebook again from a fresh kernel, or let a script do it for you:

```bash
uv run python verify/run_checkpoint.py 3        # runs the saved notebook top to bottom, prints the C3 code
uv run python verify/run_checkpoint.py 3 --offline   # Part 3 only, on the reviewed batch: no key, no API call
uv run python -m verify.check_part3             # shape check of the Part 3 files
```

`run_checkpoint.py 1` and `run_checkpoint.py 2` stop after Part 1 or Part 2. The shape check never says whether a route is right.

## What's in here

| Path | What |
|---|---|
| `project.ipynb` | The project: Part 1 (given), Part 2 (six gaps), Part 3 (yours) |
| `config.yaml` | Pinned model IDs, the seed, paths |
| `src/` | Helpers the notebook imports: extraction, the playbook, the register stub, tracing, checkpoint codes, the token setup |
| `src/generate.py` | How the synthetic data was made (templates and a fixed seed). `python -m src.generate --check` confirms the files in `data/` match it |
| `data/` | The contracts, the worked example, the playbook, the supplier register and the reviewed batch Part 3 routes (`data/reviewed-batch/`) |
| `verify/` | The fresh-run script and the Part 3 shape check |
| `out/` | Written by the notebook; not in git |
