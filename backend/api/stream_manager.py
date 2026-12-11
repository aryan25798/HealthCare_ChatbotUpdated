"""Thread-safe / asyncio-safe per-session generation & cancellation coordinator.

Tracks live chat generation status (`IDLE`, `GENERATING`, `CANCELLING`, `STOPPED`,
`COMPLETED`, `FAILED`), rejects duplicate concurrent generations on the same session,
and shields irreversible transactions (appointment booking commits) from mid-commit aborts.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Literal

ExecutionStatus = Literal[
    "IDLE",
    "GENERATING",
    "CANCELLING",
    "STOPPED",
    "COMPLETED",
    "FAILED",
]


class ConcurrentGenerationError(RuntimeError):
    """Raised when a session attempts to start a second concurrent generation."""


@dataclass
class ActiveGeneration:
    session_id: str
    generation_id: str = field(default_factory=lambda: f"gen-{uuid.uuid4().hex[:12]}")
    status: ExecutionStatus = "GENERATING"
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[Any] | None = None
    partial_parts: list[str] = field(default_factory=list)
    irreversible_in_progress: bool = False

    def partial_text(self) -> str:
        return "".join(self.partial_parts)


class StreamSessionManager:
    """Manages active SSE streaming generations per patient session."""

    MAX_LAST_STATUS_ENTRIES = 2000

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._active: dict[str, ActiveGeneration] = {}
        self._last_status: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def _record_last_status(self, session_id: str, payload: dict[str, Any]) -> None:
        self._last_status[session_id] = payload
        self._last_status.move_to_end(session_id)
        while len(self._last_status) > self.MAX_LAST_STATUS_ENTRIES:
            self._last_status.popitem(last=False)

    async def start(self, session_id: str) -> ActiveGeneration:
        async with self._lock:
            existing = self._active.get(session_id)
            if existing and existing.status in {"GENERATING", "CANCELLING"}:
                raise ConcurrentGenerationError(
                    "Another response is still generating for this session."
                )
            gen = ActiveGeneration(session_id=session_id)
            self._active[session_id] = gen
            self._record_last_status(
                session_id,
                {
                    "session_id": session_id,
                    "generation_id": gen.generation_id,
                    "status": gen.status,
                },
            )
            return gen

    async def attach_task(self, session_id: str, generation_id: str, task: asyncio.Task[Any]) -> None:
        async with self._lock:
            gen = self._active.get(session_id)
            if gen and gen.generation_id == generation_id:
                gen.task = task

    async def mark_irreversible(self, session_id: str, generation_id: str) -> None:
        async with self._lock:
            gen = self._active.get(session_id)
            if gen and gen.generation_id == generation_id:
                gen.irreversible_in_progress = True

    def append_partial(self, gen: ActiveGeneration, text: str) -> None:
        if text:
            gen.partial_parts.append(text)

    async def request_stop(
        self, session_id: str, generation_id: str | None = None
    ) -> dict[str, Any]:
        async with self._lock:
            gen = self._active.get(session_id)
            if not gen:
                prev = self._last_status.get(session_id)
                return {
                    "session_id": session_id,
                    "generation_id": generation_id or (prev.get("generation_id") if prev else None),
                    "status": prev.get("status", "IDLE") if prev else "IDLE",
                    "stopped": False,
                    "partial_text": "",
                }

            if generation_id and gen.generation_id != generation_id:
                return {
                    "session_id": session_id,
                    "generation_id": generation_id,
                    "status": "COMPLETED",
                    "stopped": False,
                    "partial_text": "",
                }

            if gen.irreversible_in_progress:
                return {
                    "session_id": session_id,
                    "generation_id": gen.generation_id,
                    "status": gen.status,
                    "stopped": False,
                    "reason": "Appointment confirmation is finalizing and cannot be interrupted.",
                    "partial_text": gen.partial_text(),
                }

            if gen.status in {"GENERATING", "CANCELLING"}:
                gen.status = "CANCELLING"
                gen.cancel_event.set()
                self._record_last_status(
                    session_id,
                    {
                        "session_id": session_id,
                        "generation_id": gen.generation_id,
                        "status": "CANCELLING",
                    },
                )
                if gen.task and not gen.task.done():
                    gen.task.cancel()

            return {
                "session_id": session_id,
                "generation_id": gen.generation_id,
                "status": gen.status,
                "stopped": True,
                "partial_text": gen.partial_text(),
            }

    async def finish(
        self, session_id: str, generation_id: str, final_status: ExecutionStatus
    ) -> None:
        async with self._lock:
            gen = self._active.get(session_id)
            if gen and gen.generation_id == generation_id:
                gen.status = final_status
                self._active.pop(session_id, None)
                self._record_last_status(
                    session_id,
                    {
                        "session_id": session_id,
                        "generation_id": generation_id,
                        "status": final_status,
                    },
                )

    async def get_status(self, session_id: str) -> dict[str, Any]:
        async with self._lock:
            gen = self._active.get(session_id)
            if gen:
                return {
                    "session_id": session_id,
                    "generation_id": gen.generation_id,
                    "status": gen.status,
                }
            return self._last_status.get(
                session_id,
                {
                    "session_id": session_id,
                    "generation_id": None,
                    "status": "IDLE",
                },
            )
