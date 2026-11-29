"""`docs_src/agents/several_agents.py`: two agent tasks on the same inputs, and their runs
against the fake daemon, whose handler plays both agents, Git and the tests; the fake publishes
no `codex` kit, so the test publishes one."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, PublishedKit

HEAD = "3f2a1c0d9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f"
"""The commit both clones start from."""

CODEX = PublishedKit(
    {
        "schemaVersion": "3",
        "kind": "workload",
        "displayName": "Codex",
        "capabilities": [
            {"type": "com.docker.sandbox/sbx@1"},
            {
                "type": "com.docker.sandbox/network-policy@1",
                "config": {"runtime": {"allow": ["api.openai.com:443"]}},
            },
            {
                "type": "com.docker.sandbox/credential@1",
                "config": {
                    "service": "openai",
                    "apiKey": {
                        "inject": [
                            {
                                "domain": "api.openai.com",
                                "header": "Authorization",
                                "format": "Bearer %s",
                            }
                        ]
                    },
                },
            },
        ],
    },
    entrypoint=["codex"],
)
"""The published kit of Codex, in the shape of the published kit of Claude Code the fake serves."""


def test_one_task_per_agent(load_example: Callable[[str], ModuleType]) -> None:
    app = load_example("agents/several_agents.py").app
    agents = {name: task.agent.value for name, task in app.tasks.items() if task.agent}
    assert agents == {"fix_with_claude": "claude", "fix_with_codex": "codex"}
    for task in app.tasks.values():
        assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir(clone=True)]
        assert task.input_schema["required"] == ["repo", "issue"]
        assert set(task.output_schema["properties"]) == {"agent", "passed", "patch"}


async def test_both_agents_run_at_once_and_the_tests_decide(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-openai-key")
    fake_environment.kits["docker.io/sbx/codex"] = CODEX
    working: set[str] = set()
    both_working = asyncio.Event()
    together: list[bool] = []

    @fake_environment.on_exec
    async def play(sandbox: str, cmd: list[str]) -> ExecOutput:
        agent = fake_environment.sandboxes[sandbox]["agent"]
        if cmd[0] == agent:
            # Each agent waits a moment for the other: the two runs are under way at once.
            working.add(agent)
            if len(working) == 2:
                both_working.set()
            try:
                await asyncio.wait_for(both_working.wait(), 5)
                together.append(True)
            except TimeoutError:
                together.append(False)
            return ExecOutput(exit_code=0, stdout=json.dumps({"type": "result"}))
        if cmd == ["git", "rev-parse", "HEAD"]:
            return ExecOutput(exit_code=0, stdout=f"{HEAD}\n")
        if cmd == ["sh", "-c", "make test"]:
            # The fix of Claude Code passes the tests, that of Codex does not.
            return ExecOutput(exit_code=0 if agent == "claude" else 2)
        if cmd == ["git", "format-patch", "--stdout", f"{HEAD}..HEAD"]:
            return ExecOutput(exit_code=0, stdout=f"the patch of {agent}\n")
        return ExecOutput(exit_code=128, stderr=f"fatal: unexpected {cmd}\n")

    module = load_example("agents/several_agents.py")
    await module.main(str(repo), "the parser drops the last line")
    assert capsys.readouterr().out == "claude: passed\ncodex: failed\n"
    assert together == [True, True]
    # One client for both runs, each run in a sandbox of its own, on a clone of the same repository.
    assert len(fake_environment.requests_to("GET", "/daemon/health")) == 1
    created = [request.json() for request in fake_environment.requests_to("POST", "/sandbox")]
    assert sorted(body["agent"] for body in created) == ["claude", "codex"]
    assert {(body["workspace"], body["clone"]) for body in created} == {(str(repo), True)}
    # In each: the head read, the tests run once the agent is done, and the commits as a patch.
    commands = fake_environment.requests_to("POST", "/sandbox/{name}/exec")
    for body in created:
        assert [r.json()["cmd"] for r in commands if r.params["name"] == body["name"]] == [
            ["git", "rev-parse", "HEAD"],
            ["sh", "-c", "make test"],
            ["git", "format-patch", "--stdout", f"{HEAD}..HEAD"],
        ]
    prompts = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert sorted(request.json()["cmd"][0] for request in prompts) == ["claude", "codex"]
    assert all(
        "the parser drops the last line\n\nFix it and commit the fix." in request.json()["cmd"]
        for request in prompts
    )
    assert fake_environment.sandboxes == {}
