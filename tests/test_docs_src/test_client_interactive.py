"""`docs_src/client/interactive.py`: the fake daemon attaches the commands and leaves their
standard input aside, so its handler plays them; `tests/live/` pipes the input through them."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon

GREETER = ["sh", "-c", "read name; echo hello $name"]
"""The second command of the snippet, a script, as the daemon receives it."""

OUTPUTS = {("tr", "a-z", "A-Z"): "PIPED THROUGH THE SANDBOX\n", tuple(GREETER): "hello sandbox\n"}
"""What the commands print, given what the snippet writes to them."""


async def test_interactive(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    @fake_environment.on_exec
    def play(sandbox: str, cmd: list[str]) -> ExecOutput:
        return ExecOutput(exit_code=0, stdout=OUTPUTS[tuple(cmd)])

    await load_example("client/interactive.py").main()
    assert capsys.readouterr().out == "PIPED THROUGH THE SANDBOX\nhello sandbox\n"
    attached = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert [request.json()["cmd"] for request in attached] == [["tr", "a-z", "A-Z"], GREETER]
    # Without a terminal: the output comes multiplexed, stdout apart from stderr.
    assert [request.json().get("tty", False) for request in attached] == [False, False]
    assert all(request.headers["upgrade"] == "tcp" for request in attached)
    assert fake_environment.sandboxes == {}
