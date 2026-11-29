"""A daemon whose API version this release was not audited on: refused, warned of, or let be."""

from __future__ import annotations

import logging

import pytest

import fastsandbox
from fastsandbox.exceptions import UnsupportedVersionError
from fastsandbox.testing import FakeDaemon


async def test_a_daemon_outside_the_range_is_refused_warned_of_or_let_be(
    daemon: FakeDaemon, caplog: pytest.LogCaptureFixture
) -> None:
    daemon.api_version = "0.99.0"
    socket = daemon.socket_path
    with pytest.raises(UnsupportedVersionError):
        await fastsandbox.connect(socket)
    caplog.set_level(logging.WARNING, logger="fastsandbox")
    client = await fastsandbox.connect(socket, version_policy="warn")
    assert client.health.api_version == "0.99.0"
    [warning] = [record for record in caplog.records if record.name == "fastsandbox"]
    assert warning.getMessage() == (
        "sandboxd speaks API 0.99.0, which this release of fastsandbox was not audited on "
        "(supported >=0.52.0, <0.53.0)"
    )
    caplog.clear()
    await fastsandbox.connect(socket, version_policy="ignore")
    assert not [record for record in caplog.records if record.name == "fastsandbox"]


async def test_a_daemon_in_the_range_is_not_warned_of(
    daemon: FakeDaemon, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="fastsandbox")
    await fastsandbox.connect(daemon.socket_path, version_policy="warn")
    assert not [record for record in caplog.records if record.name == "fastsandbox"]
