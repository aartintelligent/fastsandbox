"""`docs_src/agents/mcp_tools.py`: its declaration, and a run against the fake daemon, whose
handler plays the agent; the fake has no MCP gateway, so the test answers the loading of a
server as the daemon does."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, Request, Response

DIFFERENCES = "README.md documents `--fast`, which the docs no longer have.\n"
"""What the agent writes to DIFFERENCES.md."""


def test_check_docs_is_an_agent_task(load_example: Callable[[str], ModuleType]) -> None:
    task = load_example("agents/mcp_tools.py").app.get_task("check_docs")
    assert task.agent is not None
    assert task.agent == "claude"
    assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir(clone=True)]
    assert task.timeout == 1200


async def test_the_server_is_loaded_before_the_agent_runs(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    workdir = str(repo)
    loaded: list[tuple[str, str]] = []
    seen_by_the_agent: list[tuple[str, str]] = []

    @fake_environment.route("POST", "/sandbox/{name}/mcp/gateway/servers")
    def load(request: Request) -> Response:
        loaded.append((request.params["name"], request.json()["server"]))
        return Response(200, {"sandbox": request.params["name"], "server": loaded[-1][1]})

    @fake_environment.on_exec
    def agent(sandbox: str, cmd: list[str]) -> ExecOutput:
        seen_by_the_agent.extend(loaded)
        fake_environment.files[(sandbox, f"{workdir}/DIFFERENCES.md")] = DIFFERENCES.encode()
        return ExecOutput(exit_code=0, stdout=json.dumps({"type": "result", "result": "done"}))

    app = load_example("agents/mcp_tools.py").app
    assert await app.run("check_docs", repo=repo) == DIFFERENCES
    # The server is loaded into the gateway of the sandbox of the run, before its agent starts.
    sandbox = fake_environment.requests_to("POST", "/sandbox")[0].json()["name"]
    assert loaded == seen_by_the_agent == [(sandbox, "docs-tools")]
    (prompt,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert "the tools of the docs-tools MCP server" in prompt.json()["cmd"][3]
    assert prompt.json()["working_dir"] == workdir
    assert fake_environment.sandboxes == {}
