"""Only synthetic cases receive simulated review fields in these tests."""
import copy
import hashlib
import json

import pytest

from scripts import review_phase2_qa as review
from scripts import score_phase2_qa as score


def paper(family, version):
    name = f"{family}v{version}"
    return {"id": name, "filename": name + ".pdf", "arxiv_id": family, "version": version,
            "chunks": [{"id": f"{name}:p1:c{i}", "paper_id": name, "page": 1, "text": text}
                       for i, text in enumerate(("Previous block", "Example result", "Next block"))]}


def proposal(identifier, papers, expected, version=None):
    targets = [{"paper": p["filename"], "paper_id": p["id"], "version": p["version"],
                "chunk_id": p["chunks"][1]["id"], "page": 1, "source_quote": "Example result",
                "needle": "result"} for p in expected]
    return {"id": identifier, "question": identifier, "papers": [p["filename"] for p in papers], "targets": targets,
            "version_policy": "explicit" if version else "latest", "explicit_version": version,
            "expected_behavior": "answer" if expected else "abstain"}


@pytest.fixture
def sources(monkeypatch):
    old, new, other = paper("A", 1), paper("A", 2), paper("B", 1)
    papers = {p["filename"]: p for p in (old, new, other)}
    cases = [proposal("old", [old, new], [old], version=1),
             proposal("cross", [old, new, other], [new, other]),
             proposal("missing", [other], [])]
    metadata = {"dataset_sha256": "test", "pdf_sha256": {name: p["id"] for name, p in papers.items()}}
    monkeypatch.setattr(review, "load_sources", lambda _: (metadata, cases, papers))
    return cases, papers


@pytest.fixture
def filled(sources):
    template, chunks = review.prepare(None)
    packet = copy.deepcopy(template)
    for row in packet["cases"]:
        fields = row["review"]
        fields.update(complete=True, reviewer_type="human", reviewer_id="test-1",
                      rationale="Synthetic reason", decision=row["proposal"]["expected_behavior"])
        for unit in fields["required_evidence_units"]:
            unit["fact"] = "Synthetic fact for " + unit["citations"][0]["chunk_id"]
            unit["citations"][0]["quote"] = "result"
    packet["cases"][0]["review"]["second_review"] = {
        "reviewer_type": "human", "reviewer_id": "test-2", "agrees": True, "rationale": "Test only"}
    return packet, template, chunks


def test_real_frozen_proposals_replay_all_pdf_anchors_without_labels():
    data = review.ROOT / "data"
    if not all((data / "phase2_papers" / name).is_file() for name in
               ("2010.08895v1.pdf", "2010.08895v3.pdf", "1703.00564v3.pdf")):
        pytest.skip("本机缺少冻结评测 PDF")
    template, chunks = review.prepare(data)
    cases = {row["proposal"]["id"]: row for row in template["cases"]}
    assert len(cases) == 12 and len(template["pdf_sha256"]) == 3
    assert sum(len(row["proposal"]["targets"]) for row in cases.values()) == 12
    assert all(row["proposal"]["split"] == "frozen_test_proposal" for row in cases.values())
    assert set(cases["test_fno_old"]["selected_sources"]) == {"2010.08895v1.pdf"}
    assert len(cases["test_cross_domain"]["selected_sources"]) == 2
    assert not cases["test_unanswerable"]["review"]["required_evidence_units"]
    context = cases["test_molecule_limit"]["adjacent_blocks"]
    assert [block["chunk_id"].split(":")[-1] for block in context] == ["c26", "c28"]
    assert all(row["review"]["reviewer_id"] is None for row in cases.values())
    assert all(unit["fact"] is None and unit["citations"][0]["quote"] is None
               for row in cases.values() for unit in row["review"]["required_evidence_units"])
    assert review.check(template, template, chunks)["complete"] == 0


