"""Exercise QA configuration replay without access to the project library or network."""
import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from scripts import evaluate_phase2_qa as runner
from scripts import check_phase2_run as audit
from scripts import score_phase2_qa as score
from src.config import Settings
from src.model_budget import ModelBudget


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for directory in ("data", "experiments", "scripts", "src"):
        (tmp_path / directory).mkdir()
    for pattern in ("data/phase2_qa_tasks*.json", "scripts/*phase2*.py", "src/*.py"):
        for path in runner.ROOT.glob(pattern):
            shutil.copyfile(path, tmp_path / path.relative_to(runner.ROOT))
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    settings = Settings(data_dir=tmp_path / "private", model_name="example", model_enabled=True,
                        model_key="DO_NOT_SAVE", model_base_url="https://unused.invalid",
                        model_input_usd_per_million=1, model_output_usd_per_million=2,
                        agent_max_rounds=3, agent_max_tools=5)
    monkeypatch.setattr(runner, "Settings", lambda: settings)
    monkeypatch.setattr(runner, "execute_case", lambda *a: pytest.fail("unexpected model call"))
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: pytest.fail("unexpected corpus access"))
    return settings


SELECTION = ["--split", "frozen_test_proposal", "--limit", "2", "--variants", "proposed_agent", "direct_llm"]


def save_report(tmp_path, capsys, *options):
    assert runner.main(["--preflight", *SELECTION, *options]) == 1
    raw = capsys.readouterr().out
    assert "DO_NOT_SAVE" not in raw and "unused.invalid" not in raw and "private" not in raw
    path = tmp_path / "report.json"
    path.write_text(raw, encoding="utf-8-sig")
    return path


