# Contract Review Assistant (P-200)

A Partner Academy project. You build an assistant that reads a fictional client's supplier contracts with Document AI, reviews each one against the client's playbook held in a Mistral Studio library, looks up each supplier with a token kept out of code, traces every review, and routes each contract by the client's policy with an audit record behind it.

The guide course in Partner Academy holds the brief, the setup steps and the Final Project Check. This folder holds the notebook and everything it needs.

All data here is synthetic. Kesterwold Group, its suppliers, its contracts and its playbook are fictional, and the playbook isn't legal guidance. Checked with `mistralai==3.8.0` as of December 2026.

## What you need

- A sandbox organization on an Enterprise plan (traces need it), with the Developer role and Workspace Admin or Observability Viewer in its workspace.
- An API key for that workspace.
- Python 3.11 or later, and Jupyter (installed below), or a Google Colab account.

The notebook makes paid calls to the live Mistral API in your workspace.

## Set up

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

## Run it

```bash
uv run jupyter lab                    # or: jupyter lab, in the activated environment
```

Open `project.ipynb` and run the cells in order. Each part ends with a checkpoint cell that prints a code (C1, C2, C3); you enter the three codes in the guide course's Final Project Check.

In Colab, open `project.ipynb` from this folder, add `MISTRAL_API_KEY` in Colab's Secrets panel, and run the first cell.

## Before you enter your codes

Run the whole notebook again from a fresh kernel, or let a script do it for you:

```bash
uv run python verify/run_checkpoint.py 3        # runs the saved notebook top to bottom, prints the C3 code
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
| `data/` | The contracts, the worked example, the playbook and the supplier register |
| `verify/` | The fresh-run script and the Part 3 shape check |
| `out/` | Written by the notebook; not in git |
