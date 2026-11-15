from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from src.app import create_app
from src.config import Settings
from test_core import pdf_bytes


def test_research_fallback_status_and_resume_keep_source_and_zero_model_budget(tmp_path):
    client=TestClient(create_app(Settings(data_dir=tmp_path)))
    pid=client.post("/api/papers",files={"file":("paper.pdf",pdf_bytes("The model is trained with eight GPUs."))}).json()["paper_id"]
    result=client.post("/api/research",json={"question":"training GPUs","paper_ids":[pid],"use_model":True}).json()
    assert result["mode"]=="extractive_fallback" and result["rounds"]==0
    assert result["synthesis"]["claims"] and result["accounting"]["attempts_reserved"]==0
    status=client.get("/api/research/"+result["run_id"])
    resumed=client.post("/api/research/"+result["run_id"]+"/resume")
    assert status.json()["trace"]==resumed.json()["trace"]
    assert client.get("/api/model/status").json()["inference_executed"] is False
    assert client.post("/api/model/probe",json={"inference":True}).status_code==503
    assert not (tmp_path/"model_budget.sqlite3").exists()


def test_cross_paper_version_diff_does_not_become_a_fake_version_conflict(tmp_path):
    client=TestClient(create_app(Settings(data_dir=tmp_path)))
    ids=[client.post("/api/papers",files={"file":(str(i)+".pdf",pdf_bytes(f"Different research subject {i} uses GPUs."))}).json()["paper_id"] for i in range(2)]
    assert client.get("/api/version-facts",params={"first":ids[0],"second":ids[1]}).status_code==400
    assert client.get("/api/research/../../.env").status_code==404


def test_research_map_uses_known_dates_and_keeps_hypotheses_empty(tmp_path):
    client=TestClient(create_app(Settings(data_dir=tmp_path)))
    result=client.get("/api/research-map").json()
    assert result["model_hypotheses"]==[] and result["timeline"]==[]
    client.post("/api/papers",files={"file":("p.pdf",pdf_bytes("A paper without verified submission date."))})
    result=client.get("/api/research-map").json()
    assert result["timeline"][0]["first_submitted"] is None
    assert result["timeline"][0]["date_status"]=="unknown_not_inferred"


def test_real_fno_abstract_comparison_and_pdf_anchors(tmp_path):
    sources = Path(__file__).resolve().parents[1] / "data/phase2_papers"
    paths = [sources / f"2010.08895v{version}.pdf" for version in (1, 3)]
    if not all(path.is_file() for path in paths):
        pytest.skip("真实 FNO 修订版 PDF 未下载")
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        ids = []
        for path in paths:
            response = client.post("/api/papers?decision=keep_both",
                                   files={"file": (path.name, path.read_bytes())})
            assert response.status_code == 200
            ids.append(response.json()["paper_id"])
        params = {"first": ids[1], "second": ids[0]}
        original = client.get("/api/version-facts", params=params).json()
        scoped = client.get("/api/version-facts", params={**params, "scope": "abstract"}).json()
        comparison = scoped.pop("abstract_comparison")
        assert original == scoped
        assert comparison["status"] == "compared"
        assert any("zero-shot super-resolution" in sentence
                   for change in comparison["changes"] for sentence in change["new"])
        for key, paper_id, version, suffix in zip(("old", "new"), ids, (1, 3), ("c4", "c5")):
            source, = comparison[key]
            assert source["paper_id"] == paper_id and source["version"] == version and source["page"] == 1
            assert source["chunk_id"] == f"{paper_id}:p1:{suffix}"
            paper = client.get(f"/api/papers/{paper_id}").json()
            chunk = next(chunk for chunk in paper["chunks"] if chunk["id"] == source["chunk_id"])
            assert source["quote"] == chunk["text"]
            image = client.get(f"/api/papers/{paper_id}/pages/1/image",
                               params={"chunk_id": source["chunk_id"]})
            assert image.status_code == 200 and image.headers["content-type"] == "image/png"
        same = client.get("/api/version-facts", params={"first": ids[0], "second": ids[0], "scope": "abstract"})
        assert same.json()["abstract_comparison"]["status"] == "same_document"
