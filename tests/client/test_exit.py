"""A program that awaits the extension, then exits at once, exits cleanly."""

from __future__ import annotations

import asyncio
import sys

from fastsandbox.testing import FakeDaemon

PROGRAM = """
import asyncio, os, sys
# One CPU makes the race of the exit likely: the result handed over by a thread of the runtime
# while the main thread takes it and finalizes the interpreter at once.
if hasattr(os, "sched_setaffinity"):
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
import fastsandbox
asyncio.run(fastsandbox.connect(sys.argv[1]))
"""
"""A program that connects, then exits: the result of `connect` is the last thing it awaits."""

RUNS = 5
"""How many times the program runs: before the fix, almost every run crashed on Python 3.12."""


async def test_a_program_exits_cleanly_right_after_its_last_await(daemon: FakeDaemon) -> None:
    codes = []
    for _ in range(RUNS):
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-c", PROGRAM, str(daemon.socket_path)
        )
        codes.append(await process.wait())
    # A crash on the way out is a negative code (the signal), 139 through a shell.
    assert codes == [0] * RUNS
