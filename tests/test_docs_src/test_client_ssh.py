"""`docs_src/client/ssh.py`: the fake daemon has no SSH server and answers the tunnel with 501,
so the test answers its route with the greeting of one."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon, Request, Response

GREETING = b"SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13\r\n"
"""What an SSH server sends first, ahead of its key exchange."""


async def test_ssh(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    @fake_environment.route("POST", "/sandbox/{name}/ssh")
    def tunnel(request: Request) -> Response:
        # The connection switches to the tunnel, the bytes after the head its stream.
        return Response(101, raw=GREETING)

    await load_example("client/ssh.py").main()
    assert capsys.readouterr().out == "SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13\n"
    (opened,) = fake_environment.requests_to("POST", "/sandbox/{name}/ssh")
    assert opened.headers["upgrade"] == "ssh"
    # The tunnel is asked for the sandbox of the block, while its session is held.
    (created,) = fake_environment.requests_to("POST", "/sandbox")
    assert opened.params["name"] == created.json()["name"]
    assert fake_environment.requests_to("GET", "/sandbox/{name}/session")
    assert fake_environment.sandboxes == {}
