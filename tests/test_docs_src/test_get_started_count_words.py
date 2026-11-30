"""`docs_src/get_started/count_words.py`."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon


async def test_count_words(
    fake_environment: FakeDaemon, load_example: Callable[[str], ModuleType]
) -> None:
    commands: list[list[str]] = []

    @fake_environment.on_exec
    def wc(sandbox: str, cmd: list[str]) -> ExecOutput:
        commands.append(cmd)
        return ExecOutput(exit_code=0, stdout="3\n")

    module = load_example("get_started/count_words.py")
    result = await module.app.run("count_words", text="one two three")
    assert result == module.WordCount(text="one two three", words=3)
    # The text reaches the shell quoted, a single argument of `printf`.
    assert commands == [["sh", "-c", "printf '%s\\n' 'one two three' | wc -w"]]
    assert fake_environment.sandboxes == {}
