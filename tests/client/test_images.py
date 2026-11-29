"""The images of the daemon: an export streamed, or held whole."""

from __future__ import annotations

import pytest

import fastsandbox
from fastsandbox.exceptions import NotFoundError

SHELL = "docker.io/sbx/shell:latest"


async def test_an_export_comes_by_chunks(client: fastsandbox.Client) -> None:
    # The forge pulls the published image of the kit: the daemon then holds it.
    await client.kits.package(client, "shell")
    stream = await client.images.export_stream(SHELL)
    chunks = [chunk async for chunk in stream]
    assert all(isinstance(chunk, bytes) for chunk in chunks)
    assert b"".join(chunks) == await client.images.export(SHELL)


async def test_an_export_stops_early_on_close(client: fastsandbox.Client) -> None:
    await client.kits.package(client, "shell")
    stream = await client.images.export_stream(SHELL)
    await stream.aclose()


async def test_an_image_the_daemon_does_not_hold_is_not_exported(
    client: fastsandbox.Client,
) -> None:
    with pytest.raises(NotFoundError):
        await client.images.export_stream("docker.io/sbx/none:latest")
