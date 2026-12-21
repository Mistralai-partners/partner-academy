"""Offline checks for the Lesson 10 scripts (no network, no API key needed).

They run under the L10 pins: Python 3.12, the course pin mistralai-agents>=1.2.1,<1.3 (mistralai 3.12.0), mistralai-evaluations==0.11.6,
jinja2 and python-dotenv (verify.py's second stage). Without those packages, the checks
that need them are skipped. Every request the SDK could send is blocked: the Judge's model
call is replaced by a stand-in that returns fixed labels.
"""

import asyncio
import json
import re
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("dotenv")
pytest.importorskip("mistralai.client")

HERE = Path(__file__).resolve().parents[1]
DATA = HERE.parents[3] / "data" / "MAIS-300"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise RuntimeError("network blocked in the offline checks")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def _jsonl(name):
    path = DATA / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- Data ------------------------------------------------------------------------
def test_labelled_data_shape_and_traps():
    rows = _jsonl("l10_labelled_replies.jsonl")
    assert len(rows) == 20
    assert {r["label"] for r in rows} == {"pass", "fail"}
    assert sum(r["label"] == "fail" for r in rows) == 8
    assert sum(r["ambiguous"] for r in rows) == 2
    cases = {r["case"] for r in rows}
    assert {"short_correct", "polite_wrong_window", "unanswered", "ambiguous"} <= cases
    assert len({r["id"] for r in rows}) == 20


def test_traffic_data():
    rows = _jsonl("l10_traffic.jsonl")
    assert len(rows) == 12
    assert all(re.search(r"\d+ days ago", r["question"]) for r in rows)


# --- l10_live.py (mistralai 3.12.0) -----------------------------------------------
def test_live_eval_request_matches_the_sdk_models():
    import l10_live
    from mistralai.client import models

    selector = models.PipelineConfigSelector.model_validate(
        {"source_kind": "span", "filter": l10_live.FILTER}
    )
    assert selector.model_dump(by_alias=True)["filter"] == l10_live.FILTER
    ref = models.LlmJudgeReference.model_validate(
        {
            "slug": "refund-policy-judge-1a2b3c4d",
            "mapping": {"question": "input_messages", "reply": "output_messages"},
            "sampling": l10_live.SAMPLING,
        }
    )
    assert ref.sampling.percentage == 20
    # Filter keys are raw OpenTelemetry attribute names, no span fields.
    assert "gen_ai.request.model" in l10_live.FILTER
    for field in ("duration", "status", "span_name"):
        assert field not in l10_live.FILTER


def test_go_live_and_read_results_call_shapes(monkeypatch):
    import l10_live

    calls = {}
    cfg = SimpleNamespace(
        slug="refund-policy-judge-1a2b3c4d-7b04d1aa", scorer_version=1
    )

    def create_pipeline(**kw):
        calls["create_pipeline"] = kw
        return SimpleNamespace(id="pl_1", pipeline_configs=[cfg])

    def search_span_evaluations(**kw):
        calls["search"] = kw
        return SimpleNamespace(span_evaluations=SimpleNamespace(results=None))

    fake = SimpleNamespace(
        beta=SimpleNamespace(
            observability=SimpleNamespace(
                evaluations=SimpleNamespace(create_pipeline=create_pipeline),
                spans=SimpleNamespace(search_span_evaluations=search_span_evaluations),
            )
        )
    )
    monkeypatch.setattr(l10_live, "client", fake)
    live, got = l10_live.go_live("refund-policy-judge-1a2b3c4d")
    kw = calls["create_pipeline"]
    assert kw["definitions"][0]["slug"] == "refund-policy-judge-1a2b3c4d"
    assert kw["definitions"][0]["sampling"] == {
        "type": "probabilistic",
        "percentage": 20,
    }
    assert got is cfg

    assert l10_live.read_results(cfg.slug) == []
    expr = calls["search"]["search_expression"]
    assert expr == "evaluation_name = 'judge:refund-policy-judge-1a2b3c4d-7b04d1aa'"
    window = calls["search"]["to"] - calls["search"]["from_"]
    assert window.total_seconds() == 24 * 3600  # within the 750-hour cap


