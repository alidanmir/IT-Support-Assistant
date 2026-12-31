import json
import sqlite3

from pypdf import PdfReader

from backend.main import get_latest_tool_data
from src.citations import validate_sources
from src.policy_documents import policy_pdf_path
from src.retrieval import (
    build_policy_index,
    ingest_documents,
    load_policies,
    read_document,
    search_docs,
    search_it_policy,
)


def test_pdf_catalog_has_exact_pages_and_original_requirements():
    policies = load_policies()
    assert [p["id"] for p in policies] == ["IT-001", "IT-002", "IT-003"]
    requirements = [
        ["Employees should report unresolved docking-station issues through the internal IT support portal.",
         "A replacement docking station requires approval from IT.", "Employees should not purchase a replacement themselves.",
         "laptop model; docking-station model; description of the issue; troubleshooting steps already attempted"],
        ["Employees must use the company self-service password reset portal", "If they cannot access the portal, they must contact IT support.",
         "Employees must never share passwords or verification codes"],
        ["Remote access to internal company systems requires the approved VPN.",
         "Employees must obtain IT approval before VPN access is enabled.", "If a VPN connection fails, record the error message and contact IT."],
    ]
    for p, phrases in zip(policies, requirements):
        pdf = PdfReader(policy_pdf_path(p["id"]))
        assert len(pdf.pages) == len(p["pages"]) == 4
        assert p["version"] == "1.0"
        assert p["last_updated"] == "2026-12-31"
        for page, raw in zip(p["pages"], pdf.pages):
            assert page["section"] in raw.extract_text()
            assert "Fictional enterprise policy" in raw.extract_text()
            assert len(page["content"]) > 500
        for phrase in phrases:
            assert phrase.lower() in p["content"].lower()


def test_pdf_ingestion_migrates_old_db_and_retrieves_page_provenance(tmp_path, monkeypatch):
    from src import retrieval

    db_path = tmp_path / "knowledge.sqlite3"
    monkeypatch.setattr(retrieval, "KNOWLEDGE_DB", db_path)
    monkeypatch.setattr(retrieval, "CHROMA_DIR", tmp_path / "chroma")
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE chunks (chunk_id TEXT PRIMARY KEY, document_id TEXT, text TEXT NOT NULL, embedding TEXT)")
    ingest_documents()
    with sqlite3.connect(db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == retrieval.INDEX_SCHEMA_VERSION
        assert db.execute("SELECT COUNT(DISTINCT page_number) FROM chunks WHERE document_id='IT-001'").fetchone()[0] == 4
    results = search_docs("replacement docking station procurement approval", limit=10)
    policy_hits = [r for r in results if r.get("policy_id")]
    assert policy_hits
    catalog = {p["id"]: p for p in load_policies()}
    for r in policy_hits:
        page = catalog[r["policy_id"]]["pages"][r["page_number"] - 1]
        assert r["section"] == page["section"]
        assert r["text"] in " ".join(page["content"].split())
    assert read_document("IT-001")["pages"] == catalog["IT-001"]["pages"]


def test_legacy_policy_search_and_citation_metadata_are_page_specific():
    policies = build_policy_index(None)
    result = search_it_policy(None, policies, "IT-001 page 3 replacement purchase approval")
    assert result["source_id"] == "IT-001"
    assert any(r["page_number"] == 3 for r in result["results"])
    history = [{"role": "tool", "content": json.dumps(result)}]
    _, _, sources, *_ = get_latest_tool_data(history)
    assert len(sources) == len(result["results"])
    assert all(s["source_filename"] == "IT-001.pdf" and s["page_number"] for s in sources)
    valid = validate_sources([sources[0], {**sources[0], "page_number": 99},
                              {**sources[0], "section": "fake"}], sources)
    assert len(valid) == 1
    assert valid[0]["section"] == sources[0]["section"]
