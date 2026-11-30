"""The shared helpers."""

from __future__ import annotations

import asyncio
import gc
import threading
import weakref

import pytest

from fastsandbox.utils import PerLoop, parse_timeout


def test_durations() -> None:
    assert parse_timeout("10m") == 600
    assert parse_timeout("1h30m") == 5400
    assert parse_timeout("500ms") == 0.5
    assert parse_timeout(12) == 12.0
    with pytest.raises(ValueError, match="invalid duration"):
        parse_timeout("soon")


def test_each_event_loop_keeps_its_value_while_loops_run_in_parallel_threads() -> None:
    per_loop: PerLoop[object] = PerLoop(object)
    both_made = threading.Barrier(2, timeout=5)
    values: dict[str, tuple[object, object]] = {}

    def run(name: str) -> None:
        async def main() -> tuple[object, object]:
            first = per_loop.get()
            # The other loop asks for its value in the meantime.
            both_made.wait()
            return first, per_loop.get()

        values[name] = asyncio.run(main())

    threads = [threading.Thread(target=run, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    (a_first, a_again), (b_first, b_again) = values["a"], values["b"]
    assert a_first is a_again
    assert b_first is b_again
    assert a_first is not b_first


def test_the_values_of_closed_loops_go() -> None:
    made: list[weakref.ref[asyncio.Semaphore]] = []

    def make() -> asyncio.Semaphore:
        semaphore = asyncio.Semaphore()
        made.append(weakref.ref(semaphore))
        return semaphore

    per_loop = PerLoop(make)

    async def contend() -> None:
        semaphore = per_loop.get()
        async with semaphore:
            waiter = asyncio.create_task(semaphore.acquire())
            # The waiter waits: the semaphore now refers to its loop, which is closed after.
            await asyncio.sleep(0)
        await waiter
        semaphore.release()

    for _ in range(3):
        asyncio.run(contend())
    gc.collect()
    assert len(made) == 3
    # Only the value of the last loop may be left, until a loop asks for its own.
    assert sum(ref() is not None for ref in made) == 1
