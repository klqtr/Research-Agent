"""Build source-anchored condition candidates from a saved research run."""
import re

from .evidence_verifier import WORD_NUMBERS

NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
COUNT = rf"(?:{NUMBER}|{'|'.join(WORD_NUMBERS)})"
ACCELERATORS = re.compile(
    rf"\b{COUNT}\s+(?:(?:nvidia|cloud|tesla)\s+)*(?:[a-z]\d+\s+)?"
    r"(?P<device>gpus?|tpus?)(?P<chip>\s+chips?)?\b", re.I
)
BATCH_SIZE = re.compile(
    rf"\bbatch\s+size\s*(?:(?:of|is|was)\s*|[=:]\s*)?{NUMBER}"
    r"(?:\s+(?P<unit>tokens?|examples?|samples?|sequences?|sentences?))?\b", re.I
)
BATCH_TOKENS = re.compile(
    rf"\bbatch\b[^.!?]{{0,120}}?\b{NUMBER}\s+(?:source|target)\s+tokens?"
    rf"(?:\s+and\s+{NUMBER}\s+(?:source|target)\s+tokens?)?", re.I
)
POWER = re.compile(
    rf"\b(?:measured|observed|recorded)\b[^.!?]{{0,60}}?\bpower"
    rf"(?:\s+(?:draw|consumption|usage))?\s*(?:(?:of|was|averaged)\s*|[=:]\s*)?"
    rf"{NUMBER}\s*(?P<unit>watts?|kilowatts?|kW|W)\b", re.I
)
FOCUS = (
    ("measured_power", re.compile(r"\b(?:watts?|power draw|power consumption)\b|功耗|瓦特", re.I)),
    ("batch_size", re.compile(r"\bbatch(?:[\s-]+size|es)?\b|批大小|批量", re.I)),
)
FIELDS = ("accelerators", "batch_size", "measured_power")


def _mentions(text):
    for match in ACCELERATORS.finditer(text):
        device = match["device"].lower().rstrip("s")
        unit = device + "_chip" if match["chip"] else device
        yield "accelerators", match[0], unit
    for match in BATCH_SIZE.finditer(text):
        unit = match["unit"]
        yield "batch_size", match[0], unit.lower().rstrip("s") if unit else None
    for match in BATCH_TOKENS.finditer(text):
        yield "batch_size", match[0], "token"
    for match in POWER.finditer(text):
        unit = match["unit"].lower()
        yield "measured_power", match[0], "kilowatt" if unit.startswith("k") else "watt"


def _comparison(sources):
    if any(not source["observations"] for source in sources) or not sources:
        return "insufficient"
    if len(sources) == 1:
        return "single_source"
    units = [{row["unit"] for row in source["observations"]} for source in sources]
    if all(None not in group for group in units) and len(set.union(*units)) > 1:
        return "different_units"
    return "conditions_unconfirmed"


def build_evidence_review(state):
    """Inspect this run's retrieved passages, never infer values for missing sources."""
    evidence = state.get("evidence") or []
    context = state.get("version_context") or {}
    selected_ids = context.get("selected_ids", list(dict.fromkeys(row["paper_id"] for row in evidence)))
    metadata = {paper["paper_id"]: paper for paper in state.get("review_sources", [])}
    for row in evidence:
        metadata.setdefault(row["paper_id"], {
            "paper_id": row["paper_id"], "title": row.get("title", ""),
            "version": row.get("source_version"), "family": row.get("source_family"),
        })
    grouped = {field: {paper_id: [] for paper_id in selected_ids} for field in FIELDS}
    for source in evidence:
        paper_id = source["paper_id"]
        if paper_id not in grouped["accelerators"]:
            continue
        seen = set()
        for field, quote, unit in _mentions(source["text"]):
            if (field, quote) in seen:
                continue
            seen.add((field, quote))
            grouped[field][paper_id].append({
                "quote": quote, "unit": unit, "excerpt": source["text"],
                "page": source["page"], "chunk_id": source["id"],
            })

    fields = {}
    for field, groups in grouped.items():
        sources = [metadata.get(paper_id, {"paper_id": paper_id}) | {"observations": rows}
                   for paper_id, rows in groups.items()]
        fields[field] = {"status": _comparison(sources), "sources": sources}
    question = state.get("objective", "")
    focus = next((field for field, pattern in FOCUS if pattern.search(question)), "accelerators")
    return {"question": question, "focus": focus, "fields": fields}