def test_decide_counts_labels_and_fail_share(capsys):
    import l10_live

    rows = [
        SimpleNamespace(score_label=label, trace_id=f"t{i}", explanation="why")
        for i, label in enumerate(["pass", "fail", "pass", "fail"])
    ]
    assert l10_live.decide(rows) == 0.5
    out = capsys.readouterr().out
    assert "fail share 50%" in out and "t1 why" in out and "t3 why" in out
    assert l10_live.decide([]) == 0.0


# --- l10_send_traffic.py ---------------------------------------------------------
def test_traffic_helper_builds_chat_messages():
    import l10_send_traffic

    questions = l10_send_traffic.load_questions()
    assert len(questions) == 12
    msgs = l10_send_traffic.messages_for(questions[0])
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "day" not in l10_send_traffic.ASSISTANT_PROMPT  # it doesn't know the policy


# --- l10_validate.py (Evaluation SDK, Python 3.12) -------------------------------
@pytest.fixture
def validate_module():
    pytest.importorskip("mistralai.evaluations")
    pytest.importorskip("jinja2")
    import l10_validate

    return l10_validate


def test_judge_config_matches_the_sdk_model(validate_module):
    from jinja2 import Environment, meta
    from mistralai.client import models

    v = validate_module
    config = {
        "model": "mistral-small-latest",
        "prompt_template": v.JUDGE_PROMPT,
        "output_spec": {"type": "categorical", "labels": ["pass", "fail"]},
        "params": {"temperature": 0, "random_seed": 42},
    }
    models.LlmJudgeConfig.model_validate(config)
    variables = meta.find_undeclared_variables(Environment().parse(v.JUDGE_PROMPT))
    assert variables == {"question", "reply"}  # the live eval maps exactly these


def test_loader_drops_the_ambiguous_records(validate_module):
    records = validate_module.load_labelled()
    assert len(records) == 18
    assert not any(r["ambiguous"] for r in records)


def test_offline_validation_run_with_a_stand_in_model(validate_module, monkeypatch):
    v = validate_module
    records = v.load_labelled()
    # Stand-in model: agrees with the human label except on two "fail" records.
    flip = {r["reply"] for r in records if r["label"] == "fail"}
    flip = set(sorted(flip)[:2])
    seen_prompts = []

    async def fake_parse_async(**kw):
        prompt = kw["messages"][0]["content"]
        seen_prompts.append(prompt)
        rec = next(r for r in records if f"Reply: {r['reply']}" in prompt)
        label = "pass" if rec["reply"] in flip else rec["label"]
        parsed = v.Verdict(label=label, reason="stand-in")
        msg = SimpleNamespace(parsed=parsed)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    monkeypatch.setattr(v.client.chat, "parse_async", fake_parse_async)
    dataset = [
        {"question": r["question"], "reply": r["reply"], "expected": r["label"]}
        for r in records
    ]
    run, values, passed = asyncio.run(v.validate(dataset, local=True))

    assert len(seen_prompts) == 18
    assert all("{{" not in p for p in seen_prompts)  # the template rendered
    assert run.passed is None  # Studio's verdict: not set on a local run
    assert values["precision"] == 1.0
    assert values["recall"] == pytest.approx(6 / 8)
    assert values["f1"] == pytest.approx(2 * 0.75 / 1.75)
    assert passed is True  # f1 0.857 meets the 0.8 goal
    misses = v.disagreements(run, v.load_labelled())
    assert len(misses) == 2
    assert all(m["expected"] == "fail" and m["predicted"] == "pass" for m in misses)


def test_goal_verdict_when_recall_is_low(validate_module):
    # Lesson check: precision 0.90, recall 0.45 gives f1 0.60, under the 0.8 goal.
    f1 = 2 * 0.90 * 0.45 / (0.90 + 0.45)
    assert round(f1, 2) == 0.6
    assert validate_module.F1_GOAL.evaluate(f1) is False
