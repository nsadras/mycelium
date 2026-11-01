"""Opt-in native check of explicit saving, restoration, pinning, Build and chat.

MYCELIUM_RUN_AGENT_MEMORY=1 .venv/bin/pytest -q -s tests/test_agent_memory_integration.py
Uses the configured models and a fresh temporary store; no server is started.
"""

import asyncio
import json
import os
from dataclasses import asdict
from pathlib import Path

import pytest

from mycelium import Mycelium, PinRequest, RememberRequest
from mycelium.artifact_integrity import artifact_integrity
from mycelium.memory_tools import MEMORY_TOOL_DEFINITIONS
from server import runtime
from server.api import memory_context, sessions
from tests.session_support import configure_sessions, seed_sessions


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("MYCELIUM_RUN_AGENT_MEMORY") != "1",
                    reason="Set MYCELIUM_RUN_AGENT_MEMORY=1 to use the configured Ollama models")
@pytest.mark.asyncio
async def test_explicit_memories_restore_build_and_reach_chat(tmp_path, monkeypatch):
    print(f"Agent memory artifacts: {tmp_path}", flush=True)
    monkeypatch.setenv("MYCELIUM_LLM_DEBUG_DIR", str(tmp_path / "llm"))
    async with asyncio.timeout(240):
        with Mycelium(tmp_path / "store", config_path=Path(__file__).resolve().parents[1] / "mycelium.toml") as memory:
            for module in (runtime, memory_context, sessions):
                monkeypatch.setattr(module, "get_mem", lambda: memory)
            configure_sessions(monkeypatch, runtime, tmp_path / "store" / "sessions_meta.json")
            monkeypatch.setattr(runtime, "_meta_lock", None)
            monkeypatch.setattr(runtime, "_dream_lock", None)
            monkeypatch.setattr(runtime, "_session_locks", {})
            statements = (
                "When helping me plan, preserve options I have not decided between.",
                "For my courtyard planting project, I have not chosen between herbs and flowers.",
            )
            saved = [await memory.remember(RememberRequest(text, f"explicit-{i}", "you"))
                     for i, text in enumerate(statements)]
            await memory.pin(PinRequest(saved[0].claim_id))
            await memory.pin(PinRequest(saved[1].claim_id, "planting"))
            restored = await memory_context.context(memory_context.ContextRequest(session_id="planting"))
            (tmp_path / "restored.json").write_text(json.dumps(restored, indent=2))
            assert {r["record_id"] for r in restored["evidence"]["records"]} == {s.claim_id for s in saved}
            assert all(r["pin_ids"] for r in restored["evidence"]["records"])
            assert restored["build_status"]["pending_claims"] == 2
            other = await memory_context.context(memory_context.ContextRequest(session_id="other"))
            assert {r["record_id"] for r in other["evidence"]["records"]} == {saved[0].claim_id}

            # Native embeddings can find an explicitly saved statement before Build.
            found = await memory.retriever.search_evidence(
                "What have I decided about courtyard planting?", limit=6, budget_tokens=6000)
            assert saved[1].claim_id in found.evidence.claim_ids
            print("Restored and searched explicit memories; building their wiki views.", flush=True)
            build = await memory.consolidate()
            (tmp_path / "build.json").write_text(json.dumps(asdict(build), indent=2, default=str))
            assert not build.report.failures
            assert [memory.artifacts.get_claim(s.claim_id).text for s in saved] == list(statements)
            assert len(memory.artifacts.list_claims()) == 2
            assert not any(artifact_integrity(memory)["issues"].values())

            seed_sessions(runtime, {"planting": {"query": "Courtyard planting", "transcript": []}})
            call_messages = memory.llm.call_messages
            async def local_chat(messages, **kwargs):
                (tmp_path / "chat_prompt.json").write_text(json.dumps(messages, indent=2))
                kwargs["tool_definitions"] = MEMORY_TOOL_DEFINITIONS
                return await call_messages(messages, **kwargs)
            monkeypatch.setattr(memory.llm, "call_messages", local_chat)
            print("Build complete; resuming the pinned session with the configured model.", flush=True)
            response = await sessions.chat("planting", sessions.ChatRequest(
                message="Help me resume planning the courtyard planting. What have I decided so far?"))
            (tmp_path / "chat.json").write_text(json.dumps(response, indent=2))
            records = response["memory_workspace"]["evidence"]["records"]
            assert {r["record_id"] for r in records if r["pin_ids"]} == {s.claim_id for s in saved}
            assert {c["source_id"] for r in records for c in r["citations"]} >= {s.source_id for s in saved}
            assert response["capture_status"] == "captured", response["capture_error"]
            assert response["response"].strip()
            print(response["response"], flush=True)
