"""Score externally supplied reviews separately; never overwrite raw model runs."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import check_phase2_run as audit
from src.qa_metrics import summarize, validate_nested_labels


def batch_state(folder):
    """Detect concurrent edits without reading the checked payloads twice."""
    state = {}
    for name in ("config.json", "raw.jsonl", "summary.json", "human_review_template.json"):
        try:
            info = (folder / name).stat()
        except FileNotFoundError:
            continue
        state[name] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    return state


def load_batch(folder):
    """Use the checker's one-pass snapshot. A failed v1 check never falls back to legacy."""
    try:
        config = audit.decode((folder / "config.json").read_bytes())
    except FileNotFoundError:
        config = None
    else:
        if not isinstance(config, dict):
            raise ValueError("运行配置须为对象")
        if ("preflight" in config or "case_ids" in config
                or "scripts/evaluate_phase2_qa.py" in config.get("source_hashes", {})):
            report, records, template = audit.inspect_run(folder, config)
            if not report["run_complete"]:
                defects = [] if report["records_complete"] else ["raw.jsonl"]
                defects.extend(name for name, item in report["outputs"].items() if item["status"] == "invalid")
                raise ValueError(f"批次一致性检查失败（{', '.join(defects)}），请运行 scripts/check_phase2_run.py 查看详情")
            return config, records, template, {"raw_sha256": report["raw_sha256"], "run_integrity": "verified_v1"}
        if not {"split", "dataset_sha256", "source_paper_ids"} <= config.keys():
            raise ValueError("无法识别运行配置，不能确认批次完整性")

    # Pre-v1 archives have no frozen run manifest. Do not infer one from their rows.
    raw = (folder / "raw.jsonl").read_bytes()
    records = [audit.decode(line) for line in raw.split(b"\n") if line.strip()]
    if not records or not all(isinstance(row, dict) for row in records):
        raise ValueError("原始记录为空或格式错误")
    if config is None and ((folder / "summary.json").exists()
                           or any("case_id" in row or row.get("status") != "not_run" for row in records)):
        raise ValueError("缺少 config.json，不能确认批次完整性")
    return config, records, None, {"raw_sha256": hashlib.sha256(raw).hexdigest(), "run_integrity": "legacy_unverified"}


def validate_reviews(records,reviews):
    if not isinstance(reviews,list):raise ValueError("审阅文件须为数组")
    identifiers={row["record_id"]:row for row in records};seen=set()
    for review in reviews:
        if not isinstance(review,dict):raise ValueError("每条审阅须为对象")
        identifier=review.get("record_id")
        if not isinstance(identifier,str) or identifier not in identifiers or identifier in seen:raise ValueError("未知或重复审阅record_id")
        seen.add(identifier)
        if review.get("complete") is not None and type(review["complete"]) is not bool:raise ValueError("complete须为布尔值")
        if not review.get("complete"):continue
        if identifiers[identifier]["status"]!="completed_real_endpoint":raise ValueError("未运行/失败记录不能填完整人工效果标签")
        if review.get("reviewer_type")!="human" or not isinstance(review.get("reviewer_id"),str) or not review["reviewer_id"].strip():raise ValueError("效果分须由真实人工审阅，AI草稿不能伪装人工")
        for key in ("answer_correct","task_success"):
            if type(review.get(key)) is not bool:raise ValueError("完整审阅缺少整体正确/成功二元标签")
        if review.get("version_consistent") is not None and type(review["version_consistent"]) is not bool:raise ValueError("版本标签须为布尔或不适用null")
        validate_nested_labels(review)


