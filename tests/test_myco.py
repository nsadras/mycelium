import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mycelium.config import Config
from mycelium.budget import count_tokens
from mycelium.database import MemoryDatabase
from myco.context import build_context
from myco.execution import ExecutionGate
from myco.schedules import RoutineInput, Schedule, occurrence, utc_now
from myco.service import MycoService
from myco.store import MycoStore
from myco.tools import MycoTools


@pytest.fixture
def store(tmp_path):
    db = MemoryDatabase(tmp_path)
    yield MycoStore(db)
    db.close()


def weekly(**kwargs):
    return RoutineInput(name="Review", instruction="Review current work.", sources=[], schedule={
        "kind": "weekly", "timezone": "America/Los_Angeles", "weekdays": list(range(7)), "hour": 8, **kwargs})


def service_for(store, generator=None):
    config = Config.defaults()
    config.llm.reasoning_enabled = False
    mem = SimpleNamespace(db=store.db, store_path=store.db.root, config=config, ingest_source=AsyncMock())
    google = SimpleNamespace(status=lambda: {"connected": False, "calendars": ["primary"], "account": "example@example.test"})
    return MycoService(mem, ExecutionGate(), google=google, **({"generator": generator} if generator else {}))


def test_dst_gap_and_repeated_hour_are_single_occurrences():
    spring = weekly(hour=2, minute=30).schedule
    assert occurrence(spring, datetime.fromisoformat("2026-03-08T09:00:00+00:00"), next_=True) == datetime.fromisoformat("2026-03-08T10:00:00+00:00")
    fall = weekly(hour=1, minute=30).schedule
    first_fold = datetime.fromisoformat("2026-11-01T08:30:00+00:00")
    assert occurrence(fall, first_fold + timedelta(minutes=40), next_=False) == first_fold
    assert occurrence(fall, first_fold, next_=True).date().isoformat() == "2026-11-02"


def test_schedule_validation_and_one_time():
    with pytest.raises(ValueError):
        Schedule(kind="once", timezone="UTC", at="2026-01-01T08:00:00")
    with pytest.raises(ValueError):
        weekly(weekdays=[7])
    with pytest.raises(ValueError):
        weekly(timezone="Not/AZone")
    schedule = Schedule(kind="once", timezone="UTC", at="2026-01-01T08:00:00Z")
    assert occurrence(schedule, datetime.fromisoformat("2026-01-02T00:00:00Z"), next_=True) is None


def test_missed_runs_coalesce_and_publication_is_atomic(store):
    routine = store.save_routine(weekly())
    routine["active_since"] = "2026-01-01T00:00:00Z"
    store.db.put("myco-routines", routine["id"], routine)
    before = datetime.fromisoformat("2026-12-01T18:00:00Z")
    yesterday = store.enqueue_due(before)[0]
    today = store.enqueue_due(before + timedelta(days=1))[0]
    assert store.db.get("myco-runs", yesterday["id"])["status"] == "cancelled"
    assert store.enqueue_due(before + timedelta(days=1))[0]["id"] == today["id"]
    today["context_cutoff"] = before.isoformat()
    store.publish(today, {"content": "A suggested priority"})
    store.publish(today, {"content": "Must not be duplicated"})
    assert len(store.conversation()["transcript"]) == 1
    assert store.conversation()["transcript"][0]["role"] == "assistant"
    assert store.db.get("myco-routines", routine["id"])["last_run_id"] == today["id"]
    store.recover()
    assert store.db.get("myco-runs", today["id"])["status"] == "succeeded"


def test_publication_rollback_and_recovery(store, monkeypatch):
    run = store.enqueue(message="Hello")
    run["context_cutoff"] = utc_now().isoformat()
    original = store.db.put

    def fail(kind, key, value):
        if kind == "myco-runs" and value["status"] == "succeeded":
            raise RuntimeError("Injected commit failure")
        return original(kind, key, value)
    monkeypatch.setattr(store.db, "put", fail)
    with pytest.raises(RuntimeError):
        store.publish(run, {"content": "Hello back"})
    assert [m["role"] for m in store.conversation()["transcript"]] == ["user"]
    monkeypatch.setattr(store.db, "put", original)
    store.recover()
    assert store.db.get("myco-runs", run["id"])["status"] == "interrupted"


def test_each_routine_keeps_its_own_previous_output_and_all_chat_updates(store):
    a, b = store.save_routine(weekly()), store.save_routine(weekly(hour=9))
    cutoff = utc_now() - timedelta(days=1)
    for routine, content in [(a, "Earlier brief"), (b, "Weekly reflection")]:
        run = store.enqueue(routine=routine)
        run["context_cutoff"] = cutoff.isoformat()
        store.publish(run, {"content": content})
    store.sessions.save("ordinary", {"query": "Project", "transcript": [
        {"role": "user", "content": "I sent the document.", "timestamp": (cutoff + timedelta(hours=2)).isoformat()}]})
    run = store.enqueue(routine=a)
    run["context_cutoff"] = utc_now().isoformat()
    context, updates = build_context(store, run)
    assert context["previous_routine_output"] == "Earlier brief"
    assert any(item["content"] == "I sent the document." for item in updates)
    assert not any(item["content"] == "Weekly reflection" for item in updates)
    assert store.db.ids("claims") == []  # No consolidation is necessary to see this update.


