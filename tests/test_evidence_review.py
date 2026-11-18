from src.evidence_review import build_evidence_review


def test_evidence_review_keeps_unit_unknown_and_missing_scope():
    state = {
        "objective": "Compare batch sizes.",
        "version_context": {"selected_ids": ["a", "b"]},
        "evidence": [
            {"id": "a:1", "paper_id": "a", "page": 1,
             "text": "Training used a batch size of 256 tokens. The GPU datasheet lists a 300 W rating."},
        ],
    }
    result = build_evidence_review(state)
    assert result["focus"] == "batch_size"
    assert result["fields"]["batch_size"]["status"] == "insufficient"
    assert not result["fields"]["measured_power"]["sources"][0]["observations"]
    state["evidence"].append({"id": "b:1", "paper_id": "b", "page": 1,
                              "text": "We used a batch size of 256."})
    batch = build_evidence_review(state)["fields"]["batch_size"]
    assert batch["status"] == "conditions_unconfirmed"
    assert batch["sources"][1]["observations"][0]["unit"] is None
    state["evidence"][1]["text"] = "We used a batch size of 256 examples."
    assert build_evidence_review(state)["fields"]["batch_size"]["status"] == "different_units"


def test_measured_power_keeps_exact_quote_and_unit():
    state = {"objective": "What was the power draw?", "evidence": [
        {"id": "historical:7", "paper_id": "historical", "page": 7,
         "text": "We measured the average GPU power draw of 178.2 watts during evaluation."},
    ]}
    power = build_evidence_review(state)["fields"]["measured_power"]
    assert power["status"] == "single_source"
    mention, = power["sources"][0]["observations"]
    assert mention["quote"] == "measured the average GPU power draw of 178.2 watts"
    assert mention["unit"] == "watt" and mention["page"] == 7
