import pytest
from src.qa_metrics import SUPPORT_STATUSES, summarize,wilson
from scripts.score_phase2_qa import validate_reviews


def test_no_real_model_or_human_labels_never_become_zero_accuracy():
    result=summarize([{"record_id":"a","status":"not_run"}])
    assert result["answer_correctness"]["value"] is None
    assert result["hallucination_rate"] is None and result["total_cost_usd"] is None
    assert wilson(0,0) is None


def test_declared_ai_labels_are_not_human_gold():
    records=[{"record_id":"a","status":"completed_real_endpoint","latency_ms":20,"cost_usd":None}]
    annotation={"record_id":"a","reviewer_type":"AI","reviewer_id":"model","complete":True,"answer_correct":True}
    assert summarize(records,[annotation])["human_reviewed_answers"]==0


def test_human_metrics_denominators_and_unknowns():
    records=[{"record_id":"a","status":"completed_real_endpoint","latency_ms":20,"cost_usd":0}]
    annotation={"record_id":"a","reviewer_type":"human","reviewer_id":"reviewer_1","complete":True,"answer_correct":False,"task_success":False,"version_consistent":True,
                "claims":[{"support":"fully_supported"},{"support":"evidence_conflict"},{"support":"cannot_judge"}],
                "citations":[{"relevant_and_supporting":True},{"relevant_and_supporting":False}],"required_evidence_units":[{"covered":True},{"covered":False}]}
    result=summarize(records,[annotation])
    assert result["evidence_support_rate"]==.5 and result["hallucination_rate"]==.5
    assert result["citation_precision"]==.5 and result["citation_recall"]==.5
    assert result["unknown_support_count"]==1 and result["answer_correctness"]["n"]==1
    assert 0<=result["answer_correctness"]["wilson95"][0]<=result["answer_correctness"]["wilson95"][1]<=1


@pytest.mark.parametrize("reviews",[[{"record_id":"missing"}], [{"record_id":"a","complete":"false"}], [{"record_id":"a","complete":True,"reviewer_type":"AI","reviewer_id":"model"}], [{"record_id":"a"},{"record_id":"a"}], [None]])
def test_scoring_rejects_unknown_duplicate_nonhuman_or_malformed_reviews(reviews):
    with pytest.raises(ValueError):validate_reviews([{"record_id":"a","status":"not_run"}],reviews)


@pytest.fixture
def reviewed_answer():
    record = {"record_id": "synthetic:direct_llm", "status": "completed_real_endpoint"}
    review = {"record_id": record["record_id"], "reviewer_type": "human", "reviewer_id": "test-only",
              "complete": True, "answer_correct": False, "task_success": False, "version_consistent": None,
              "claims": [{"support": "fully_supported"}],
              "citations": [{"relevant_and_supporting": True}],
              "required_evidence_units": [{"covered": True}]}
    return record, review


@pytest.mark.parametrize("group,item,path", [
    ("claims", {"support": "fully_supportd"}, "claims[1].support"),
    ("claims", {"support": "unknown"}, "claims[1].support"),
    ("claims", {"support": "fully_supported "}, "claims[1].support"),
    ("claims", {"support": None}, "claims[1].support"),
    ("claims", {"support": ["fully_supported"]}, "claims[1].support"),
    ("claims", {"status": "fully_supported"}, "claims[1].support"),
    ("claims", None, "claims[1]"),
    ("citations", {"relevant_and_supporting": "false"}, "citations[1].relevant_and_supporting"),
    ("citations", {"relevant_and_supporting": 1}, "citations[1].relevant_and_supporting"),
    ("citations", {"relevant_and_supporting": None}, "citations[1].relevant_and_supporting"),
    ("citations", {}, "citations[1].relevant_and_supporting"),
    ("citations", True, "citations[1]"),
    ("required_evidence_units", {"covered": 0}, "required_evidence_units[1].covered"),
    ("required_evidence_units", {"covered": "true"}, "required_evidence_units[1].covered"),
    ("required_evidence_units", {"covered": None}, "required_evidence_units[1].covered"),
    ("required_evidence_units", {}, "required_evidence_units[1].covered"),
    ("required_evidence_units", [], "required_evidence_units[1]"),
])
def test_bad_item_never_shrinks_denominator(reviewed_answer, group, item, path):
    record, review = reviewed_answer
    review[group].append(item)
    for check in (validate_reviews, summarize):
        with pytest.raises(ValueError) as exc:
            check([record], [review])
        assert f'{record["record_id"]} {path}' in str(exc.value)


