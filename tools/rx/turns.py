"""Rev. 22: one turn's record and its tool calls kept together while tier-2 moments run at once.

The run checker (`check.asked_calls`) pairs the tool calls the agent's record asks for with the
server's `call` lines in order. With moments running concurrently, a `response` line of one moment
could be written while another moment's calls are still on their way, and the two orders would no
longer match. A turn therefore holds the run's lock from writing its `response` line until its last
tool answer, and every harness call (`harness_call`) holds it from its line to its answer. The MCP
server runs one call at a time anyway (AG-D C9), so the lock costs little. The lock is re-entrant
within a task: a harness call made inside a turn (the frame check's records) does not wait for it.
Without a lock (`turn_lock` absent, every revision before 22) `held` does nothing.
"""

from __future__ import annotations

import contextvars
from contextlib import asynccontextmanager

import anyio

_HOLDING: contextvars.ContextVar[object | None] = contextvars.ContextVar(
    "calliope_rx_turn", default=None
)


class TurnLock:
    """The run's lock; re-entrant within the task that holds it."""

    def __init__(self) -> None:
        self._lock = anyio.Lock()

    @asynccontextmanager
    async def hold(self):
        if _HOLDING.get() is self:
            yield
            return
        async with self._lock:
            token = _HOLDING.set(self)
            try:
                yield
            finally:
                _HOLDING.reset(token)


@asynccontextmanager
async def held(owner):
    """`owner.turn_lock` held for the block, when `owner` has one."""

    lock = getattr(owner, "turn_lock", None)
    if lock is None:
        yield
        return
    async with lock.hold():
        yield


class Ordered:
    """A session whose calls hold the run's lock (rev. 22): a call made outside a turn waits for
    the turn in progress."""

    def __init__(self, session, lock: TurnLock) -> None:
        self._session = session
        self.turn_lock = lock

    async def call_tool(self, name, arguments=None, *args, **kwargs):
        async with self.turn_lock.hold():
            return await self._session.call_tool(name, arguments, *args, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._session, name)