def bind_task_reviews(config, records, reviews, task_path, raw_sha256, prepare):
    """Use the same reviewed facts as the recall denominator for every variant."""
    from scripts.review_phase2_qa import fixed_fields, read_reviews

    packet, summary, digest = read_reviews(task_path)
    if not summary["ready_for_manual_signoff"]:
        raise ValueError("题目审阅未完成或缺少双人抽查")
    if not config or config["split"] != "frozen_test_proposal" or config["dataset_sha256"] != packet["dataset_sha256"]:
        raise ValueError("运行与审阅表的冻结任务不一致")
    tasks = {row["proposal"]["id"]: row for row in packet["cases"]}
    completed = {}
    for record in records:
        if record["status"] != "completed_real_endpoint":
            continue
        identifier = record["record_id"]
        task = tasks.get(record["case_id"])
        if (not task or identifier != record["case_id"] + ":" + record["variant"]
                or record["question"] != task["proposal"]["question"]):
            raise ValueError("运行记录与冻结题目不匹配或重复")
        for name in task["proposal"]["papers"]:
            if config["source_paper_ids"].get(name) != packet["pdf_sha256"][name][:20]:
                raise ValueError("运行语料与审阅来源不一致")
        completed[identifier] = task["review"]
    if prepare and (not completed or set(completed) != {r["record_id"] for r in reviews}):
        raise ValueError("没有真实完成记录或原始回答模板与记录不匹配")
    for review in reviews:
        if not prepare and not review.get("complete"):
            continue
        identifier = review["record_id"]
        task = completed[identifier]
        units = task["required_evidence_units"]
        if prepare:
            if review.get("complete") or review.get("required_evidence_units"):
                raise ValueError("请使用运行器生成的空白回答模板")
            review.update(task_review_sha256=digest, raw_sha256=raw_sha256, task_decision=task["decision"],
                          required_evidence_units=[dict(unit, covered=None) for unit in units])
            continue
        if (review.get("task_review_sha256") != digest or review.get("raw_sha256") != raw_sha256
                or review.get("task_decision") != task["decision"]):
            raise ValueError(f"{identifier} 运行记录、题目审阅版本或决定变化")
        actual = review.get("required_evidence_units")
        if not isinstance(actual, list) or len(actual) != len(units):
            raise ValueError(f"{identifier} 必要事实数量不符")
        for label, unit in zip(actual, units):
            if (not isinstance(label, dict) or type(label.get("covered")) is not bool
                    or fixed_fields(label, "covered") != fixed_fields(unit, "covered")):
                raise ValueError(f"{identifier} 必要事实或引文已变化，或缺少 covered 布尔标签")
    return digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_folder", type=Path)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--task-reviews", type=Path, help="校验冻结题目审阅及必要事实")
    parser.add_argument("--prepare", action="store_true", help="从原始回答模板生成待审副本，不评分")
    args = parser.parse_args(argv)
    if args.prepare and not args.task_reviews:
        parser.error("--prepare 需要 --task-reviews")
    folder = args.run_folder
    template_path = folder / "human_review_template.json"
    source = template_path if args.prepare else args.annotations
    try:
        initial_state = batch_state(folder)
        config, records, template, provenance = load_batch(folder)
        raw = template if template is not None and source.resolve() == template_path.resolve() else source.read_bytes()
        reviews = audit.decode(raw)
        validate_reviews(records, reviews)
        if len({r["record_id"] for r in records}) != len(records):
            raise ValueError("运行记录 ID 重复")
        if args.task_reviews:
            provenance["task_review_sha256"] = bind_task_reviews(
                config, records, reviews, args.task_reviews, provenance["raw_sha256"], args.prepare)
        elif any("task_review_sha256" in review or "raw_sha256" in review for review in reviews):
            raise ValueError("已绑定题目审阅，请提供 --task-reviews 原文件")
        if args.prepare:
            output, payload = args.annotations, reviews
        else:
            results = {variant: summarize([r for r in records if r["variant"] == variant], reviews, include_coverage=True)
                       for variant in sorted({r["variant"] for r in records})}
            output = folder / ("scored_" + time.strftime("%Y%m%d_%H%M%S") + ".json")
            payload = {**provenance, "annotation_sha256": hashlib.sha256(raw).hexdigest(), "results": results,
                       "caveat": "human字段不是人工行为证明；真实性由实际审阅过程/身份/记录核验。未标注保持null。"}
        encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        if initial_state != batch_state(folder):
            raise ValueError("批次文件在检查期间发生变化，未写入结果，请重新检查")
        with output.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
        print(str(output))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
