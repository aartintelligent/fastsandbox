"""A fake daemon for the tests: no Docker Sandboxes, no sandbox, no network."""

from collections.abc import AsyncIterator

import pytest

import fastsandbox
from fastsandbox.testing import FakeDaemon


@pytest.fixture
async def daemon(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeDaemon]:
    """A fake daemon the application reaches as it would the real one.

    `DOCKER_SANDBOXES_API` names its socket, so that the code under test needs
    no change; its kits are forged against the published kits the fake serves,
    without the `sbx` CLI.
    """
    async with FakeDaemon() as fake:
        monkeypatch.setenv(fastsandbox.SOCKET_ENV, str(fake.socket_path))
        yield fake
