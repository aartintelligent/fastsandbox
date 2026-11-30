"""`docs_src/operations/remove_leftovers.py`."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

import fastsandbox
from fastsandbox.testing import FakeDaemon


async def test_only_the_stopped_sandboxes_of_the_prefix_go(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = await fastsandbox.connect()
    left = await client.create("ci-run-tests-0badc0de", kit="shell")
    await left.stop()
    running = await client.create("ci-run-tests-c0ffee00", kit="shell")
    other = await client.create("someone-else-1", kit="shell")
    await other.stop()

    await load_example("operations/remove_leftovers.py").main("ci-run-tests-")

    assert sorted(fake_environment.sandboxes) == [running.name, other.name]
    assert capsys.readouterr().out.startswith("removing ci-run-tests-0badc0de, created ")