def test_interactive_followup_can_see_prior_briefs_and_keeps_chronological_order(store):
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    run["context_cutoff"] = utc_now().isoformat()
    store.publish(run, {"content": "Suggested priorities to discuss"})
    now = utc_now()
    store.sessions.save("ordinary", {"query": "Progress", "transcript": [
        {"role": "user", "content": "Earlier", "timestamp": (now - timedelta(hours=1)).isoformat()},
        {"role": "user", "content": "Later", "timestamp": now.astimezone(timezone(timedelta(hours=-8))).isoformat()},
    ]})
    followup = store.enqueue(message="Adjust those priorities")
    followup["context_cutoff"] = utc_now().isoformat()
    context, updates = build_context(store, followup)
    assert any(item["content"] == "Suggested priorities to discuss" for item in context["conversation_updates"])
    assert [item["content"] for item in updates if item["reference"].startswith("ordinary:")] == ["Earlier", "Later"]


def test_routine_context_uses_local_calendar_date(store):
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    run["context_cutoff"] = "2026-12-04T03:00:00+00:00"
    context, _ = build_context(store, run)
    assert context["as_of"] == "2026-12-03T19:00:00-08:00"


def test_large_previous_brief_is_bounded_and_remains_readable_by_reference(store):
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    run["context_cutoff"] = utc_now().isoformat()
    store.publish(run, {"content": "日程" * 3000})
    next_run = store.enqueue(routine=routine)
    next_run["context_cutoff"] = utc_now().isoformat()
    context, _ = build_context(store, next_run, budget=500)
    assert count_tokens(json.dumps(context, ensure_ascii=False)) <= 500
    assert context["previous_output_truncated"]
    assert context["previous_output_reference"] == "myco:0"


@pytest.mark.asyncio
async def test_history_overflow_can_be_read_without_semantic_matching(store):
    service = service_for(store)
    store.sessions.save("ordinary", {"query": "Work", "transcript": [
        {"role": "user", "content": "Long message " * 1500, "timestamp": (utc_now() - timedelta(hours=1)).isoformat()},
        {"role": "user", "content": "Finished it.", "timestamp": (utc_now() - timedelta(minutes=1)).isoformat()},
    ]})
    run = store.enqueue(message="Plan today")
    run["context_cutoff"] = utc_now().isoformat()
    context, updates = build_context(store, run, budget=300)
    assert context["earlier_updates_available"] == 1
    tools = MycoTools(service, run, updates)
    result = await tools.run("conversation_read", {"offset": 0})
    parsed = json.loads(result.result)
    assert parsed["next_content_offset"] == 3000
    assert parsed["reference"] == "ordinary:0"


@pytest.mark.asyncio
async def test_scheduled_execution_cannot_mutate_routines(store):
    service = service_for(store)
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    tools = MycoTools(service, run, [])
    assert "routine_manage" not in [d["function"]["name"] for d in tools.definitions]
    result = await tools.run("routine_manage", {"action": "delete", "routine_id": routine["id"]})
    assert result.metadata["failed"]
    assert len(store.routines()) == 1


@pytest.mark.asyncio
async def test_interactive_schedule_tool_persists_and_pause_cancels_queued(store):
    service = service_for(store)
    run = store.enqueue(message="Schedule a review")
    tools = MycoTools(service, run, [])
    saved = json.loads((await tools.run("routine_manage", {"action": "save", "routine": weekly().model_dump(mode="json")})).result)
    pending = service.enqueue_routine(saved["id"])
    await tools.run("routine_manage", {"action": "pause", "routine_id": saved["id"]})
    assert not store.db.get("myco-routines", saved["id"])["enabled"]
    assert store.db.get("myco-runs", pending["id"])["status"] == "cancelled"


@pytest.mark.asyncio
async def test_rejected_routine_tool_result_does_not_leave_a_saved_schedule(store):
    service = service_for(store)
    tools = MycoTools(service, store.enqueue(message="Schedule a review"), [])
    tools.remaining = 300
    data = weekly().model_dump(mode="json")
    data["instruction"] = "Review the supplied context. " * 200
    result = await tools.run("routine_manage", {"action": "save", "routine": data})
    assert result.metadata["failed"]
    assert "budget" in result.result
    assert store.routines() == []


@pytest.mark.asyncio
async def test_gate_prioritizes_interactive_and_releases_on_cancellation():
    gate = ExecutionGate()
    order = []

    async def enter(name, background):
        async with gate.enter(background=background):
            order.append(name)
    async with gate.enter():
        background = asyncio.create_task(enter("routine", True))
        interactive = asyncio.create_task(enter("user", False))
        await asyncio.sleep(0)
    await asyncio.gather(background, interactive)
    assert order == ["user", "routine"]
    async with gate.enter():
        cancelled = asyncio.create_task(enter("cancelled", False))
        await asyncio.sleep(0)
        cancelled.cancel()
        await asyncio.gather(cancelled, return_exceptions=True)
    assert not gate.busy and gate.interactive_waiters == 0


