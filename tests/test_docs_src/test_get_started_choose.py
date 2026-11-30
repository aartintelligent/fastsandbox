"""`docs_src/get_started/choose_*.py`: one goal, reached with each API."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


@pytest.mark.parametrize("snippet", ["choose_client", "choose_spec"])
async def test_a_program_says_hello(
    snippet: str,
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    await load_example(f"get_started/{snippet}.py").main()
    # Commands of the fake environment print their last argument.
    assert capsys.readouterr().out == "hello\n"
    assert fake_environment.sandboxes == {}


async def test_a_task_says_hello(
    fake_environment: FakeDaemon, load_example: Callable[[str], ModuleType]
) -> None:
    app = load_example("get_started/choose_task.py").app
    assert await app.run("hello") == "hello"
    assert fake_environment.sandboxes == {}


async def test_the_client_adds_its_rule_the_spec_and_the_task_declare_theirs(
    fake_environment: FakeDaemon, load_example: Callable[[str], ModuleType]
) -> None:
    # The spec and the task forge their host rule into the kit, before the creation.
    await load_example("get_started/choose_spec.py").main()
    await load_example("get_started/choose_task.py").app.run("hello")
    assert fake_environment.rules == []
    # The client adds its own once the sandbox runs, scoped to that sandbox.
    await load_example("get_started/choose_client.py").main()
    assert [rule["resources"] for rule in fake_environment.rules] == [["example.org"]]
