from unittest.mock import AsyncMock

import pytest

from mycelium import Mycelium, RememberRequest
from mycelium.artifact_integrity import artifact_integrity
from tests.lifecycle_support import lifecycle_response


@pytest.mark.asyncio
async def test_remember_preserves_exact_authored_evidence_and_only_builds_views(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        memory.llm.call_structured = AsyncMock(side_effect=lifecycle_response)
        monkeypatch.setattr(memory.retriever.claim_index, "search", AsyncMock(return_value=[]))
        request = RememberRequest("  Proposed plan; still awaiting approval.\n", "remember-1", "you",
                                  author="planning-agent", role="assistant")
        result = await memory.remember(request)
        claim = memory.artifacts.get_claim(result.claim_id)
        source = memory.artifacts.get_source(result.source_id)
        assert claim.text == request.text == source.segments[0].content
        assert source.segments[0].speaker == "planning-agent"
        assert source.segments[0].role == "assistant"
        assert claim.provenance[0].segment_ids == [source.segments[0].segment_id]
        assert memory.artifacts.get_episode(result.episode_id).extraction_status == "complete"
        assert memory.consolidation_status().pending_sources == 0
        assert memory.consolidation_status().pending_claims == 1
        assert memory.artifacts.memory_tier(result.claim_id) == "short_term"
        memory.llm.call_structured.assert_not_awaited()
        assert await memory.remember(request) == result
        build = await memory.consolidate()
        assert not build.report.failures
        assert [c.kwargs['debug_label'] for c in memory.llm.call_structured.call_args_list] == ["memory-presentation"]
        assert memory.artifacts.get_claim(result.claim_id).text == request.text
        assert len(memory.artifacts.list_claims()) == 1
        assert not any(artifact_integrity(memory)["issues"].values())


@pytest.mark.asyncio
async def test_retry_after_restart_does_not_reactivate_withdrawn_memory(tmp_path):
    request = RememberRequest("A saved statement.", "stable")
    with Mycelium(tmp_path) as memory:
        result = await memory.remember(request)
        claim = memory.artifacts.get_claim(result.claim_id)
        claim.status = "retracted"
        memory.artifacts.save_claim(claim)
    with Mycelium(tmp_path) as memory:
        assert await memory.remember(request) == result
        assert memory.artifacts.get_claim(result.claim_id).status == "retracted"
        assert len(memory.artifacts.list_claims()) == 1
        with pytest.raises(ValueError, match="different input"):
            await memory.remember(RememberRequest("Changed statement.", "stable"))


@pytest.mark.asyncio
async def test_remember_rolls_back_capture_when_subject_or_claim_write_fails(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        with pytest.raises(FileNotFoundError):
            await memory.remember(RememberRequest("A statement.", "missing", "no-such-subject"))
        assert memory.artifacts.list_sources() == []
        assert memory.artifacts.list_ingestion_operations() == []
        def fail(claim):
            raise RuntimeError("write failed")
        monkeypatch.setattr(memory.artifacts, "save_claim", fail)
        with pytest.raises(RuntimeError, match="write failed"):
            await memory.remember(RememberRequest("A statement.", "failed"))
        assert memory.artifacts.list_sources() == []
        assert memory.artifacts.list_episodes() == []


@pytest.mark.asyncio
async def test_publication_failure_keeps_saved_memory_retryable_without_duplication(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        original = memory.db.publish
        def fail_publication():
            if not memory.db.depth:
                raise OSError("disk unavailable")
        monkeypatch.setattr(memory.db, "publish", fail_publication)
        request = RememberRequest("A durable statement.", "disk-failure")
        with pytest.raises(OSError):
            await memory.remember(request)
        assert len(memory.artifacts.list_claims()) == 1
        monkeypatch.setattr(memory.db, "publish", original)
        saved = await memory.remember(request)
        assert memory.artifacts.get_claim(saved.claim_id).text == request.text
        assert len(memory.artifacts.list_claims()) == 1


@pytest.mark.asyncio
async def test_remember_http_contract(tmp_path, monkeypatch):
    from fastapi import FastAPI
    import httpx
    from server.api import memory_lifecycle
    with Mycelium(tmp_path) as memory:
        monkeypatch.setattr(memory_lifecycle, "get_mem", lambda: memory)
        # Call in the owning thread: the production store deliberately rejects cross-thread access.
        app = FastAPI()
        app.include_router(memory_lifecycle.router, prefix="/memory")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/memory/remember", json={"text": "Saved via API.", "idempotency_key": "http"})
            assert response.status_code == 200
            assert memory.artifacts.get_claim(response.json()["claim_id"]).text == "Saved via API."
            assert (await client.post("/memory/remember", json={"text": "  "})).status_code == 409
            assert (await client.post("/memory/remember", json={"text": "Text", "role": "system"})).status_code == 422
