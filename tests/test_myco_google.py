import base64
import json
import os
import time
from datetime import datetime, timezone
from random import Random
from string import ascii_letters, digits
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock

import httpx
import pytest

from myco.google import GoogleClient, GoogleError, SCOPES, mail_body
from myco.tools import MycoTools


@pytest.fixture
def google(tmp_path):
    config = tmp_path / "desktop.json"
    config.write_text(json.dumps({"installed": {"client_id": "test-client", "client_secret": "test-secret"}}))
    return GoogleClient(tmp_path / "memory", credentials_dir=tmp_path / "credentials", client_file=config)


def credentials(**updates):
    return {"access_token": "test-access", "refresh_token": "test-refresh", "expires_at": time.time() + 3600,
            "scope": " ".join(SCOPES), "account": "person@example.test", "calendars": ["primary"], **updates}


@pytest.mark.asyncio
async def test_oauth_pkce_state_offline_scopes_and_private_storage(google):
    requests = []

    def transport(request):
        requests.append(request)
        if request.url.path == "/token":
            data = parse_qs(request.content.decode())
            assert data["grant_type"] == ["authorization_code"]
            assert "code_verifier" in data
            return httpx.Response(200, json={**credentials(), "expires_in": 3600})
        return httpx.Response(200, json={"emailAddress": "person@example.test"})
    google.transport = httpx.MockTransport(transport)
    query = parse_qs(urlsplit(google.connect_url()).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["access_type"] == ["offline"]
    assert set(query["scope"][0].split()) == set(SCOPES)
    await google.authorize(query["state"][0], "test-code")
    assert google.status()["connected"]
    assert os.stat(google.token_path).st_mode & 0o777 == 0o600
    assert os.stat(google.token_path.parent).st_mode & 0o777 == 0o700
    assert "access_token" not in google.status()
    with pytest.raises(GoogleError):
        await google.authorize(query["state"][0], "test-code")
    google.connect_url()
    with pytest.raises(GoogleError):
        await google.authorize("wrong-state", "test-code")
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_refresh_pagination_and_disconnect(google):
    google.save_tokens(credentials(expires_at=0))
    requests = []

    def transport(request):
        requests.append(request)
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "renewed-access", "expires_in": 3600})
        if request.url.path == "/revoke":
            return httpx.Response(200, json={})
        assert request.headers["Authorization"] == "Bearer renewed-access"
        assert request.url.params["pageToken"] == "next-page"
        return httpx.Response(200, json={"threads": [{"id": "t1"}], "nextPageToken": "later-page"})
    google.transport = httpx.MockTransport(transport)
    result = await google.search_mail("after:2026/01/01", "next-page")
    assert result["next_page_token"] == "later-page"
    assert google.tokens()["refresh_token"] == "test-refresh"
    await google.disconnect()
    assert not google.token_path.exists()
    assert not google.status()["connected"]
    assert len(requests) == 3


@pytest.mark.asyncio
async def test_error_does_not_expose_credentials_and_failed_revoke_disconnects(google):
    google.save_tokens(credentials())
    google.transport = httpx.MockTransport(lambda request: httpx.Response(401, text="sensitive-provider-error"))
    with pytest.raises(GoogleError) as error:
        await google.search_mail("example")
    assert "sensitive-provider-error" not in str(error.value)
    assert "test-access" not in str(error.value)
    assert "warning" in await google.disconnect()
    assert not google.status()["connected"]


