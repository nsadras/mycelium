"""One local inference slot with interactive work ahead of scheduled work."""

import asyncio
from contextlib import asynccontextmanager


class ExecutionGate:
    def __init__(self):
        self.condition = asyncio.Condition()
        self.busy = False
        self.interactive_waiters = 0

    @asynccontextmanager
    async def enter(self, *, background=False):
        async with self.condition:
            if not background:
                self.interactive_waiters += 1
            try:
                await self.condition.wait_for(lambda: not self.busy and (not background or not self.interactive_waiters))
                self.busy = True
            finally:
                if not background:
                    self.interactive_waiters -= 1
                self.condition.notify_all()
        try:
            yield
        finally:
            async with self.condition:
                self.busy = False
                self.condition.notify_all()