@pytest.mark.parametrize("group,bad", [
    ("claims", {}), ("citations", None), ("required_evidence_units", "[]"),
])
def test_supplied_collection_requires_an_array(reviewed_answer, group, bad):
    record, review = reviewed_answer
    review[group] = bad
    for check in (validate_reviews, summarize):
        with pytest.raises(ValueError, match=group):
            check([record], [review])


def test_support_vocabulary_and_metric_denominators(reviewed_answer):
    from src.evidence_verifier import STATUSES

    assert set(SUPPORT_STATUSES) == set(STATUSES)
    record, review = reviewed_answer
    review["claims"] = [{"support": value, "reason": "synthetic"} for value in STATUSES]
    review["citations"].append({"relevant_and_supporting": False, "chunk_id": "test"})
    review["required_evidence_units"].append({"covered": False, "citations": [{"quote": "test"}]})
    validate_reviews([record], [review])
    result = summarize([record], [review])
    assert result["evidence_support_rate"] == .25
    assert result["hallucination_rate"] == .5
    assert result["unknown_support_count"] == result["partial_support_count"] == 1
    assert result["citation_precision"] == result["citation_recall"] == .5
    assert result["version_consistency"]["value"] is None


def test_no_applicable_citations_and_undecidable_claim_keep_null(reviewed_answer):
    record, review = reviewed_answer
    review["claims"] = [{"support": "cannot_judge"}]
    review["citations"] = []
    del review["required_evidence_units"]
    validate_reviews([record], [review])
    result = summarize([record], [review])
    assert result["unknown_support_count"] == 1
    for field in ("evidence_support_rate", "hallucination_rate", "citation_precision", "citation_recall"):
        assert result[field] is None


def test_unfinished_placeholders_do_not_enter_metrics(reviewed_answer):
    record, review = reviewed_answer
    review.update(complete=False, claims=[{"support": None}], citations=[{"relevant_and_supporting": None}],
                  required_evidence_units=[{"covered": None}])
    validate_reviews([record], [review])
    assert summarize([record], [review])["human_reviewed_answers"] == 0


def test_direct_summary_cannot_overwrite_an_earlier_review(reviewed_answer):
    record, review = reviewed_answer
    with pytest.raises(ValueError, match="重复"):
        summarize([record], [review, dict(review, claims=[])])
    with pytest.raises(ValueError, match=r"claims\[0\].support"):
        summarize([record], [dict(review, claims=[{"support": "invalid"}]), review])


def test_review_coverage_counts_only_real_answers_and_resolved_labels(reviewed_answer):
    record, review = reviewed_answer
    records = [record, dict(record, record_id="pending"),
               dict(record, record_id="failed", status="failed_or_budget_limited"),
               dict(record, record_id="fallback", status="not_comparable_fallback_or_model_unavailable")]
    review["claims"].extend([{"support": "cannot_judge"}, {"support": "partially_supported"}])
    review["citations"].append({"relevant_and_supporting": False})
    labels = [review, {"record_id": "pending", "complete": False}]
    result = summarize(records, labels, include_coverage=True)
    assert result.pop("review_coverage") == {
        "pending": 1, "rate": .5,
        "denominators": {"answer_correctness": 1, "task_success_rate": 1, "version_consistency": 0,
                         "citation_precision": 2, "citation_recall": 1, "evidence_support_rate": 2,
                         "hallucination_rate": 2},
    }
    assert result == summarize(records, labels)


def test_coverage_distinguishes_no_answers_from_no_reviews(reviewed_answer):
    record, _ = reviewed_answer
    assert summarize([], include_coverage=True)["review_coverage"]["rate"] is None
    result = summarize([record], include_coverage=True)
    assert result["review_coverage"]["rate"] == 0
    assert result["review_coverage"]["pending"] == 1
    assert not any(result["review_coverage"]["denominators"].values())
    assert result["answer_correctness"]["value"] is None
