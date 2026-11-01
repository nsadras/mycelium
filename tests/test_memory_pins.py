from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from mycelium import Mycelium, PinRequest, RememberRequest, RetrievalRequest
from mycelium.budget import ContextBudgetError, count_message_tokens
from mycelium.artifacts import ReconsolidationProposal
from mycelium.claim_index import ClaimSearchHit
from mycelium.claim_lifecycle import ClaimLifecycleService
from mycelium.context_selection import AssistantContextSelection, AssistantContextSelector
from mycelium.operations import MemoryEvidence
from mycelium.operations import RetrievalError
from mycelium.memory_tools import MemoryToolset
from server.api.sessions import build_chat_prompt
from server.api import memory_context, memory_lifecycle
from tests.lifecycle_support import lifecycle_response


def pinned(result):
    return {r.record_id for r in result.evidence.records if r.pin_ids}


@pytest.mark.asyncio
async def test_pins_bypass_search_and_selection_respect_scope_and_survive_restart(tmp_path):
    with Mycelium(tmp_path) as memory:
        global_memory = await memory.remember(RememberRequest("Keep the stated uncertainty.", "global"))
        session_memory = await memory.remember(RememberRequest("This discussion is exploratory.", "session"))
        global_pin = await memory.pin(PinRequest(global_memory.claim_id))
        await memory.pin(PinRequest(session_memory.claim_id, "planning"))
        assert await memory.pin(PinRequest(global_memory.claim_id)) == global_pin
        memory.retriever.claim_index.search = AsyncMock(return_value=[])
        memory.llm.call_structured = AsyncMock(side_effect=AssertionError("Pins must not be selected by a model"))
        assert pinned(await memory.retrieve_context(RetrievalRequest("Unrelated request"))) == {global_memory.claim_id}
        assert pinned(await memory.retrieve_context(RetrievalRequest("", session_id="planning"))) == {global_memory.claim_id, session_memory.claim_id}
        assert pinned(await memory.retrieve_context(RetrievalRequest("", session_id="other"))) == {global_memory.claim_id}
        memory.llm.call_structured.assert_not_awaited()
    with Mycelium(tmp_path) as memory:
        assert len(memory.list_pins()) == 2
        result = await memory.retrieve_context(RetrievalRequest("", session_id="planning"))
        assert pinned(result) == {global_memory.claim_id, session_memory.claim_id}
        assert {s.source_id for s in result.evidence.sources} == {global_memory.source_id, session_memory.source_id}


@pytest.mark.asyncio
async def test_pin_limits_and_budgets_never_silently_drop_required_records(tmp_path):
    with Mycelium(tmp_path) as memory:
        saved = [await memory.remember(RememberRequest("A deliberate statement with useful context. " * 30, str(i))) for i in range(9)]
        for item in saved[:8]:
            await memory.pin(PinRequest(item.claim_id))
        with pytest.raises(ValueError, match="At most 8"):
            await memory.pin(PinRequest(saved[8].claim_id))
        assert len(memory.list_pins()) == 8
        with pytest.raises(ContextBudgetError, match="Pinned memories"):
            await memory.retrieve_context(RetrievalRequest("", budget_tokens=256))
        evidence = (await memory.retrieve_context(RetrievalRequest("", budget_tokens=16000))).evidence
        assert len(evidence.records) == 8  # More than the five optional retrieval slots.
        options = {"workspace_search_limit": 3, "workspace_evidence_budget_tokens": 6000}
        base, _, _ = build_chat_prompt({"transcript": []}, "Continue", MemoryEvidence(), budget_tokens=16000, **options)
        with pytest.raises(ContextBudgetError, match="Pinned memories"):
            build_chat_prompt({"transcript": []}, "Continue", evidence,
                              budget_tokens=count_message_tokens(base) + 20, **options)


