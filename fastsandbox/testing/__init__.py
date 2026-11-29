"""Testing without the daemon.

A fake `sandboxd` on a Unix socket, and kit packages that need no `sbx` CLI.

`FakeDaemon` speaks enough of the daemon API for the client and FastSandbox:
health, the life cycle of sandboxes, held sessions, command execution,
attached commands and agent sessions, network rules, credentials, files, image
loading, and the pulls and exports of
the published kits `shell` and `claude` with the kit settings, so that kits
are forged without the CLI as they are by default. Its state is in memory
and every request is recorded. Replace or add a route with `route`, and decide
what commands print with `on_exec`.

Example:
    >>> async with FakeDaemon() as daemon:
    ...     daemon.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout="ok"))
    ...     app = FastSandbox(socket=str(daemon.socket_path), kit=fake_package(tmp_path))
    ...     await app.run("my_task")

Attached commands and agent sessions upgrade the connection, as the daemon does,
and `on_exec` answers them too. SSH tunnels are not faked: the fake answers them
with `501`, so code that uses them needs the real daemon.
"""

from .daemon import FakeDaemon as FakeDaemon
from .daemon import Request as Request
from .daemon import Response as Response
from .kits import PublishedKit as PublishedKit
from .kits import fake_package as fake_package
from .kits import published_kits as published_kits
from .kits import repository as repository

__all__ = ["FakeDaemon", "PublishedKit", "Request", "Response", "fake_package"]
