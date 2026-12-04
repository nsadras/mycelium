"""Durable captures, immutable revisions, and resumable work in Engram's database."""

import hashlib
import json
import uuid
from datetime import datetime, timezone

from engram.note_models import UpdateNote
from engram.store import EngramStore


class NoteConflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


class NoteStore:
    def __init__(self, store: EngramStore):
        self.connect = store._connect
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    revision INTEGER NOT NULL, evidence_revision INTEGER NOT NULL,
                    status TEXT NOT NULL, memory_status TEXT NOT NULL,
                    error TEXT, deleted INTEGER NOT NULL DEFAULT 0, audio_path TEXT,
                    idempotency_key TEXT NOT NULL UNIQUE, input_digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS note_revisions (
                    note_id TEXT NOT NULL REFERENCES notes(id), revision INTEGER NOT NULL,
                    body_json TEXT NOT NULL, PRIMARY KEY(note_id, revision)
                );
            """)

    def existing(self, key, input_digest):
        with self.connect() as db:
            row = db.execute(
                "SELECT id, input_digest, deleted FROM notes WHERE idempotency_key=?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        if row["input_digest"] != input_digest or row["deleted"]:
            raise NoteConflict(
                "This save key already belongs to different content or a deleted note"
            )
        return self.get(row["id"])

    def create(self, *, kind, title, text, origin, key, input_digest, audio_path=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id FROM notes WHERE idempotency_key=?", (key,)
            ).fetchone()
            if prior:
                return self.existing(key, input_digest)
            identifier, timestamp = str(uuid.uuid4()), now()
            body = dict(
                title=title.strip() or "Untitled note",
                text=text,
                segments=[],
                origin=origin,
                captured_at=timestamp,
            )
            db.execute(
                """INSERT INTO notes(id,kind,created_at,updated_at,revision,evidence_revision,status,memory_status,audio_path,idempotency_key,input_digest)
                          VALUES (?,?,?,?,1,1,?,'pending',?,?,?)""",
                (
                    identifier,
                    kind,
                    timestamp,
                    timestamp,
                    "queued" if kind == "audio" else "ready",
                    audio_path,
                    key,
                    input_digest,
                ),
            )
            db.execute(
                "INSERT INTO note_revisions VALUES (?,?,?)",
                (identifier, 1, json.dumps(body, ensure_ascii=False)),
            )
        return self.get(identifier)

    def get(self, identifier):
        with self.connect() as db:
            row = db.execute(
                """SELECT n.*, r.body_json FROM notes n JOIN note_revisions r
                ON r.note_id=n.id AND r.revision=n.revision WHERE n.id=?""",
                (identifier,),
            ).fetchone()
        if row is None:
            raise FileNotFoundError("Note not found")
        note = dict(row)
        note.update(json.loads(note.pop("body_json")))
        note["deleted"] = bool(note["deleted"])
        return note

    def revision(self, identifier, revision):
        with self.connect() as db:
            row = db.execute(
                "SELECT body_json FROM note_revisions WHERE note_id=? AND revision=?",
                (identifier, revision),
            ).fetchone()
        return json.loads(row["body_json"])

    def list(self, *, work=False):
        with self.connect() as db:
            if work:
                rows = db.execute(
                    "SELECT id FROM notes WHERE (deleted=1 AND memory_status='pending') OR (deleted=0 AND (status IN ('queued','transcribing') OR (status='ready' AND memory_status='pending'))) ORDER BY created_at"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id FROM notes WHERE deleted=0 OR memory_status!='withdrawn' ORDER BY created_at DESC"
                ).fetchall()
        return [self.get(row["id"]) for row in rows]

    def state(self, identifier, **changes):
        allowed = {"status", "memory_status", "error", "audio_path", "deleted"}
        if not changes or not changes.keys() <= allowed:
            raise ValueError("Invalid note state update")
        with self.connect() as db:
            db.execute(
                f"UPDATE notes SET {', '.join(key + '=?' for key in changes)}, updated_at=? WHERE id=?",
                (*changes.values(), now(), identifier),
            )
        return self.get(identifier)

    def update(self, identifier, request: UpdateNote):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            note = self.get(identifier)
            if note["deleted"] or note["revision"] != request.expected_revision:
                raise NoteConflict(
                    "This note changed. Reload it before saving your edits."
                )
            body = self.revision(identifier, note["revision"])
            evidence_changed = False
            if request.text is not None:
                if note["kind"] != "text":
                    raise NoteConflict(
                        "Correct an audio transcript using its segment IDs"
                    )
                evidence_changed = request.text != body["text"]
                body["text"] = request.text
            if request.segments is not None:
                if note["kind"] != "audio" or note["status"] != "ready":
                    raise NoteConflict("The transcript is not ready for corrections")
                corrections = {s.id: s.text for s in request.segments}
                if set(corrections) != {s["id"] for s in body["segments"]}:
                    raise NoteConflict(
                        "Supply each existing transcript segment exactly once"
                    )
                segments = [
                    {**s, "text": corrections[s["id"]]} for s in body["segments"]
                ]
                evidence_changed = segments != body["segments"]
                body["segments"] = segments
                body["text"] = "\n".join(s["text"] for s in segments)
            if request.origin is not None:
                origin = request.origin.model_dump()
                if not body["origin"] or any(
                    origin[k] != body["origin"][k]
                    for k in ("app", "document_id", "selection_id")
                ):
                    raise NoteConflict(
                        "A saved selection cannot change its origin identity"
                    )
                body["origin"] = origin
            if request.title is not None:
                body["title"] = request.title.strip() or "Untitled note"
            revision = note["revision"] + 1
            if evidence_changed:
                body["captured_at"] = now()
            db.execute(
                "INSERT INTO note_revisions VALUES (?,?,?)",
                (identifier, revision, json.dumps(body, ensure_ascii=False)),
            )
            db.execute(
                "UPDATE notes SET revision=?, evidence_revision=?, memory_status=?, error=?, updated_at=? WHERE id=?",
                (
                    revision,
                    revision if evidence_changed else note["evidence_revision"],
                    "pending" if evidence_changed else note["memory_status"],
                    None if evidence_changed else note["error"],
                    now(),
                    identifier,
                ),
            )
        return self.get(identifier)

    def save_transcript(self, identifier, segments):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            note = self.get(identifier)
            if note["deleted"]:
                return note
            body = self.revision(identifier, note["revision"])
            body.update(text="\n".join(s["text"] for s in segments), segments=segments)
            revision = note["revision"] + 1
            db.execute(
                "INSERT INTO note_revisions VALUES (?,?,?)",
                (identifier, revision, json.dumps(body, ensure_ascii=False)),
            )
            db.execute(
                "UPDATE notes SET revision=?, evidence_revision=?, status='ready', memory_status='pending', error=NULL, updated_at=? WHERE id=?",
                (revision, revision, now(), identifier),
            )
        return self.get(identifier)
