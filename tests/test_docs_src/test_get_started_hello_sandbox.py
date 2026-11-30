"""`docs_src/get_started/hello_sandbox.py`."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_hello_sandbox(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    await load_example("get_started/hello_sandbox.py").main()
    # Commands of the fake environment print their last argument.
    assert re.fullmatch(
        r"sandbox: fastsandbox-[0-9a-f]{8}\n"
        r"Hello from the sandbox\n"
        r"exit code: 0\n"
        r"still there: False\n",
        capsys.readouterr().out,
    )
    assert fake_environment.sandboxes == {}
