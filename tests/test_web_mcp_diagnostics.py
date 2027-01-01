import json
import sys
import time
from types import SimpleNamespace

import pytest

import src.mcp_runtime as mcp_runtime
import src.web as web
from src.web_mcp_server import web_search_tool


def _events(captured):
    prefix = "WEB_MCP_DIAGNOSTIC "
    return [
        json.loads(line[len(prefix):])
        for line in captured.err.splitlines()
        if line.startswith(prefix)
    ]


def _tavily_module(response=None, error=None):
    class FakeTavilyClient:
        def __init__(self, api_key):
            assert api_key == "synthetic-test-key"

        def search(self, **kwargs):
            del kwargs
            if error:
                raise error
            return response

    return SimpleNamespace(TavilyClient=FakeTavilyClient)


@pytest.fixture(autouse=True)
def clean_search_state(monkeypatch):
    web._search_times.clear()
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("DEMO_TAVILY_MAX_SEARCHES_PER_MINUTE", "10")
    monkeypatch.setenv("DEMO_TAVILY_MAX_RESULTS", "3")


def test_missing_subprocess_credential_is_logged_without_secret(monkeypatch, capsys):
    monkeypatch.delenv("TAVILY_API_KEY")

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result["unavailable"] is True
    captured = capsys.readouterr()
    event = _events(captured)[-1]
    assert event["event"] == "provider_request_not_attempted"
    assert event["credential_present"] is False
    assert "synthetic-test-key" not in captured.err


def test_provider_authentication_error_records_status_and_category(monkeypatch, capsys):
    class AuthenticationError(Exception):
        status_code = 401

    monkeypatch.setitem(sys.modules, "tavily", _tavily_module(error=AuthenticationError()))

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result["unavailable"] is True
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_request_failed"][-1]
    assert event["http_status_code"] == 401
    assert event["exception_category"] == "AuthenticationError"


def test_provider_rate_limit_is_distinguished_from_provider_failure(monkeypatch, capsys):
    monkeypatch.setenv("DEMO_TAVILY_MAX_SEARCHES_PER_MINUTE", "1")
    web._search_times.append(time.monotonic())

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result["rate_limited"] is True
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_request_not_attempted"][-1]
    assert event["reason_category"] == "local_rate_limit"


def test_provider_timeout_is_logged_as_a_sanitized_failure(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tavily", _tavily_module(error=TimeoutError()))

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result["unavailable"] is True
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_request_failed"][-1]
    assert event["exception_category"] == "TimeoutError"
    assert event["http_status_code"] is None


def test_invalid_tavily_schema_is_not_treated_as_valid_evidence(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tavily", _tavily_module(response={"answer": "not a result list"}))

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result == {"unavailable": True, "reason": "InvalidTavilyResponse", "results": []}
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_response_processed"][-1]
    assert event["response_schema_valid"] is False
    assert event["raw_result_count"] == 0


def test_empty_provider_results_are_observable(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tavily", _tavily_module(response={"results": []}))

    result = web.web_search("official Lenovo ThinkPad T14 compatibility")

    assert result["unavailable"] is True
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_response_processed"][-1]
    assert event["response_schema_valid"] is True
    assert event["raw_result_count"] == 0
    assert event["domain_filtered_result_count"] == 0
    assert event["evidence_filtered_result_count"] == 0


def test_valid_results_survive_domain_and_evidence_filtering(monkeypatch, capsys):
    response = {
        "results": [
            {"title": "Dell WD19", "url": "https://www.dell.com/support/wd19", "content": "dual display"},
            {"title": "Unrelated", "url": "https://example.com/result", "content": "noise"},
        ]
    }
    monkeypatch.setitem(sys.modules, "tavily", _tavily_module(response=response))
    monkeypatch.setattr(web, "_safe_url", lambda url: url.startswith("https://www.dell.com/"))

    result = web.web_search("official Lenovo ThinkPad T14 Dell WD19 dual display compatibility")

    assert len(result["results"]) == 1
    event = [item for item in _events(capsys.readouterr()) if item["event"] == "provider_response_processed"][-1]
    assert event["raw_result_count"] == 2
    assert event["domain_filtered_result_count"] == 1
    assert event["evidence_filtered_result_count"] == 1


def test_mcp_result_serialization_and_application_decode_are_counted(monkeypatch, capsys):
    payload = {"results": [{"url": "https://www.dell.com/support/wd19"}]}
    monkeypatch.setattr("src.web_mcp_server.web_search", lambda query, max_results=5: payload)
    result = web_search_tool("public compatibility")
    del result

    decoded = mcp_runtime._decode(
        SimpleNamespace(structuredContent=None, content=[SimpleNamespace(text=json.dumps(payload))]),
        request_id="synthetic-request",
    )

    assert decoded == payload
    events = _events(capsys.readouterr())
    assert any(event["event"] == "mcp_tool_result_pre_serialization" for event in events)
    decoded_event = [event for event in events if event["event"] == "mcp_response_decoded"][-1]
    assert decoded_event["application_received_result_count"] == 1


def test_mcp_failure_logs_fallback_and_preserves_safe_degraded_result(monkeypatch, capsys):
    async def fail(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("provider subprocess failed")

    monkeypatch.setattr(mcp_runtime, "_call", fail)
    result = mcp_runtime.call_tool_sync(
        "web_search", {"query": "public compatibility"},
        lambda: {"unavailable": True, "results": []},
        request_id="synthetic-request",
    )

    assert result["unavailable"] is True
    events = _events(capsys.readouterr())
    failure = [event for event in events if event["event"] == "mcp_call_failed"][-1]
    assert failure["exception_category"] == "RuntimeError"
    assert failure["fallback_used"] is True
