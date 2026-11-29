"""`docs_src/agents/review_stream.py`: its declaration, and a run against the fake daemon, whose
handler plays the agent."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import WorkspaceDir
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon


def test_review_is_an_agent_task(load_example: Callable[[str], ModuleType]) -> None:
    task = load_example("agents/review_stream.py").app.get_task("review")
    assert task.agent is not None
    assert task.agent == "claude"
    assert task.input_schema["required"] == ["repo"]
    assert [p.marker for p in task.parameters if p.name == "repo"] == [WorkspaceDir()]
    assert task.timeout == 1800


async def test_review_logs_each_event_and_returns_the_result(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    lines = [
        json.dumps({"type": "system", "subtype": "init"}),
        # A line that is not JSON comes as text, which the task skips.
        "Thinking...",
        json.dumps({"type": "assistant", "message": {"content": []}}),
        json.dumps({"type": "result", "result": "1. No tests. 2. No lock. 3. No CI."}),
    ]
    fake_environment.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout="\n".join(lines)))

    app = load_example("agents/review_stream.py").app
    with caplog.at_level(logging.INFO, logger="fastsandbox.task.review"):
        summary = await app.run("review", repo=repo)
    assert summary == "1. No tests. 2. No lock. 3. No CI."
    sandbox = fake_environment.requests_to("POST", "/sandbox")[0].json()["name"]
    assert [
        record.getMessage() for record in caplog.records if "agent event" in record.getMessage()
    ] == [
        f"review [{sandbox}] agent event: system",
        f"review [{sandbox}] agent event: assistant",
        f"review [{sandbox}] agent event: result",
    ]
    (stream,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert stream.json()["cmd"][3] == "Review this project and list its three main risks."
    assert stream.json()["working_dir"] == str(repo)
    assert fake_environment.sandboxes == {}
