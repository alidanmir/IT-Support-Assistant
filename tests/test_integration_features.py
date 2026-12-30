import json
from pathlib import Path

from src.citations import validate_sources
from src.mcp_servers import list_mcp_tools
from src.retrieval import ingest_documents, read_document, search_docs
from src.security import sanitize_external_query, validate_public_url
from src.tickets import create_dock_ticket


def test_three_mcp_servers_expose_six_tools():
    tools = list_mcp_tools()
    assert sum(len(items) for items in tools.values()) == 6
    assert set(tools["knowledge"]) == {"search_docs", "read_document"}
    assert set(tools["web"]) == {"web_search", "fetch_page"}
    assert set(tools["ticket"]) == {"create_dock_ticket", "get_ticket"}


def test_ingestion_and_multiple_evidence_results(tmp_path, monkeypatch):
    import src.retrieval as retrieval
    db = tmp_path / "knowledge.sqlite3"
    monkeypatch.setattr(retrieval, "KNOWLEDGE_DB", db)
    assert ingest_documents()["documents"] >= 6
    results = search_docs("dock monitor", limit=5)
    assert len(results) >= 2
    assert read_document("IT-001")["content"]


def test_private_query_is_blocked_and_public_url_is_checked():
    assert sanitize_external_query("my password is abc123") == (None, "query contains private or credential-like information")
    assert validate_public_url("http://192.168.1.1/a") is False
    assert validate_public_url("https://learn.microsoft.com") is True


def test_citations_only_keep_currently_retrieved_sources():
    retrieved = [{"document_id": "IT-001", "source_filename": "policies.json", "url": None}]
    assert len(validate_sources([retrieved[0], {"document_id": "fabricated"}], retrieved)) == 1


def test_duplicate_ticket_is_idempotent(tmp_path, monkeypatch):
    import src.tickets as tickets
    path = tmp_path / "tickets.json"
    path.write_text("[]")
    monkeypatch.setattr(tickets, "TICKET_FILE", path)
    args = dict(laptop_model="Dell", docking_station_model="WD19", issue_description="black monitor", troubleshooting_steps="restarted")
    first = create_dock_ticket(**args)
    second = create_dock_ticket(**args)
    assert first["ticket_id"] == second["ticket_id"]
    assert second["duplicate"] is True
    assert len(json.loads(path.read_text())) == 1
