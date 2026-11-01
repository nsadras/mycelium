"""Explicit references to memories required in global or session context."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime

from mycelium.artifacts import ArtifactStore
from mycelium.operations import MemoryPin, PinRequest


MAX_PINS_PER_SCOPE = 8


class MemoryPins:
    def __init__(self, artifacts: ArtifactStore):
        self.artifacts = artifacts

    def list(self) -> list[MemoryPin]:
        return sorted(
            (MemoryPin(**self.artifacts.db.get("memory-pins", key))
             for key in self.artifacts.db.ids("memory-pins")),
            key=lambda pin: (pin.session_id is not None, pin.created_at, pin.pin_id),
        )

    def add(self, request: PinRequest) -> MemoryPin:
        if request.session_id is not None and (not request.session_id.strip() or len(request.session_id) > 256):
            raise ValueError("A session pin requires a nonempty session ID of at most 256 characters")
        with self.artifacts.db.transaction():
            claim = self.artifacts.get_claim(request.claim_id)
            if claim.status != "active" or not self._active_successors(claim.claim_id):
                raise ValueError("Only a current memory with active source support can be pinned")
            scoped = [p for p in self.list() if p.session_id == request.session_id]
            for pin in scoped:
                if request.claim_id in self._active_successors(pin.claim_id):
                    return pin
            if len(scoped) >= MAX_PINS_PER_SCOPE:
                raise ValueError(f"At most {MAX_PINS_PER_SCOPE} memories can be pinned per scope; unpin one first")
            identity = json.dumps([request.claim_id, request.session_id]).encode()
            pin = MemoryPin(
                "pin-" + hashlib.sha256(identity).hexdigest()[:24], request.claim_id,
                request.session_id, datetime.now().astimezone().isoformat(),
            )
            self.artifacts.db.put("memory-pins", pin.pin_id, asdict(pin))
            return pin

    def remove(self, pin_id: str) -> None:
        self.artifacts.db.delete("memory-pins", pin_id)

    def resolve(self, session_id: str | None = None) -> dict[str, tuple[str, ...]]:
        return self.resolve_ids([p.pin_id for p in self.list()
                                 if p.session_id is None or p.session_id == session_id])

    def resolve_ids(self, pin_ids) -> dict[str, tuple[str, ...]]:
        result: dict[str, tuple[str, ...]] = {}
        for pin_id in dict.fromkeys(pin_ids):
            try:
                pin = MemoryPin(**self.artifacts.db.get("memory-pins", pin_id))
            except FileNotFoundError:
                continue  # A removed pin no longer requires its memory.
            for claim_id in self._active_successors(pin.claim_id):
                result[claim_id] = (*result.get(claim_id, ()), pin_id)
        return result

    def _active_successors(self, claim_id: str, visiting: frozenset[str] = frozenset()) -> list[str]:
        if claim_id in visiting:
            raise ValueError("Pinned memory has a cyclic replacement chain")
        claim = self.artifacts.get_claim(claim_id)
        if claim.status == "active":
            return [claim_id] if any(
                self.artifacts.get_source(p.source_id).status == "active" for p in claim.provenance
            ) else []
        if claim.status == "retracted":
            return []
        # Only approved canonical links move a pin. Pending proposals do not.
        return list(dict.fromkeys(
            current for link in claim.links if link.get("relation") == "superseded_by"
            for current in self._active_successors(link["target"], visiting | {claim_id})
        ))
