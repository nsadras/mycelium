"""Myco conversation, routines, run inspection and local Google authorization."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from myco.google import GoogleError
from myco.schedules import RoutineInput
from server.runtime import get_myco

router = APIRouter()


class MessageInput(BaseModel):
    message: str = Field(min_length=1, max_length=16000)


class CalendarsInput(BaseModel):
    calendars: list[str] = Field(min_length=1, max_length=30)


class EnabledInput(BaseModel):
    enabled: bool


def routine(identifier):
    try:
        return get_myco().mem.db.get("myco-routines", identifier)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Routine not found") from exc


@router.get("/state")
async def state():
    service = get_myco()
    runs = sorted(service.store.records("myco-runs"), key=lambda r: r["created_at"], reverse=True)
    return {"conversation": service.store.conversation(), "routines": service.store.routines(),
            "runs": runs[:30], "google": service.google.status()}


@router.post("/messages", status_code=202)
async def message(data: MessageInput):
    if not data.message.strip():
        raise HTTPException(422, "Message must not be blank")
    return get_myco().enqueue_message(data.message)


@router.get("/runs/{identifier}")
async def run(identifier: str):
    try:
        return get_myco().mem.db.get("myco-runs", identifier)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Run not found") from exc


@router.post("/routines", status_code=201)
async def create_routine(data: RoutineInput):
    try:
        return get_myco().save_routine(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/routines/{identifier}")
async def update_routine(identifier: str, data: RoutineInput):
    routine(identifier)
    try:
        return get_myco().save_routine(data, identifier)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/routines/{identifier}")
async def enable_routine(identifier: str, data: EnabledInput):
    record = routine(identifier)
    updated = RoutineInput.model_validate({key: record[key] for key in RoutineInput.model_fields})
    updated.enabled = data.enabled
    try:
        return get_myco().save_routine(updated, identifier)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/routines/{identifier}")
async def delete_routine(identifier: str):
    routine(identifier)
    get_myco().delete_routine(identifier)
    return {"deleted": identifier}


@router.post("/routines/{identifier}/run", status_code=202)
async def run_routine(identifier: str):
    routine(identifier)
    return get_myco().enqueue_routine(identifier)


@router.post("/google/connect")
async def connect():
    try:
        return {"url": get_myco().google.connect_url()}
    except GoogleError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/google/callback", response_class=HTMLResponse)
async def callback(state: str = "", code: str = "", error: str = ""):
    if error or not code:
        raise HTTPException(400, "Google access was not granted. Return to Myco to connect again.")
    try:
        await get_myco().google.authorize(state, code)
    except GoogleError as exc:
        raise HTTPException(400, str(exc)) from exc
    return HTMLResponse("<html><title>Myco connected</title><body><h1>Google connected</h1><p>You can close this tab and return to Myco.</p></body></html>",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/google/disconnect")
async def disconnect():
    return await get_myco().google.disconnect()


@router.get("/google/calendars")
async def calendars(page_token: str | None = None):
    try:
        return await get_myco().google.calendars(page_token)
    except GoogleError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/google/calendars")
async def select_calendars(data: CalendarsInput):
    try:
        return await get_myco().google.select_calendars(data.calendars)
    except GoogleError as exc:
        raise HTTPException(400, str(exc)) from exc
