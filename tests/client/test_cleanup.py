"""The way out of a block whose cleanup fails: the error of the block is never masked."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, cast

import pytest

import fastsandbox
from fastsandbox import FastSandbox, KitPackage, SandboxSpec, SshTunnel
from fastsandbox.exceptions import ApiError, ConflictError
from fastsandbox.testing import FakeDaemon, Request, Response

if TYPE_CHECKING:
    from fastsandbox import _native


def refuse_deletions(daemon: FakeDaemon) -> None:
    """Makes the fake daemon fail every deletion of a sandbox, as a daemon in trouble would."""

    @daemon.route("DELETE", "/sandbox/{name}")
    def refused(request: Request) -> Response:
        return Response(500, {"message": "the daemon could not remove the sandbox"})


async def test_the_error_of_a_block_goes_on_when_the_deletion_fails_too(
    client: fastsandbox.Client,
    daemon: FakeDaemon,
    package: KitPackage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    refuse_deletions(daemon)
    with pytest.raises(ValueError, match="the work failed") as raised:
        async with client.create("job-1", kit=package):
            raise ValueError("the work failed")
    # Its type is kept for the handlers around the block; the failed deletion is noted on it.
    [note] = raised.value.__notes__
    assert note.startswith("the deletion of sandbox job-1 (id ")
    assert "could not remove the sandbox" in note
    assert any(
        record.name == "fastsandbox" and "job-1" in record.message for record in caplog.records
    )
    assert "job-1" in daemon.sandboxes


async def test_a_deletion_that_fails_after_a_block_that_ended_well_is_raised(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    refuse_deletions(daemon)
    with pytest.raises(ApiError, match="could not remove the sandbox"):
        async with client.create("job-1", kit=package):
            pass


async def test_a_cancellation_goes_on_when_the_deletion_fails_too(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    refuse_deletions(daemon)
    with pytest.raises(TimeoutError) as raised:
        async with asyncio.timeout(0.05), client.create("job-1", kit=package):
            await asyncio.sleep(10)
    # The cancellation the timeout made carries the note, and the timeout raises from it.
    assert any(
        "the deletion of sandbox job-1" in note
        for error in (raised.value, raised.value.__context__)
        for note in getattr(error, "__notes__", [])
    )


async def test_a_sandbox_already_gone_is_no_failure(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    async with client.create("job-1", kit=package) as sandbox:
        await sandbox.delete(force=True)
    assert daemon.sandboxes == {}


async def test_a_block_deletes_its_sandbox_by_its_identifier(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    async with client.create("job-1", kit=package):
        sandbox_id = daemon.sandboxes["job-1"]["id"]
    [deletion] = daemon.requests_to("DELETE", "/sandbox/job-1")
    assert deletion.query["expected_id"] == sandbox_id
    assert daemon.sandboxes == {}


async def replace(
    client: fastsandbox.Client, sandbox: fastsandbox.Sandbox, package: KitPackage
) -> str:
    """Does what another program may do: deletes `sandbox` and creates its own of that name."""
    await sandbox.delete(force=True)
    created = await client.create(sandbox.name, kit=package)
    return (await created.inspect()).id


async def test_a_sandbox_that_took_the_name_of_the_block_stays(
    client: fastsandbox.Client,
    daemon: FakeDaemon,
    package: KitPackage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with client.create("job-1", kit=package) as sandbox:
        other = await replace(client, sandbox, package)
    assert daemon.sandboxes["job-1"]["id"] == other
    assert any(
        record.levelname == "WARNING" and "sandbox job-1 (id " in record.message
        for record in caplog.records
    )


async def test_the_error_of_a_block_says_that_its_sandbox_was_replaced(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    async def work(sandbox: fastsandbox.Sandbox) -> None:
        await replace(client, sandbox, package)
        raise LookupError("the work failed")

    with pytest.raises(LookupError, match="the work failed") as raised:
        async with client.create("job-1", kit=package) as sandbox:
            await work(sandbox)
    [note] = raised.value.__notes__
    assert note.startswith("sandbox job-1 (id ")
    assert note.endswith("was replaced by another sandbox of that name, which stays")
    # The note names the sandbox of the block, not the one that stays.
    assert daemon.sandboxes["job-1"]["id"] not in note


async def test_another_conflict_is_a_failed_deletion(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    @daemon.route("DELETE", "/sandbox/{name}")
    def busy(request: Request) -> Response:
        return Response(409, {"message": "the sandbox is busy", "code": "sandbox_busy"})

    # Only a sandbox replaced under its name is nothing to delete.
    with pytest.raises(ConflictError, match="the sandbox is busy"):
        async with client.create("job-1", kit=package):
            pass
    assert "job-1" in daemon.sandboxes


async def test_the_error_of_a_lease_goes_on_when_its_removal_fails_too(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    refuse_deletions(daemon)
    spec = SandboxSpec.package(package.dir or "")
    with pytest.raises(KeyError) as raised:
        async with spec.launch(client, "job-1"):
            raise KeyError("work")
    [note] = raised.value.__notes__
    assert note.startswith("the removal of sandbox job-1 (id ")
    with pytest.raises(ApiError):
        async with spec.launch(client, "job-2"):
            pass


async def test_a_task_keeps_its_error_and_its_result_when_the_removal_fails(
    daemon: FakeDaemon,
    make_app: Callable[..., FastSandbox],
    caplog: pytest.LogCaptureFixture,
) -> None:
    refuse_deletions(daemon)
    app = make_app()

    @app.task
    async def fails() -> None:
        raise RuntimeError("the task failed")

    @app.task
    async def works() -> str:
        return "done"

    caplog.set_level(logging.WARNING)
    with pytest.raises(RuntimeError, match="the task failed") as raised:
        await app.run("fails")
    [note] = raised.value.__notes__
    assert note.startswith("the removal of sandbox ci-fails-")
    # A run that ended well keeps its result; the sandbox it may leave is logged.
    assert await app.run("works") == "done"
    warnings = [record for record in caplog.records if record.name == "fastsandbox.task.works"]
    assert warnings
    assert "the removal of sandbox ci-works-" in warnings[0].message


class Tunnel:
    """The native handle of an SSH tunnel, which the fake daemon does not open."""

    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails
        self.closed = False

    async def close(self) -> None:
        if self.fails:
            raise ApiError("the tunnel could not be closed", status=500)
        self.closed = True


async def test_an_ssh_tunnel_is_closed_on_the_way_out_without_masking_the_error() -> None:
    native = Tunnel()
    async with SshTunnel(cast("_native.SshTunnel", native)):
        pass
    assert native.closed
    with pytest.raises(LookupError, match="the work failed") as raised:
        async with SshTunnel(cast("_native.SshTunnel", Tunnel(fails=True))):
            raise LookupError("the work failed")
    [note] = raised.value.__notes__
    assert note.startswith("the closing of an SSH tunnel failed: ApiError")
