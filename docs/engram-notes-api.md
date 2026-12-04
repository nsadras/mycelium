# Engram Notes API

Notes are available in **Engram → Notes**; the existing recording workflow is in **Meetings**.
All paths below are relative to the running Mycelium backend. The default URL is
`http://127.0.0.1:8000`. Run Verso on a different port when both apps share a host.

Notes preserve original text and audio. Saving does not run an LLM or build memory.
A server-owned worker transcribes audio locally using the configured Engram Whisper
model. It skips speaker detection and meeting summaries. Sources become eligible
for the next **Memory → Maintenance → Build memory** operation. Build also flushes
pending written-note captures so a long transcription does not hold them up.

## Create and read

`POST /api/engram/notes` accepts JSON:

```json
{
  "idempotency_key": "a-client-generated-save-id",
  "text": "The exact selected passage, including whitespace.",
  "title": "Optional title",
  "origin": {
    "app": "Verso",
    "document_id": "notebook-identifier",
    "document_title": "Project notebook",
    "url": "http://localhost:8001/?topic=notebook-identifier",
    "selection_id": "a-client-generated-id-for-this-saved-passage"
  }
}
```

`title` and `origin` are optional. Omit origin for personal notes; selected document
content retains its provenance without asserting that it was written by or about
the user. Backlinks must be HTTP(S) URLs without credentials. Mycelium does not
fetch them. The link above is illustrative: Verso should supply its actual notebook URL.

The API accepts notes from any application. `document_id` and `document_title`
identify the source document in that application; Verso supplies its notebook ID
and title. Mycelium treats the document ID as an opaque identifier.

Text is limited to 1 MiB of UTF-8 bytes and must contain non-whitespace content.
It is not trimmed or rewritten. An empty title displays as **Untitled note**.

`POST /api/engram/notes/upload` accepts multipart fields `file`, `idempotency_key`,
and optional `title`. UTF-8 `.txt` and `.md` files become text notes. Supported
audio extensions are `.wav`, `.mp3`, `.m4a`, `.mp4`, `.flac`, `.ogg`, `.webm`, and
`.aac`. Audio uses the existing `[engram]` upload size limit. Files and database
receipts are persisted before HTTP 201 is returned; audio transcription is asynchronous.

Repeat an uncertain save with the **same key and identical inputs**. The server
returns the same note. Reusing a key for different input or a deleted note returns
409. Keep that key until success is acknowledged; never retry with a fresh key
merely because the connection failed. Text-file uploads use the same text-capture
contract as JSON creation. Audio retries include the same filename extension.

`GET /api/engram/notes` returns newest-first summaries (including a 200-character
preview). `GET /api/engram/notes/{id}` adds exact `text` and transcript `segments`.
Responses include ID, revision, title, kind, origin, creation/update times, status,
memory status, error, deleted flag, and a relative audio URL where available.
Each transcript segment has `id`, `start_seconds`, `end_seconds`, and `text`.
`GET /api/engram/notes/{id}/audio` supports the browser's normal audio/range playback.

Processing status is `queued`, `transcribing`, `ready`, or `failed`. Memory status
is `pending`, `queued`, `failed`, or `withdrawn`; **queued** means the source has
been captured for memory, not that an LLM build has completed. UI wording is
**Saved**. Captured notes remain available after a later memory build.

## Explicit updates

Persist the returned note ID and revision alongside the calling application's saved-selection record.
Each selected passage gets its own selection ID and note ID; saving two passages
from one document must not overwrite either passage.

`PATCH /api/engram/notes/{id}` accepts `expected_revision` and any of:

- `title`: change the displayed title without rebuilding evidence.
- `text`: replace a text note with the exact explicitly supplied selection.
- `origin`: update document title/backlink. Application, document ID, and selection
  ID are immutable for an existing saved selection.
- `segments`: for audio only, the complete list of existing segment IDs and corrected
  text, e.g. `[{"id":"0","text":"Corrected transcription"}]`. Timestamps and IDs
  stay unchanged. Send segments or text, never both.

Every accepted update advances the revision. A stale revision returns 409 and
preserves the current note. After an uncertain update, fetch the note and compare
its revision/content before making another edit. Mycelium never watches the source
application, re-selects passages, or imports surrounding document text automatically.

Changed content queues replacement evidence. The worker withdraws old sources
before admitting the replacement, under the same mutation lock used by Build.
Prior revisions remain for provenance. Unsupported claims are retracted; memories
with independent active evidence survive. If synchronization fails, the UI exposes
the error and Build waits for the failed operation to be retried.

## Retry, deletion, and recovery

`POST /api/engram/notes/{id}/retry` retries failed transcription or memory sync and
returns HTTP 202. Audio and completed transcripts survive failures. A recording
with no recognized speech remains playable but contributes no empty evidence.

`DELETE /api/engram/notes/{id}` returns HTTP 202 with a tombstone. The note can no
longer be opened or edited. Pending/failed withdrawals appear in the list response
with `deleted: true`, separately from regular notes in the UI, until withdrawal
completes. Retry failures with the same `/retry` endpoint. Deleting again is safe.
The worker retracts all versions of this note's evidence and removes audio after
native processing releases it. Audit/source history is retained; deletion is not
a forensic purge. Late transcription results cannot restore deleted notes.

The worker resumes persisted pending work at server startup. Ordinary processing
failures wait for an explicit retry. There is no external job broker or automatic
memory-build schedule. Keep backups of both the memory store and Engram's SQLite
and audio directories.

## Browser recording and Verso integration

Direct recording targets desktop Chrome and Android Chrome. The browser chooses
a supported recording format; users can upload audio when recording is unavailable.
Microphone access requires HTTPS or a localhost secure context. On Android,
`http://<desktop-LAN-IP>` is not a secure microphone origin. Serve Mycelium through
a trusted HTTPS endpoint and include that hostname in `MYCELIUM_ALLOWED_HOSTS`.
Configure a trusted reverse proxy to forward the original host and scheme; do not
relax the application's same-origin protection to enable recording.

Record, stop, optionally preview, then Save note. Navigating within the app stops
an active recording and retains captured audio. Unsaved text and stopped audio
survive in-app tab changes, but not reloads or closing the page. Saving requires a
connection to the server. Mobile browser suspension/phone locking is not a promise
of uninterrupted background recording. Failed saves retain their draft for manual
retry while the page is open.

Verso's future browser action should call its own backend, which calls this API
on the host. This preserves both apps' same-origin rules and keeps the host URL
configuration out of individual mobile browser sessions. This release implements
only Mycelium's API and Notes UI; no changes to Verso are required yet.

Automated coverage includes real persistence with deterministic transcription,
revision/withdrawal races, HTTP validation, and simulated browser recording.
Physical Android microphone and playback validation remains a release check:
record over HTTPS, save, leave/reopen Notes, play from a timestamp, correct text,
and exercise denied permission and a failed upload. Do not treat emulation as a
substitute for that hardware check.
