"""Explicit memory build and development reset endpoints."""

from dataclasses import asdict

from fastapi import APIRouter, HTTPException
from engram.note_store import NoteConflict
from mycelium.operations import PinRequest, RememberRequest
from mycelium.pins import MemoryPins
from mycelium.lifecycle_transaction import mutation_lock
from server.runtime import (
    clear_memory_store,
    rebuild_wiki_store,
    get_mem,
    run_consolidation,
)

router = APIRouter()


@router.get("/pins")
async def list_pins():
    mem = get_mem()
    pins = MemoryPins(mem.artifacts)
    return [{**asdict(pin), "current_claims": [
        {"claim_id": cid, "text": mem.artifacts.get_claim(cid).text}
        for cid in pins.resolve_ids([pin.pin_id])
    ]} for pin in pins.list()]


@router.post("/pins")
async def pin_memory(req: PinRequest):
    try:
        return asdict(await get_mem().pin(req))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Memory or supporting source not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/pins/{pin_id}")
async def unpin_memory(pin_id: str):
    await get_mem().unpin(pin_id)
    return {"pin_id": pin_id, "status": "removed"}


@router.post("/remember")
async def remember(req: RememberRequest):
    try:
        return asdict(await get_mem().remember(req))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Memory subject not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/build")
async def build_memory():
    try:
        return await run_consolidation()
    except NoteConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/build/status")
async def build_status():
    mem = get_mem()
    return {
        **mem.consolidation_status().as_dict(),
        "publication": mem.db.publication_status(),
    }


@router.post("/dev/clear")
async def clear_memory():
    async with mutation_lock(get_mem().artifacts.root):
        return clear_memory_store()


@router.post("/rebuild-wiki")
async def rebuild_wiki():
    async with mutation_lock(get_mem().artifacts.root):
        return rebuild_wiki_store()


@router.post("/build/publication/retry")
async def retry_publication():
    mem = get_mem()
    async with mutation_lock(mem.artifacts.root):
        try:
            mem.db.publish()
        except Exception as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"publication": mem.db.publication_status()}