@pytest.mark.asyncio
async def test_calendar_selection_and_current_instances(google):
    google.save_tokens(credentials())
    with pytest.raises(GoogleError):
        await google.events("unselected", "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
    await google.select_calendars(["work@example.test"])

    def transport(request):
        assert request.url.params["singleEvents"] == "true"
        assert request.url.params["showDeleted"] == "true"
        assert request.url.params["timeMin"] == "2026-01-01T00:00:00Z"
        return httpx.Response(200, json={"items": [{"id": "event1", "status": "cancelled", "recurringEventId": "series1"}], "nextPageToken": "p2"})
    google.transport = httpx.MockTransport(transport)
    result = await google.events("work@example.test", "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
    assert result["items"][0]["status"] == "cancelled"
    assert result["nextPageToken"] == "p2"


def encoded(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def test_mail_body_uses_structural_mime_and_omits_attachments():
    assert mail_body({"parts": [
        {"mimeType": "text/plain", "body": {"data": encoded("Visible message")}},
        {"mimeType": "text/html", "body": {"data": encoded("<p>Duplicate</p>")}},
        {"mimeType": "text/plain", "filename": "private.txt", "body": {"data": encoded("attachment")}},
    ]}) == "Visible message"
    assert "hidden" not in mail_body({"mimeType": "text/html", "body": {"data": encoded("<style>hidden</style><p>Visible</p>")}})


@pytest.mark.asyncio
async def test_consulted_message_keys_ignore_new_replies_but_keep_provenance(google):
    google.save_tokens(credentials())
    mail = {"id": "m1", "internalDate": "1760000000000", "payload": {
        "mimeType": "text/plain", "body": {"data": encoded("The document is ready.")},
        "headers": [{"name": "From", "value": "Sender <sender@example.test>"}, {"name": "Subject", "value": "Project update"}],
    }}
    count = 1
    google.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"messages": [mail] * count}))
    service = SimpleNamespace(google=google, mem=SimpleNamespace(ingest_source=AsyncMock()))
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    first = await tools.run("google_read", {"action": "read_thread", "thread_id": "t1"})
    assert "The document is ready." in first.result
    count = 2
    await tools.run("google_read", {"action": "read_thread", "thread_id": "t1"})
    sources = [call.args[0] for call in service.mem.ingest_source.call_args_list]
    assert sources[0].idempotency_key == sources[1].idempotency_key
    assert sources[0].segments[0].speaker == "Sender <sender@example.test>"
    assert sources[0].metadata["provider_id"] == "m1"
    assert "test-access" not in sources[0].transcript
    assert "previous_message_index" not in sources[0].transcript


@pytest.mark.asyncio
async def test_thread_starts_with_latest_reply_and_can_read_earlier_context(google):
    google.save_tokens(credentials())
    messages = [{"id": f"message-{index}", "internalDate": str(1760000000000 + index * 1000), "payload": {
        "mimeType": "text/plain", "body": {"data": encoded(content)}}}
        for index, content in enumerate(["Original request", "New reply"])]
    google.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"messages": list(reversed(messages))}))
    service = SimpleNamespace(google=google, mem=SimpleNamespace(ingest_source=AsyncMock()))
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    latest = json.loads((await tools.run("google_read", {"action": "read_thread", "thread_id": "t1"})).result)
    assert latest["content"] == "New reply"
    earlier = json.loads((await tools.run("google_read", {"action": "read_thread", "thread_id": "t1", "message_index": latest["previous_message_index"]})).result)
    assert earlier["content"] == "Original request"
    assert earlier["previous_message_index"] is None


@pytest.mark.asyncio
async def test_email_excerpt_fits_remaining_budget_and_preserves_continuation(google):
    from mycelium.budget import count_tokens

    google.save_tokens(credentials())
    random = Random(7)
    body = "".join(random.choices(ascii_letters + digits, k=4000))
    message = {"id": "message", "internalDate": "1760000000000", "payload": {
        "mimeType": "text/plain", "body": {"data": encoded(body)}}}
    google.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"messages": [message]}))
    service = SimpleNamespace(google=google, mem=SimpleNamespace(ingest_source=AsyncMock()))
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    tools.remaining = 700
    result = await tools.run("google_read", {"action": "read_thread", "thread_id": "thread"})
    assert not result.metadata.get("failed"), result.result
    assert count_tokens(result.result) <= 700
    page = json.loads(result.result)
    assert page["content"] and body.startswith(page["content"])
    assert page["next_offset"] == len(page["content"])
    captured = json.loads(service.mem.ingest_source.call_args.args[0].transcript)
    assert captured["content"] == page["content"]
    assert "fetched_at" not in captured

    # A later run can continue from the exact character where this page stopped.
    continuation = MycoTools(service, {"trigger": "interactive"}, [])
    offset, parts = page["next_offset"], [page["content"]]
    for _ in range(10):
        result = await continuation.run("google_read", {"action": "read_thread", "thread_id": "thread", "offset": offset})
        assert not result.metadata.get("failed"), result.result
        page = json.loads(result.result)
        parts.append(page["content"])
        offset = page["next_offset"]
        if offset is None:
            break
    assert "".join(parts) == body


