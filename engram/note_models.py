"""Contracts shared by note storage and the HTTP boundary."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TEXT_LIMIT = 1024 * 1024
AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
    ".aac": "audio/aac",
}


def validate_text(text: str) -> str:
    if not text.strip():
        raise ValueError("A note needs non-empty text")
    if len(text.encode("utf-8")) > TEXT_LIMIT:
        raise ValueError("Note text exceeds the 1 MiB limit")
    return text


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoteOrigin(Contract):
    app: str = Field(min_length=1, max_length=120)
    document_id: str = Field(min_length=1, max_length=500)
    document_title: str = Field(max_length=1000)
    url: str = Field(max_length=4000)
    selection_id: str = Field(min_length=1, max_length=500)

    @field_validator("url")
    @classmethod
    def safe_link(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
        ):
            raise ValueError(
                "The document link must be an HTTP(S) URL without credentials"
            )
        return value


class CreateNote(Contract):
    text: str
    title: str = Field(default="", max_length=500)
    origin: NoteOrigin | None = None
    idempotency_key: str = Field(min_length=1, max_length=200)

    _text = field_validator("text")(validate_text)


class SegmentCorrection(Contract):
    id: str
    text: str


class UpdateNote(Contract):
    expected_revision: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=500)
    text: str | None = None
    segments: list[SegmentCorrection] | None = None
    origin: NoteOrigin | None = None

    @model_validator(mode="after")
    def check_update(self):
        if self.text is not None:
            validate_text(self.text)
        if self.text is not None and self.segments is not None:
            raise ValueError("Update text or transcript segments, not both")
        if self.segments is not None:
            validate_text("\n".join(s.text for s in self.segments))
            if len({s.id for s in self.segments}) != len(self.segments):
                raise ValueError("Transcript segment IDs must be unique")
        if all(
            getattr(self, name) is None
            for name in ("title", "text", "segments", "origin")
        ):
            raise ValueError("No changes supplied")
        return self


class NoteSegment(Contract):
    id: str
    start_seconds: float
    end_seconds: float
    text: str


class NoteSummaryResponse(Contract):
    id: str
    kind: Literal["text", "audio"]
    title: str
    preview: str
    origin: NoteOrigin | None
    revision: int
    created_at: str
    updated_at: str
    status: Literal["queued", "transcribing", "ready", "failed"]
    memory_status: Literal["pending", "queued", "failed", "withdrawn"]
    error: str | None
    deleted: bool
    audio_url: str | None


class NoteResponse(NoteSummaryResponse):
    text: str
    segments: list[NoteSegment]
