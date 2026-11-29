"""The first steps with fastsandbox: connect, look around, create, run, delete.

The example connects to the daemon of Docker Sandboxes of the current user,
lists the sandboxes it holds and counts its images, creates a sandbox of the
`shell` kit, runs a command in it, and deletes it. It is the shape of every
program written with the client: one connection, a kit package, a sandbox
created in an `async with` block, a session that keeps it running, and the
deletion on the way out.

It needs the daemon running for the current user (`sbx version` answers); the
`sbx` CLI itself is not used. The first run pulls the image of the `shell` kit
once. It leaves nothing behind.

Run it with:

    just example base
"""

from __future__ import annotations

import sys

import fastsandbox


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, asks the daemon for its health and
    # checks its API version: a daemon that is not running raises `DaemonUnavailableError`,
    # one that speaks an API this release was not checked against `UnsupportedVersionError`.
    # The client opens a connection per request, so a program connects once and passes the
    # client, or the handles it gives, to the code that needs them.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Look at what the daemon holds.
    # `client.sandboxes` and `client.images` are handles of the client: building one checks
    # nothing, each call is a request to the daemon. The sandboxes of the `sbx` CLI and those
    # of other programs are listed alike: they all belong to the same daemon.
    for existing in await client.sandboxes.list():
        print(f"sandbox {existing.name:<30} {existing.status:<8} {existing.agent}")
    print(f"{len(await client.images.list())} images held by the daemon")

    # 3. Take the package of the `shell` kit.
    # The daemon cannot resolve a kit by itself: a kit package holds what the `sbx` CLI would
    # send it, and every sandbox of the kit is created from it through the socket alone.
    # `client.package()` asks the kit cache of the client, which forges the package without
    # the CLI on first use: the daemon pulls and exports the published image of the kit,
    # `docker.io/sbx/shell`, once, and the forge rebuilds the kit from it, in a few seconds
    # once the image is there. The package is then kept in memory for the process.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # 4. Create a sandbox, and keep it running while it is used.
    # `client.create()` used as an async context manager deletes the sandbox on the way out,
    # whatever happens: an error, a failed check, Ctrl-C. A sandbox runs right after its
    # creation, but the daemon stops it about 30 seconds after its last session closes:
    # `sandbox.running()` holds a session for the duration of the block, as the `sbx` CLI
    # holds one for each of its commands. `unique_name` keeps two runs apart. The creation
    # loads the images of the package into the daemon, then answers with the sandbox and the
    # credentials of its kits the daemon withholds: none for `shell`, which declares none.
    async with (
        client.create(fastsandbox.unique_name("example-base"), kit=package) as sandbox,
        sandbox.running(),
    ):
        info = await sandbox.inspect()
        print(f"{info.name} is {info.status} (id {info.id})")

        # 5. Run a command in the sandbox.
        # A list is the program and its arguments, not interpreted by a shell. A non-zero
        # exit code is an output, not an error; `check=True` turns it into a
        # `CommandFailedError` that keeps the outputs.
        output = await sandbox.exec(["uname", "-a"], check=True)
        print(output.stdout, end="")

    # 6. The block deleted the sandbox.
    # The handle still names it, and asking the daemon about it shows that it is gone: the
    # name is free again.
    if await sandbox.exists():
        raise SystemExit(f"error: {sandbox.name} is still there after its block")
    print(f"{sandbox.name} deleted on the way out of its block")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
