import json
import sqlite3
from dataclasses import replace

import pytest

from scripts import evaluate_phase2_qa as runner
from scripts.phase2_budget import preflight
from src.config import Settings
from src.model_budget import BudgetExceeded, ModelBudget
from src.research_agent import tool_schemas


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "预算 #1", model_input_usd_per_million=1,
                    model_output_usd_per_million=2, model_max_cost_usd=1,
                    model_max_output_tokens=100, model_max_calls=100, model_max_reserved_tokens=1000000)


CASES = [{"id": "one"}, {"id": "two"}]
DIRECT = ["direct_llm"]


def test_planning_counts_agent_rounds_and_retries(settings):
    ModelBudget(settings)
    result = preflight(settings, CASES, runner.VARIANTS, 200)
    assert result["plan"]["attempts"] == 80
    assert result["per_case"]["without_agent_planning"]["attempts"] == 2
    assert result["per_case"]["without_version"]["attempts"] == 8
    assert result["complete_cases_within_plan"] == 2
    assert result["plan"]["actual_cost_usd"] is result["plan"]["actual_usage"] is None
    assert result["fits_estimate"]
    alternate = replace(settings, agent_max_rounds=2, model_max_attempts=3)
    assert preflight(alternate, CASES, runner.VARIANTS, 200)["plan"]["attempts"] == 72


@pytest.mark.parametrize("agent", [True, False])
def test_reservation_parity_and_read_only_failed_history(settings, agent):
    ledger = ModelBudget(settings)
    body = {"messages": [{"role": "user", "content": "跨篇对比"}]}
    if agent:
        body["tools"] = tool_schemas(False)
    ledger.finish(ledger.reserve(body), "failed")
    size = len(json.dumps(body["messages"], ensure_ascii=False).encode())
    before = ledger.path.read_bytes()
    result = preflight(settings, CASES, ["proposed_agent" if agent else "direct_llm"], size)
    assert ledger.path.read_bytes() == before
    assert result["used"]["attempts"] == 1
    assert result["remaining_before_plan"]["attempts"] == 99
    attempt, = result["per_case"].values()
    assert result["used"]["reserved_tokens"] == attempt["tokens_per_attempt"]
    assert result["used"]["reserved_usd"] == attempt["usd_per_attempt"]


@pytest.mark.parametrize("limit,reason", [
    ({"model_max_calls": 3}, "attempt_limit"),
    ({"model_max_reserved_tokens": 990}, "token_limit"),
    ({"model_max_cost_usd": 0.00129}, "usd_limit"),
])
def test_only_whole_cases_fit(settings, limit, reason):
    # 100 message bytes + 2 tools bytes + 128 overhead + 100 output, two attempts per case.
    ModelBudget(settings)
    result = preflight(replace(settings, **limit), CASES, DIRECT, 100)
    assert result["complete_cases_within_plan"] == 1
    assert result["blockers"] == [reason]
    assert not result["fits_estimate"]


def test_exact_limit_and_less_than_one_round(settings):
    s = replace(settings, model_max_calls=2, model_max_reserved_tokens=660, model_max_cost_usd=.00086)
    ledger = ModelBudget(s)
    assert preflight(s, CASES[:1], DIRECT, 100)["fits_estimate"]
    body = {"messages": ["x" * 96]}
    ledger.reserve(body)
    result = preflight(s, CASES[:1], DIRECT, 100)
    assert result["complete_cases_within_plan"] == 0
    assert set(result["blockers"]) == {"attempt_limit", "token_limit", "usd_limit"}
    ledger.reserve(body)
    with pytest.raises(BudgetExceeded):
        ledger.reserve(body)


def test_unknown_prices_history_and_explicit_free(settings):
    unknown = replace(settings, model_max_cost_usd=0, model_input_usd_per_million=None)
    ledger = ModelBudget(unknown)
    result = preflight(unknown, CASES, DIRECT, 100)
    assert result["plan"]["reserved_usd"] is None and "unknown_pricing" in result["blockers"]
    free = replace(settings, model_input_usd_per_million=0, model_output_usd_per_million=0)
    assert preflight(free, CASES, DIRECT, 100)["plan"]["reserved_usd"] == 0
    ledger.reserve({})
    result = preflight(settings, CASES, DIRECT, 100)
    assert result["used"]["reserved_usd"] is result["remaining_before_plan"]["reserved_usd"] is None
    assert result["blockers"] == ["unknown_history_cost"]


@pytest.mark.parametrize("changes", [{"model_input_usd_per_million": -1}, {"model_max_cost_usd": float("nan")},
                                      {"model_max_attempts": 4}, {"agent_max_rounds": 0}])
def test_bad_config(settings, changes):
    with pytest.raises(ValueError):
        preflight(replace(settings, **changes), CASES, DIRECT)


def test_cli_never_loads_corpus_creates_ledger_or_runs_model(settings, monkeypatch, capsys):
    monkeypatch.setattr(runner, "Settings", lambda: replace(settings, model_enabled=True))
    monkeypatch.setattr(runner, "execute_case", lambda *args: pytest.fail("unexpected inference"))
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: pytest.fail("unexpected library access"))
    assert runner.main(["--preflight", "--split", "frozen_test_proposal", "--limit", "18"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert len(result["case_ids"]) == 12 and result["plan"]["attempts"] == 480
    assert "ledger_missing" in result["blockers"] and result["used"] is None
    assert {"attempt_limit", "token_limit", "usd_limit"} <= set(result["blockers"])
    assert not settings.data_dir.exists()
    ModelBudget(settings)
    assert runner.main(["--preflight", "--variants", "direct_llm", "--message-bytes", "100"]) == 0
    assert json.loads(capsys.readouterr().out)["plan"]["reserved_tokens"] == 660


def test_agent_schema_must_fit_even_with_tiny_scenario(settings):
    ModelBudget(settings)
    result = preflight(replace(settings, model_max_context_chars=512), CASES, ["proposed_agent"], 10)
    assert "tool_schema_exceeds_context" in result["blockers"]


@pytest.mark.parametrize("argv", [["--preflight", "--execute-models"], ["--message-bytes", "1"],
                                  ["--preflight", "--message-bytes", "0"],
                                  ["--preflight", "--variants", "direct_llm", "direct_llm"]])
def test_invalid_cli_combinations(argv):
    with pytest.raises(SystemExit) as exc:
        runner.main(argv)
    assert exc.value.code == 2


def test_no_schema_migration(settings):
    settings.data_dir.mkdir()
    path = settings.data_dir / "model_budget.sqlite3"
    path.write_bytes(b"not sqlite")
    with pytest.raises(sqlite3.DatabaseError):
        preflight(settings, CASES, DIRECT)
    assert path.read_bytes() == b"not sqlite"
