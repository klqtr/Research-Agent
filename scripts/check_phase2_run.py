"""Check a saved phase2_plan_v1 run without loading the application, model or ledger."""
import argparse
import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.qa_metrics import unscored_outputs

DATA = ROOT / "data"
NOT_RUN = "not_run_no_explicit_execution_or_authorized_model"
FAILED = "failed_or_budget_limited"
FALLBACK = "not_comparable_fallback_or_model_unavailable"
COMPLETED = "completed_real_endpoint"
# The saved v1 format uses different traces for agent and single-round cases.
AGENTS = {"proposed_agent", "without_version", "without_verifier", "without_facet_rerank"}
SINGLE_ROUND = {"direct_llm", "conventional_rag", "citation_integrity_rag", "without_agent_planning"}


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("重复 JSON 键")
    return result


def invalid_number(_):
    raise ValueError("非法 JSON 数值")


def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields, parse_constant=invalid_number)


def expected_records(config):
    plan = config.get("preflight")
    if not isinstance(plan, dict) or plan.get("schema") != "phase2_plan_v1":
        raise ValueError("需要带 phase2_plan_v1 的运行配置，不能从现有记录猜测缺失题目")
    for key in ("dataset_sha256", "split", "case_ids", "variants", "model_enabled", "model_name"):
        if json.dumps(config[key]) != json.dumps(plan[key]):
            raise ValueError(f"配置与预检不一致：{key}")
    if (type(config["execute_requested"]) is not bool or type(config["model_enabled"]) is not bool
            or not isinstance(config["model_name"], (str, type(None)))):
        raise ValueError("执行开关无效")
    raw = (DATA / "phase2_qa_tasks.json").read_bytes()
    lock = decode((DATA / "phase2_qa_tasks.lock.json").read_bytes())
    if hashlib.sha256(raw).hexdigest() != lock["sha256"] or plan["dataset_sha256"] != lock["sha256"]:
        raise ValueError("冻结任务哈希不匹配")
    limit, variants = plan["limit"], plan["variants"]
    if (type(limit) is not int or not 1 <= limit <= 18 or not isinstance(variants, list)
            or not variants or not all(isinstance(v, str) and v for v in variants)
            or len(set(variants)) != len(variants) or not set(variants) <= AGENTS | SINGLE_ROUND
            or not isinstance(plan["per_case"], dict) or set(variants) != set(plan["per_case"])):
        raise ValueError("选题数量或方案无效")
    # Saved runs always use the default context bound. Scenario overrides are preflight-only.
    selection = [plan["split"], limit, variants, None]
    if (plan["assumptions"]["basis"] != "context_upper_bound"
            or hashlib.sha256(json.dumps(selection).encode()).hexdigest() != plan["selection_sha256"]):
        raise ValueError("选题或方案顺序摘要不匹配")
    cases = [c for c in decode(raw)["cases"] if c["split"] == plan["split"]][:limit]
    if not cases or [c["id"] for c in cases] != plan["case_ids"]:
        raise ValueError("计划题号与冻结题库不匹配")
    return {case["id"] + ":" + variant: (case["id"], variant, case["question"])
            for case in cases for variant in variants}


def valid_payload(row, executing):
    try:
        if datetime.fromisoformat(row.get("at")).tzinfo is None:
            return False
    except (TypeError, ValueError):
        return False
    status = row.get("status")
    if not executing:
        return status == NOT_RUN and not any(k in row for k in ("answer", "raw_result", "error", "usage", "cost_usd"))
    if status == FAILED:
        return isinstance(row.get("error"), str) and "answer" not in row and "raw_result" not in row
    trace = row.get("raw_result")
    latency = row.get("latency_ms")
    if (not isinstance(trace, dict) or "error" in row or type(latency) not in (int, float)
            or latency < 0 or (isinstance(latency, float) and not math.isfinite(latency))):
        return False
    agent = row["variant"] in AGENTS
    if status == FALLBACK:
        return agent and "answer" not in row and trace.get("mode") in ("extractive_fallback", "real_llm_rag_compatibility")
    if status != COMPLETED or not all(k in row for k in ("answer", "usage", "cost_usd")):
        return False
    if agent:
        return trace.get("mode") == "real_llm_native_tools" and "synthesis" in trace and trace["synthesis"] == row["answer"]
    return "mode" not in trace and all(k in trace for k in ("raw_output", "evidence", "model"))


def changed_fields(expected, actual):
    # JSON types matter: Python considers False equal to the count 0.
    return [key for key, value in expected.items()
            if key not in actual or json.dumps(actual[key], sort_keys=True) != json.dumps(value, sort_keys=True)]


def summary_issues(expected, actual):
    if not isinstance(actual, dict):
        return [{"reason": "expected_object"}]
    issues = []
    for variant, metrics in expected.items():
        if variant not in actual:
            issues.append({"variant": variant, "reason": "missing_variant"})
        elif not isinstance(actual[variant], dict):
            issues.append({"variant": variant, "reason": "invalid_metrics"})
        else:
            fields = changed_fields(metrics, actual[variant])
            if fields or actual[variant].keys() - metrics.keys():
                issues.append({"variant": variant, "reason": "metrics_mismatch", "fields": fields,
                               "extra_fields": len(actual[variant].keys() - metrics.keys())})
    if actual.keys() - expected.keys():
        issues.append({"reason": "unexpected_variant", "count": len(actual.keys() - expected.keys())})
    return issues