def test_dataset_lock_checked_before_parsing(tmp_path):
    (tmp_path / "phase2_qa_tasks.json").write_bytes(b"{}")
    (tmp_path / "phase2_qa_tasks.lock.json").write_bytes(b'{"sha256":"wrong"}')
    with pytest.raises(ValueError, match="SHA-256"):
        review.prepare(tmp_path)


@pytest.mark.parametrize("key,value", [
    ("page", 2), ("chunk_id", "missing"), ("source_quote", "edited"), ("needle", "invented"),
    ("paper_id", "Av2"), ("version", 2), ("paper", "Av2.pdf"),
])
def test_rejects_mismatched_proposal_anchors(sources, key, value):
    cases, _ = sources
    cases[0]["targets"][0][key] = value
    with pytest.raises(ValueError, match="old.*锚点"):
        review.prepare(None)


def test_cli_does_not_overwrite_and_distinguishes_pending_from_ready(tmp_path, filled, capsys):
    output = tmp_path / "reviews.json"
    assert review.main(["prepare", str(output)]) == 0
    initial = output.read_bytes()
    with pytest.raises(SystemExit) as exc:
        review.main(["prepare", str(output)])
    assert exc.value.code == 2 and output.read_bytes() == initial
    assert review.main(["check", str(output)]) == 0
    assert review.main(["check", str(output), "--require-ready"]) == 1
    assert output.read_bytes() == initial
    packet, _, _ = filled
    output.write_text(json.dumps(packet), encoding="utf-8-sig")
    capsys.readouterr()
    assert review.main(["check", str(output), "--require-ready"]) == 0
    assert json.loads(capsys.readouterr().out)["double_checked"] == ["old"]


