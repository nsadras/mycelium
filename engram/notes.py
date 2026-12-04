"""Note capture and a durable, local transcription/memory work queue."""

import asyncio
import hashlib
import logging
import math
import os
from pathlib import Path
import uuid

from engram.jobs import finish_before_cancelling
from engram.note_models import (
    AUDIO_TYPES,
    TEXT_LIMIT,
    CreateNote,
    UpdateNote,
    validate_text,
)
from engram.note_store import NoteStore, NoteConflict, digest
from mycelium.artifacts import SourceSegment
from mycelium.claim_lifecycle import ClaimLifecycleService
from mycelium.lifecycle_transaction import mutation_lock
from mycelium.operations import SourceInput

logger = logging.getLogger(__name__)


class NoteService:
    def __init__(self, engram):
        self.engram = engram
        self.store = NoteStore(engram.store)
        self.wake = asyncio.Event()
        self.task = None
        self.locks = {}

    def lock(self, identifier):
        return self.locks.setdefault(identifier, asyncio.Lock())

    def start(self):
        if self.task is not None:
            return
        for note in self.store.list(work=True):
            if note["status"] == "transcribing":
                self.store.state(note["id"], status="queued")
        # Only our own orphan uploads, left before the database receipt committed.
        with self.store.connect() as db:
            owned = {
                row[0]
                for row in db.execute(
                    "SELECT audio_path FROM notes WHERE audio_path IS NOT NULL"
                )
            }
        for path in self.engram.config.audio_dir.glob("note-*"):
            if str(path) not in owned and path.is_file():
                path.unlink()
        self.task = asyncio.create_task(self.run())
        self.wake.set()

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    def create_text(self, request: CreateNote):
        payload = request.model_dump(exclude={"idempotency_key"})
        key = request.idempotency_key
        input_digest = digest({"kind": "text", **payload})
        note = self.store.existing(key, input_digest)
        if note is None:
            note = self.store.create(
                kind="text", key=key, input_digest=input_digest, **payload
            )
        self.wake.set()
        return note

    async def upload(self, *, stream, filename, title, key):
        suffix = Path(filename or "").suffix.lower()
        if suffix in {".txt", ".md"}:
            raw = await finish_before_cancelling(
                asyncio.to_thread(stream.read, TEXT_LIMIT + 1)
            )
            if len(raw) > TEXT_LIMIT:
                raise ValueError("Note text exceeds the 1 MiB limit")
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("Text uploads must use UTF-8 encoding") from exc
            return self.create_text(
                CreateNote(text=text, title=title, idempotency_key=key)
            )
        if suffix not in AUDIO_TYPES:
            raise ValueError("Upload a supported audio file, .txt, or .md file")
        path = self.engram.config.audio_dir / f"note-{uuid.uuid4()}{suffix}"

        def persist():
            hasher, total = hashlib.sha256(), 0
            with path.open("xb") as target:
                while chunk := stream.read(1024 * 1024):
                    total += len(chunk)
                    if total > self.engram.config.max_upload_bytes:
                        raise ValueError(
                            "Audio upload exceeds the configured size limit"
                        )
                    hasher.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            if not total:
                raise ValueError("The audio file is empty")
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            input_digest = digest(
                dict(
                    kind="audio",
                    title=title,
                    audio_hash=hasher.hexdigest(),
                    format=suffix,
                )
            )
            prior = self.store.existing(key, input_digest)
            if prior is not None:
                path.unlink()
                return prior
            note = self.store.create(
                kind="audio",
                title=title,
                text="",
                origin=None,
                key=key,
                input_digest=input_digest,
                audio_path=str(path),
            )
            if note["audio_path"] != str(path):
                path.unlink()  # A concurrent retry committed the same receipt first.
            return note

        async def capture():
            try:
                return await asyncio.to_thread(persist)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            finally:
                self.wake.set()

        return await finish_before_cancelling(capture())

    async def update(self, identifier, request: UpdateNote):
        async with self.lock(identifier):
            result = self.store.update(identifier, request)
        self.wake.set()
        return result

    async def delete(self, identifier):
        async with self.lock(identifier):
            note = self.store.get(identifier)
            if not note["deleted"]:
                note = self.store.state(
                    identifier, deleted=True, memory_status="pending", error=None
                )
        self.wake.set()
        return note

    async def retry(self, identifier):
        async with self.lock(identifier):
            note = self.store.get(identifier)
            if note["memory_status"] == "failed":
                note = self.store.state(identifier, memory_status="pending", error=None)
            elif note["status"] == "failed" and not note["deleted"]:
                note = self.store.state(identifier, status="queued", error=None)
        self.wake.set()
        return note

    async def sync_pending(self, *, strict=False):
        """Also called before Build so a long recording cannot delay text capture."""
        for note in self.store.list(work=True):
            if note["deleted"] or note["status"] == "ready":
                try:
                    await finish_before_cancelling(self.sync(note["id"]))
                except Exception as exc:
                    self.store.state(
                        note["id"],
                        memory_status="failed",
                        error=f"Memory synchronization failed: {exc}",
                    )
                    logger.exception(
                        "Note memory synchronization failed: %s", note["id"]
                    )
        if strict and any(n["memory_status"] == "failed" for n in self.store.list()):
            raise NoteConflict(
                "Some notes could not synchronize with memory. Retry their failed operations in Engram Notes before building memory."
            )

    async def sync(self, identifier):
        async with self.lock(identifier):
            note = self.store.get(identifier)
            if note["memory_status"] != "pending":
                return
            mem = self.engram.get_mem()
            async with mutation_lock(mem.artifacts.root):
                # Metadata locates even captures committed just before an interrupted receipt.
                for source in mem.artifacts.list_sources():
                    if (
                        source.metadata.get("engram_note_id") != identifier
                        or source.status != "active"
                    ):
                        continue
                    if (
                        note["deleted"]
                        or source.metadata.get("note_revision")
                        != note["evidence_revision"]
                    ):
                        await ClaimLifecycleService(
                            mem.artifacts,
                            mem.consolidator.materializer,
                            mem.consolidator.views,
                        ).retract_source(
                            source.source_id,
                            reason="Note deleted"
                            if note["deleted"]
                            else "Note content replaced",
                        )
                if note["deleted"]:
                    # The transcription holds this same device lock until native work exits.
                    # Cleanup is handled by the worker after transcription; memory withdrawal
                    # need not wait for the device when Build flushes pending changes.
                    self.store.state(identifier, memory_status="withdrawn", error=None)
                    return
                body = self.store.revision(identifier, note["evidence_revision"])
                if note["status"] != "ready" or not body["text"].strip():
                    return
                personal = body["origin"] is None
                spans = body["segments"] or [dict(id="text", text=body["text"])]
                segments = tuple(
                    SourceSegment(
                        segment_id=s["id"],
                        index=i,
                        content=s["text"],
                        speaker="user" if personal else None,
                        role="user" if personal else None,
                        participant_id="user" if personal else None,
                        start_seconds=s.get("start_seconds"),
                        end_seconds=s.get("end_seconds"),
                    )
                    for i, s in enumerate(spans)
                )
                await mem.ingest_source(
                    SourceInput(
                        transcript=body["text"],
                        session_id=f"note-{identifier}",
                        source_type="selected_note"
                        if not personal
                        else "voice_note"
                        if note["kind"] == "audio"
                        else "personal_note",
                        occurred_at=body["captured_at"],
                        participants=("user",) if personal else (),
                        segments=segments,
                        metadata=dict(
                            engram_note_id=identifier,
                            note_revision=note["evidence_revision"],
                            title=body["title"],
                            origin=body["origin"],
                        ),
                        idempotency_key=f"engram-note:{identifier}:{note['evidence_revision']}",
                    )
                )
                self.store.state(identifier, memory_status="queued", error=None)

    async def transcribe(self, identifier):
        async with self.engram._processing_lock:
            note = self.store.get(identifier)
            if note["deleted"] or note["status"] not in {"queued", "transcribing"}:
                return
            self.store.state(identifier, status="transcribing", error=None)
            try:
                spans = await finish_before_cancelling(
                    asyncio.to_thread(
                        lambda: self.engram.transcriber_factory().transcribe_audio(
                            note["audio_path"]
                        )
                    )
                )
                segments = [
                    dict(
                        id=str(i),
                        start_seconds=s.start_seconds,
                        end_seconds=s.end_seconds,
                        text=s.text,
                    )
                    for i, s in enumerate(spans)
                ]
                validate_text("\n".join(s["text"] for s in segments))
                if any(
                    not math.isfinite(s[k]) or s[k] < 0
                    for s in segments
                    for k in ("start_seconds", "end_seconds")
                ) or any(s["end_seconds"] < s["start_seconds"] for s in segments):
                    raise ValueError("The transcription contains invalid timestamps")
                async with self.lock(identifier):
                    self.store.save_transcript(identifier, segments)
            except Exception as exc:
                self.store.state(
                    identifier, status="failed", error=f"Transcription failed: {exc}"
                )
                logger.exception("Note transcription failed: %s", identifier)

    async def cleanup_deleted(self):
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT id, audio_path FROM notes WHERE deleted=1 AND memory_status='withdrawn' AND audio_path IS NOT NULL"
            ).fetchall()
        if not rows:
            return
        # Never wait for the device while holding a note/memory lock.
        async with self.engram._processing_lock:
            for row in rows:
                try:
                    path = Path(row["audio_path"]).resolve()
                    if not path.is_relative_to(self.engram.config.audio_dir.resolve()):
                        raise ValueError("Note audio is outside its storage directory")
                    path.unlink(missing_ok=True)
                    self.store.state(row["id"], audio_path=None)
                except Exception as exc:
                    self.store.state(
                        row["id"],
                        memory_status="failed",
                        error=f"Audio cleanup failed: {exc}",
                    )
                    logger.exception("Note audio cleanup failed: %s", row["id"])

    async def run(self):
        while True:
            await self.wake.wait()
            self.wake.clear()
            try:
                await self.sync_pending()
                await self.cleanup_deleted()
                queued = [
                    n
                    for n in self.store.list(work=True)
                    if not n["deleted"] and n["status"] == "queued"
                ]
                if queued:
                    await self.transcribe(queued[0]["id"])
                    self.wake.set()
            except Exception:
                logger.exception("Note worker failed; pending work is preserved")

    def response(self, note):
        return {
            k: note[k]
            for k in (
                "id",
                "kind",
                "title",
                "text",
                "segments",
                "origin",
                "revision",
                "created_at",
                "updated_at",
                "status",
                "memory_status",
                "error",
                "deleted",
            )
        } | {
            "preview": note["text"][:200],
            "audio_url": f"/api/engram/notes/{note['id']}/audio"
            if note["audio_path"] and not note["deleted"]
            else None,
        }