@pytest.mark.asyncio
async def test_pin_tracks_correction_and_retraction_in_retrieval_and_live_workspace(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        memory.llm.call_structured = AsyncMock(side_effect=lifecycle_response)
        monkeypatch.setattr(memory.retriever.claim_index, "search", AsyncMock(return_value=[]))
        original = await memory.remember(RememberRequest("The user prefers morning updates.", "original", "you"))
        pin = await memory.pin(PinRequest(original.claim_id))
        before = await memory.retrieve_context(RetrievalRequest(""))
        service = ClaimLifecycleService(memory.artifacts, memory.consolidator.materializer, memory.consolidator.views)
        corrected = await service.correct_claim(original.claim_id, "The user prefers afternoon updates.", reason="Explicit correction")
        after = await memory.retrieve_context(RetrievalRequest(""))
        assert pinned(after) == {corrected.claim_ids[0]}
        assert after.evidence.records[0].pin_ids == (pin.pin_id,)
        refreshed = memory.retriever.refresh_evidence(before.evidence, budget_tokens=6000)
        assert {r.record_id for r in refreshed.records if r.pin_ids} == {corrected.claim_ids[0]}
        await service.retract_source(corrected.source_ids[0], reason="Withdraw the correction's source")
        assert not pinned(await memory.retrieve_context(RetrievalRequest("")))
        refreshed = memory.retriever.refresh_evidence(refreshed, budget_tokens=6000)
        assert not any(r.pin_ids for r in refreshed.records)
        assert len(memory.list_pins()) == 1  # Remains inspectable and removable.
        await memory.unpin(pin.pin_id)
        await memory.unpin(pin.pin_id)
        assert memory.list_pins() == []


@pytest.mark.asyncio
async def test_unpin_and_changed_text_refresh_without_stale_required_context(tmp_path):
    with Mycelium(tmp_path) as memory:
        item = await memory.remember(RememberRequest("Initial wording.", "edit"))
        pin = await memory.pin(PinRequest(item.claim_id))
        before = await memory.retrieve_context(RetrievalRequest(""))
        claim = memory.artifacts.get_claim(item.claim_id)
        memory.artifacts.save_claim(replace(claim, text="Current wording."))
        refreshed = memory.retriever.refresh_evidence(before.evidence, budget_tokens=6000)
        assert refreshed.records[0].statement == "Current wording."
        assert refreshed.records[0].pin_ids == (pin.pin_id,)
        await memory.unpin(pin.pin_id)
        assert not any(r.pin_ids for r in memory.retriever.refresh_evidence(refreshed, budget_tokens=6000).records)
        assert not (await memory.retrieve_context(RetrievalRequest(""))).evidence.records


@pytest.mark.asyncio
async def test_concurrent_pin_change_invalidates_selection_snapshot(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        first, other, replacement = [await memory.remember(RememberRequest(text, str(i)))
            for i, text in enumerate(("Initial context.", "Related evidence.", "New pinned context."))]
        initial_pin = await memory.pin(PinRequest(first.claim_id))
        memory.retriever.claim_index.search = AsyncMock(return_value=[
            ClaimSearchHit(other.claim_id, "", "short_term", None, None, None, None, None)])
        calls = []
        async def select(self, query, evidence, **kwargs):
            assert not any(r.pin_ids for r in evidence.records)
            calls.append(evidence)
            if len(calls) == 1:
                await memory.unpin(initial_pin.pin_id)
                await memory.pin(PinRequest(replacement.claim_id))
            return AssistantContextSelection((), {})
        monkeypatch.setattr(AssistantContextSelector, "select_with_trace", select)
        result = await memory.retrieve_context(RetrievalRequest("Relevant evidence"))
        assert len(calls) == 2
        assert pinned(result) == {replacement.claim_id}


@pytest.mark.asyncio
async def test_pin_http_controls_and_context_scope(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        for module in (memory_context, memory_lifecycle):
            monkeypatch.setattr(module, "get_mem", lambda: memory)
        item = await memory.remember(RememberRequest("A session-specific constraint.", "scoped"))
        app = FastAPI()
        app.include_router(memory_lifecycle.router, prefix="/memory")
        app.include_router(memory_context.router, prefix="/memory")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            pin = await client.post("/memory/pins", json={"claim_id": item.claim_id, "session_id": "session-a"})
            assert pin.status_code == 200
            pin_id = pin.json()["pin_id"]
            assert (await client.post("/memory/pins", json={"claim_id": item.claim_id, "session_id": "session-a"})).json()["pin_id"] == pin_id
            assert (await client.get("/memory/pins")).json()[0]["current_claims"][0]["claim_id"] == item.claim_id
            assert (await client.post("/memory/context", json={})).json()["evidence"]["records"] == []
            context = (await client.post("/memory/context", json={"session_id": "session-a"})).json()
            assert context["evidence"]["records"][0]["pin_ids"] == [pin_id]
            assert (await client.delete(f"/memory/pins/{pin_id}")).status_code == 200
            assert (await client.get("/memory/pins")).json() == []
            assert (await client.post("/memory/pins", json={"claim_id": "missing"})).status_code == 404
            assert (await client.post("/memory/pins", json={"claim_id": item.claim_id, "session_id": " "})).status_code == 409


@pytest.mark.asyncio
async def test_pending_change_does_not_move_pin_and_source_reads_keep_current_review(tmp_path, monkeypatch):
    with Mycelium(tmp_path) as memory:
        monkeypatch.setattr(memory_context, "get_mem", lambda: memory)
        original = await memory.remember(RememberRequest("The current plan is undecided.", "original"))
        other = await memory.remember(RememberRequest("A later account describes a decision.", "later"))
        pin = await memory.pin(PinRequest(original.claim_id))
        request = memory_context.SourcesRequest(claim_ids=[original.claim_id])
        assert not (await memory_context.sources(request))["evidence"]["records"][0]["reviews"]
        proposal = ReconsolidationProposal("review", [other.claim_id], [original.claim_id],
            "supersedes", "Unconfirmed update", 0.7, "build", "2026-11-01T00:00:00+00:00")
        memory.artifacts.save_reconsolidation_proposal(proposal)
        evidence = (await memory.retrieve_context(RetrievalRequest(""))).evidence
        assert {r.record_id for r in evidence.records if r.pin_ids} == {original.claim_id}
        assert evidence.records[0].pin_ids == (pin.pin_id,)
        assert evidence.records[0].reviews[0].proposal_id == proposal.proposal_id
        assert (await memory_context.sources(request))["evidence"]["records"][0]["reviews"][0]["proposal_id"] == proposal.proposal_id
        memory.artifacts.save_reconsolidation_proposal(replace(proposal, status="rejected"))
        assert not (await memory_context.sources(request))["evidence"]["records"][0]["reviews"]


@pytest.mark.asyncio
async def test_broken_pin_fails_retrieval_and_tool_refresh_without_dropping_required_context(tmp_path):
    with Mycelium(tmp_path) as memory:
        saved = await memory.remember(RememberRequest("Required context.", "required"))
        await memory.pin(PinRequest(saved.claim_id))
        initial = (await memory.retrieve_context(RetrievalRequest(""))).evidence
        tools = MemoryToolset(memory.retriever, request="Continue", initial_evidence=initial)
        claim = memory.artifacts.get_claim(saved.claim_id)
        memory.artifacts.save_claim(replace(claim, status="superseded",
            links=[{"relation": "superseded_by", "target": saved.claim_id}]))
        with pytest.raises(RetrievalError, match="cyclic replacement"):
            await memory.retrieve_context(RetrievalRequest(""))
        with pytest.raises(RetrievalError, match="cyclic replacement"):
            await tools.run("memory_sources", {"claim_ids": [saved.claim_id]})
        assert any(r.pin_ids for r in tools.workspace.evidence.records)