def test_cli_rejects_duplicate_keys_instead_of_silently_discarding_disagreements(tmp_path, sources, capsys):
    output = tmp_path / "reviews.json"
    output.write_text('{"unresolved_disagreements":["conflict"],"unresolved_disagreements":[]}', encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        review.main(["check", str(output)])
    assert exc.value.code == 2 and "重复 JSON 键" in capsys.readouterr().err


def test_multiple_verbatim_chunks_and_independent_sampling(filled):
    packet, template, chunks = filled
    fields = packet["cases"][0]["review"]
    fields["required_evidence_units"][0]["citations"].append({"chunk_id": "Av1:p1:c2", "quote": "Next"})
    assert review.check(packet, template, chunks)["ready_for_manual_signoff"]
    fields["second_review"] = None
    summary = review.check(packet, template, chunks)
    assert summary["complete"] == 3 and not summary["ready_for_manual_signoff"]


@pytest.mark.parametrize("change", [
    lambda packet: packet.update(dataset_sha256="other"),
    lambda packet: packet["cases"].pop(),
    lambda packet: packet["cases"].__setitem__(1, packet["cases"][0]),
    lambda packet: packet["cases"][0]["proposal"].update(explicit_version=True),
    lambda packet: packet["cases"][1]["adjacent_blocks"][0].update(text="changed"),
    lambda packet: packet["cases"][0]["selected_sources"].clear(),
])
def test_immutable_sources_and_case_set(filled, change):
    packet, template, chunks = filled
    change(packet)
    with pytest.raises(ValueError):
        review.check(packet, template, chunks)


@pytest.mark.parametrize("change", [
    {"reviewer_type": "AI"}, {"reviewer_id": " "}, {"rationale": ""}, {"complete": "true"},
    {"decision": None}, {"decision": "abstain"}, {"unresolved_disagreements": ["check evidence"]},
    {"required_evidence_units": []}, {"answer_correct": True},
])
def test_complete_review_requires_human_fields_and_no_answer_scores(filled, change):
    packet, template, chunks = filled
    packet["cases"][0]["review"].update(change)
    with pytest.raises(ValueError, match="old"):
        review.check(packet, template, chunks)


def test_disagreements_are_reported_and_cannot_be_signed_off(filled):
    packet, template, chunks = filled
    fields = packet["cases"][0]["review"]
    fields["second_review"]["reviewer_id"] = "test-1 "
    with pytest.raises(ValueError, match="另一名"):
        review.check(packet, template, chunks)
    fields["second_review"].update(reviewer_id="test-2", agrees=False)
    with pytest.raises(ValueError, match="分歧"):
        review.check(packet, template, chunks)
    fields["complete"] = False
    summary = review.check(packet, template, chunks)
    assert summary["pending"] == summary["disputed"] == ["old"]
    assert not summary["ready_for_manual_signoff"]


@pytest.mark.parametrize("change", [{"fact": " "}, {"citations": []}])
def test_completed_unit_needs_both_fact_and_evidence(filled, change):
    packet, template, chunks = filled
    packet["cases"][0]["review"]["required_evidence_units"][0].update(change)
    with pytest.raises(ValueError, match="必要事实"):
        review.check(packet, template, chunks)


def test_repeated_fact_cannot_inflate_recall_denominator(filled):
    packet, template, chunks = filled
    units = packet["cases"][0]["review"]["required_evidence_units"]
    units.append(copy.deepcopy(units[0]))
    with pytest.raises(ValueError, match="事实重复"):
        review.check(packet, template, chunks)


@pytest.mark.parametrize("chunk_id,quote", [
    ("Av2:p1:c1", "result"), ("Bv1:p1:c1", "result"), ("Av1:p1:c2", "result"),
    ("Av1:p1:c1", "invented"), ("Av1:p1:c1", " "), ("Av1:p1:c1", None),
])
def test_wrong_source_version_or_quote_is_rejected(filled, chunk_id, quote):
    packet, template, chunks = filled
    unit = packet["cases"][0]["review"]["required_evidence_units"][0]
    unit["citations"][0].update(chunk_id=chunk_id, quote=quote)
    with pytest.raises(ValueError, match="old"):
        review.check(packet, template, chunks)


def test_cross_paper_requires_distinct_units_and_abstention_requires_no_claims(filled):
    packet, template, chunks = filled
    _, cross, missing = packet["cases"]
    units = cross["review"]["required_evidence_units"]
    other = units.pop()
    with pytest.raises(ValueError, match="cross"):
        review.check(packet, template, chunks)
    units[0]["citations"].extend(other["citations"])
    with pytest.raises(ValueError, match="cross"):
        review.check(packet, template, chunks)
    missing["review"]["required_evidence_units"].append(other)
    packet["cases"][1] = template["cases"][1]
    with pytest.raises(ValueError, match="missing"):
        review.check(packet, template, chunks)


@pytest.fixture
def synthetic_run(tmp_path, filled):
    packet, _, _ = filled
    tasks = tmp_path / "tasks.json"
    tasks.write_text(json.dumps(packet), encoding="utf-8")
    config = {"split": "frozen_test_proposal", "dataset_sha256": "test", "source_paper_ids": packet["pdf_sha256"]}
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    records = [{"record_id": "cross:" + variant, "case_id": "cross", "question": "cross", "variant": variant,
                "status": "completed_real_endpoint" if variant != "c" else "not_run"} for variant in "abc"]
    (tmp_path / "raw.jsonl").write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    blank = [{"record_id": r["record_id"], "complete": False, "required_evidence_units": []}
             for r in records[:2]]
    (tmp_path / "human_review_template.json").write_text(json.dumps(blank), encoding="utf-8")
    return [str(tmp_path), str(tmp_path / "answers.json"), "--task-reviews", str(tasks)]


def test_bound_scoring_preserves_denominator_and_does_not_infer_coverage(tmp_path, synthetic_run):
    originals = {p: p.read_bytes() for p in tmp_path.iterdir()}
    score.main([*synthetic_run, "--prepare"])
    answers = tmp_path / "answers.json"
    reviews = json.loads(answers.read_bytes())
    first, second = reviews
    units = first["required_evidence_units"]
    assert units == second["required_evidence_units"] and [u["covered"] for u in units] == [None, None]
    assert not list(tmp_path.glob("scored_*.json"))
    first.update(complete=True, reviewer_type="human", reviewer_id="test", answer_correct=False, task_success=False)
    units[0]["covered"], units[1]["covered"] = True, False
    answers.write_text(json.dumps(reviews), encoding="utf-8")
    score.main(synthetic_run)
    result = json.loads(next(tmp_path.glob("scored_*.json")).read_bytes())
    assert result["task_review_sha256"] == hashlib.sha256((tmp_path / "tasks.json").read_bytes()).hexdigest()
    assert result["raw_sha256"] == hashlib.sha256((tmp_path / "raw.jsonl").read_bytes()).hexdigest()
    assert result["results"]["a"]["citation_recall"] == .5
    assert result["results"]["b"]["citation_recall"] is None
    assert result["results"]["c"]["completed_real_endpoint"] == 0
    assert all(p.read_bytes() == raw for p, raw in originals.items())


@pytest.mark.parametrize("problem", ["missing_label", "drop_unit", "change_quote", "omit_file", "other_hash", "other_run"])
def test_bound_scoring_rejects_changed_or_incomplete_labels(tmp_path, synthetic_run, problem):
    score.main([*synthetic_run, "--prepare"])
    answers = tmp_path / "answers.json"
    reviews = json.loads(answers.read_bytes())
    first = reviews[0]
    first.update(complete=True, reviewer_type="human", reviewer_id="test", answer_correct=False, task_success=False)
    units = first["required_evidence_units"]
    for unit in units:
        unit["covered"] = False
    if problem == "missing_label":
        units[0]["covered"] = None
    elif problem == "drop_unit":
        units.pop()
    elif problem == "change_quote":
        units[0]["citations"][0]["quote"] = "altered"
    elif problem == "omit_file":
        synthetic_run = synthetic_run[:2]
    elif problem == "other_hash":
        first["task_review_sha256"] = "other"
    elif problem == "other_run":
        raw = tmp_path / "raw.jsonl"
        records = [json.loads(line) for line in raw.read_bytes().splitlines()]
        records[0]["answer"] = "different response to the same question"
        raw.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    answers.write_text(json.dumps(reviews), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        score.main(synthetic_run)
    assert exc.value.code == 2 and not list(tmp_path.glob("scored_*.json"))


@pytest.mark.parametrize("problem", ["pending", "dataset", "source", "unrun"])
def test_incompatible_run_cannot_create_answer_reviews(tmp_path, synthetic_run, problem):
    config_path = tmp_path / "config.json"
    config = json.loads(config_path.read_bytes())
    if problem == "pending":
        tasks = tmp_path / "tasks.json"
        packet = json.loads(tasks.read_bytes())
        packet["cases"][1]["review"]["complete"] = False
        tasks.write_text(json.dumps(packet), encoding="utf-8")
    elif problem == "dataset":
        config["dataset_sha256"] = "other"
    elif problem == "source":
        config["source_paper_ids"]["Bv1.pdf"] = "wrong"
    elif problem == "unrun":
        records = tmp_path / "raw.jsonl"
        records.write_text(records.read_text().replace("completed_real_endpoint", "not_run"), encoding="utf-8")
    config_path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        score.main([*synthetic_run, "--prepare"])
    assert exc.value.code == 2 and not (tmp_path / "answers.json").exists()


def test_unbound_legacy_plan_still_has_no_human_scores(tmp_path):
    (tmp_path / "raw.jsonl").write_text('{"record_id":"x","status":"not_run","variant":"test"}', encoding="utf-8")
    empty = tmp_path / "human_review_template.json"
    empty.write_bytes(b"[]")
    score.main([str(tmp_path), str(empty)])
    row = json.loads(next(tmp_path.glob("scored_*.json")).read_bytes())["results"]["test"]
    assert row["answer_correctness"]["value"] is None and row["citation_recall"] is None