@pytest.mark.asyncio
async def test_failed_run_keeps_previous_successful_cutoff(store):
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    generator = AsyncMock(side_effect=ValueError("Model unavailable"))
    service = service_for(store, generator)
    await service.execute(run)
    assert store.db.get("myco-runs", run["id"])["status"] == "failed"
    assert "context_cutoff" not in store.db.get("myco-routines", routine["id"])
    assert not store.conversation()["transcript"]


@pytest.mark.asyncio
async def test_scheduled_output_is_derived_and_interactive_reply_is_captured(store):
    generator = AsyncMock(return_value={"content": "Suggested priorities"})
    service = service_for(store, generator)
    routine = store.save_routine(weekly())
    run = store.enqueue(routine=routine)
    await service.execute(run)
    service.mem.ingest_source.assert_not_awaited()
    user_run = service.enqueue_message("I already finished that")
    await service.execute(user_run)
    assert service.mem.ingest_source.await_count == 1
    source = service.mem.ingest_source.call_args.args[0]
    assert [segment.role for segment in source.segments] == ["user", "assistant"]
    assert source.idempotency_key == f"myco-turn:{user_run['id']}"
    assert [message["role"] for message in store.conversation()["transcript"]] == ["assistant", "user", "assistant"]


@pytest.mark.asyncio
async def test_source_capture_failure_preserves_reply_and_manual_retry(store):
    service = service_for(store, AsyncMock(return_value={"content": "Acknowledged"}))
    service.mem.ingest_source.side_effect = RuntimeError("storage failure")
    run = service.enqueue_message("An update")
    await service.execute(run)
    assert store.db.get("myco-runs", run["id"])["status"] == "succeeded"
    assert store.db.get("myco-runs", run["id"])["capture_status"] == "pending"
    service.mem.ingest_source.side_effect = None
    await service.capture_pending()
    assert store.db.get("myco-runs", run["id"])["capture_status"] == "captured"


@pytest.mark.asyncio
async def test_memory_reset_allows_recapturing_myco_turns_without_rebuilding_routines(tmp_path, monkeypatch):
    from mycelium import Mycelium
    from server import runtime

    with Mycelium(tmp_path / "memory") as memory:
        service = MycoService(memory, ExecutionGate(), generator=AsyncMock(return_value={"content": "Acknowledged"}))
        monkeypatch.setattr(runtime, "get_mem", lambda: memory)
        monkeypatch.setattr(runtime, "get_myco", lambda: service)
        run = service.enqueue_message("An update")
        await service.execute(run)
        routine = service.store.save_routine(weekly())
        await service.execute(service.enqueue_routine(routine["id"]))
        assert len(memory.artifacts.list_sources()) == 1
        runtime.clear_memory_store()
        assert not memory.artifacts.list_sources()
        await runtime.capture_saved_turns("myco")
        assert len(memory.artifacts.list_sources()) == 1
        assert len(service.store.routines()) == 1
        assert len(service.store.conversation()["transcript"]) == 3


@pytest.mark.asyncio
async def test_worker_processes_real_queue_and_shutdown(store):
    generator = AsyncMock(return_value={"content": "Done"})
    service = service_for(store, generator)
    service.start()
    try:
        run = service.enqueue_message("Hello")
        for _ in range(100):
            await asyncio.sleep(0.001)
            if store.db.get("myco-runs", run["id"])["status"] == "succeeded":
                break
        assert store.db.get("myco-runs", run["id"])["status"] == "succeeded"
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_myco_api_and_ordinary_session_separation(store, monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from server.api import myco, sessions
    service = service_for(store)
    service.store.conversation()
    store.sessions.save("ordinary", {"query": "Ordinary", "transcript": []})
    monkeypatch.setattr(myco, "get_myco", lambda: service)
    monkeypatch.setattr(sessions, "get_sessions", lambda: store.sessions)
    app = FastAPI()
    app.include_router(myco.router, prefix="/api/myco")
    app.include_router(sessions.router, prefix="/api/sessions")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/sessions/")).json() == [{"id": "ordinary", "query": "Ordinary"}]
        assert (await client.get("/api/sessions/myco")).status_code == 404
        assert (await client.post("/api/myco/messages", json={"message": "Hello"})).status_code == 202
        created = await client.post("/api/myco/routines", json=weekly().model_dump(mode="json"))
        assert created.status_code == 201
        identifier = created.json()["id"]
        assert (await client.post(f"/api/myco/routines/{identifier}/run")).status_code == 202
        assert (await client.patch(f"/api/myco/routines/{identifier}", json={"enabled": False})).json()["enabled"] is False
        assert (await client.delete(f"/api/myco/routines/{identifier}")).status_code == 200