def template_issues(expected, actual):
    if not isinstance(actual, list):
        return [{"reason": "expected_array"}]
    planned = {row["record_id"]: (i, row) for i, row in enumerate(expected)}
    seen, issues = set(), []
    last = -1
    for index, row in enumerate(actual, 1):
        key = row.get("record_id") if isinstance(row, dict) else None
        if not isinstance(key, str) or key not in planned:
            issues.append({"row": index, "reason": "unexpected_review"})
            continue
        where = {"row": index, "record_id": key}
        if key in seen:
            issues.append({**where, "reason": "duplicate_review"})
            continue
        seen.add(key)
        position, blank = planned[key]
        if position < last:
            issues.append({**where, "reason": "review_out_of_order"})
        last = max(position, last)
        fields = changed_fields(blank, row)
        if fields or row.keys() - blank.keys():
            issues.append({**where, "reason": "invalid_blank_review", "fields": fields,
                           "extra_fields": len(row.keys() - blank.keys())})
    issues.extend({"record_id": key, "reason": "missing_review"} for key in planned if key not in seen)
    return issues


def check_outputs(folder, records, variants, records_complete):
    # Never reconstruct a reference summary from a partial or invalid run.
    summary, template = unscored_outputs(records, variants) if records_complete else (None, None)
    outputs, template_bytes = {}, None
    for name, expected, compare in (("summary.json", summary, summary_issues),
                                    ("human_review_template.json", template, template_issues)):
        try:
            raw = (folder / name).read_bytes()
            actual = decode(raw)
        except FileNotFoundError:
            issues = [{"reason": "file_missing"}]
        except ValueError:
            issues = [{"reason": "invalid_json"}]
        else:
            if not records_complete:
                outputs[name] = {"status": "skipped_invalid_records", "issues": []}
                continue
            issues = compare(expected, actual)
            if name == "human_review_template.json" and not issues:
                template_bytes = raw
        outputs[name] = {"status": "invalid" if issues else "verified", "issues": issues}
    return outputs, template_bytes


def inspect_run(folder, config):
    """Return the report and the exact scoring inputs inspected in this pass."""
    if not isinstance(config, dict):
        raise ValueError("运行配置须为对象")
    expected = expected_records(config)
    executing = bool(config["execute_requested"] and config["model_enabled"] and config["model_name"])
    positions = {key: i for i, key in enumerate(expected)}
    counts = {key: 0 for key in (NOT_RUN, FAILED, FALLBACK, COMPLETED)}
    seen, issues, records = set(), [], []
    last, lines = -1, 0
    digest = hashlib.sha256()
    try:
        stream = (folder / "raw.jsonl").open("rb")
    except FileNotFoundError:
        stream = None
        issues.append({"reason": "raw_file_missing"})
    if stream is not None:
        with stream:
            for lines, raw in enumerate(stream, 1):
                digest.update(raw)
                try:
                    row = decode(raw)
                except ValueError:
                    issues.append({"line": lines, "reason": "invalid_json"})
                    continue
                identifier = row.get("record_id") if isinstance(row, dict) else None
                if not isinstance(identifier, str) or identifier not in expected:
                    issues.append({"line": lines, "reason": "unexpected_record"})
                    continue
                where = {"line": lines, "record_id": identifier}
                if identifier in seen:
                    issues.append({**where, "reason": "duplicate"})
                    continue
                seen.add(identifier)
                position = positions[identifier]
                if position < last:
                    issues.append({**where, "reason": "out_of_order"})
                last = max(last, position)
                if (row.get("case_id"), row.get("variant"), row.get("question")) != expected[identifier]:
                    issues.append({**where, "reason": "task_mismatch"})
                elif not valid_payload(row, executing):
                    issues.append({**where, "reason": "invalid_status_or_payload"})
                else:
                    counts[row["status"]] += 1
                    records.append({k: row.get(k) for k in ("record_id", "case_id", "question", "variant",
                                                           "status", "latency_ms", "cost_usd")})
    missing = [key for key in expected if key not in seen]
    complete = not issues and not missing
    outputs, template_bytes = check_outputs(folder, records, config["variants"], complete)
    report = {"run_complete": complete and all(item["status"] == "verified" for item in outputs.values()),
            "outputs": outputs, "records_complete": complete, "expected_records": len(expected),
            "lines": lines, "missing": missing, "issues": issues, "status_counts": counts,
            "raw_sha256": digest.hexdigest() if stream is not None else None}
    return report, records, template_bytes


def check_run(folder):
    report, _, _ = inspect_run(folder, decode((folder / "config.json").read_bytes()))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_folder", type=Path)
    args = parser.parse_args(argv)
    try:
        result = check_run(args.run_folder)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["run_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
