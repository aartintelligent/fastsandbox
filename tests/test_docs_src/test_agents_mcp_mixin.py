"""`docs_src/agents/mcp_mixin.py`: its declaration, and its runs against the fake daemon, whose
handler plays the agent; reaching the server of the host needs the real daemon."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox.models import ExecOutput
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
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    app = load_example("agents/mcp_mixin.py").app
    workdir = str(repo)
    accepted: list[set[str]] = []

    @fake_environment.on_exec
    def agent(sandbox: str, cmd: list[str]) -> ExecOutput:
        # While the agent runs, the server of the host accepts the token of its run.
        accepted.append(set(app.state["tokens"]))
        fake_environment.files[(sandbox, f"{workdir}/DIFFERENCES.md")] = f"{sandbox}\n".encode()
        return ExecOutput(exit_code=0, stdout=json.dumps({"type": "result", "result": "done"}))

    async with app:
        results = [await app.run("check_docs", repo=repo) for _ in range(2)]
        # Once the runs are over, the server accepts no token.
        assert app.state["tokens"] == set()
    first, second = (r.json() for r in fake_environment.requests_to("POST", "/sandbox"))
    assert results == [f"{first['name']}\n", f"{second['name']}\n"]
    # The servers are registered by a mixin the launch generated, the same for both runs.
    assert first["kits"][-1] == second["kits"][-1] == "/kits/docker-sandbox-mcp-claude"
    # Each sandbox holds the token drawn for its run, in the variable the server names.
    tokens = [r["environment"]["DOCKER_SANDBOX_MCP_DOCS_TOOLS_TOKEN"] for r in (first, second)]
    assert all(tokens)
    assert tokens[0] != tokens[1]
    assert accepted == [{tokens[0]}, {tokens[1]}]
    assert fake_environment.sandboxes == {}
