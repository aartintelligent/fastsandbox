"""`docs_src/agents/propose_patch.py`: its declaration, and a run against the fake daemon, whose
handler plays the agent and Git."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon

HEAD = "3f2a1c0d9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f"
"""The commit the clone starts from."""

PATCH = (
    "From 9c1d2e3f Mon Sep 17 00:00:00 2001\n"
    "Subject: [PATCH] Read an empty file as no words\n"
    "---\n"
    " count.py | 2 ++\n"
)
"""What `git format-patch` gives for the commit of the agent."""


def test_propose_patch_works_on_a_clone(load_example: Callable[[str], ModuleType]) -> None:
    task = load_example("agents/propose_patch.py").app.get_task("propose_patch")
    assert task.agent is not None
    assert task.agent == "claude"
    assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir(clone=True)]
    assert task.input_schema["required"] == ["repo", "issue"]


async def test_the_commits_of_the_agent_leave_as_a_patch(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    outputs = {
        ("git", "rev-parse", "HEAD"): f"{HEAD}\n",
        ("git", "format-patch", "--stdout", f"{HEAD}..HEAD"): PATCH,
    }

    @fake_environment.on_exec
    def play(sandbox: str, cmd: list[str]) -> ExecOutput:
        if cmd[0] == "claude":
            said = {"type": "result", "result": "Committed the fix."}
            return ExecOutput(exit_code=0, stdout=json.dumps(said))
        if tuple(cmd) in outputs:
            return ExecOutput(exit_code=0, stdout=outputs[tuple(cmd)])
        return ExecOutput(exit_code=128, stderr=f"fatal: unexpected {cmd}\n")

    app = load_example("agents/propose_patch.py").app
    issue = "Counting an empty file crashes."
    assert await app.run("propose_patch", repo=repo, issue=issue) == PATCH
    workdir = str(repo)
    commands = fake_environment.requests_to("POST", "/sandbox/{name}/exec")
    assert [request.json()["cmd"] for request in commands] == [list(key) for key in outputs]
    assert {request.json()["working_dir"] for request in commands} == {workdir}
    # The agent commits between the two: after the head is read, before the patch is made.
    (prompt,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert prompt.json()["cmd"][3] == f"{issue}\n\nFix it and commit the fix."
    assert prompt.json()["working_dir"] == workdir
    order = fake_environment.requests
    assert order.index(commands[0]) < order.index(prompt) < order.index(commands[1])
    assert fake_environment.requests_to("POST", "/sandbox")[0].json()["clone"] is True
    assert fake_environment.sandboxes == {}
