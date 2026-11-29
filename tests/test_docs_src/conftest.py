"""Fixtures of the tests of `docs_src/`."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A host directory for a task to work on, its path resolved as a run resolves it.

    The path a snippet gives its agent (`repo.resolve()`) is the path of the sandbox
    workspace; it is resolved here, outside the event loop of the test.
    """
    return tmp_path.resolve()