@pytest.mark.asyncio
async def test_search_does_not_capture_identifiers_as_memory(google):
    google.save_tokens(credentials())
    google.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"threads": [{"id": "t1"}]}))
    service = SimpleNamespace(google=google, mem=SimpleNamespace(ingest_source=AsyncMock()))
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    await tools.run("google_read", {"action": "search_mail", "query": "newer_than:7d"})
    service.mem.ingest_source.assert_not_awaited()
    assert not tools.errors


@pytest.mark.asyncio
async def test_populated_mail_search_fits_tool_budget_and_preserves_pagination(google):
    google.save_tokens(credentials())
    random = Random(42)
    threads = [{"id": f"{index:016x}", "historyId": str(1000000000 + index),
                "snippet": "".join(random.choices(ascii_letters + digits, k=200))}
               for index in range(20)]

    def transport(request):
        start = int(request.url.params.get("pageToken", "0"))
        end = start + int(request.url.params["maxResults"])
        data = {"threads": threads[start:end]}
        if end < len(threads):
            data["nextPageToken"] = str(end)
        return httpx.Response(200, json=data)

    google.transport = httpx.MockTransport(transport)
    service = SimpleNamespace(google=google, mem=SimpleNamespace(ingest_source=AsyncMock()))
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    seen, page = [], None
    for _ in range(len(threads)):
        result = await tools.run("google_read", {"action": "search_mail", "query": "newer_than:7d", "page_token": page})
        assert not result.metadata.get("failed"), result.result
        data = json.loads(result.result)
        seen.extend(thread["id"] for thread in data["threads"])
        page = data["next_page_token"]
        if not page:
            break
    assert seen == [thread["id"] for thread in threads]
    assert not tools.errors
    service.mem.ingest_source.assert_not_awaited()


@pytest.mark.asyncio
async def test_disconnected_google_returns_visible_tool_failure(google):
    service = SimpleNamespace(google=google)
    tools = MycoTools(service, {"trigger": "scheduled"}, [])
    result = await tools.run("google_read", {"action": "events", "start": datetime.now(timezone.utc).isoformat(), "end": "2030-01-01T00:00:00Z"})
    assert result.metadata["failed"]
    assert tools.errors


@pytest.mark.asyncio
async def test_declared_sources_are_refreshed_even_when_model_makes_no_tool_calls(google, tmp_path):
    from mycelium.config import Config
    from mycelium.database import MemoryDatabase
    from myco.execution import ExecutionGate
    from myco.schedules import RoutineInput
    from myco.service import MycoService

    google.save_tokens(credentials())
    calls = []
    body = "The latest project update"

    def transport(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/events"):
            return httpx.Response(200, json={"items": [{"id": "event", "summary": "Current calendar event", "updated": "2026-12-03T08:00:00Z"}]})
        if request.url.path.endswith("/threads"):
            return httpx.Response(200, json={"threads": [{"id": "thread"}]})
        return httpx.Response(200, json={"messages": [{"id": "message", "internalDate": "1760000000000", "payload": {
            "mimeType": "text/plain", "body": {"data": encoded(body)}}}]})

    google.transport = httpx.MockTransport(transport)
    db = MemoryDatabase(tmp_path / "memory")
    try:
        mem = SimpleNamespace(db=db, store_path=db.root, config=Config.defaults(), ingest_source=AsyncMock())
        generator = AsyncMock(side_effect=lambda *args, **kwargs: {"content": "Brief", "tool_events": []})
        service = MycoService(mem, ExecutionGate(), google=google, generator=generator)
        routine = service.store.save_routine(RoutineInput(name="Brief", instruction="Review current information", sources=["gmail", "calendar"],
                                                       schedule={"kind": "weekly", "timezone": "UTC", "hour": 8, "weekdays": [0]}))
        for body in ["The latest project update", "A changed project update"]:
            await service.execute(service.enqueue_routine(routine["id"]))
            request = generator.call_args.args[3]
            assert body in request
            assert "Current calendar event" in request
        assert sum(path.endswith("/events") for path in calls) == 2
        assert sum(path.endswith("/threads/thread") for path in calls) == 2
        assert all(event["metadata"]["prefetched"] for event in service.store.conversation()["transcript"][-1]["tool_events"])
    finally:
        db.close()
