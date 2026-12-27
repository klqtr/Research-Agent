"""Metrics from complete human annotations; missing labels stay null, never zero."""
import math
import statistics


SUPPORT_STATUSES = ("fully_supported", "partially_supported", "evidence_conflict",
                    "insufficient_evidence", "cannot_judge")


def validate_nested_labels(review):
    """Validate one completed review before any item can enter a denominator."""
    identifier = review["record_id"]
    for group, field in (("claims", "support"), ("citations", "relevant_and_supporting"),
                         ("required_evidence_units", "covered")):
        # Older reviews may omit an inapplicable collection. Explicit null is not an array.
        items = review.get(group, [])
        if not isinstance(items, list):
            raise ValueError(f"{identifier} {group} 须为数组")
        for index, item in enumerate(items):
            path = f"{identifier} {group}[{index}]"
            if not isinstance(item, dict):
                raise ValueError(f"{path} 须为对象")
            if field not in item:
                raise ValueError(f"{path}.{field} 缺少标签")
            value = item[field]
            if field == "support":
                if not isinstance(value, str) or value not in SUPPORT_STATUSES:
                    raise ValueError(f"{path}.{field} 须为 {', '.join(SUPPORT_STATUSES)} 之一")
            elif type(value) is not bool:
                raise ValueError(f"{path}.{field} 须为布尔值 true 或 false")


def unscored_outputs(records, variants):
    """Derive the original run outputs without incorporating later human labels."""
    summaries = {v: summarize([r for r in records if r["variant"] == v]) for v in variants}
    template = [
        {"record_id": r["record_id"], "reviewer_type": None, "reviewer_id": None,
         "complete": False, "answer_correct": None, "task_success": None,
         "version_consistent": None, "claims": [], "citations": [], "required_evidence_units": []}
        for r in records if r["status"] == "completed_real_endpoint"
    ]
    return summaries, template


def wilson(successes,total,z=1.96):
    if not total:return None
    probability=successes/total;denominator=1+z*z/total
    center=(probability+z*z/(2*total))/denominator
    margin=z*math.sqrt(probability*(1-probability)/total+z*z/(4*total*total))/denominator
    return [max(0,center-margin),min(1,center+margin)]


def summarize(records,annotations=None, *, include_coverage=False):
    annotations=annotations or []
    completed=[row for row in records if row.get("status")=="completed_real_endpoint"]
    completed_ids = {row["record_id"] for row in completed}
    reviewed = {}
    for row in annotations:
        if row.get("reviewer_type") != "human" or not row.get("reviewer_id") or row.get("complete") is not True:
            continue
        identifier = row["record_id"]
        if identifier not in completed_ids:
            continue
        if identifier in reviewed:
            raise ValueError(f"{identifier} 重复的完整人工审阅")
        validate_nested_labels(row)
        reviewed[identifier] = row
    labels=[reviewed[row["record_id"]] for row in completed if row["record_id"] in reviewed]
    def binary(key):
        values=[row[key] for row in labels if type(row.get(key)) is bool]
        return {"value":sum(values)/len(values) if values else None,"n":len(values),"wilson95":wilson(sum(values),len(values))}
    claims=[claim for row in labels for claim in row.get("claims",[])]
    resolved=[claim for claim in claims if claim["support"]!="cannot_judge"]
    citations=[citation for row in labels for citation in row.get("citations",[])]
    required=[unit for row in labels for unit in row.get("required_evidence_units",[])]
    latencies=[row["latency_ms"] for row in completed if isinstance(row.get("latency_ms"),(int,float))]
    costs=[row.get("cost_usd") for row in completed]
    result = {"completed_real_endpoint":len(completed),"human_reviewed_answers":len(labels),
            "answer_correctness":binary("answer_correct"),"task_success_rate":binary("task_success"),"version_consistency":binary("version_consistent"),
            "citation_precision":sum(c["relevant_and_supporting"] for c in citations)/len(citations) if citations else None,
            "citation_recall":sum(unit["covered"] for unit in required)/len(required) if required else None,
            "evidence_support_rate":sum(c["support"]=="fully_supported" for c in resolved)/len(resolved) if resolved else None,
            "hallucination_rate":sum(c["support"] in ("evidence_conflict","insufficient_evidence") for c in resolved)/len(resolved) if resolved else None,
            "unknown_support_count":sum(c["support"]=="cannot_judge" for c in claims),
            "partial_support_count":sum(c["support"]=="partially_supported" for c in claims),
            "latency_median_ms":statistics.median(latencies) if latencies else None,
            "total_cost_usd":sum(costs) if costs and all(type(c) in (int,float) and math.isfinite(c) for c in costs) else None,
            "note":"人工标签缺失/分母为零记null；支持度无法判断单列。Wilson仅适用于已标注二元样本，非独立性/小样本不允许强统计结论。"}
    if include_coverage:
        # Only scored reports opt in. Original summary.json must remain reproducible.
        result["review_coverage"] = {
            "pending": len(completed) - len(labels),
            "rate": len(labels) / len(completed) if completed else None,
            "denominators": {
                "answer_correctness": result["answer_correctness"]["n"],
                "task_success_rate": result["task_success_rate"]["n"],
                "version_consistency": result["version_consistency"]["n"],
                "citation_precision": len(citations), "citation_recall": len(required),
                "evidence_support_rate": len(resolved), "hallucination_rate": len(resolved),
            },
        }
    return result
