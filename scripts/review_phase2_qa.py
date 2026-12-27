"""Prepare and check frozen task reviews offline, before any model answers exist."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings
from src.parsing import parse_pdf
from src.versions import select_versions


class ReviewFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Citation(ReviewFields):
    chunk_id: str
    quote: str | None


class EvidenceUnit(ReviewFields):
    fact: str | None
    citations: list[Citation]


class SecondReview(ReviewFields):
    reviewer_type: Literal["human"]
    reviewer_id: str
    agrees: bool
    rationale: str


class TaskReview(ReviewFields):
    reviewer_type: Literal["human"] | None = None
    reviewer_id: str | None = None
    complete: bool = False
    decision: Literal["answer", "abstain"] | None = None
    rationale: str | None = None
    required_evidence_units: list[EvidenceUnit]
    second_review: SecondReview | None = None
    unresolved_disagreements: list[str]


def load_sources(data_dir):
    raw = (data_dir / "phase2_qa_tasks.json").read_bytes()
    lock = json.loads((data_dir / "phase2_qa_tasks.lock.json").read_bytes())
    if hashlib.sha256(raw).hexdigest() != lock["sha256"]:
        raise ValueError("冻结任务 SHA-256 不匹配")
    dataset = json.loads(raw)
    cases = [case for case in dataset["cases"] if case["split"] == "frozen_test_proposal"]
    if not cases or len(cases) != lock["test_cases"] or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("冻结题数量不符或题号重复")

    papers, hashes = {}, {}
    settings = Settings(model_enabled=False, mail_enabled=False)
    for name in sorted({name for case in cases for name in case["papers"]}):
        pdf = (data_dir / "phase2_papers" / name).read_bytes()
        hashes[name] = hashlib.sha256(pdf).hexdigest()
        papers[name] = parse_pdf(pdf, name, settings)
    metadata = {"schema": "phase2_task_review_v1", "dataset_sha256": lock["sha256"],
                "label_provenance": dataset["label_provenance"], "pdf_sha256": hashes}
    return metadata, cases, papers


def prepare(data_dir):
    metadata, cases, papers = load_sources(data_dir)
    chunks = {c["id"]: c for paper in papers.values() for c in paper["chunks"]}
    positions = {c["id"]: i for paper in papers.values() for i, c in enumerate(paper["chunks"])}
    rows = []
    for case in cases:
        selected, _ = select_versions([papers[name] for name in case["papers"]],
                                      case["version_policy"], case["explicit_version"])
        sources = {p["filename"]: {"paper_id": p["id"], "version": p["version"]} for p in selected}
        if not sources:
            raise ValueError(f'{case["id"]} 没有可用版本')
        context, units = [], []
        for target in case["targets"]:
            chunk = chunks.get(target["chunk_id"])
            source = sources.get(target["paper"])
            if (not chunk or not source or source["paper_id"] != target["paper_id"]
                    or source["version"] != target["version"] or chunk["paper_id"] != source["paper_id"]
                    or chunk["page"] != target["page"] or chunk["text"] != target["source_quote"]
                    or target["needle"] not in chunk["text"]):
                raise ValueError(f'{case["id"]} 冻结锚点与原 PDF 或版本策略不符')
            # A sentence can span adjacent PDF blocks. Keep each block verbatim.
            i = positions[chunk["id"]]
            neighbors = papers[target["paper"]]["chunks"][max(0, i - 1):i + 2]
            context.extend({"chunk_id": c["id"], "page": c["page"], "text": c["text"]}
                           for c in neighbors if c["id"] != chunk["id"])
            units.append(EvidenceUnit(fact=None, citations=[Citation(chunk_id=chunk["id"], quote=None)]))
        review = TaskReview(required_evidence_units=units, unresolved_disagreements=[])
        rows.append({"proposal": case, "selected_sources": sources, "adjacent_blocks": context,
                     "review": review.model_dump()})
    return {**metadata, "cases": rows}, chunks


def check_review(review, row, chunks):
    """Check provenance and coverage only. Humans decide whether the quotes support the facts."""
    second = review.second_review
    if any(not note.strip() for note in review.unresolved_disagreements):
        raise ValueError("分歧记录不可为空")
    if second and (not second.reviewer_id.strip() or not second.rationale.strip()
                   or second.reviewer_id.strip() == (review.reviewer_id or "").strip()):
        raise ValueError("抽查须有另一名审阅者及理由")
    if not review.complete:
        return
    if review.reviewer_type != "human" or not (review.reviewer_id or "").strip():
        raise ValueError("完成审阅须填写人工审阅者")
    if not (review.rationale or "").strip():
        raise ValueError("完成审阅须说明判断依据")
    if review.unresolved_disagreements or (second and not second.agrees):
        raise ValueError("分歧未解决，不能标为完成")
    proposal = row["proposal"]
    if review.decision != proposal.get("expected_behavior", "answer"):
        raise ValueError("决定缺失或与冻结任务不符，请保留分歧")
    if review.decision == "abstain":
        if review.required_evidence_units:
            raise ValueError("拒答题不可填入肯定事实")
        return

    selected = {p["paper_id"] for p in row["selected_sources"].values()}
    covered, facts = set(), set()
    for unit in review.required_evidence_units:
        if not (unit.fact or "").strip() or not unit.citations:
            raise ValueError("必要事实和引文不可为空")
        unit_sources = set()
        for citation in unit.citations:
            chunk = chunks.get(citation.chunk_id)
            if not chunk or chunk["paper_id"] not in selected:
                raise ValueError("引文块不存在或不属于题目所选版本")
            if not (citation.quote or "").strip() or citation.quote not in chunk["text"]:
                raise ValueError("引文必须是对应块的非空原文子串")
            unit_sources.add(chunk["paper_id"])
        if len(unit_sources) != 1:
            raise ValueError("跨论文事实须按来源分开填写")
        source, = unit_sources
        key = (source, unit.fact.strip())
        if key in facts:
            raise ValueError("同一来源的必要事实重复，请合并引文")
        facts.add(key)
        covered.add(source)
    if not covered or not {t["paper_id"] for t in proposal["targets"]} <= covered:
        raise ValueError("必要事实未覆盖题目要求的全部来源")


def fixed_fields(obj, editable):
    # JSON equality preserves the distinction between e.g. true and version 1.
    return json.dumps({k: v for k, v in obj.items() if k != editable}, sort_keys=True)


def check(packet, template, chunks):
    if not isinstance(packet, dict) or not isinstance(packet.get("cases"), list):
        raise ValueError("需要题目审阅表")
    rows = packet["cases"]
    if len(rows) != len(template["cases"]) or fixed_fields(packet, "cases") != fixed_fields(template, "cases"):
        raise ValueError("审阅表元数据、文件哈希或题数不符")
    pending, disputed, double_checked = [], [], []
    for row, original in zip(rows, template["cases"]):
        identifier = original["proposal"]["id"]
        if (not isinstance(row, dict) or "review" not in row
                or fixed_fields(row, "review") != fixed_fields(original, "review")):
            raise ValueError(f"{identifier} 题目顺序、内容或来源已变化")
        try:
            review = TaskReview.model_validate(row["review"])
            check_review(review, original, chunks)
        except ValueError as exc:
            raise ValueError(f"{identifier} {exc}") from exc
        if not review.complete:
            pending.append(identifier)
        if review.unresolved_disagreements or (review.second_review and not review.second_review.agrees):
            disputed.append(identifier)
        if review.complete and review.second_review:
            double_checked.append(identifier)
    return {"total": len(rows), "complete": len(rows) - len(pending), "pending": pending,
            "disputed": disputed, "double_checked": double_checked,
            "ready_for_manual_signoff": not pending and bool(double_checked)}


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("审阅文件存在重复 JSON 键")
    return fields


def read_reviews(path):
    raw = path.read_bytes()
    packet = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    template, chunks = prepare(ROOT / "data")
    return packet, check(packet, template, chunks), hashlib.sha256(raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("output", type=Path)
    validate = commands.add_parser("check")
    validate.add_argument("reviews", type=Path)
    validate.add_argument("--require-ready", action="store_true", help="要求全部完成且已有双人抽查")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            template, _ = prepare(ROOT / "data")
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(template, stream, ensure_ascii=False, indent=2)
            print(json.dumps({"cases": len(template["cases"]), "output": str(args.output)}))
        else:
            _, summary, _ = read_reviews(args.reviews)
            print(json.dumps(summary))
            if args.require_ready and not summary["ready_for_manual_signoff"]:
                return 1
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
