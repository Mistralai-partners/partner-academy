#!/usr/bin/env python
"""Lesson 10, steps 1 to 3: build a labelled Dataset, define the Judge, validate it.

Ostmere changed its refund policy. Before a Judge rates live billing replies, you check
its labels against 18 replies a person labelled: precision, recall and F1 on "fail",
with a goal of F1 >= 0.8.

Full run (Enterprise organization, user API key): creates the Dataset and the Judge in
Studio, runs the offline evaluation on the Dataset and saves the run in Studio.

    uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with 'mistralai-evaluations==0.11.6' --with jinja2 --with python-dotenv \
      python l10_validate.py

Local run (any plan): same command with --local. No Dataset and no Judge are created;
the records go to the run as a list with local=True, and nothing is sent to Studio.
Only the Judge's chat calls reach the API (one per record).

Python 3.12 or later and the Evaluation SDK (mistralai-evaluations) are needed for this
script only: the base mistralai client reads evaluation runs but has no call that creates one.
jinja2 renders the Judge's prompt template; neither package installs it.

The data is synthetic (data/MAIS-300/l10_labelled_replies.jsonl, fixed seed, CC0).
"""

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Literal

import structlog
from dotenv import load_dotenv
from jinja2 import Template
from mistralai.evaluations import (
    Dataset,
    Evaluation,
    Evaluator,
    Goal,
    Mistral,
    Project,
    Score,
    ScorerContext,
    Statistic,
    TaskContext,
)
from pydantic import BaseModel

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "data" / "MAIS-300"
STATE = (
    HERE / "l10_resources.json"
)  # what this lab created, for l10_live.py and clean-up

load_dotenv(HERE / ".env")  # this folder's .env only, never a parent folder's
# The Evaluation SDK logs every record at debug level; keep the run output readable.
structlog.configure(
    wrapper_class=structlog.make_filtering_bound_logger(logging.WARNING)
)
client = Mistral(api_key=os.environ.get("MISTRAL_API_KEY") or "not-set")

JUDGE_NAME = "Refund policy judge 2026-12"
JUDGE_PROMPT = (
    "You check billing replies against Ostmere's refund policy: a refund within "
    "30 days, store credit from day 31 to 60, nothing after day 60.\n"
    "Label fail if the reply states a wrong window, promises a refund the policy "
    "does not allow, or leaves the refund question unanswered. "
    "Brevity alone is never a failure.\n"
    "Label pass otherwise. Give a one-sentence reason.\n\n"
    "Question: {{ question }}\nReply: {{ reply }}"
)
POSITIVE = "fail"  # the label whose misses cost Ostmere most
F1_GOAL = Goal.gte(0.8)


class Verdict(BaseModel):
    label: Literal["pass", "fail"]
    reason: str


def load_labelled():
    """The labelled replies, minus the records flagged ambiguous."""
    path = DATA / "l10_labelled_replies.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [r for r in rows if not r["ambiguous"]]


# Step 1: build the labelled Dataset (mistralai 3.12.0)
def build_dataset(records):
    ds = client.beta.observability.datasets.create(
        name="billing_refund_labels_2026_12",
        description="Billing replies labelled pass/fail by hand, December refund policy",
    )
    for rec in records:
        client.beta.observability.datasets.create_record(
            dataset_id=ds.id,
            payload={
                "question": rec["question"],
                "reply": rec["reply"],
                "expected": rec["label"],
            },
            properties={"split": "validation"},
        )
    return ds


# Step 2: define the Judge (mistralai 3.12.0)
def create_judge():
    judge = client.beta.observability.evaluations.scorers.create(
        name=JUDGE_NAME,
        kind="llm_judge",
        config={
            "model": "mistral-small-latest",
            "prompt_template": JUDGE_PROMPT,
            "output_spec": {"type": "categorical", "labels": ["pass", "fail"]},
            "params": {"temperature": 0, "random_seed": 42},
        },
    )
    print("Judge:", judge.slug, judge.latest_version.variables)
    return judge


def find_judge():
    """Creating a Judge isn't idempotent: reuse the one an earlier run created."""
    page = client.beta.observability.evaluations.scorers.list(
        q=JUDGE_NAME, created_by_me=True
    )
    for summary in page.scorers.results or []:
        if summary.name == JUDGE_NAME:
            judge = client.beta.observability.evaluations.scorers.get(
                scorer_slug=summary.slug
            )
            print("Judge (reused):", judge.slug, judge.latest_version.variables)
            return judge
    return None


# Step 3: validate the Judge on the Dataset (Evaluation SDK)
def task(ctx: TaskContext) -> str:
    # The reply is fixed: you are testing the Judge, not the assistant.
    return ctx.input_record["reply"]


