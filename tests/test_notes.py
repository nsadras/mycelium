import asyncio
from dataclasses import replace
import io
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engram.config import EngramConfig
from engram.pipeline import EngramService
from engram.store import EngramStore
from engram.notes import NoteService
from engram.note_models import CreateNote, UpdateNote, NoteOrigin, TEXT_LIMIT
from engram.note_store import NoteConflict
from mycelium.core import Mycelium
from mycelium.artifacts import ClaimProvenance
from mycelium.lifecycle_transaction import mutation_lock
from tests.memory_helpers import claim
from server.api import notes as api
from server.upload_limits import AudioUploadLimitMiddleware


@pytest.fixture
def service(tmp_path):
    mem = Mycelium(store_path=tmp_path / "memory", memory_profile="none")
    config = EngramConfig(store_path=tmp_path / "engram", audio_dir=tmp_path / "audio")
    config.ensure_dirs()
    engram = EngramService(
        config,
        EngramStore(config.db_path),
        lambda: mem,
        transcriber_factory=lambda: SimpleNamespace(
            transcribe_audio=lambda path: [
                SimpleNamespace(
                    start_seconds=1.5, end_seconds=3.0, text="Recorded words"
                )
            ]
        ),
    )
    yield NoteService(engram)
    mem.close()


def save(service, text="A thought", key="one", **kwargs):
    return service.create_text(CreateNote(text=text, idempotency_key=key, **kwargs))


def sources(service):
    return service.engram.get_mem().artifacts.list_sources()


@pytest.mark.asyncio
async def test_exact_text_and_idempotent_capture_without_models(service):
    text = "  # My note\r\n\r\nUSER: not a conversation header\n\n  雪 🪴  "
    note = save(service, text)
    assert service.response(note)["text"] == text
    assert save(service, text)["id"] == note["id"]
    with pytest.raises(NoteConflict):
        save(service, "Changed text")
    await service.sync_pending()
    assert "".join(s.content for s in sources(service)[0].segments) == text
    assert sources(service)[0].source_type == "personal_note"
    await service.sync_pending()
    assert len(sources(service)) == 1


@pytest.mark.asyncio
async def test_replacement_retracts_old_evidence_preserves_independent_support(service):
    first = save(service, "Original evidence")
    independent = save(service, "Independent evidence", key="other")
    await service.sync_pending()
    mem = service.engram.get_mem()
    old = next(
        s for s in sources(service) if s.metadata["engram_note_id"] == first["id"]
    )
    other = next(
        s for s in sources(service) if s.metadata["engram_note_id"] == independent["id"]
    )
    only = replace(
        claim("only", "Original fact", first["created_at"]),
        provenance=[ClaimProvenance(old.source_id, [old.segments[0].segment_id])],
    )
    shared = replace(
        claim("shared", "Supported elsewhere", first["created_at"]),
        provenance=[
            *only.provenance,
            ClaimProvenance(other.source_id, [other.segments[0].segment_id]),
        ],
    )
    mem.artifacts.save_claim(only)
    mem.artifacts.save_claim(shared)
    changed = await service.update(
        first["id"], UpdateNote(expected_revision=1, text="Corrected evidence")
    )
    with pytest.raises(NoteConflict):
        await service.update(
            first["id"], UpdateNote(expected_revision=1, text="Stale edit")
        )
    await service.sync_pending()
    assert mem.artifacts.get_source(old.source_id).status == "retracted"
    assert mem.artifacts.get_claim("only").status == "retracted"
    assert mem.artifacts.get_claim("shared").status == "active"
    assert service.store.revision(first["id"], 1)["text"] == "Original evidence"
    count = len(sources(service))
    await service.update(
        first["id"],
        UpdateNote(expected_revision=changed["revision"], title="Better title"),
    )
    await service.sync_pending()
    assert len(sources(service)) == count
    await service.delete(first["id"])
    await service.sync_pending()
    assert all(
        s.status == "retracted"
        for s in sources(service)
        if s.metadata["engram_note_id"] == first["id"]
    )
    assert mem.artifacts.get_claim("shared").status == "active"
    with pytest.raises(NoteConflict):
        save(service, "Original evidence")


