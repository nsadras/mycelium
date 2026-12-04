from contextlib import asynccontextmanager
from server import runtime
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from mycelium.operations import RetrievalError
from mycelium.budget import ContextBudgetError

from server.api import sessions, memory, engram, myco, notes
from server.upload_limits import AudioUploadLimitMiddleware
from engram.config import EngramConfig

load_dotenv()

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app):
    memory = runtime.get_mem()
    assistant = runtime.get_myco()
    note_service = runtime.get_notes()
    note_service.start()
    assistant.start()
    try:
        yield
    finally:
        await note_service.close()
        await note_service.engram.close()
        runtime._notes_service = None
        runtime._engram = None
        await assistant.close()
        runtime._myco_service = None
        runtime._execution_gate = None
        memory.close()
        runtime._mem = None


app = FastAPI(title="Mycelium API", lifespan=lifespan)


@app.exception_handler(ContextBudgetError)
async def context_budget_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.exception_handler(RetrievalError)
async def retrieval_error(request, exc):
    return JSONResponse({"detail": str(exc), "stage": exc.stage, "retryable": True}, status_code=503)

# Requests use the UI origin; explicitly list private-network hostnames.
allowed_hosts = [host.strip() for host in os.environ.get(
    "MYCELIUM_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]"
).split(",") if host.strip()]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)


@app.middleware("http")
async def same_origin(request, call_next):
    from urllib.parse import urlsplit

    origin = request.headers.get("origin")
    if origin:
        try:
            parsed = urlsplit(origin)
            matches = parsed.scheme == request.url.scheme and parsed.netloc == request.headers.get("host")
        except ValueError:
            matches = False
        if not matches:
            return JSONResponse({"detail": "Cross-origin requests are not allowed"}, status_code=403)
    try:
        return await call_next(request)
    finally:
        if request.url.path == "/api/myco/google/callback":
            # Uvicorn's access logger uses the scope after the response completes.
            request.scope["query_string"] = b""

# Bound the whole multipart body, allowing 64 KiB for title/part headers.
app.add_middleware(AudioUploadLimitMiddleware,
                   max_body_bytes=lambda: EngramConfig.from_toml().max_upload_bytes + 64 * 1024)

# Include routers
app.include_router(sessions.router, prefix="/api/sessions", tags=["sessions"])
app.include_router(memory.router, prefix="/api/memory", tags=["memory"])
app.include_router(engram.router, prefix="/api/engram", tags=["engram"])
app.include_router(notes.router, prefix="/api/engram/notes", tags=["notes"])
app.include_router(myco.router, prefix="/api/myco", tags=["myco"])


ui_dist = Path(__file__).resolve().parents[1] / "ui" / "dist"
if ui_dist.is_dir():
    app.mount("/", StaticFiles(directory=ui_dist, html=True), name="ui")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.environ.get("MYCELIUM_API_HOST", "127.0.0.1"), port=8000, workers=1)
