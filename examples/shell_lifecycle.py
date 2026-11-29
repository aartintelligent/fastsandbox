"""The life of a shell sandbox step by step, with the errors a program meets on the way.

`client.create()` in an `async with` block does most of this for a program;
this example takes the life of a sandbox apart, call by call, for a program
that manages sandboxes that outlive it. Each error has its own class, so that a
program tells them apart without reading messages:

- A creation with an unknown governance profile is refused before anything is
  created (`InvalidInputError`).
- The creation is followed as it happens (`client.sandboxes.create_stream`),
  with a port published from the start, the shared skills store turned off and
  the credential bindings file of the host recorded, as the CLI does; a failure
  would come as an item of that stream.
- A sandbox that does not exist is `NotFoundError`; a command in a stopped
  sandbox is `ConflictError`.
- A session (`Sandbox.hold_session`) keeps the sandbox running once it is
  started (`Sandbox.start`); the daemon stops it about 30 seconds after the
  last session closes.
- The port published from the start is part of the *desired* configuration:
  replacing it there changes nothing until the next start. A UDP port is
  published and unpublished on a running sandbox.
- The working directory is recorded.
- The deletion names the identifier returned at creation: a deletion that names
  another one is refused, so that a program never deletes a sandbox recreated
  under the same name by someone else.

It needs the daemon running for the current user, and three free ports of the
host from 40000 up, chosen from the process id. The sandbox is deleted at the
end, also on an error or Ctrl-C: nothing is left behind.

Run it with:

    just example shell-lifecycle
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import ConflictError, NotFoundError, PortBinding
from fastsandbox.exceptions import InvalidInputError
from fastsandbox.models import (
    CreateFailure,
    CreateProgress,
    CreateResult,
    CreateUnknown,
    SkillsMode,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastsandbox import Client, KitPackage, Sandbox
    from fastsandbox.models import Created

SANDBOX_PORT = 8080
"""Port of the sandbox published from the start."""

UDP_PORT = 5353
"""UDP port of the sandbox published while it runs."""

WORKING_DIR = "/tmp"
"""Working directory recorded for the sandbox."""

MISSING = "example-no-such-sandbox"
"""The name of a sandbox that does not exist."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds. The package also gives
    # the creation request of a sandbox of the kit, which this example adjusts itself.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")
    name = fastsandbox.unique_name("example-lifecycle")
    # Host ports of this run, apart from those of another run.
    base_port = 40_000 + os.getpid() % 20_000
    # A handle by name: building it checks nothing, each call is a request to the daemon.
    sandbox = client.sandbox(name)
    try:
        # 3. Ask for a creation the daemon refuses, and see that it created nothing.
        # The daemon checks a creation request before it creates anything: an unknown
        # governance profile is `InvalidInputError`, and no sandbox is left behind.
        await refused_creation(client, package, name)

        # 4. Create the sandbox, following the creation as it happens.
        # `create_stream()` reports what the daemon does as it does it; the request publishes
        # a port from the start and turns the shared skills store off.
        created = await streamed_creation(client, package, name, base_port)

        # 5. Look up a sandbox that does not exist.
        # A handle of a missing sandbox fails when it is used, with `NotFoundError` and the
        # code of the daemon; `client.sandboxes.find()` answers `None` instead.
        try:
            await client.sandbox(MISSING).inspect()
        except NotFoundError as error:
            print(f"a sandbox that does not exist: not found (code {error.code or 'none'})")
        if await client.sandboxes.find(MISSING) is not None:
            raise SystemExit(f"error: {MISSING} was found")

        # 6. Stop the sandbox, and send it a command.
        # A sandbox runs right after its creation, until about 30 seconds after its last
        # session; `stop()` stops it at once, sessions or not.
        info = await sandbox.stop()
        if info.is_running:
            raise SystemExit("error: the sandbox is still running")
        print(f"stopped: {info.status}")
        await stopped_command(sandbox)

        # 7. Start it again, with a session that keeps it running.
        # `hold_session()` opens a session without starting the sandbox, `start()` starts
        # it: without the session, it would stop again about 30 seconds later.
        # `sandbox.running()` does both in one block; they are apart here to show each.
        session = await sandbox.hold_session()
        info = await sandbox.start()
        if not info.is_running:
            raise SystemExit("error: the sandbox is not running")
        print(f"started: {info.status}, session open: {session.is_connected}")

        # 8. Change its ports: the desired one, then a UDP port published now.
        # The ports given at creation are the desired configuration, published again at every
        # start; a port published on the running sandbox applies at once.
        await port_changes(sandbox, base_port)

        # 9. Record the working directory of the next sessions.
        # The sessions opened from now on start there, and `SandboxInfo.working_dir` records
        # it. The session is then released: the sandbox is no longer worked in.
        await sandbox.set_working_dir(WORKING_DIR)
        info = await sandbox.inspect()
        print(f"working directory recorded: {info.working_dir or '(none)'}")
        session.release()

        # 10. Delete the sandbox by its identifier.
        # `expected_id` guards the deletion against a sandbox that someone else recreated
        # under the same name.
        await guarded_deletion(sandbox, created.id)
    finally:
        # 11. Delete the sandbox on an early exit, if the example did not get to it.
        # `force_delete()` stops it first when it runs.
        with contextlib.suppress(NotFoundError):
            await sandbox.force_delete()


