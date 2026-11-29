"""`docs_src/testing/test_agent_task.py`, the test of an agent task against the fake daemon."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest


async def test_agent_task_example(
    load_example: Callable[[str], ModuleType], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await load_example("testing/test_agent_task.py").test_show_command(tmp_path, monkeypatch)
