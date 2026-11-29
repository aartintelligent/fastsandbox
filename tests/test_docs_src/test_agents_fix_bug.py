"""`docs_src/agents/fix_bug.py`: its declaration, and a run against the fake daemon, whose
handler plays the agent and the tests."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon


def test_fix_bug_is_an_agent_task(load_example: Callable[[str], ModuleType]) -> None:
    task = load_example("agents/fix_bug.py").app.get_task("fix_bug")
    assert task.agent is not None
    assert task.agent == "claude"
    assert set(task.input_schema["properties"]) == {"repo", "issue", "command"}
    assert task.input_schema["required"] == ["repo", "issue"]
    assert task.timeout == 1200


async def test_the_tests_decide_whatever_the_agent_says(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")

    @fake_environment.on_exec
    def play(sandbox: str, cmd: list[str]) -> ExecOutput:
        if cmd[0] == "claude":
            said = {"type": "result", "result": "Fixed: the tests pass."}
            return ExecOutput(exit_code=0, stdout=json.dumps(said))
        # The tests, run by the task once the agent is done, still fail.
        return ExecOutput(exit_code=2, stdout="FAILED test_parse\n", stderr="Error 1\n")

    app = load_example("agents/fix_bug.py").app
    report = await app.run("fix_bug", repo=repo, issue="Parsing an empty file crashes.")
    assert (report.passed, report.summary) == (False, "FAILED test_parse\nError 1\n")
    (prompt,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert prompt.json()["cmd"][3] == (
        "Parsing an empty file crashes.\n\nFix it, then run `make test` to confirm."
    )
    (check,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec")
    assert check.json()["cmd"] == ["sh", "-c", "make test"]
    assert check.json()["working_dir"] == str(repo)
    # The repository is mounted, and example.org denied by the network mixin of the kit.
    create = fake_environment.requests_to("POST", "/sandbox")[0].json()
    assert create["workspace"] == str(repo)
    assert not create.get("clone")
    network = create["kit_artifacts"][create["kits"].index("/kits/docker-sandbox-network")]
    assert network["caps"]["network"] == {"deny": ["example.org"]}
    assert fake_environment.sandboxes == {}
