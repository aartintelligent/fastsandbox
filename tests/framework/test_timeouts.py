"""Timeouts and failures of tasks."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest

from fastsandbox import (
    FastSandbox,
    SandboxTimeoutError,
)
from fastsandbox.testing import FakeDaemon


async def test_timeouts_and_failures_delete_the_sandbox(
    daemon: FakeDaemon, make_app: Callable[..., FastSandbox]
) -> None:

    app = make_app()

    @app.task(timeout="200ms")
    async def slow() -> None:
        await asyncio.sleep(5)

    @app.task
    async def broken() -> None:
        raise RuntimeError("boom")

    with pytest.raises(SandboxTimeoutError) as raised:
        await app.run("slow")
    assert raised.value.after == pytest.approx(0.2)
    with pytest.raises(RuntimeError, match="boom"):
        await app.run("broken")
    assert daemon.sandboxes == {}


async def test_a_timeout_inside_a_task_is_not_the_timeout_of_the_task(
    daemon: FakeDaemon, make_app: Callable[..., FastSandbox]
) -> None:
    app = make_app()

    @app.task(timeout="10s")
    async def agent_over() -> None:
        # What `exec(timeout=)` or `prompt(timeout=)` raise when their own deadline is over.
        raise SandboxTimeoutError("agent claude ran over 900.0s", operation="agent run", after=900)

    @app.task
    async def own_timeout() -> None:
        raise TimeoutError("the service did not answer")

    with pytest.raises(SandboxTimeoutError, match="agent claude ran over") as raised:
        await app.run("agent_over")
    assert raised.value.after == 900
    with pytest.raises(TimeoutError, match="the service did not answer") as plain:
        await app.run("own_timeout")
    assert not isinstance(plain.value, SandboxTimeoutError)
    assert daemon.sandboxes == {}
