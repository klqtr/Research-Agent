"""Compare lexical evidence rankings on the unchanged paper holdout, without model calls."""
import hashlib
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings
from src.parsing import parse_pdf, tokens
from src.retrieval import retrieve, terms

K = 5
CANDIDATE_K = 16


def coverage_rerank(question, papers):
    query = set(terms(question))
    candidates = retrieve(question, papers, k=CANDIDATE_K)
    ranked = sorted(candidates, key=lambda chunk: len(query.intersection(tokens(chunk["text"]))),
                    reverse=True)
    # Keep one candidate per represented paper in corpus order, like the baseline.
    first_by_paper = {}
    for chunk in ranked:
        first_by_paper.setdefault(chunk["paper_id"], chunk)
    quota = [first_by_paper[paper["id"]] for paper in papers if paper["id"] in first_by_paper]
    picked = {chunk["id"] for chunk in quota}
    return (quota + [chunk for chunk in ranked if chunk["id"] not in picked])[:K]


def main():
    dataset = ROOT / "data/holdout_cases.json"
    raw = dataset.read_bytes()
    cases = json.loads(raw)["cases"]
    papers, pdf_hashes = {}, {}
    for name in sorted({name for case in cases for name in case["papers"]}):
        pdf = (ROOT / "data/papers" / name).read_bytes()
        pdf_hashes[name] = hashlib.sha256(pdf).hexdigest()
        papers[name] = parse_pdf(pdf, name, Settings())
    methods = {
        "fusion_quota": lambda q, p: retrieve(q, p, k=K),
        "fusion_quota_hardware_facets": lambda q, p: retrieve(q, p, k=K, facet_rerank=True),
        "fusion_quota_coverage_rerank": coverage_rerank,
    }
    records, summary = [], {}
    for variant, method in methods.items():
        rows = []
        for case in cases:
            start = time.perf_counter()
            evidence = method(case["question"], [papers[name] for name in case["papers"]])
            elapsed = (time.perf_counter() - start) * 1000
            hits = [any(chunk["paper_id"] == papers[target["paper"]]["id"] and
                        chunk["page"] == target["page"] and target["needle"] in chunk["text"]
                        for chunk in evidence) for target in case["targets"]]
            rows.append({"variant": variant, "case_id": case["id"], "target_hits": hits,
                         "multi_paper": len(case["papers"]) > 1, "latency_ms": elapsed,
                         "evidence": [{key: chunk[key] for key in ("id", "paper_id", "page")}
                                      for chunk in evidence]})
        positives = [row for row in rows if row["target_hits"]]
        targets = [hit for row in positives for hit in row["target_hits"]]
        multi = [row for row in positives if row["multi_paper"]]
        summary[variant] = {
            "all_targets_found": sum(all(row["target_hits"]) for row in positives),
            "answerable_cases": len(positives), "targets_found": sum(targets), "targets": len(targets),
            "multi_all_found": sum(all(row["target_hits"]) for row in multi), "multi_cases": len(multi),
            "unanswerable_empty_retrieval": sum(not row["evidence"] for row in rows if not row["target_hits"]),
            "unanswerable_cases": len(rows) - len(positives),
            "median_latency_ms": round(statistics.median(row["latency_ms"] for row in rows), 3),
        }
        records.extend(rows)
    config = {
        "dataset": str(dataset.relative_to(ROOT)), "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "k": K, "candidate_k": CANDIDATE_K, "pdf_hashes": pdf_hashes, "python": sys.version,
        "source_hashes": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                          ("src/parsing.py", "src/retrieval.py", "scripts/evaluate_evidence_rerank.py")},
        "model_requests": 0, "external_baseline": {"paperqa2": "not_run"},
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT / "experiments" / ("evidence_rerank_" + stamp)
    folder.mkdir()
    for name, value in (("config", config), ("summary", summary)):
        (folder / f"{name}.json").write_text(json.dumps(value, indent=2), encoding="utf-8")
    (folder / "raw.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    print(folder.relative_to(ROOT).as_posix())
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