async def refused_creation(client: Client, package: KitPackage, name: str) -> None:
    """Creates `name` with an unknown governance profile, which the daemon refuses.

    `package.request(name)` is the creation request of the kit, plain data a program
    adjusts with `model_copy`; `create_with` loads the images of the package and sends it.
    The daemon checks the request before it creates anything: no sandbox is left behind.

    Raises:
        SystemExit: When the creation succeeds, or leaves a sandbox behind.
    """
    refused = package.request(name).model_copy(update={"profile": "example-no-such-profile"})
    try:
        await package.create_with(client, refused)
    except InvalidInputError as error:
        message = str(error)
    else:
        raise SystemExit("error: a creation with an unknown profile succeeded")
    if await client.sandboxes.find(name) is not None:
        raise SystemExit("error: the refused sandbox exists")
    print(f"unknown profile: refused as invalid input, nothing created ({message})")


async def streamed_creation(
    client: Client, package: KitPackage, name: str, host_port: int
) -> Created:
    """Creates `name` with a port published from the start and no skills store.

    The creation is followed as it happens: `create_stream` gives progress lines, then
    the result or the failure. Unlike `client.create()`, it creates from images already
    on the daemon: the images of the package are loaded first.

    Raises:
        SystemExit: When the creation fails, or its stream ends early.
    """
    request = package.request(name).with_port(PortBinding.tcp(SANDBOX_PORT, host_port))
    request = request.model_copy(update={"skills": SkillsMode.OFF})
    # The CLI records the file of the credentials the user approved for third-party kits;
    # built-in kits need none. The path is recorded, the file is not read here.
    if home := os.environ.get("HOME"):
        bindings = Path(home) / ".config/sbx/credentials.yaml"
        request = request.model_copy(update={"bindings_path": os.fspath(bindings)})

    loaded = await package.load_images(client)
    print(f"{loaded} kit archives loaded, the others already on the daemon")
    progress = 0
    created: Created | None = None
    async with await client.sandboxes.create_stream(request) as events:
        async for event in events:
            match event:
                case CreateProgress(message=message):
                    progress += 1
                    print(f"  creating: {message}")
                case CreateResult(created=result):
                    created = result
                    break
                # A failure comes as an item of the stream, the answer of the daemon being
                # HTTP 200: it is not raised.
                case CreateFailure(message=message):
                    raise SystemExit(f"error: creation failed: {message}")
                case CreateUnknown(raw=raw):
                    print(f"  unknown line: {raw}")
    if created is None:
        raise SystemExit("error: the creation stream ended early")
    print(
        f"created {created.name} (id {created.id}), {created.status}, "
        f"after {progress} progress lines"
    )
    return created


async def stopped_command(sandbox: Sandbox) -> None:
    """Runs a command in the stopped sandbox, which the daemon refuses with `ConflictError`.

    A conflict is `transient`: the same command succeeds once the sandbox runs.

    Raises:
        SystemExit: When the command runs.
    """
    try:
        await sandbox.exec(["true"])
    except ConflictError as error:
        print(
            "a command in a stopped sandbox: conflict, worth retrying once it runs: "
            f"{error.transient}"
        )
    else:
        raise SystemExit("error: a command ran in a stopped sandbox")


async def port_changes(sandbox: Sandbox, base_port: int) -> None:
    """Replaces the desired port, then publishes and unpublishes a UDP port.

    The ports given at creation are the *desired* configuration, published at every start:
    `replace_desired_port` changes it for the next start, leaving what is published now as
    it is. `publish` and `unpublish` act on the running sandbox at once.
    """
    print(f"published from the start: {ports(await sandbox.ports())}")
    old = PortBinding.tcp(SANDBOX_PORT, base_port)
    new = PortBinding.tcp(SANDBOX_PORT, base_port + 1)
    await sandbox.replace_desired_port(old, new)
    print(f"desired port replaced, published now: {ports(await sandbox.ports())}")
    # The session held by `main` keeps the sandbox running after this start.
    await sandbox.stop()
    await sandbox.start()
    print(f"after a stop and a start: {ports(await sandbox.ports())}")

    udp = PortBinding.udp(UDP_PORT, base_port + 2, host_ip="127.0.0.1")
    published = await sandbox.publish(udp)
    print(f"UDP published: {ports(published)}")
    await sandbox.unpublish(*published)
    print(f"UDP unpublished: {ports(await sandbox.ports())}")


async def guarded_deletion(sandbox: Sandbox, sandbox_id: str) -> None:
    """Deletes `sandbox` naming another identifier, refused, then its own `sandbox_id`.

    `expected_id` guards a deletion against a sandbox that someone else recreated under the
    same name: the daemon refuses it with `ConflictError`. `force=True` stops the sandbox
    first.

    Raises:
        SystemExit: When the first deletion succeeds, or the second leaves the sandbox
            behind.
    """
    try:
        await sandbox.delete(force=True, expected_id="not-the-id-of-the-sandbox")
    except ConflictError as error:
        print(
            f"deletion with another identifier: refused as a conflict (code {error.code or 'none'})"
        )
    else:
        raise SystemExit("error: a deletion with another identifier succeeded")
    await sandbox.delete(force=True, expected_id=sandbox_id)
    if await sandbox.exists():
        raise SystemExit("error: the sandbox is still there")
    print("deleted with its own identifier")


def ports(bindings: Sequence[PortBinding]) -> str:
    """`bindings` as `host:port->sandbox_port/protocol` items, `none` when there are none."""
    if not bindings:
        return "none"
    return ", ".join(
        f"{port.host_ip or '*'}:{port.host_port}->{port.sandbox_port}/{port.protocol or 'tcp'}"
        for port in bindings
    )


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `finally` above removes the sandbox on the way out.
    fastsandbox.run(main())
