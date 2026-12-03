"""Opt-in two-morning check with the configured Ollama model and simulated Google.

MYCO_RUN_INTEGRATION=1 .venv/bin/pytest -q -s tests/test_myco_integration.py
No real Google account is contacted. Printed artifacts support semantic review.
"""

import base64
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from mycelium import Mycelium, RememberRequest
from myco.execution import ExecutionGate
from myco.google import GoogleClient
from myco.schedules import RoutineInput
from myco.service import MycoService


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("MYCO_RUN_INTEGRATION") != "1", reason="Set MYCO_RUN_INTEGRATION=1 for local model verification")
@pytest.mark.asyncio
async def test_two_mornings_with_real_model(tmp_path, monkeypatch):
    import myco.service as service_module
    print(f"Myco acceptance artifacts: {tmp_path}", flush=True)
    config = Path(__file__).resolve().parents[1] / "mycelium.toml"
    day = 0
    morning = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0)
    calls = []

    def google_api(request):
        calls.append((day, request.url.path))
        date = morning + timedelta(days=day)
        if request.url.path.endswith("/events"):
            event_start = date + timedelta(hours=7 + day)
            if not datetime.fromisoformat(request.url.params["timeMin"]) <= event_start < datetime.fromisoformat(request.url.params["timeMax"]):
                return httpx.Response(200, json={"items": []})
            return httpx.Response(200, json={"items": [{"id": "review", "summary": "Kestrel rollout review", "status": "confirmed",
                "updated": date.isoformat(), "start": {"dateTime": (date + timedelta(hours=7 + day)).isoformat()},
                "end": {"dateTime": (date + timedelta(hours=8 + day)).isoformat()}, "htmlLink": "https://calendar.google.com/calendar/event?eid=review"}]})
        if request.url.path.endswith("/threads"):
            return httpx.Response(200, json={"threads": [{"id": "thread1", "snippet": "Rollout review correspondence"}]})
        if request.url.path.endswith("/threads/thread1"):
            messages = []
            for reply_day in range(day + 1):
                body = "Please send the updated delivery estimate before our rollout review." if reply_day == 0 else "Thanks, I received your delivery estimate. Our review is now at 16:00 UTC. No further preparation is needed."
                messages.append({"id": f"message{reply_day}", "internalDate": str(int((morning + timedelta(days=reply_day, hours=-1)).timestamp() * 1000)),
                    "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": "colleague@example.test"}, {"name": "Subject", "value": "Rollout review"}],
                                "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()}}})
            return httpx.Response(200, json={"messages": messages})
        return httpx.Response(200, json={"items": [{"id": "primary", "summary": "Calendar", "primary": True}]})

    with Mycelium(tmp_path / "store", config_path=config) as memory:
        await memory.remember(RememberRequest("My ongoing project is the Kestrel rollout. The review will cover its delivery estimate.", "myco-acceptance-project"))
        google = GoogleClient(tmp_path / "store", credentials_dir=tmp_path / "credentials", transport=httpx.MockTransport(google_api))
        google.save_tokens({"access_token": "test-only", "refresh_token": "test-only", "expires_at": 10**12, "account": "person@example.test", "calendars": ["primary"]})
        service = MycoService(memory, ExecutionGate(), google=google)
        routine = service.store.save_routine(RoutineInput(name="Morning brief", sources=["gmail", "calendar"], instruction="Review my calendar and email alongside ongoing work, revise the previous brief using current evidence, and suggest today's priorities with source links. Read the relevant email threads to understand what changed.", schedule={"kind": "weekly", "timezone": "UTC", "weekdays": list(range(7)), "hour": 8}))
        for day in range(2):
            current = morning + timedelta(days=day)
            monkeypatch.setattr(service_module, "utc_now", lambda: current)
            if day:
                service.store.sessions.save("project-chat", {"query": "Project progress", "transcript": [
                    {"role": "user", "content": "I sent the Kestrel delivery estimate yesterday. That action is finished.", "timestamp": (current - timedelta(hours=12)).isoformat()}]})
            run = service.enqueue_routine(routine["id"])
            await service.execute(run)
            stored = memory.db.get("myco-runs", run["id"])
            assert stored["status"] == "succeeded", stored.get("error")
            message = service.store.conversation()["transcript"][stored["output_index"]]
            (tmp_path / f"morning-{day + 1}.json").write_text(json.dumps(message, indent=2))
            print(f"Morning {day + 1}:\n{message['content']}", flush=True)
            assert any(call_day == day and path.endswith("/events") for call_day, path in calls)
            assert any(call_day == day and path.endswith("/threads/thread1") for call_day, path in calls)
        assert len(service.store.conversation()["transcript"]) == 2
        assert memory.db.ids("myco-routines") == [routine["id"]]
