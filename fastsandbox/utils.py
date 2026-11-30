"""Helpers shared by the client and the framework: durations, names, awaitables, loops, cleanups."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import threading
import weakref
from datetime import timedelta
from typing import TYPE_CHECKING

from pydantic import SecretStr

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

__all__ = [
    "EVERY_PATH",
    "LOGGER",
    "PerLoop",
    "as_coroutine",
    "clean_up",
    "parse_timeout",
    "secret_value",
    "unique_name",
]

EVERY_PATH = "/**"
"""The path pattern of an HTTP rule that covers every path."""


LOGGER = logging.getLogger("fastsandbox")
"""The logger of the library: a cleanup that failed after an error is reported on it."""


_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h|d)")


_UNITS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_timeout(value: float | str | timedelta | None) -> float | None:
    """A timeout in seconds.

    From seconds, a `timedelta`, or a duration such as `"90s"`, `"10m"`, `"1h30m"`, `"500ms"`
    or `"1d"`.

    Raises:
        ValueError: When the duration cannot be read.

    """
    if value is None:
        return None
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, int | float):
        return float(value)
    text = value.strip().lower().replace(" ", "")
    parts = _DURATION.findall(text)
    if not parts or "".join(n + u for n, u in parts) != text:
        raise ValueError(f"invalid duration {value!r}: expected e.g. '90s', '10m' or '1h30m'")
    return sum(float(number) * _UNITS[unit] for number, unit in parts)


def unique_name(prefix: str = "fastsandbox") -> str:
    """A sandbox name unlikely to be taken: `prefix` and a random suffix."""
    return f"{prefix}-{secrets.token_hex(4)}"


async def as_coroutine[T](awaitable: Awaitable[T]) -> T:
    """`awaitable` as a coroutine, which `run_coroutine_threadsafe` requires."""
    return await awaitable


class PerLoop[T]:
    """A value made once per event loop, such as an asyncio lock or semaphore.

    An asyncio lock or semaphore belongs to the loop it first waits in, and raises
    `RuntimeError` when it waits in another: one held across the loops of `asyncio.run`, by an
    application for instance, is made again in each. What it bounds, it bounds within one loop.
    Each loop keeps its own value, also while loops run in parallel threads; the value of a
    loop goes once the loop is closed or gone.
    """

    def __init__(self, make: Callable[[], T]) -> None:
        """Values made by `make`, the first time one is asked for in a loop."""
        self._make = make
        self._values: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, T] = (
            weakref.WeakKeyDictionary()
        )
        self._lock = threading.Lock()

    def get(self) -> T:
        """The value of the running event loop, made now if it has none.

        Raises:
            RuntimeError: When no event loop runs.
        """
        loop = asyncio.get_running_loop()
        with self._lock:
            if loop not in self._values:
                # A semaphore refers to its loop, which the weak key alone would then keep: the
                # values of the closed loops go here.
                for closed in [other for other in self._values if other.is_closed()]:
                    del self._values[closed]
                self._values[loop] = self._make()
            return self._values[loop]


def secret_value(value: str | SecretStr) -> str:
    """The value of a secret, given as text or as a `pydantic.SecretStr`, for the extension.

    A program that holds a key as a `SecretStr` passes it on as it is: it is exposed here, at
    the boundary of the extension, which keeps it and never gives it back.
    """
    return value.get_secret_value() if isinstance(value, SecretStr) else value


async def clean_up(
    cleanup: Awaitable[object],
    error: BaseException | None,
    what: str,
    *,
    logger: logging.Logger = LOGGER,
    raise_after_success: bool = True,
) -> None:
    """Awaits `cleanup` on the way out of a block, without ever masking the error of the block.

    When the block raised `error`, an error, a cancellation or Ctrl-C, a failure of the cleanup is
    noted on it (`BaseException.add_note`) and logged as a warning on `logger`, and `error` goes
    on as it is, its type kept for the handlers around the block. When the block ended well, the
    failure is raised, unless `raise_after_success` is false, which logs it instead: the program
    is to know that what the cleanup removes may stay. `what` names what the cleanup does, e.g.
    `the deletion of sandbox job-1`. A cleanup that is itself cancelled is not caught.
    """
    try:
        await cleanup
    except Exception as failure:
        if error is None and raise_after_success:
            raise
        message = f"{what} failed: {type(failure).__name__}: {failure}"
        if error is not None:
            error.add_note(message)
        logger.warning("%s", message)