@pytest.mark.asyncio
async def test_update_before_capture_admits_only_latest_and_origin_is_not_user_authorship(
    service,
):
    origin = NoteOrigin(
        app="Verso",
        document_id="book",
        document_title="Notebook",
        url="http://localhost:8001/?topic=book",
        selection_id="selection-a",
    )
    note = save(service, "A selected passage", origin=origin)
    await service.update(
        note["id"], UpdateNote(expected_revision=1, text="Updated selection")
    )
    another = save(
        service,
        "A second passage",
        key="second",
        origin=origin.model_copy(update={"selection_id": "selection-b"}),
    )
    await service.sync_pending()
    assert another["id"] != note["id"] and len(sources(service)) == 2
    source = next(
        s for s in sources(service) if s.metadata["engram_note_id"] == note["id"]
    )
    assert source.segments[0].content == "Updated selection"
    assert source.participants == [] and source.segments[0].speaker is None
    assert source.metadata["origin"]["document_title"] == "Notebook"
    with pytest.raises(ValueError):
        NoteOrigin(**{**origin.model_dump(), "url": "javascript:alert(1)"})


@pytest.mark.asyncio
async def test_crash_after_capture_before_receipt_recovers_then_deletes_without_duplicates(
    service, monkeypatch
):
    note = save(service)
    state = service.store.state

    def crash(identifier, **changes):
        if changes.get("memory_status") == "queued":
            raise RuntimeError("Interrupted receipt")
        return state(identifier, **changes)

    monkeypatch.setattr(service.store, "state", crash)
    with pytest.raises(RuntimeError):
        await service.sync(note["id"])
    assert len(sources(service)) == 1
    restarted = NoteService(service.engram)
    await restarted.sync_pending()
    assert len(sources(service)) == 1
    assert restarted.store.get(note["id"])["memory_status"] == "queued"
    await restarted.delete(note["id"])
    await restarted.sync_pending()
    assert sources(service)[0].status == "retracted"


@pytest.mark.asyncio
async def test_audio_saved_before_transcription_and_corrections_keep_timing(service):
    note = await service.upload(
        stream=io.BytesIO(b"fake audio"), filename="phone.webm", title="", key="audio"
    )
    assert (
        note["status"] == "queued"
        and Path(note["audio_path"]).read_bytes() == b"fake audio"
    )
    repeated = await service.upload(
        stream=io.BytesIO(b"fake audio"), filename="phone.webm", title="", key="audio"
    )
    assert (
        repeated["id"] == note["id"]
        and len(list(service.engram.config.audio_dir.iterdir())) == 1
    )
    await service.transcribe(note["id"])
    await service.sync_pending()
    note = service.store.get(note["id"])
    assert note["text"] == "Recorded words"
    segment = note["segments"][0]
    updated = await service.update(
        note["id"],
        UpdateNote(
            expected_revision=note["revision"],
            segments=[{"id": segment["id"], "text": "Correct words"}],
        ),
    )
    assert updated["segments"][0] == {**segment, "text": "Correct words"}
    await service.sync_pending()
    assert (
        len(sources(service)) == 2
        and sum(s.status == "active" for s in sources(service)) == 1
    )
    await service.delete(note["id"])
    await service.sync_pending()
    await service.cleanup_deleted()
    assert not Path(note["audio_path"]).exists()


@pytest.mark.asyncio
async def test_deleted_audio_cleanup_failure_is_visible_and_retryable(
    service, monkeypatch
):
    note = await service.upload(
        stream=io.BytesIO(b"audio"), filename="voice.webm", title="", key="audio"
    )
    await service.delete(note["id"])
    await service.sync_pending()
    audio_path = Path(note["audio_path"])
    original_unlink = Path.unlink

    def deny_audio_delete(path, *args, **kwargs):
        if path == audio_path:
            raise PermissionError("Audio cannot be removed")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_audio_delete)
        await service.cleanup_deleted()
    failed = service.store.list()[0]
    assert failed["deleted"] and failed["memory_status"] == "failed"
    assert "Audio cleanup failed" in failed["error"] and audio_path.exists()

    await service.retry(note["id"])
    await service.sync_pending()
    await service.cleanup_deleted()
    assert not audio_path.exists() and service.store.list() == []


