"""Direct conversation continuity, including sources not yet consolidated."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from mycelium.budget import count_tokens


def conversation_updates(store, start, end, *, exclude_run=None, include_routine_outputs=False):
    updates = []
    for session_id, summary in store.sessions.summaries().items():
        for index, message in enumerate(store.sessions.get(session_id).get("transcript", [])):
            if not include_routine_outputs and message.get("trigger") in {"scheduled", "manual"}:
                continue  # Derived routine outputs are supplied separately, not fresh evidence.
            timestamp = datetime.fromisoformat(message["timestamp"])
            if not start <= timestamp < end or (exclude_run and message.get("run_id") == exclude_run):
                continue
            updates.append({"reference": f"{session_id}:{index}", "conversation": summary["query"],
                            "role": message["role"], "timestamp": message["timestamp"],
                            "content": message["content"], "trigger": message.get("trigger")})
    return sorted(updates, key=lambda item: (datetime.fromisoformat(item["timestamp"]), item["reference"]))


def build_context(store, run, budget=5000):
    cutoff = datetime.fromisoformat(run["context_cutoff"])
    previous = None
    start = cutoff - timedelta(days=7)
    local_time = cutoff
    if run["routine_id"]:
        routine = store.db.get("myco-routines", run["routine_id"])
        local_time = cutoff.astimezone(ZoneInfo(routine["schedule"]["timezone"]))
        if routine.get("last_run_id"):
            prior_run = store.db.get("myco-runs", routine["last_run_id"])
            previous = store.conversation()["transcript"][prior_run["output_index"]]
            start = datetime.fromisoformat(routine["context_cutoff"])
    updates = conversation_updates(store, start, cutoff, exclude_run=run["id"],
                                   include_routine_outputs=run["trigger"] == "interactive")
    base = {"as_of": local_time.isoformat(), "updates_since": start.isoformat(),
            "previous_routine_output": previous["content"] if previous else None,
            "conversation_updates": [], "total_updates": len(updates), "earlier_updates_available": 0}
    # Bound large prior output explicitly; exact text remains accessible in chat history.
    if previous and count_tokens(json.dumps(base)) > budget // 2:
        base["previous_output_truncated"] = True
        base["previous_output_reference"] = f"myco:{prior_run['output_index']}"
        while base["previous_routine_output"] and count_tokens(json.dumps(base, ensure_ascii=False)) > budget // 2:
            text = base["previous_routine_output"]
            base["previous_routine_output"] = text[:len(text) // 2]
    for item in reversed(updates):
        trial = {**base, "conversation_updates": [item, *base["conversation_updates"]]}
        if count_tokens(json.dumps(trial, ensure_ascii=False)) > budget:
            break
        base = trial
    base["earlier_updates_available"] = len(updates) - len(base["conversation_updates"])
    return base, updates
