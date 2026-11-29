"""`docs_src/agents/follow_progress.py`: its declaration, and a run against the fake daemon,
whose handler plays the agent, its progress shown by the handler of the snippet."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon

EVENTS = [
    {"type": "system", "subtype": "init"},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "Reading."}]}},
    {"type": "user", "message": {"content": [{"type": "tool_result"}]}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}},
    {"type": "result", "subtype": "success", "result": "1. No tests. 2. No lock. 3. No CI."},
]
"""What the agent reports, one JSON line each."""


def test_review_reports_progress(
    load_example: Callable[[str], ModuleType], capsys: pytest.CaptureFixture[str]
) -> None:
    module = load_example("agents/follow_progress.py")
    task = module.app.get_task("review")
    assert task.agent is not None
    assert task.agent == "claude"
    assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir(clone=True)]
    module.show(3, None, "the agent took a step")
    assert capsys.readouterr().out == "step 3: the agent took a step\n"


async def test_each_step_of_the_agent_is_reported(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    # A line that is not JSON comes as text, which the task skips.
    lines = [json.dumps(event) for event in EVENTS[:2]] + ["Thinking..."]
    lines += [json.dumps(event) for event in EVENTS[2:]]
    fake_environment.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout="\n".join(lines)))

    module = load_example("agents/follow_progress.py")
    answer = await module.app.run("review", repo=repo, on_progress=module.show)
    assert answer == "1. No tests. 2. No lock. 3. No CI."
    # One step per message of the assistant.
    assert capsys.readouterr().out == (
        "step 1: the agent took a step\nstep 2: the agent took a step\n"
    )
    (stream,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert stream.json()["cmd"][3] == "Review this project and list its three main risks."
    assert stream.json()["working_dir"] == str(repo)
    assert fake_environment.sandboxes == {}