def test_scenario_replay_uses_saved_selection_and_does_not_write(tmp_path, sandbox, capsys):
    path = save_report(tmp_path, capsys, "--message-bytes", "4096")
    original = path.read_bytes()
    assert runner.main(["--verify-plan", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["plan_matches"] and not result["current_fits_estimate"]
    assert "ledger_missing" in result["current_blockers"]
    assert not sandbox.data_dir.exists() and not list((tmp_path / "experiments").iterdir())
    assert path.read_bytes() == original


def test_new_usage_is_not_configuration_drift(tmp_path, sandbox, capsys):
    ledger = ModelBudget(sandbox)
    path = save_report(tmp_path, capsys)
    ledger.reserve({})
    before = ledger.path.read_bytes()
    assert runner.main(["--verify-plan", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["plan_matches"] and "used" in result["changed_budget_state"]
    assert ledger.path.read_bytes() == before


@pytest.mark.parametrize("change,field", [
    ({"model_max_attempts": 1}, "assumptions"), ({"agent_max_tools": 4}, "assumptions"),
    ({"agent_max_rounds": 2}, "per_case"), ({"model_input_usd_per_million": 10}, "plan"),
    ({"model_max_calls": 21}, "limits"), ({"model_name": "other"}, "model_name"),
])
def test_changed_settings(tmp_path, sandbox, capsys, monkeypatch, change, field):
    path = save_report(tmp_path, capsys)
    monkeypatch.setattr(runner, "Settings", lambda: replace(sandbox, **change))
    assert runner.main(["--verify-plan", str(path)]) == 1
    assert field in json.loads(capsys.readouterr().out)["changed_plan_fields"]


def test_changed_source_and_order(tmp_path, sandbox, capsys):
    path = save_report(tmp_path, capsys)
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    report["variants"].reverse()
    path.write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "scripts/phase2_budget.py").write_text("# changed", encoding="utf-8")
    assert runner.main(["--verify-plan", str(path)]) == 1
    assert set(json.loads(capsys.readouterr().out)["changed_plan_fields"]) == {"selection_sha256", "source_hashes"}


def test_plan_matches_dry_run_and_preserves_record_order(tmp_path, sandbox, capsys, monkeypatch):
    path = save_report(tmp_path, capsys)
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: [])
    runner.main(SELECTION)
    folder = tmp_path / json.loads(capsys.readouterr().out)["folder"]
    config_path = folder / "config.json"
    config = json.loads(config_path.read_bytes())
    assert config["preflight"] == report
    assert "3模型轮/5工具" in config["fairness"]
    records = [json.loads(line) for line in (folder / "raw.jsonl").read_bytes().splitlines()]
    assert [r["record_id"] for r in records] == [c + ":" + v for c in report["case_ids"] for v in report["variants"]]
    assert all(r["status"].startswith("not_run") for r in records)
    assert runner.main(["--verify-plan", str(config_path)]) == 0
    capsys.readouterr()
    config["case_ids"].reverse()
    config_path.write_text(json.dumps(config), encoding="utf-8")
    assert runner.main(["--verify-plan", str(config_path)]) == 1
    assert json.loads(capsys.readouterr().out)["inconsistent_config_fields"] == ["case_ids"]


def test_snapshot_precedes_first_case(tmp_path, sandbox, monkeypatch):
    dataset = json.loads((tmp_path / "data/phase2_qa_tasks.json").read_bytes())
    names = {name for case in dataset["cases"] for name in case["papers"]}
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: [{"filename": n, "id": n} for n in names])
    def interrupt(*args):
        raise InterruptedError
    monkeypatch.setattr(runner, "execute_case", interrupt)
    with pytest.raises(InterruptedError):
        runner.main(["--execute-models", *SELECTION])
    config, = (tmp_path / "experiments").glob("*/config.json")
    assert json.loads(config.read_bytes())["preflight"]["plan"]["attempts"] == 16
    assert not (config.parent / "raw.jsonl").exists()


def test_single_round_passes_config_to_stub_client(monkeypatch):
    settings = Settings(model_enabled=False, model_max_attempts=1)

    class StubClient:
        def __init__(self, configured):
            assert configured is settings

        def complete(self, prompt, system):
            assert json.loads(prompt) == {"question": "example", "evidence": []}
            assert system == runner.BASE_SYSTEM
            return {"output": {"claims": []}, "model": "stub"}

    monkeypatch.setattr(runner, "ModelClient", StubClient)
    result = runner.execute_case({"question": "example"}, "direct_llm", [], settings)
    assert result["raw_result"]["model"] == "stub" and result["cost_usd"] is None


@pytest.mark.parametrize("flags", [[], ["--execute-models"], ["--preflight"], ["--limit", "2"], ["--message-bytes", "4"]])
def test_reject_legacy_or_conflicting_options(tmp_path, sandbox, flags):
    legacy = tmp_path / "config.json"
    legacy.write_bytes(b'{"split":"development"}')
    with pytest.raises(SystemExit) as exc:
        runner.main(["--verify-plan", str(legacy), *flags])
    assert exc.value.code == 2


def test_replay_checks_frozen_bytes(tmp_path, sandbox, capsys):
    path = save_report(tmp_path, capsys)
    (tmp_path / "data/phase2_qa_tasks.json").write_bytes(b"{}")
    with pytest.raises(SystemExit) as exc:
        runner.main(["--verify-plan", str(path)])
    assert exc.value.code == 2 and "冻结数据" in capsys.readouterr().err


@pytest.fixture
def dry_run(tmp_path, sandbox, capsys, monkeypatch):
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: [])
    monkeypatch.setattr(audit, "DATA", tmp_path / "data")
    runner.main(SELECTION)
    folder = tmp_path / json.loads(capsys.readouterr().out)["folder"]
    rows = [json.loads(line) for line in (folder / "raw.jsonl").read_bytes().splitlines()]
    return folder, rows


def write_rows(folder, rows):
    (folder / "raw.jsonl").write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in rows))


