"""`docs_src/agents/mcp_mixin.py`: its declaration, and its launch up to the agent; running the
agent needs the real daemon, a server of the host and a key."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox.exceptions import ApiError
from fastsandbox.testing import FakeDaemon


def test_check_docs_gets_the_server_and_its_token(
    load_example: Callable[[str], ModuleType],
) -> None:
    example = load_example("agents/mcp_mixin.py")
    task = example.app.get_task("check_docs")
    assert task.agent == "claude"
    assert task.mcp == (example.tools,)
    assert example.tools.url == "http://host.docker.internal:47813/mcp"
    assert example.tools.token_env == "DOCKER_SANDBOX_MCP_DOCS_TOOLS_TOKEN"
    assert task.timeout == 1200


async def test_each_run_gets_a_token_of_its_own(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    app = load_example("agents/mcp_mixin.py").app
    for _ in range(2):
        # The fake daemon answers the agent run with 501: the launch before it is real.
        with pytest.raises(ApiError):
            await app.run("check_docs", repo=tmp_path)
    first, second = (r.json() for r in fake_environment.requests_to("POST", "/sandbox"))
    # The servers are registered by a mixin the launch generated, the same for both runs.
    assert first["kits"][-1] == second["kits"][-1] == "/kits/docker-sandbox-mcp-claude"
    # Each sandbox holds the token drawn for its run, in the variable the server names.
    tokens = [r["environment"]["DOCKER_SANDBOX_MCP_DOCS_TOOLS_TOKEN"] for r in (first, second)]
    assert all(tokens)
    assert tokens[0] != tokens[1]
    assert fake_environment.sandboxes == {}
