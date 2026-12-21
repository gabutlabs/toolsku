import asyncio
from collections.abc import Callable
from contextlib import suppress
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")


async def run_file_task(func: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Wait for file work to finish before cancellation can trigger cleanup."""
    task = asyncio.create_task(asyncio.to_thread(func, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancelling the awaiting coroutine cannot stop a thread using the files.
        with suppress(Exception):
            await task
        raise
