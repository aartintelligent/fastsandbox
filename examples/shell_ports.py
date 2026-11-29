"""A web server in a shell sandbox, published on a port of the host and reached from it.

A program that runs a service in a sandbox, a preview of a web application or
a development server an agent started, does this: the sandbox has a network
of its own, and a port of the sandbox is reached from the host only once it
is published on a port of the host. The example starts a web server in a
sandbox, publishes its port on a loopback port of the host, fetches the page
from the host, then unpublishes the port. The server is the `serve` command of
`common/programs/tools.py`, a script of the Python standard library copied
into the sandbox and started as an interactive execution, which keeps it
running while the example works.

It needs the daemon running for the current user, and a free port of the host
between 40000 and 59999, chosen from the process id. The sandbox is deleted at
the end, its port with it, also on an error or Ctrl-C: nothing is left behind.

Run it with:

    just example shell-ports
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox.models import PortBinding

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastsandbox import Interactive

PROGRAMS = Path(__file__).parent / "common" / "programs"
"""The scripts of the examples run inside sandboxes, standard library only."""

TOOLS = "/tmp/example-tools.py"
"""Where the tools script is copied in the sandbox."""

SANDBOX_PORT = 8000
"""Port of the server inside the sandbox."""

START_TIMEOUT = 10.0
"""How long the server may take to listen, in seconds."""

ATTEMPTS = 20
"""How many times the published port is tried before giving up."""

RETRY_DELAY = 0.5
"""Pause between two attempts on the published port, in seconds."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit.
    # The daemon cannot resolve a kit by its name: it creates a sandbox from a kit package.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds; the package is kept on
    # disk for the next runs.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # The port of the host is apart from those of another run: the daemon refuses a host
    # port already taken.
    host_port = 40_000 + os.getpid() % 20_000

    # 3. Create the sandbox, and keep it running while it serves.
    # The daemon stops a sandbox about 30 seconds after its last session closes, and the
    # server with it: `running()` holds a session for the block. The `async with` block
    # deletes the sandbox on the way out, stopped first if it runs, whatever happens,
    # Ctrl-C included: the server ends with it, and a port still published goes with it.
    name = fastsandbox.unique_name("example-ports")
    print(f"creating sandbox {name}", file=sys.stderr)
    async with client.create(name, kit=package) as sandbox, sandbox.running():
        # 4. Write the page, into a directory created first.
        # The daemon extracts a file into a directory that exists, and does not create it.
        await sandbox.exec(["mkdir", "-p", "/tmp/www"], check=True)
        await sandbox.write_file("/tmp/www/index.html", "<h1>served from a sandbox</h1>\n")

        # 5. Copy the server into the sandbox, and start it.
        # A sandbox runs Linux whatever the host, and the `shell` kit ships Python 3: a script
        # of the standard library runs there as it is. `exec()` would wait for the server to
        # end; `attach()` starts it as an interactive execution, which runs until it exits or
        # the sandbox goes, while the example reads its output as it comes.
        await sandbox.write_file(TOOLS, (PROGRAMS / "tools.py").read_bytes(), mode=0o755)
        print("tools copied into the sandbox", file=sys.stderr)
        server = await sandbox.attach(["python3", TOOLS, "serve", str(SANDBOX_PORT), "/tmp/www"])
        # Its output is read until it says it listens: a port published before would leave
        # the host with refused connections for a while.
        await wait_listening(server)

        # 6. Publish the port of the server on a loopback port of the host.
        # `publish()` binds `127.0.0.1` unless the binding names another address, and returns
        # the bindings as the daemon made them, which is what `unpublish()` takes back; a
        # host port already taken raises `ConflictError`. `ports()` lists what is published
        # now.
        published = await sandbox.publish(PortBinding.tcp(SANDBOX_PORT, host_port))
        host_ip = published[0].host_ip or "127.0.0.1"
        print(f"published sandbox port {SANDBOX_PORT} on {host_ip}:{host_port}")
        print(f"ports published now: {ports(await sandbox.ports())}")

        # 7. Fetch the page from the host, through the published port.
        # Right after the publication, a connection may still be refused or reset: `fetch`
        # retries for a few seconds.
        page = await fetch(host_port)
        print(page.splitlines()[-1] if page else "")

        # 8. Unpublish the port.
        # The server still runs in the sandbox, out of reach of the host.
        await sandbox.unpublish(*published)
        print(f"unpublished, ports published now: {ports(await sandbox.ports())}")


async def wait_listening(server: Interactive) -> None:
    """Reads the output of `server` until it says that it listens.

    Raises:
        SystemExit: When it ends before, or does not listen in time.
    """
    started = ""
    chunks = aiter(server)
    try:
        async with asyncio.timeout(START_TIMEOUT):
            while "listening on" not in started:
                started += (await anext(chunks)).text
    except StopAsyncIteration:
        raise SystemExit("error: the server ended before listening") from None
    except TimeoutError:
        raise SystemExit("error: the server did not start") from None


async def fetch(port: int) -> str:
    """`GET /` on the loopback port `port`, retried while the published port is not ready.

    Until it is, the connection is refused or reset.

    Raises:
        SystemExit: When the server does not answer `200` in time.
    """
    for _ in range(ATTEMPTS):
        with contextlib.suppress(OSError):
            response = await get(port)
            if response.split()[1:2] == ["200"]:
                return response
        await asyncio.sleep(RETRY_DELAY)
    raise SystemExit("error: the server did not answer on the published port")


async def get(port: int) -> str:
    """One `GET /` on the loopback port `port`: the whole response, headers included.

    Written by hand, in HTTP/1.0, so that the server closes the connection once it has
    answered.
    """
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
        await writer.drain()
        return (await reader.read()).decode(errors="replace")
    finally:
        writer.close()
        with contextlib.suppress(OSError):
            await writer.wait_closed()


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
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