@pytest.mark.asyncio
async def test_empty_transcription_and_failed_sync_are_retryable(service, monkeypatch):
    note = await service.upload(
        stream=io.BytesIO(b"audio"), filename="voice.m4a", title="", key="audio"
    )
    monkeypatch.setattr(
        service.engram,
        "transcriber_factory",
        lambda: SimpleNamespace(transcribe_audio=lambda path: []),
    )
    await service.transcribe(note["id"])
    assert service.store.get(note["id"])["status"] == "failed"
    assert Path(note["audio_path"]).exists() and not sources(service)
    await service.retry(note["id"])
    assert service.store.get(note["id"])["status"] == "queued"
    written = save(service)
    mem = service.engram.get_mem()
    ingest = mem.ingest_source

    async def fail(_):
        raise RuntimeError("Storage unavailable")

    monkeypatch.setattr(mem, "ingest_source", fail)
    await service.sync_pending()
    assert service.store.get(written["id"])["memory_status"] == "failed"
    monkeypatch.setattr(mem, "ingest_source", ingest)
    await service.retry(written["id"])
    await service.sync_pending()
    assert service.store.get(written["id"])["memory_status"] == "queued"


@pytest.mark.asyncio
async def test_deleted_recording_cannot_be_restored_by_late_transcription(
    service, monkeypatch
):
    started, release = threading.Event(), threading.Event()

    def transcribe(path):
        started.set()
        assert release.wait(5)
        assert Path(path).exists()
        return [SimpleNamespace(start_seconds=0, end_seconds=1, text="Late words")]

    monkeypatch.setattr(
        service.engram,
        "transcriber_factory",
        lambda: SimpleNamespace(transcribe_audio=transcribe),
    )
    note = await service.upload(
        stream=io.BytesIO(b"audio"), filename="voice.wav", title="", key="audio"
    )
    job = asyncio.create_task(service.transcribe(note["id"]))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        await service.delete(note["id"])
        await service.sync_pending()
        cleanup = asyncio.create_task(service.cleanup_deleted())
        await asyncio.sleep(0)
        assert not cleanup.done()
        release.set()
        await job
        await cleanup
        assert service.store.get(note["id"])["deleted"]
        assert not sources(service) and not Path(note["audio_path"]).exists()
    finally:
        release.set()
        await asyncio.gather(job, return_exceptions=True)


@pytest.mark.asyncio
async def test_restart_resumes_durable_queue_and_serializes_with_memory_build(service):
    note = save(service)
    audio = await service.upload(
        stream=io.BytesIO(b"audio"), filename="voice.ogg", title="", key="audio"
    )
    service.store.state(audio["id"], status="transcribing")
    mem = service.engram.get_mem()
    async with mutation_lock(mem.artifacts.root):
        service.start()
        await asyncio.sleep(0.02)
        assert not sources(service)
    try:
        for _ in range(100):
            if service.store.get(audio["id"])["memory_status"] == "queued":
                break
            await asyncio.sleep(0.01)
        assert service.store.get(audio["id"])["status"] == "ready"
        assert service.store.get(note["id"])["memory_status"] == "queued"
        assert len(sources(service)) == 2
    finally:
        await service.close()


@pytest.fixture
def client(service, monkeypatch):
    monkeypatch.setattr(api, "get_notes", lambda: service)
    app = FastAPI()
    app.add_middleware(AudioUploadLimitMiddleware, max_body_bytes=lambda: 2048)
    app.include_router(api.router, prefix="/api/engram/notes")
    with TestClient(app) as client:
        yield client


