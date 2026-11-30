"""`docs_src/agents/explain_project.py`, the agent of the quickstart: its declaration, and a run
against the fake daemon, whose handler plays the agent."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.exceptions import TaskError
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon

EXPLANATION = "A word counter: `count.py` reads the files, `tests/` checks it.\n"
"""What the agent writes to EXPLAINED.md."""


def test_explain_works_on_a_clone(load_example: Callable[[str], ModuleType]) -> None:
    task = load_example("agents/explain_project.py").app.get_task("explain")
    assert task.agent is not None
    assert task.agent == "claude"
    assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir(clone=True)]
    assert task.input_schema["required"] == ["repo"]
    assert task.timeout == 900


async def test_explain_returns_what_the_agent_wrote(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    workdir = str(repo)

    @fake_environment.on_exec
    def agent(sandbox: str, cmd: list[str]) -> ExecOutput:
        # The agent writes its explanation in the clone, inside the sandbox.
        fake_environment.files[(sandbox, f"{workdir}/EXPLAINED.md")] = EXPLANATION.encode()
        return ExecOutput(exit_code=0, stdout=json.dumps({"type": "result", "result": "done"}))

    app = load_example("agents/explain_project.py").app
    assert await app.run("explain", repo=repo) == EXPLANATION
    # The sandbox works on a clone of the repository, not on the repository itself.
    create = fake_environment.requests_to("POST", "/sandbox")[0].json()
    assert (create["workspace"], create["clone"]) == (workdir, True)
    (prompt,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert prompt.json()["cmd"][:3] == ["claude", "--dangerously-skip-permissions", "-p"]
    assert "write the explanation to EXPLAINED.md" in prompt.json()["cmd"][3]
    assert prompt.json()["working_dir"] == workdir
    (read,) = fake_environment.requests_to("GET", "/sandbox/{name}/files")
    assert read.query["path"] == f"{workdir}/EXPLAINED.md"
    assert fake_environment.sandboxes == {}


async def test_explain_says_why_the_agent_failed(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    repo: Path,
) -> None:
    @fake_environment.on_exec
    def agent(sandbox: str, cmd: list[str]) -> ExecOutput:
        # An agent that cannot start writes nothing, and says why on its standard error.
        return ExecOutput(exit_code=1, stderr="Invalid API key\n")

    app = load_example("agents/explain_project.py").app
    with pytest.raises(TaskError, match="Claude Code exited with 1: Invalid API key"):
        await app.run("explain", repo=repo)
    # The file is never read, and the sandbox is gone all the same.
    assert fake_environment.requests_to("GET", "/sandbox/{name}/files") == []
    assert fake_environment.sandboxes == {}
