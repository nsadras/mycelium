from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import uuid

from myco.runner import generate
from myco import SESSION_ID
from server.runtime import (
    capture_saved_turns,
    append_turn,
    ensure_session_record,
    get_meta_lock,
    get_mem,
    get_session_lock,
    iso_now,
    get_sessions,
    get_execution_gate,
)

router = APIRouter()


def _session_meta(session_id):
    if session_id == SESSION_ID:
        raise HTTPException(status_code=404, detail="Use the Myco conversation API")
    try:
        return {session_id: get_sessions().get(session_id)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Session not found")


class SessionCreate(BaseModel):
    query: Optional[str] = "New session"


class SessionUpdate(BaseModel):
    query: str


class ChatRequest(BaseModel):
    message: str


class Message(BaseModel):
    role: str
    content: str
    timestamp: str
    loaded_pages: Optional[List[dict]] = None
    tool_events: Optional[List[dict]] = None
    retrieval_trace: Optional[dict] = None
    memory_workspace: Optional[dict] = None


class SessionInfo(BaseModel):
    id: str
    query: str
    transcript: List[Message]


@router.get("/", response_model=List[dict])
async def list_sessions():
    return [
        {"id": key, "query": record["query"]}
        for key, record in get_sessions().summaries().items()
        if key != SESSION_ID
    ]


@router.post("/", response_model=dict)
async def create_session(req: SessionCreate):
    session_id = str(uuid.uuid4())[:8]
    async with get_meta_lock():
        meta = {}
        meta[session_id] = {"query": req.query, "transcript": []}
        ensure_session_record(meta[session_id], session_id)
        get_sessions().save(session_id, meta[session_id])
    return {"id": session_id, "query": req.query}


@router.get("/{session_id}", response_model=SessionInfo)
async def get_session(session_id: str):
    async with get_meta_lock():
        meta = _session_meta(session_id)
        if session_id not in meta:
            raise HTTPException(status_code=404, detail="Session not found")
        ensure_session_record(meta[session_id], session_id)
    return {"id": session_id, **meta[session_id]}


@router.patch("/{session_id}", response_model=dict)
async def update_session(session_id: str, req: SessionUpdate):
    name = req.query.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Session name cannot be empty")
    async with get_session_lock(session_id):
        async with get_meta_lock():
            meta = _session_meta(session_id)
            if session_id not in meta:
                raise HTTPException(status_code=404, detail="Session not found")
            ensure_session_record(meta[session_id], session_id)
            get_sessions().rename(session_id, name)
    return {"id": session_id, "query": name}


@router.post("/{session_id}/chat")
async def chat(session_id: str, req: ChatRequest):
    if session_id == SESSION_ID:
        raise HTTPException(status_code=404, detail="Use the Myco conversation API")
    async with get_execution_gate().enter():
        return await _chat(session_id, req)


async def _chat(session_id: str, req: ChatRequest):
    user_timestamp = iso_now()
    async with get_session_lock(session_id):
        async with get_meta_lock():
            meta = _session_meta(session_id)
            if session_id not in meta:
                raise HTTPException(status_code=404, detail="Session not found")
            record = ensure_session_record(meta[session_id], session_id)

        generated = await generate(get_mem(), session_id, record, req.message)
        assistant_timestamp = iso_now()
        response_text = generated["content"]
        tool_events = generated["tool_events"]
        memory_workspace = generated["memory_workspace"]
        loaded_page_meta = generated["loaded_pages"]

        async with get_meta_lock():
            meta = _session_meta(session_id)
            if session_id not in meta:
                raise HTTPException(status_code=404, detail="Session not found")
            append_turn(
                meta,
                session_id,
                req.message,
                response_text,
                user_timestamp,
                assistant_timestamp,
                loaded_page_meta,
                tool_events,
                generated["retrieval_trace"],
                memory_workspace,
            )
            get_sessions().save(session_id, meta[session_id])

        capture_error = None
        try:
            await capture_saved_turns(session_id)
        except Exception as exc:
            # The reply is already durable. Build Memory or the next turn retries capture.
            capture_error = str(exc)

        return {
            "response": response_text,
            "user_timestamp": user_timestamp,
            "assistant_timestamp": assistant_timestamp,
            "loaded_pages": loaded_page_meta,
            "retrieval_trace": generated["retrieval_trace"],
            "tool_events": tool_events,
            "memory_workspace": memory_workspace,
            "capture_status": "pending" if capture_error else "captured",
            "capture_error": capture_error,
        }