def test_http_text_upload_conflicts_and_deleted_visibility(client):
    data = {"text": "\n Exact text  ", "idempotency_key": "http"}
    saved = client.post("/api/engram/notes", json=data)
    assert saved.status_code == 201 and saved.json()["text"] == data["text"]
    identifier = saved.json()["id"]
    assert (
        client.post("/api/engram/notes", json={**data, "text": "different"}).status_code
        == 409
    )
    rows = client.get("/api/engram/notes").json()
    assert rows[0]["preview"] == data["text"] and "text" not in rows[0]
    assert (
        client.patch(
            f"/api/engram/notes/{identifier}",
            json={"expected_revision": 99, "text": "new"},
        ).status_code
        == 409
    )
    upload = client.post(
        "/api/engram/notes/upload",
        data={"idempotency_key": "file"},
        files={"file": ("thought.md", b" # Exact Markdown\r\n", "text/markdown")},
    )
    assert (
        upload.status_code == 201 and upload.json()["text"] == " # Exact Markdown\r\n"
    )
    assert (
        client.post(
            "/api/engram/notes/upload",
            data={"idempotency_key": "bad"},
            files={"file": ("bad.txt", b"\xff")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/engram/notes/upload",
            data={"idempotency_key": "huge"},
            files={"file": ("voice.wav", b"x" * 3000)},
        ).status_code
        == 413
    )
    assert (
        client.post(
            "/api/engram/notes",
            json={"text": "x" * (TEXT_LIMIT + 1), "idempotency_key": "large"},
        ).status_code
        == 422
    )
    assert client.delete(f"/api/engram/notes/{identifier}").status_code == 202
    assert client.get(f"/api/engram/notes/{identifier}").status_code == 404
    assert (
        client.patch(
            f"/api/engram/notes/{identifier}",
            json={"expected_revision": 1, "text": "resurrect"},
        ).status_code
        == 409
    )


@pytest.mark.asyncio
async def test_deletion_after_unrecorded_capture_retracts_it(service, monkeypatch):
    note = save(service)
    original = service.store.state

    def fail(identifier, **changes):
        if changes.get("memory_status") == "queued":
            raise RuntimeError("Receipt lost")
        return original(identifier, **changes)

    monkeypatch.setattr(service.store, "state", fail)
    with pytest.raises(RuntimeError):
        await service.sync(note["id"])
    await service.delete(note["id"])
    await service.sync_pending()
    assert sources(service)[0].status == "retracted"


@pytest.mark.asyncio
async def test_build_flushes_text_while_transcription_waits_and_blocks_failed_sync(
    service, monkeypatch
):
    from server import runtime
    from mycelium.models import DreamReport
    from mycelium.operations import ConsolidationResult
    from unittest.mock import AsyncMock

    note = save(service)
    mem = service.engram.get_mem()

    async def consolidate(_request):
        assert service.store.get(note["id"])["memory_status"] == "queued"
        return ConsolidationResult(
            report=DreamReport(pages_updated=0, pages_created=0, entries_consolidated=0)
        )

    monkeypatch.setattr(runtime, "_notes_service", service)
    monkeypatch.setattr(runtime, "get_mem", lambda: mem)
    monkeypatch.setattr(runtime, "_dream_lock", None)
    monkeypatch.setattr(runtime, "_execution_gate", None)
    monkeypatch.setattr(mem, "consolidate", AsyncMock(side_effect=consolidate))
    async with service.engram._processing_lock:
        await runtime.run_consolidation()
    assert len(sources(service)) == 1
    service.store.state(note["id"], memory_status="failed", error="Withdrawal failed")
    with pytest.raises(NoteConflict, match="Retry"):
        await runtime.run_consolidation()
    assert mem.consolidate.await_count == 1


@pytest.mark.asyncio
async def test_worker_shutdown_waits_for_native_work_then_restart_recovers(
    service, monkeypatch
):
    started, release = threading.Event(), threading.Event()

    def transcribe(path):
        started.set()
        assert release.wait(5)
        return [SimpleNamespace(start_seconds=0, end_seconds=1, text="Recovered audio")]

    monkeypatch.setattr(
        service.engram,
        "transcriber_factory",
        lambda: SimpleNamespace(transcribe_audio=transcribe),
    )
    note = await service.upload(
        stream=io.BytesIO(b"audio"), filename="voice.wav", title="", key="shutdown"
    )
    service.start()
    assert await asyncio.to_thread(started.wait, 5)
    close = asyncio.create_task(service.close())
    try:
        await asyncio.sleep(0.01)
        assert not close.done() and service.engram._processing_lock.locked()
    finally:
        release.set()
        await close
    assert service.store.get(note["id"])["status"] == "transcribing"
    restarted = NoteService(service.engram)
    restarted.start()
    try:
        for _ in range(100):
            if restarted.store.get(note["id"])["memory_status"] == "queued":
                break
            await asyncio.sleep(0.01)
        assert restarted.store.get(note["id"])["text"] == "Recovered audio"
    finally:
        await restarted.close()
