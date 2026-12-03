"""Persistent Myco work queue and application lifecycle."""

import asyncio
import json
import logging
from dataclasses import asdict

from mycelium.artifacts import SourceSegment
from mycelium.operations import SourceInput
from mycelium.prompting import render_prompt
from myco import SESSION_ID
from myco.context import build_context
from myco.google import GoogleClient
from myco.runner import generate
from myco.schedules import utc_now
from myco.store import MycoStore
from myco.tools import MycoTools

logger = logging.getLogger(__name__)


class MycoService:
    def __init__(self, mem, gate, *, google=None, generator=generate):
        self.mem, self.gate, self.generator = mem, gate, generator
        self.store = MycoStore(mem.db)
        self.google = google or GoogleClient(mem.store_path)
        self.wake = asyncio.Event()
        self.worker = None
        self.clock = None

    def start(self):
        self.store.conversation()
        self.store.recover()
        self.worker = asyncio.create_task(self.work())
        self.clock = asyncio.create_task(self.tick())

    async def close(self):
        tasks = [task for task in (self.worker, self.clock) if task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def tick(self):
        while True:
            self.store.enqueue_due()
            self.wake.set()
            await asyncio.sleep(30)

    def enqueue_message(self, message):
        run = self.store.enqueue(message=message)
        self.wake.set()
        return run

    def enqueue_routine(self, identifier):
        routine = self.mem.db.get("myco-routines", identifier)
        run = self.store.enqueue(routine=routine)
        self.wake.set()
        return run

    def cancel_queued(self, identifier):
        for run in self.store.records("myco-runs"):
            if run["routine_id"] == identifier and run["status"] == "queued":
                self.store.finish_error(run, "Routine changed before execution", status="cancelled")

    def save_routine(self, data, identifier=None):
        with self.mem.db.transaction():
            saved = self.store.save_routine(data, identifier)
            if identifier:
                self.cancel_queued(identifier)
            return saved

    def delete_routine(self, identifier):
        self.mem.db.get("myco-routines", identifier)
        self.cancel_queued(identifier)
        self.mem.db.delete("myco-routines", identifier)

    async def work(self):
        while True:
            self.wake.clear()
            self.store.enqueue_due()
            queued = sorted((r for r in self.store.records("myco-runs") if r["status"] == "queued"),
                            key=lambda r: (r["trigger"] != "interactive", r["created_at"], r["id"]))
            if not queued:
                await self.wake.wait()
                continue
            run = queued[0]
            async with self.gate.enter(background=run["trigger"] != "interactive"):
                if self.mem.db.get("myco-runs", run["id"])["status"] != "queued":
                    continue
                # A user may have arrived while this background run waited for the gate.
                if run["trigger"] != "interactive" and any(r["status"] == "queued" and r["trigger"] == "interactive" for r in self.store.records("myco-runs")):
                    continue
                await self.execute(run)

    async def execute(self, run):
        run.update(status="running", started_at=utc_now().isoformat(), context_cutoff=utc_now().isoformat())
        self.mem.db.put("myco-runs", run["id"], run)
        try:
            context, updates = build_context(self.store, run, budget=min(5000, self.mem.config.context_budget_tokens // 4))
            tools = MycoTools(self, run, updates)
            async with asyncio.timeout(self.mem.config.llm.timeout_seconds):
                observations = await tools.prepare_sources(run["sources"])
                request = render_prompt("assistant/myco_request.user.jinja", trigger=run["trigger"],
                                        context=json.dumps(context, ensure_ascii=False),
                                        google=json.dumps(self.google.status()), instruction=run["instruction"],
                                        observations="\n\n".join(json.dumps(event.arguments) + "\n" + event.result for event in observations)
                                        or "No sources were requested for automatic refresh.")
                result = await self.generator(self.mem, SESSION_ID, {"query": "Myco", "transcript": []}, request,
                                              extra_tools=tools, system_instructions=render_prompt("assistant/myco.instructions.jinja"))
            result["tool_events"] = [*[asdict(event) for event in observations], *result.get("tool_events", [])]
            coverage = context["earlier_updates_available"] - len(tools.covered.intersection(range(context["earlier_updates_available"])))
            result["coverage"] = {"unread_conversation_updates": coverage, "tool_errors": tools.errors}
            if coverage or tools.errors:
                notices = []
                if coverage:
                    notices.append(f"{coverage} earlier conversation updates were not fully reviewed")
                if tools.errors:
                    notices.append("some requested information could not be read; see tool details")
                result["content"] += "\n\n*Partial coverage: " + "; ".join(notices) + ".*"
            self.store.publish(run, result)
        except asyncio.CancelledError:
            self.store.finish_error(run, "Interrupted during backend shutdown", status="interrupted")
            raise
        except Exception as exc:
            logger.warning("Myco run %s failed (%s)", run["id"], type(exc).__name__)
            self.store.finish_error(run, "Run failed: " + (str(exc) if isinstance(exc, (ValueError, TimeoutError)) else type(exc).__name__))
            return
        await self.capture_pending()

    async def capture_pending(self):
        for run in self.store.records("myco-runs"):
            if run["status"] != "succeeded" or run.get("capture_status") != "pending":
                continue
            try:
                if run["trigger"] == "interactive":
                    message = self.store.conversation()["transcript"][run["output_index"]]
                    segments = tuple(SourceSegment(segment_id="", index=i, speaker=role, role=role, content=content, timestamp=timestamp)
                                     for i, (role, content, timestamp) in enumerate([
                                         ("user", run["instruction"], run["created_at"]),
                                         ("assistant", message["content"], message["timestamp"])]))
                    await self.mem.ingest_source(SourceInput(
                        transcript="\n".join(f"{s.role}: {s.content}" for s in segments), session_id=SESSION_ID,
                        occurred_at=run["created_at"], segments=segments, metadata={"run_id": run["id"]},
                        idempotency_key=f"myco-turn:{run['id']}",
                    ))
                # Scheduled suggestions remain derived conversation artifacts. Their consulted
                # external evidence was captured directly by the tools, with original authorship.
                run["capture_status"] = "captured"
                self.mem.db.put("myco-runs", run["id"], run)
            except Exception:
                logger.warning("Myco source capture pending for %s", run["id"])
