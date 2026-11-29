"""SSH into a shell sandbox through the socket, with the SSH client of the system.

A program that gives its users a remote shell, an editor session or file
transfers into a sandbox (an IDE, a web terminal, `scp` and `rsync`) relays
the SSH tunnel of the library the same way, without publishing a port.

The daemon exposes SSH as an API: `POST /sandbox/{name}/ssh` turns the
connection into a tunnel to the SSH server of the sandbox, which greets with
`SSH-2.0-Go`. No network port is published and no client key is needed: the
socket is the boundary, and the server accepts the `none` method for any user,
`root` included. A program that relays this tunnel further must therefore
guard it as it guards the socket.

The example first reads the greeting of the server through the tunnel of the
library (`Sandbox.ssh_tunnel`). Then it runs `ssh` as `agent` and as `root`.
`sbx setup ssh` writes a `ProxyCommand` running `sbx ssh proxy` into the SSH
configuration of the user; this example writes nothing there: it runs `ssh`
with `-F /dev/null`, a temporary `known_hosts`, no key and no agent, and a
`ProxyCommand` that runs this script again as `ssh-proxy <sandbox>`, which
relays its standard input and output to the tunnel (`SshTunnel.proxy_stdio`).
`fastsandbox ssh-proxy <sandbox>` is that relay ready-made, for a
`~/.ssh/config`.

It needs the daemon running for the current user, and an OpenSSH client
(`ssh`) on the host. The sandbox and the temporary `known_hosts` are removed
at the end, also on an error or Ctrl-C: nothing is left behind.

Run it with:

    just example shell-ssh
"""

from __future__ import annotations

import asyncio
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox

if TYPE_CHECKING:
    from fastsandbox import Sandbox

SCRIPT = Path(__file__).resolve()
"""This script, which `ssh` runs again as its proxy."""

RELAY = "ssh-proxy"
"""First argument with which `ssh` runs this script as its proxy."""

USERS = ("agent", "root")
"""The users the example logs in as."""

COMMAND = "id -un; pwd"
"""What the example runs over SSH."""


async def main() -> None:
    """Runs the example, or relays the SSH tunnel when `ssh` runs this script as its proxy."""
    # 1. Relay the tunnel, when `ssh` runs this script as its `ProxyCommand`.
    # Step 6 runs `ssh` with a `ProxyCommand` that starts this script again as
    # `ssh-proxy <sandbox>`: that process relays its standard input and output to the tunnel
    # of the sandbox, and does nothing else. It prints nothing: its standard output is the
    # SSH connection.
    if len(sys.argv) == 3 and sys.argv[1] == RELAY:
        await relay(sys.argv[2])
        return

    # 2. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 3. Take the package of the `shell` kit.
    # The daemon cannot resolve a kit by its name: it creates a sandbox from a kit package.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds; the package is kept on
    # disk for the next runs.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # 4. Create the sandbox, and keep it running while SSH reaches it.
    # Its name is unique to this run, so that two runs never meet. The SSH server runs
    # inside the sandbox: a tunnel to a stopped sandbox fails, and the daemon stops a sandbox
    # about 30 seconds after its last session closes. The session of `sandbox.running()`
    # keeps it running for the block, the relays of step 6 included, and the `async with`
    # block deletes it on the way out, stopped first, whatever happens, Ctrl-C included.
    name = fastsandbox.unique_name("example-ssh")
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(name, kit=package)
    async with creation as sandbox, sandbox.running():
        # The kit declares these credentials, and no bindings file authorizes them: the
        # daemon gives the sandbox none of their values. The `shell` kit declares none.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kit declares: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )

        # 5. Read the greeting of the SSH server through the tunnel of the library.
        # `ssh_tunnel()` turns a request of the socket into a raw connection to the SSH
        # server of the sandbox, which speaks first: its first line names the protocol,
        # `SSH-2.0-`, and the server.
        banner = await greeting(sandbox)
        if not banner.startswith("SSH-2.0-"):
            raise SystemExit(f"error: not an SSH server: {banner!r}")
        print(f"the tunnel reaches an SSH server: {banner}")

        # 6. Log in with the SSH client of the system, as `agent` and as `root`.
        # The server accepts any user without a key: `root` as well as the `agent` user the
        # shell kit runs as. Each sandbox has a host key of its own, new when it is created
        # again: the known hosts of this run are kept apart, in a directory removed whatever
        # happens.
        work = Path(tempfile.mkdtemp(prefix="example-ssh-"))
        try:
            for user in USERS:
                answer = await ssh(work, sandbox.name, user, COMMAND)
                print(f"ssh {user}@{sandbox.name}: {', '.join(answer.splitlines())}")
        finally:
            shutil.rmtree(work, ignore_errors=True)


async def relay(name: str) -> None:
    """Relays standard input and output to the SSH tunnel of the sandbox `name`.

    The `ProxyCommand` side of `ssh`: a process of its own, started by `ssh`, which
    connects to the daemon again and only knows the sandbox by its name. The session the
    example holds keeps the sandbox running meanwhile. `proxy_stdio()` returns when either
    side closes the connection; leaving the `async with` block closes the tunnel.
    """
    client = await fastsandbox.connect()
    async with await client.sandbox(name).ssh_tunnel() as tunnel:
        await tunnel.proxy_stdio()


async def greeting(sandbox: Sandbox) -> str:
    """The first line the SSH server of `sandbox` sends through the tunnel of the library.

    `read()` returns `b""` at the end of the stream; leaving the `async with` block closes
    the tunnel.
    """
    async with await sandbox.ssh_tunnel() as tunnel:
        received = b""
        while b"\n" not in received:
            data = await tunnel.read()
            if not data:
                break
            received += data
    return received.partition(b"\n")[0].decode(errors="replace").rstrip("\r")


async def ssh(work: Path, name: str, user: str, command: str) -> str:
    """Runs `command` as `user` in the sandbox `name` with the SSH client of the system.

    It goes through the relay of step 1, with no configuration, key or agent of the user;
    `work` holds the `known_hosts` file of the run, and the standard output of the command
    is returned.

    Raises:
        SystemExit: When `ssh` is not installed or fails.
    """
    # `ssh` runs the proxy command through a shell: its words are quoted. The host name of
    # the command line only names the sandbox, which the relay finds by its name.
    proxy = shlex.join([sys.executable, str(SCRIPT), RELAY, name])
    options = {
        "ProxyCommand": proxy,
        "UserKnownHostsFile": str(work / "known_hosts"),
        "GlobalKnownHostsFile": "/dev/null",
        # The host key is new at each run: accept it, and keep it for this run only.
        "StrictHostKeyChecking": "accept-new",
        # Never a prompt, and neither the agent nor the keys of the user: the server lets
        # the `none` method in.
        "BatchMode": "yes",
        "IdentityAgent": "none",
        "IdentitiesOnly": "yes",
        "IdentityFile": "/dev/null",
        "ConnectTimeout": "20",
        "LogLevel": "ERROR",
    }
    # No configuration file of the user or of the system.
    arguments = ["-F", "/dev/null"]
    for key, value in options.items():
        arguments += ["-o", f"{key}={value}"]
    try:
        process = await asyncio.create_subprocess_exec(
            "ssh",
            *arguments,
            f"{user}@{name}",
            command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        raise SystemExit("error: cannot run ssh: is an SSH client installed?") from None
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        raise SystemExit(f"error: ssh {user}@{name}: {stderr.decode(errors='replace').strip()}")
    return stdout.decode()


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