def test_record_check_is_read_only_and_distinguishes_not_run(dry_run, capsys):
    folder, rows = dry_run
    before = {p: p.read_bytes() for p in folder.iterdir()}
    assert audit.main([str(folder)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["run_complete"] and all(item["status"] == "verified" for item in result["outputs"].values())
    assert result["expected_records"] == result["lines"] == len(rows)
    assert result["status_counts"][audit.NOT_RUN] == 4
    assert result["status_counts"][audit.COMPLETED] == 0
    assert result["raw_sha256"] == hashlib.sha256(before[folder / "raw.jsonl"]).hexdigest()
    assert {p: p.read_bytes() for p in folder.iterdir()} == before


@pytest.mark.parametrize("index", [0, 1, -1])
def test_missing_record_does_not_shift_remaining_order(dry_run, index):
    folder, rows = dry_run
    removed = rows.pop(index)
    write_rows(folder, rows)
    result = audit.check_run(folder)
    assert result["missing"] == [removed["record_id"]] and not result["issues"]
    assert not result["records_complete"]
    assert not result["run_complete"]
    assert all(item["status"] == "skipped_invalid_records" for item in result["outputs"].values())


@pytest.mark.parametrize("field,value,reason", [
    ("record_id", "unplanned", "unexpected_record"), ("case_id", "other", "task_mismatch"),
    ("variant", "other", "task_mismatch"), ("question", "other", "task_mismatch"),
    ("status", audit.COMPLETED, "invalid_status_or_payload"), ("status", "unknown", "invalid_status_or_payload"),
    ("answer", {}, "invalid_status_or_payload"), ("at", None, "invalid_status_or_payload"),
])
def test_record_mismatch_reports_line_without_echoing_payload(dry_run, field, value, reason):
    folder, rows = dry_run
    rows[1][field] = value
    write_rows(folder, rows)
    result = audit.check_run(folder)
    issue, = result["issues"]
    assert issue["line"] == 2 and issue["reason"] == reason
    assert "other" not in json.dumps(result) and not result["records_complete"]


def test_duplicate_and_swapped_records(dry_run):
    folder, rows = dry_run
    write_rows(folder, [rows[1], rows[0], rows[1], *rows[2:]])
    result = audit.check_run(folder)
    assert [(i["line"], i["reason"]) for i in result["issues"]] == [(2, "out_of_order"), (3, "duplicate")]
    assert result["status_counts"][audit.NOT_RUN] == 4 and not result["missing"]


@pytest.mark.parametrize("suffix", [b'{"status":', b'{"a":1,"a":2}', b"\xff", b"\n", b"NaN"])
def test_corrupt_final_line_keeps_previous_records(dry_run, suffix, capsys):
    folder, rows = dry_run
    write_rows(folder, rows[:-1])
    with (folder / "raw.jsonl").open("ab") as stream:
        stream.write(suffix)
    assert audit.main([str(folder)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["issues"] == [{"reason": "invalid_json", "line": 4}]
    assert result["missing"] == [rows[-1]["record_id"]]


def test_config_without_raw_is_incomplete(dry_run):
    folder, rows = dry_run
    (folder / "raw.jsonl").unlink()
    result = audit.check_run(folder)
    assert result["missing"] == [r["record_id"] for r in rows] and result["raw_sha256"] is None
    assert result["issues"] == [{"reason": "raw_file_missing"}]


def test_synthetic_statuses_are_separate_and_fallback_cannot_count_as_completed(dry_run):
    folder, rows = dry_run
    path = folder / "config.json"
    config = json.loads(path.read_bytes())
    config["execute_requested"] = True
    path.write_text(json.dumps(config), encoding="utf-8")
    rows[0].update(status=audit.FALLBACK, raw_result={"mode": "extractive_fallback"}, latency_ms=1)
    rows[1].update(status=audit.COMPLETED, raw_result={"raw_output": {}, "evidence": [], "model": "stub"},
                   latency_ms=1, answer={}, usage=None, cost_usd=None)
    for row in rows[2:]:
        row.update(status=audit.FAILED, error="test only")
    write_rows(folder, rows)
    result = audit.check_run(folder)
    assert result["records_complete"]
    assert result["status_counts"] == {audit.FAILED: 2, audit.FALLBACK: 1, audit.COMPLETED: 1, audit.NOT_RUN: 0}
    rows[0].update(status=audit.COMPLETED, answer={}, usage=None, cost_usd=None)
    write_rows(folder, rows)
    assert not audit.check_run(folder)["records_complete"]
    rows[0]["raw_result"] = {"mode": "real_llm_native_tools", "synthesis": {}}
    write_rows(folder, rows)
    assert audit.check_run(folder)["records_complete"]
    rows[0]["answer"] = {"claims": ["different"]}
    write_rows(folder, rows)
    assert not audit.check_run(folder)["records_complete"]


def test_v1_status_checks_cover_runner_variants():
    assert audit.AGENTS == set(runner.AGENT_VARIANTS)
    assert audit.AGENTS | audit.SINGLE_ROUND == set(runner.VARIANTS)
    assert audit.AGENTS.isdisjoint(audit.SINGLE_ROUND)


@pytest.mark.parametrize("change", ["legacy", "reorder", "drop_case", "dataset"])
def test_invalid_saved_plan_has_distinct_exit_code(dry_run, change):
    folder, _ = dry_run
    path = folder / "config.json"
    config = json.loads(path.read_bytes())
    if change == "legacy":
        del config["preflight"]
    if change == "reorder":
        for section in (config, config["preflight"]):
            section["variants"].reverse()
    if change == "drop_case":
        for section in (config, config["preflight"]):
            section["case_ids"].pop()
    if change == "dataset":
        (audit.DATA / "phase2_qa_tasks.json").write_bytes(b"{}")
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        audit.main([str(folder)])
    assert exc.value.code == 2


SUMMARY = "summary.json"
TEMPLATE = "human_review_template.json"


@pytest.fixture
def mixed_run(tmp_path, sandbox, monkeypatch, capsys):
    """Synthetic outputs only. Use the real writer to exercise both artifact formats."""
    dataset = json.loads((tmp_path / "data/phase2_qa_tasks.json").read_bytes())
    names = {name for c in dataset["cases"] for name in c["papers"]}
    monkeypatch.setattr("scripts.phase2_corpus.load_corpus", lambda: [{"filename": n, "id": n} for n in names])
    monkeypatch.setattr(audit, "DATA", tmp_path / "data")
    calls = iter([1, 2])

    def simulated(case, variant, papers, settings):
        if variant == "proposed_agent":
            if case["id"] == "test_fno_equations":
                return {"status": audit.FALLBACK, "raw_result": {"mode": "extractive_fallback"}, "latency_ms": 900}
            raise ValueError("simulated failure")
        i = next(calls)
        return {"status": audit.COMPLETED, "answer": {}, "latency_ms": 10 * i, "cost_usd": .125 * i,
                "raw_result": {"raw_output": {}, "model": "stub", "evidence": []}, "usage": None}

    monkeypatch.setattr(runner, "execute_case", simulated)
    runner.main(["--execute-models", *SELECTION])
    return tmp_path / json.loads(capsys.readouterr().out)["folder"]


def test_recompute_summary_and_template_for_mixed_statuses(mixed_run):
    summary = json.loads((mixed_run / SUMMARY).read_bytes())
    assert summary["direct_llm"]["completed_real_endpoint"] == 2
    assert summary["direct_llm"]["latency_median_ms"] == 15
    assert summary["direct_llm"]["total_cost_usd"] == .375
    assert summary["direct_llm"]["answer_correctness"]["value"] is None
    assert summary["proposed_agent"]["completed_real_endpoint"] == 0
    assert summary["proposed_agent"]["latency_median_ms"] is None
    template = json.loads((mixed_run / TEMPLATE).read_bytes())
    assert [r["record_id"] for r in template] == ["test_fno_equations:direct_llm", "test_fno_runtime:direct_llm"]
    assert all(r["complete"] is False and r["reviewer_id"] is None for r in template)
    assert audit.check_run(mixed_run)["run_complete"]


@pytest.mark.parametrize("name", [SUMMARY, TEMPLATE])
@pytest.mark.parametrize("data,reason", [(None, "file_missing"), (b"{", "invalid_json"),
                                         (b'{"x":1,"x":2}', "invalid_json"), (b"NaN", "invalid_json")])
def test_interrupted_or_invalid_output_does_not_hide_other_file(dry_run, capsys, name, data, reason):
    folder, _ = dry_run
    if data is None:
        (folder / name).unlink()
    else:
        (folder / name).write_bytes(data)
    assert audit.main([str(folder)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["records_complete"] and not result["run_complete"]
    assert result["outputs"][name]["issues"] == [{"reason": reason}]
    other = TEMPLATE if name == SUMMARY else SUMMARY
    assert result["outputs"][other]["status"] == "verified"
    if data is None:
        assert not (folder / name).exists()
    else:
        assert (folder / name).read_bytes() == data


def test_changed_raw_cost_invalidates_old_summary_but_not_template(mixed_run):
    rows = [json.loads(line) for line in (mixed_run / "raw.jsonl").read_bytes().splitlines()]
    rows[1]["cost_usd"] = None
    write_rows(mixed_run, rows)
    outputs = audit.check_run(mixed_run)["outputs"]
    assert outputs[SUMMARY]["issues"][0]["fields"] == ["total_cost_usd"]
    assert outputs[TEMPLATE]["status"] == "verified"
    path = mixed_run / SUMMARY
    summary = json.loads(path.read_bytes())
    summary["direct_llm"]["total_cost_usd"] = None
    path.write_text(json.dumps(summary, sort_keys=True), encoding="utf-8")
    assert audit.check_run(mixed_run)["run_complete"]


def test_missing_outputs_reported_even_when_raw_is_incomplete(dry_run):
    folder, rows = dry_run
    write_rows(folder, rows[:-1])
    for name in (SUMMARY, TEMPLATE):
        (folder / name).unlink()
    result = audit.check_run(folder)
    assert not result["records_complete"] and not result["run_complete"]
    assert all(item["issues"] == [{"reason": "file_missing"}] for item in result["outputs"].values())


@pytest.mark.parametrize("field,value", [
    ("completed_real_endpoint", 1), ("latency_median_ms", 30), ("total_cost_usd", None),
    ("human_reviewed_answers", False), ("citation_recall", 0),
    ("answer_correctness", {"value": 1, "n": 1, "wilson95": None}),
])
def test_summary_changes_are_named_without_disclosing_values(mixed_run, field, value):
    path = mixed_run / SUMMARY
    summary = json.loads(path.read_bytes())
    summary["direct_llm"][field] = value
    path.write_text(json.dumps(summary), encoding="utf-8")
    result = audit.check_run(mixed_run)
    assert not result["run_complete"]
    issue, = result["outputs"][SUMMARY]["issues"]
    assert issue["variant"] == "direct_llm" and issue["fields"] == [field]


def test_missing_and_extra_variant_and_nonempty_unrun_template(dry_run):
    folder, rows = dry_run
    summary = json.loads((folder / SUMMARY).read_bytes())
    summary["unknown"] = summary.pop("direct_llm")
    (folder / SUMMARY).write_text(json.dumps(summary), encoding="utf-8")
    (folder / TEMPLATE).write_text(json.dumps([{"record_id": rows[0]["record_id"]}]), encoding="utf-8")
    outputs = audit.check_run(folder)["outputs"]
    assert [i["reason"] for i in outputs[SUMMARY]["issues"]] == ["missing_variant", "unexpected_variant"]
    assert outputs[TEMPLATE]["issues"][0]["reason"] == "unexpected_review"


@pytest.mark.parametrize("change,reason", [
    ("duplicate", "duplicate_review"), ("omit", "missing_review"), ("swap", "review_out_of_order"),
    ("fallback", "unexpected_review"), ("failure", "unexpected_review"), ("prefill", "invalid_blank_review"),
    ("extra", "invalid_blank_review"), ("wrong_type", "invalid_blank_review"), ("missing_field", "invalid_blank_review"),
])
def test_template_only_allows_exact_ordered_blank_completed_rows(mixed_run, change, reason):
    path = mixed_run / TEMPLATE
    rows = json.loads(path.read_bytes())
    if change == "duplicate":
        rows.append(rows[0])
    elif change == "omit":
        rows.pop()
    elif change == "swap":
        rows.reverse()
    elif change in ("fallback", "failure"):
        case = "test_fno_equations" if change == "fallback" else "test_fno_runtime"
        rows.append(dict(rows[0], record_id=case + ":proposed_agent"))
    elif change == "prefill":
        rows[0].update(reviewer_id="PRIVATE_LABEL", answer_correct=True)
    elif change == "extra":
        rows[0]["PRIVATE_LABEL"] = 1
    elif change == "wrong_type":
        rows[0]["complete"] = 0
    else:
        del rows[0]["citations"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    result = audit.check_run(mixed_run)
    assert result["records_complete"] and not result["run_complete"]
    issue, = result["outputs"][TEMPLATE]["issues"]
    assert issue["reason"] == reason and "PRIVATE_LABEL" not in json.dumps(result)


@pytest.mark.parametrize("problem", [
    "missing_config", "broken_config", "missing_preflight", "stripped_plan", "unknown_schema",
    "missing_raw", "truncated", "duplicate", "swapped", "missing_summary", "wrong_cost",
    "missing_template", "edited_template", "fallback_review",
])
def test_scoring_and_prepare_reject_defective_runs_before_writing(mixed_run, problem, monkeypatch):
    folder = mixed_run
    config = folder / "config.json"
    raw = folder / "raw.jsonl"
    summary = folder / SUMMARY
    template = folder / TEMPLATE
    if problem.startswith("missing_") and problem != "missing_preflight":
        {"missing_config": config, "missing_raw": raw, "missing_summary": summary,
         "missing_template": template}[problem].unlink()
    elif problem == "broken_config":
        config.write_bytes(b"{")
    elif problem in ("missing_preflight", "stripped_plan", "unknown_schema"):
        data = json.loads(config.read_bytes())
        if problem == "unknown_schema":
            data["preflight"]["schema"] = "unknown"
        else:
            del data["preflight"]
            if problem == "stripped_plan":
                del data["case_ids"]
        config.write_text(json.dumps(data), encoding="utf-8")
    elif problem in ("truncated", "duplicate", "swapped"):
        lines = raw.read_bytes().splitlines(keepends=True)
        if problem == "truncated":
            lines[-1] = lines[-1][:10]
        elif problem == "duplicate":
            lines.append(lines[-1])
        else:
            lines[0], lines[1] = lines[1], lines[0]
        raw.write_bytes(b"".join(lines))
    elif problem == "wrong_cost":
        data = json.loads(summary.read_bytes())
        data["direct_llm"]["total_cost_usd"] = 0
        summary.write_text(json.dumps(data), encoding="utf-8")
    else:
        rows = json.loads(template.read_bytes())
        if problem == "edited_template":
            rows[0]["reviewer_id"] = "test"
        else:
            rows.append(dict(rows[0], record_id="test_fno_equations:proposed_agent"))
        template.write_text(json.dumps(rows), encoding="utf-8")

    def unexpected(*args, **kwargs):
        pytest.fail("defective run reached review binding or scoring")

    monkeypatch.setattr(score, "bind_task_reviews", unexpected)
    monkeypatch.setattr(score, "summarize", unexpected)
    annotations = folder / "annotations.json"
    annotations.write_bytes(b"[]")
    old_score = folder / "scored_previous.json"
    old_score.write_bytes(b"{}")
    before = {p: p.read_bytes() for p in folder.iterdir()}
    for options in ([str(annotations)], [str(annotations), "--task-reviews", "unused"],
                    [str(folder / "answers.json"), "--task-reviews", "unused", "--prepare"]):
        with pytest.raises(SystemExit) as exc:
            score.main([str(folder), *options])
        assert exc.value.code == 2
        assert {p: p.read_bytes() for p in folder.iterdir()} == before


def test_unbound_scoring_uses_only_the_verified_snapshot(mixed_run, monkeypatch):
    raw = mixed_run / "raw.jsonl"
    template = mixed_run / TEMPLATE
    raw_digest = hashlib.sha256(raw.read_bytes()).hexdigest()
    template_digest = hashlib.sha256(template.read_bytes()).hexdigest()
    reads = {p: 0 for p in mixed_run.iterdir()}
    original_open = Path.open

    def count_reads(path, *args, **kwargs):
        if path in reads:
            reads[path] += 1
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", count_reads)
    score.main([str(mixed_run), str(template)])
    assert set(reads.values()) == {1}
    output, = mixed_run.glob("scored_*.json")
    result = json.loads(output.read_bytes())
    assert result["run_integrity"] == "verified_v1"
    assert result["raw_sha256"] == raw_digest and result["annotation_sha256"] == template_digest
    assert result["results"]["direct_llm"]["total_cost_usd"] == .375
    assert result["results"]["proposed_agent"]["completed_real_endpoint"] == 0


@pytest.mark.parametrize("name", ["config.json", "raw.jsonl", SUMMARY, TEMPLATE])
def test_concurrent_batch_edits_abort_output(mixed_run, name, monkeypatch, capsys):
    inspect = audit.inspect_run

    def change_after_inspection(folder, config):
        snapshot = inspect(folder, config)
        (folder / name).write_bytes(b"broken")
        return snapshot

    monkeypatch.setattr(audit, "inspect_run", change_after_inspection)
    with pytest.raises(SystemExit) as exc:
        score.main([str(mixed_run), str(mixed_run / TEMPLATE)])
    assert exc.value.code == 2 and "检查期间发生变化" in capsys.readouterr().err
    assert not list(mixed_run.glob("scored_*.json"))


def test_checked_prepare_and_bound_scoring_share_verified_inputs(mixed_run, monkeypatch):
    config = json.loads((mixed_run / "config.json").read_bytes())
    dataset = json.loads((audit.DATA / "phase2_qa_tasks.json").read_bytes())
    packet = {"dataset_sha256": config["dataset_sha256"], "pdf_sha256": config["source_paper_ids"],
              "cases": [{"proposal": case,
                         "review": {"decision": "answer", "required_evidence_units": [{"fact": "synthetic"}]}}
                        for case in dataset["cases"] if case["id"] in config["case_ids"]]}
    # Only simulate the separate human signoff. Run all artifact and binding checks.
    monkeypatch.setattr("scripts.review_phase2_qa.read_reviews",
                        lambda path: (packet, {"ready_for_manual_signoff": True}, "synthetic-digest"))
    answers = mixed_run / "answers.json"
    options = [str(mixed_run), str(answers), "--task-reviews", "synthetic.json"]
    original = {p: p.read_bytes() for p in mixed_run.iterdir()}
    score.main([*options, "--prepare"])
    labels = json.loads(answers.read_bytes())
    assert len(labels) == 2 and all(not label["complete"] for label in labels)
    labels[0].update(complete=True, reviewer_type="human", reviewer_id="test", answer_correct=False, task_success=False)
    labels[0]["required_evidence_units"][0]["covered"] = False
    answers.write_text(json.dumps(labels), encoding="utf-8")
    score.main(options)
    output, = mixed_run.glob("scored_*.json")
    result = json.loads(output.read_bytes())
    assert result["run_integrity"] == "verified_v1" and result["task_review_sha256"] == "synthetic-digest"
    assert result["raw_sha256"] == labels[0]["raw_sha256"]
    assert result["results"]["direct_llm"]["human_reviewed_answers"] == 1
    assert result["results"]["direct_llm"]["review_coverage"]["rate"] == .5
    assert result["results"]["proposed_agent"]["review_coverage"]["rate"] is None
    assert all(p.read_bytes() == raw for p, raw in original.items())


@pytest.mark.parametrize("group,field,bad", [
    ("claims", "support", "PRIVATE_INVALID_STATUS"),
    ("citations", "relevant_and_supporting", "false"),
    ("required_evidence_units", "covered", 0),
])
def test_nested_label_error_stops_entire_batch(mixed_run, group, field, bad, capsys):
    rows = json.loads((mixed_run / TEMPLATE).read_bytes())
    for row in rows:
        row.update(complete=True, reviewer_type="human", reviewer_id="test", answer_correct=False, task_success=False)
    rows[1][group].append({field: bad, "reason": "PRIVATE_NOTE"})
    annotations = mixed_run / "annotations.json"
    annotations.write_text(json.dumps(rows), encoding="utf-8")
    before = {p: p.read_bytes() for p in mixed_run.iterdir()}
    with pytest.raises(SystemExit) as exc:
        score.main([str(mixed_run), str(annotations)])
    stderr = capsys.readouterr().err
    assert exc.value.code == 2 and f'{rows[1]["record_id"]} {group}[0].{field}' in stderr
    assert "PRIVATE_" not in stderr
    assert {p: p.read_bytes() for p in mixed_run.iterdir()} == before
