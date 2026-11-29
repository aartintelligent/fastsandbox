"""An interactive shell in a sandbox, relayed to the local terminal.

Keys go to the shell, its output comes back, and resizing the window resizes
its terminal: what `sbx run shell` does, written with the client. The session
is an interactive execution with a pseudo-terminal (`Sandbox.attach` with
`tty=True`); `common.terminal` relays the local terminal to it, which is
terminal plumbing rather than a use of the library: raw mode, keys read on a
thread of their own, window size changes forwarded with `Interactive.resize`.

It needs the daemon running for the current user, and a terminal. Leave the
shell with `exit`: the sandbox is deleted when it ends, and nothing is left
behind.

Run it with:

    just example shell-interactive
"""

from __future__ import annotations

import sys

import fastsandbox
from common import terminal


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses and checks the API version of the
    # daemon; a daemon that is not running raises `DaemonUnavailableError`.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, and the package is kept in memory for the process.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # 3. Create the sandbox, and keep it running while the shell is open.
    # The `shell` kit declares no credential, so the daemon withholds none. The `async with`
    # block deletes the sandbox when the shell ends, when a step fails, or when the program
    # is interrupted. `sandbox.running()` holds a session: without one, the daemon stops the
    # sandbox about 30 seconds after the last one closed, even with a shell open in it.
    async with (
        client.create(fastsandbox.unique_name("example-interactive"), kit=package) as sandbox,
        sandbox.running(),
    ):
        # 4. Start a login shell in a terminal of the size of the local window.
        # `tty=True` gives the command a pseudo-terminal: the shell prompts, edits lines and
        # draws full-screen programs as it would on a console, and its output is a single
        # raw stream, standard error included. `bash -l` reads the profile of the kit, as a
        # shell of `sbx run` does. The session runs until the shell exits: closing its
        # standard input would not end it, as closing a terminal would not, so the relay
        # types Ctrl-D when its input ends.
        print("a login shell, relayed to this terminal; leave it with `exit`", file=sys.stderr)
        session = await sandbox.attach(["bash", "-l"], tty=True, size=terminal.size())

        # 5. Relay the local terminal until the shell exits, and report its exit code.
        # The relay switches the local terminal to raw mode, writes every key to the input
        # of the execution and its output to the screen, and resizes the terminal of the
        # execution with the window (`Interactive.resize`). It returns the exit code once
        # the output ends. In raw mode, Ctrl-C is a key like another, which goes to the shell
        # in the sandbox: the signal only comes before the relay starts, or when the input
        # is not a terminal.
        code = await terminal.relay(session)
        print(f"shell exited with code {code}", file=sys.stderr)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C reaches the shell
    # while the terminal is relayed, and the `async with` blocks above remove what the
    # example created on the way out.
    fastsandbox.run(main())
