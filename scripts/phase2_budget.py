"""Offline budget scenarios for the QA runner. Never instantiate a client or ledger."""
import json
import math
import sqlite3
from contextlib import closing

from src.model_budget import reservation_estimate
from src.research_agent import tool_schemas

AGENT_VARIANTS = ("proposed_agent", "without_version", "without_verifier", "without_facet_rerank")


def read_usage(path):
    # ModelBudget.__init__ creates/migrates the database, so don't call it here.
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        count, tokens, spent, unknown, invalid = db.execute("""
            SELECT COUNT(*), COALESCE(SUM(reserved_tokens), 0), COALESCE(SUM(reserved_cost), 0),
                   COUNT(*) - COUNT(reserved_cost),
                   COUNT(*) FILTER (WHERE typeof(reserved_tokens) != 'integer' OR reserved_tokens < 0
                      OR typeof(reserved_cost) NOT IN ('integer','real','null') OR reserved_cost < 0)
            FROM model_calls
        """).fetchone()
    if invalid or not math.isfinite(spent):
        raise ValueError("历史预留记录无效")
    return {"attempts": count, "reserved_tokens": tokens, "reserved_usd": None if unknown else spent,
            "unknown_cost_attempts": unknown}


def preflight(settings, cases, variants, message_bytes=None):
    s = settings
    if not cases or not variants or len(set(variants)) != len(variants):
        raise ValueError("需要非空题集及不重复的方案")
    if (not 1 <= s.model_max_attempts <= 3 or s.agent_max_rounds < 1 or s.model_max_context_chars < 512
            or min(s.model_max_calls, s.model_max_reserved_tokens, s.model_max_output_tokens) < 1
            or not math.isfinite(s.model_max_cost_usd) or s.model_max_cost_usd < 0):
        raise ValueError("预算或回合上限无效")
    # _request limits the serialized messages + tools in characters. Count tools
    # separately in the ledger's ASCII representation, even in the worst case.
    ceiling = 4 * s.model_max_context_chars
    if message_bytes is not None and not 1 <= message_bytes <= ceiling:
        raise ValueError("消息字节假设超出范围")
    used = read_usage(s.data_dir / "model_budget.sqlite3")
    cap = s.model_max_cost_usd
    remaining = None if used is None else {
        "attempts": s.model_max_calls - used["attempts"],
        "reserved_tokens": s.model_max_reserved_tokens - used["reserved_tokens"],
        "reserved_usd": cap - used["reserved_usd"] if cap and used["reserved_usd"] is not None else None,
    }
    tools = tool_schemas(allow_network=False)
    per_case = {}
    for variant in variants:
        agent = variant in AGENT_VARIANTS
        rounds = s.agent_max_rounds if agent else 1
        tokens, cost = reservation_estimate(s, message_bytes or ceiling, tools if agent else [],
                                            s.model_max_output_tokens)
        per_case[variant] = {"rounds": rounds, "attempts": rounds * s.model_max_attempts,
                             "tokens_per_attempt": tokens, "usd_per_attempt": cost}
    attempts = sum(v["attempts"] for v in per_case.values())
    tokens = sum(v["attempts"] * v["tokens_per_attempt"] for v in per_case.values())
    costs = [v["usd_per_attempt"] for v in per_case.values() for _ in range(v["attempts"])]
    reasons = []
    if any(v in AGENT_VARIANTS for v in variants):
        context_min = len(json.dumps({"messages": [], "tools": tools}, ensure_ascii=False))
        if context_min >= s.model_max_context_chars:
            reasons.append("tool_schema_exceeds_context")
    if used is None:
        reasons.append("ledger_missing")
    elif used["unknown_cost_attempts"]:
        reasons.append("unknown_history_cost")
    if None in costs:
        reasons.append("unknown_pricing")
    # Match the ledger's order of additions, including the exact-limit case.
    # Even if prior usage is unknown, a plan larger than the entire cap cannot fit.
    projected = (used["reserved_usd"] if used else None)
    cost_floor = 0 if projected is None else projected
    calls_left = remaining["attempts"] if remaining else s.model_max_calls
    tokens_left = remaining["reserved_tokens"] if remaining else s.model_max_reserved_tokens
    fit = 0
    for i in range(1, len(cases) + 1):
        if None not in costs:
            for cost in costs:
                cost_floor += cost
            if not math.isfinite(cost_floor):
                raise ValueError("累计预留费用超出范围")
            if cap and cost_floor > cap:
                reasons.append("usd_limit")
        if attempts * i > calls_left:
            reasons.append("attempt_limit")
        if tokens * i > tokens_left:
            reasons.append("token_limit")
        if not reasons:
            fit = i
    total_cost = None if None in costs else sum(costs) * len(cases)
    return {
        "mode": "offline_preflight", "case_ids": [c["id"] for c in cases],
        "assumptions": {"message_bytes": message_bytes or ceiling,
                        "basis": "scenario" if message_bytes is not None else "context_upper_bound",
                        "output_tokens": s.model_max_output_tokens, "attempts_per_round": s.model_max_attempts,
                        "input_usd_per_million": s.model_input_usd_per_million,
                        "output_usd_per_million": s.model_output_usd_per_million},
        "limits": {"attempts": s.model_max_calls, "reserved_tokens": s.model_max_reserved_tokens,
                   "reserved_usd": cap or None},
        "used": used, "remaining_before_plan": remaining, "per_case": per_case,
        "plan": {"attempts": attempts * len(cases), "reserved_tokens": tokens * len(cases),
                 "reserved_usd": total_cost, "actual_usage": None, "actual_cost_usd": None},
        "complete_cases_within_plan": fit, "fits_estimate": not reasons,
        "blockers": list(dict.fromkeys(reasons)),
        "note": "仅按假设估算共享账本预留，未发请求、未占额度。美元上限为空表示未设限，不能推断余额或授权。",
    }