async def refund_judge(ctx: ScorerContext) -> Score:
    prompt = Template(JUDGE_PROMPT).render(
        question=ctx.input_record["question"], reply=ctx.output
    )
    out = await client.chat.parse_async(
        model="mistral-small-latest",
        temperature=0,
        random_seed=42,
        messages=[{"role": "user", "content": prompt}],
        response_format=Verdict,
    )
    v = out.choices[0].message.parsed
    return Score(
        value=v.label,
        rationale=v.reason,
        metadata={"expected": ctx.input_record["expected"]},
    )


async def validate(dataset, local):
    run = await client.evaluation.run(
        project=Project(name="Ostmere billing"),
        evaluation=Evaluation(name="Refund judge validation"),
        dataset=dataset,  # Dataset(id=ds.id) in Studio; the record list with --local
        task=task,
        evaluators=[
            Evaluator(
                name="refund_judge",
                scorer=refund_judge,
                statistics=[
                    Statistic.f1(positive_label=POSITIVE, goal=F1_GOAL),
                    Statistic.precision(positive_label=POSITIVE),
                    Statistic.recall(positive_label=POSITIVE),
                ],
            )
        ],
        local=local,
    )
    stats = run.statistics["refund_judge"]
    values = {v.id: v.value for v in stats.values}  # f1, precision, recall
    print({k: round(x, 2) for k, x in values.items()}, stats.confusion_matrix)
    passed = run.passed if run.passed is not None else F1_GOAL.evaluate(values["f1"])
    print("passed:", passed)  # run.passed is Studio's verdict: None on a local run
    return run, values, passed


def disagreements(run, records):
    """Each record where the Judge's label differs from the human label."""
    by_text = {(r["question"], r["reply"]): r["id"] for r in records}
    rows = []
    for rec in run.output_records:
        score = rec.generations[0].scores["refund_judge"][0]
        expected = rec.input_record["expected"]
        if score.value != expected:
            key = (rec.input_record["question"], rec.input_record["reply"])
            rows.append(
                {
                    "id": by_text.get(key, "?"),
                    "expected": expected,
                    "predicted": score.value,
                    "reason": score.rationale,
                }
            )
    return sorted(rows, key=lambda r: r["id"])


def record_run(run, values, passed, misses, local):
    """Maintainers: save this run's results as the shipped output in data/MAIS-300/."""
    stats = run.statistics["refund_judge"]
    out = {
        "mode": "local" if local else "studio",
        "judge_model": "mistral-small-latest",
        "records": stats.count,
        "statistics": values,
        "goal": "f1 >= 0.8",
        "passed": passed,
        "confusion_matrix": {
            "labels": stats.confusion_matrix.labels,
            "matrix": stats.confusion_matrix.matrix,
        },
        "disagreements": misses,
    }
    path = DATA / "l10_validation_run.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("Recorded", path.name)


def save_state(**items):
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state.update(items)
    STATE.write_text(json.dumps(state, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--local",
        action="store_true",
        help="run locally on the record list (any plan); nothing goes to Studio",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="maintainers: write the results to data/MAIS-300/l10_validation_run.json",
    )
    args = parser.parse_args()
    if not os.environ.get("MISTRAL_API_KEY"):
        sys.exit("MISTRAL_API_KEY is not set: put it in app/.env (see .env.example).")

    records = load_labelled()
    print(f"Labelled replies: {len(records)} (ambiguous records dropped)")
    if args.local:
        dataset = [
            {"question": r["question"], "reply": r["reply"], "expected": r["label"]}
            for r in records
        ]
    else:
        ds = build_dataset(records)
        print("Dataset:", ds.id, f"({len(records)} records)")
        judge = find_judge() or create_judge()
        save_state(dataset_id=ds.id, judge_slug=judge.slug, judge_name=JUDGE_NAME)
        dataset = Dataset(id=ds.id)

    run, values, passed = asyncio.run(validate(dataset, args.local))
    if run.run_id:
        print("Run:", run.run_id, run.run_url or "")
        save_state(run_id=run.run_id)
    misses = disagreements(run, records)
    print(f"Disagreements with the human labels: {len(misses)}")
    for m in misses:
        print(
            f"  {m['id']} expected {m['expected']}, Judge said {m['predicted']}: {m['reason']}"
        )
    if args.record:
        record_run(run, values, passed, misses, args.local)
    print("L10_VALIDATE PASS" if passed else "L10_VALIDATE GOAL NOT MET")


if __name__ == "__main__":
    main()
