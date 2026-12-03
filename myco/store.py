"""Application-owned records, sharing the backend's single SQLite writer."""

import uuid
from datetime import datetime

from mycelium.sessions import SessionStore
from myco import SESSION_ID
from myco.schedules import RoutineInput, Schedule, occurrence, utc_now


class MycoStore:
    def __init__(self, db):
        self.db = db
        self.sessions = SessionStore(db)

    def conversation(self):
        try:
            return self.sessions.get(SESSION_ID)
        except FileNotFoundError:
            record = {"query": "Myco", "transcript": [], "captured_turns": 0}
            self.sessions.save(SESSION_ID, record)
            return record

    def records(self, kind):
        return [self.db.get(kind, key) for key in self.db.ids(kind)]

    def routines(self):
        now = utc_now()
        return [{**r, "next_at": self.next_at(r, now)} for r in self.records("myco-routines")]

    @staticmethod
    def next_at(routine, now):
        value = occurrence(Schedule.model_validate(routine["schedule"]), now, next_=True) if routine["enabled"] else None
        return value.isoformat() if value else None

    def save_routine(self, data: RoutineInput, identifier=None):
        now = utc_now().isoformat()
        old = self.db.get("myco-routines", identifier) if identifier else {}
        if (data.enabled and data.schedule.kind == "once" and data.schedule.at <= datetime.fromisoformat(now)
                and (not old or old.get("schedule") != data.schedule.model_dump(mode="json") or not old["enabled"])):
            raise ValueError("Choose a future time for a one-time routine")
        identifier = identifier or str(uuid.uuid4())
        record = {**old, **data.model_dump(mode="json"), "id": identifier,
                  "updated_at": now, "created_at": old.get("created_at", now)}
        # Edits take effect from now; old missed occurrences must not reappear.
        if old.get("schedule") != record["schedule"] or old.get("enabled") != record["enabled"]:
            record["active_since"] = now
        self.db.put("myco-routines", identifier, record)
        return record

    def enqueue(self, *, message=None, routine=None, due_at=None, now=None):
        now = now or utc_now()
        trigger = "interactive" if message is not None else "scheduled" if due_at else "manual"
        identifier = f"{routine['id']}:{due_at.isoformat()}" if due_at else str(uuid.uuid4())
        with self.db.transaction():
            try:
                return self.db.get("myco-runs", identifier)
            except FileNotFoundError:
                pass
            run = {"id": identifier, "trigger": trigger, "status": "queued", "created_at": now.isoformat(),
                   "instruction": message if message is not None else routine["instruction"],
                   "sources": routine["sources"] if routine else [],
                   "routine_id": routine["id"] if routine else None,
                   "routine_name": routine["name"] if routine else None,
                   "due_at": due_at.isoformat() if due_at else None}
            if message is not None:
                record = self.conversation()
                record["transcript"].append({"role": "user", "content": message,
                                             "timestamp": now.isoformat(), "run_id": identifier})
                self.sessions.save(SESSION_ID, record)
            self.db.put("myco-runs", identifier, run)
        return run

    def enqueue_due(self, now=None):
        now = now or utc_now()
        queued = []
        for routine in self.records("myco-routines"):
            if not routine["enabled"]:
                continue
            due = occurrence(Schedule.model_validate(routine["schedule"]), now, next_=False)
            if due and due >= datetime.fromisoformat(routine["active_since"]):
                for pending in self.records("myco-runs"):
                    if (pending["routine_id"] == routine["id"] and pending["status"] == "queued"
                            and pending["trigger"] == "scheduled" and datetime.fromisoformat(pending["due_at"]) < due):
                        self.finish_error(pending, "Superseded by the latest scheduled occurrence", status="cancelled")
                queued.append(self.enqueue(routine=routine, due_at=due, now=now))
        return queued

    def recover(self):
        # Explicit rerun is required: a previous attempt may have performed tool writes.
        for run in self.records("myco-runs"):
            if run["status"] in {"queued", "running"}:
                self.finish_error(run, "Interrupted by backend restart", status="interrupted")

    def finish_error(self, run, error, *, status="failed"):
        run.update(status=status, error=error, finished_at=utc_now().isoformat())
        self.db.put("myco-runs", run["id"], run)

    def publish(self, run, output):
        with self.db.transaction():
            existing = self.db.get("myco-runs", run["id"])
            if existing["status"] == "succeeded":
                return
            record = self.conversation()
            message = {**output, "role": "assistant", "timestamp": utc_now().isoformat(),
                       "run_id": run["id"], "trigger": run["trigger"],
                       "routine_id": run["routine_id"], "routine_name": run["routine_name"]}
            record["transcript"].append(message)
            self.sessions.save(SESSION_ID, record)
            run.update(status="succeeded", finished_at=message["timestamp"],
                       output_index=len(record["transcript"]) - 1, capture_status="pending")
            self.db.put("myco-runs", run["id"], run)
            if run["routine_id"]:
                try:
                    routine = self.db.get("myco-routines", run["routine_id"])
                except FileNotFoundError:
                    return
                routine.update(last_run_id=run["id"], context_cutoff=run["context_cutoff"])
                self.db.put("myco-routines", routine["id"], routine)
