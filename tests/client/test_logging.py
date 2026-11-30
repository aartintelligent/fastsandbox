"""The logs of the crates, which reach the `logging` of Python under `fastsandbox.native`."""

from __future__ import annotations

import asyncio
import gc
import logging

import pytest

import fastsandbox
from fastsandbox import KitPackage, SandboxSpec
from fastsandbox.testing import FakeDaemon

NATIVE = "fastsandbox.native"
"""The logger the records of the crates go under."""


def records_of(caplog: pytest.LogCaptureFixture, level: int) -> list[logging.LogRecord]:
    """The records of the crates logged at `level`."""
    return [
        record
        for record in caplog.records
        if record.name.startswith(f"{NATIVE}.") and record.levelno == level
    ]


async def test_a_warning_of_a_crate_reaches_python(
    client: fastsandbox.Client, package: KitPackage, caplog: pytest.LogCaptureFixture
) -> None:
    loop = asyncio.get_running_loop()
    warned = asyncio.Event()

    class Warned(logging.Handler):
        """Wakes the test when a crate warns, from whichever thread logs."""

        def emit(self, record: logging.LogRecord) -> None:
            loop.call_soon_threadsafe(warned.set)

    handler = Warned(logging.WARNING)
    logging.getLogger(NATIVE).addHandler(handler)
    try:
        lease = await SandboxSpec.package(package.dir or "").launch(client, "job-1")
        # A lease dropped without shutdown leaves its sandbox, which the crate warns of, from a
        # thread of the runtime, where the lease is dropped.
        del lease
        gc.collect()
        async with asyncio.timeout(5):
            await warned.wait()
    finally:
        logging.getLogger(NATIVE).removeHandler(handler)
    [record] = records_of(caplog, logging.WARNING)
    assert record.name == f"{NATIVE}.docker_sandbox_blueprint.launch.lease"
    assert record.getMessage().startswith("a lease was dropped without shutdown")
    # The fields of the event follow its message.
    assert record.getMessage().endswith('sandbox="job-1"')


async def test_the_levels_set_before_a_connection_apply(
    daemon: FakeDaemon, caplog: pytest.LogCaptureFixture
) -> None:
    await fastsandbox.connect(daemon.socket_path)
    # By default the requests to the daemon, logged at DEBUG, do not show.
    assert records_of(caplog, logging.DEBUG) == []
    caplog.set_level(logging.DEBUG, logger=NATIVE)
    await fastsandbox.connect(daemon.socket_path)
    [request] = records_of(caplog, logging.DEBUG)
    assert request.name == f"{NATIVE}.docker_sandbox.transport"
    assert request.getMessage().startswith('sandboxd request operation="daemon health"')


async def test_a_daemon_of_another_api_is_warned_of_once(
    daemon: FakeDaemon, caplog: pytest.LogCaptureFixture
) -> None:
    daemon.api_version = "0.99.0"
    caplog.set_level(logging.DEBUG, logger=NATIVE)
    await fastsandbox.connect(daemon.socket_path, version_policy="warn")
    # fastsandbox warns of it itself, with the range it supports: the crate does not.
    [warning] = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert warning.name == "fastsandbox"
    assert "sandboxd speaks API 0.99.0" in warning.getMessage()
