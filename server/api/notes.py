"""Engram's note API; external applications call this from their backend."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.responses import FileResponse

from engram.note_models import (
    AUDIO_TYPES,
    CreateNote,
    NoteResponse,
    NoteSummaryResponse,
    UpdateNote,
)
from engram.note_store import NoteConflict
from server.runtime import get_notes


async def note_errors():
    try:
        yield
    except FileNotFoundError as exc:
        raise HTTPException(404, "Note not found") from exc
    except NoteConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


router = APIRouter(dependencies=[Depends(note_errors)])


@router.get("", response_model=list[NoteSummaryResponse])
async def list_notes():
    service = get_notes()
    return [
        {
            key: value
            for key, value in service.response(note).items()
            if key not in {"text", "segments"}
        }
        for note in service.store.list()
    ]


@router.post("", response_model=NoteResponse, status_code=201)
async def create_note(request: CreateNote):
    service = get_notes()
    return service.response(service.create_text(request))


@router.post("/upload", response_model=NoteResponse, status_code=201)
async def upload_note(
    file: UploadFile = File(...),
    title: str = Form(default="", max_length=500),
    idempotency_key: str = Form(min_length=1, max_length=200),
):
    service = get_notes()
    note = await service.upload(
        stream=file.file, filename=file.filename, title=title, key=idempotency_key
    )
    return service.response(note)


@router.get("/{note_id}", response_model=NoteResponse)
async def get_note(note_id: str):
    service = get_notes()
    note = service.store.get(note_id)
    if note["deleted"]:
        raise FileNotFoundError()
    return service.response(note)


@router.patch("/{note_id}", response_model=NoteResponse)
async def update_note(note_id: str, request: UpdateNote):
    service = get_notes()
    return service.response(await service.update(note_id, request))


@router.delete("/{note_id}", response_model=NoteResponse, status_code=202)
async def delete_note(note_id: str):
    service = get_notes()
    return service.response(await service.delete(note_id))


@router.post("/{note_id}/retry", response_model=NoteResponse, status_code=202)
async def retry_note(note_id: str):
    service = get_notes()
    return service.response(await service.retry(note_id))


@router.get("/{note_id}/audio", response_class=FileResponse)
async def note_audio(note_id: str):
    service = get_notes()
    note = service.store.get(note_id)
    if note["deleted"] or not note["audio_path"]:
        raise FileNotFoundError()
    path = Path(note["audio_path"]).resolve()
    if (
        not path.is_relative_to(service.engram.config.audio_dir.resolve())
        or not path.is_file()
    ):
        raise FileNotFoundError()
    return FileResponse(
        path, media_type=AUDIO_TYPES[path.suffix], content_disposition_type="inline"
    )
