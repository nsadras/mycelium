import io
import json
from unittest.mock import AsyncMock
from urllib.error import URLError

import httpx
import pytest
from fastapi import FastAPI

from mycelium import Mycelium, RememberRequest, SourceInput
from mycelium.budget import count_tokens
from mycelium.claim_index import ClaimSearchHit
from mycelium.context_selection import AssistantContextSelection, AssistantContextSelector
from mycelium import cli
from server.api import memory_context


@pytest.mark.asyncio
async def test_context_restores_cited_evidence_with_status_and_whole_output_budget(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        saved = await memory.remember(RememberRequest("The maintenance window starts after sunset.", "context"))
        await memory.ingest_source(SourceInput("Unbuilt discussion.", "pending"))
        hit = ClaimSearchHit(saved.claim_id, "", "short_term", None, None, None, None, 1.0)
        memory.retriever.claim_index.search = AsyncMock(return_value=[hit])
        selection = AsyncMock(side_effect=lambda query, candidates, **kw:
                              AssistantContextSelection(tuple(r.record_id for r in candidates.records), {}))
        monkeypatch.setattr(AssistantContextSelector, "select_with_trace", selection)
        monkeypatch.setattr(memory_context, "get_mem", lambda: memory)
        before = memory.db.revision("claims")
        app = FastAPI()
        app.include_router(memory_context.router, prefix="/memory")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/memory/context", json={"query": "When is maintenance?", "budget_tokens": 1500})
            assert response.status_code == 200
            context = response.json()
            assert saved.claim_id in context["rendered_context"]
            assert saved.source_id in context["rendered_context"]
            assert context["build_status"]["pending_sources"] == 1
            assert context["evidence"]["build_incomplete"]
            assert count_tokens(context["rendered_context"]) <= 1500
            sources = (await client.post("/memory/sources/read", json={"claim_ids": [saved.claim_id]})).json()
            assert sources["evidence"]["sources"][0]["segments"][0]["content"] == "The maintenance window starts after sunset."
            assert (await client.post("/memory/sources/read", json={"claim_ids": ["missing"]})).status_code == 404
            assert (await client.post("/memory/search", json={"query": "   "})).status_code == 422
            search = await client.post("/memory/search", json={"query": "maintenance", "budget_tokens": 1500})
            assert search.status_code == 200
            assert saved.claim_id in search.json()["rendered_context"]
        assert memory.db.revision("claims") == before
        assert selection.await_count == 1  # Follow-up search does not add model selection.


@pytest.mark.asyncio
async def test_empty_prime_requires_no_embedding_or_generation(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        monkeypatch.setattr(memory_context, "get_mem", lambda: memory)
        memory.retriever.claim_index.search = AsyncMock(side_effect=AssertionError("unexpected embedding"))
        memory.llm.call_structured = AsyncMock(side_effect=AssertionError("unexpected generation"))
        result = await memory_context.context(memory_context.ContextRequest(budget_tokens=256))
        assert result["evidence"]["records"] == ()
        assert "Sources awaiting Build Memory: 0" in result["rendered_context"]
        assert count_tokens(result["rendered_context"]) <= 256
        memory.retriever.claim_index.search.assert_not_awaited()
        memory.llm.call_structured.assert_not_awaited()


def test_cli_uses_http_and_preserves_structured_output(monkeypatch, capsys):
    requests = []
    def respond(request, timeout):
        requests.append((request.full_url, json.loads(request.data), timeout))
        return io.BytesIO(json.dumps({"rendered_context": "Cited context", "evidence": {"records": []}}).encode())
    monkeypatch.setattr(cli, "urlopen", respond)
    assert cli.main(["--api-url", "http://localhost:8000", "prime", "Continue work", "--budget", "1200", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rendered_context"] == "Cited context"
    assert requests == [("http://localhost:8000/api/memory/context", {"query": "Continue work", "budget_tokens": 1200, "session_id": None}, 120)]
    assert cli.main(["sources", "claim-1", "claim-2"]) == 0
    assert requests[-1][1]["claim_ids"] == ["claim-1", "claim-2"]


def test_cli_failed_save_reports_retry_key_and_never_retries_automatically(monkeypatch, capsys):
    calls = []
    def fail(request, timeout):
        calls.append(json.loads(request.data))
        raise URLError("connection lost")
    monkeypatch.setattr(cli, "urlopen", fail)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("  Authored text.\n"))
    assert cli.main(["remember", "-", "--key", "stable-key", "--author", "agent", "--role", "assistant"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "--key stable-key" in output.err
    assert len(calls) == 1
    assert calls[0]["text"] == "  Authored text.\n"
    assert calls[0]["author"] == "agent" and calls[0]["role"] == "assistant"


def test_cli_pin_commands_share_explicit_scope_and_use_read_and_delete_methods(monkeypatch, capsys):
    calls = []
    def respond(request, timeout):
        calls.append((request.method, request.full_url,
                      json.loads(request.data) if request.data else None))
        return io.BytesIO(b'{}')
    monkeypatch.setattr(cli, "urlopen", respond)
    assert cli.main(["pin", "claim-1", "--session", "planning", "--json"]) == 0
    assert calls[-1][0] == "POST" and calls[-1][2] == {"claim_id": "claim-1", "session_id": "planning"}
    assert cli.main(["prime", "--session", "planning", "--json"]) == 0
    assert calls[-1][2]["session_id"] == "planning"
    assert cli.main(["pins", "--json"]) == 0
    assert calls[-1][0] == "GET" and calls[-1][2] is None
    assert cli.main(["unpin", "pin-1", "--json"]) == 0
    assert calls[-1][0] == "DELETE" and calls[-1][1].endswith("/pins/pin-1")
