"""The runs of an agent, `AgentRunner`, against the fake daemon: its handler plays the agent."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

import fastsandbox
from fastsandbox import Agent, AgentRunner, KitAgent, KitPackage, SandboxTimeoutError, TaskError
from fastsandbox.client.sessions import Interactive
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, Request, Response, fake_package

EVENTS = [{"type": "system"}, {"type": "result", "result": "fixed"}]
"""What the agent of these tests reports, as JSON lines."""


def kit_agent(name: str, binary: str | None) -> KitAgent:
    """The agent a kit declares, with its program."""
    manifest = {"name": name} if binary is None else {"name": name, "binary": binary}
    agent = KitAgent.from_artifact({"manifest": manifest})
    assert agent is not None
    return agent


@pytest.fixture
async def sandbox(
    client: fastsandbox.Client, claude_package: KitPackage
) -> AsyncIterator[fastsandbox.Sandbox]:
    async with client.create("job-1", kit=claude_package) as sandbox, sandbox.running():
        yield sandbox


async def test_a_prompt_runs_the_agent_unattended(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox, claude_package: KitPackage
) -> None:
    lines = [json.dumps(event) for event in EVENTS]
    daemon.on_exec(
        lambda name, cmd: ExecOutput(
            exit_code=1, stdout="\n".join([lines[0], "not json", lines[1]]), stderr="warning\n"
        )
    )
    assert claude_package.agent is not None
    runner = AgentRunner(sandbox, Agent.CLAUDE, claude_package.agent)
    run = await runner.prompt("fix the bug", working_dir="/work", env={"CI": "1"})
    assert (run.ok, run.exit_code, run.stderr) == (False, 1, "warning\n")
    # The lines that are not JSON are left out of the events.
    assert run.events == EVENTS
    (sent,) = daemon.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert sent.json()["cmd"] == runner.command("fix the bug")
    assert sent.json()["working_dir"] == "/work"
    assert sent.json()["env"] == {"CI": "1"}


async def test_a_stream_yields_what_the_agent_reports(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox, claude_package: KitPackage
) -> None:
    # The last line has no end of line: it is yielded once the output ends.
    stdout = f"{json.dumps(EVENTS[0])}\nnot json\n{json.dumps(EVENTS[1])}"
    daemon.on_exec(lambda name, cmd: ExecOutput(exit_code=0, stdout=stdout, stderr="warning\n"))
    assert claude_package.agent is not None
    runner = AgentRunner(sandbox, Agent.CLAUDE, claude_package.agent)
    events = [event async for event in runner.stream("review the change")]
    # Standard error is dropped; a line that is not JSON comes as text.
    assert events == [EVENTS[0], "not json", EVENTS[1]]


async def test_an_agent_that_reports_text_streams_lines(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox
) -> None:
    daemon.on_exec(lambda name, cmd: ExecOutput(exit_code=0, stdout="reading\ndone\n"))
    runner = AgentRunner(sandbox, Agent.COPILOT, kit_agent("copilot", "copilot"))
    assert [line async for line in runner.stream("explain")] == ["reading", "done"]
    run = await runner.prompt("explain")
    assert (run.stdout, run.events) == ("reading\ndone\n", [])


async def test_the_variables_an_agent_reads_in_clear_are_forwarded(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KIRO_API_KEY", "dummy-key")
    runner = AgentRunner(sandbox, Agent.KIRO, kit_agent("kiro", "kiro-cli"))
    await runner.prompt("explain")
    _ = [line async for line in runner.stream("explain")]
    sent = daemon.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert [request.json()["env"] for request in sent] == [{"KIRO_API_KEY": "dummy-key"}] * 2


async def test_a_kit_without_the_program_of_its_agent_runs_nothing(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox
) -> None:
    runner = AgentRunner(sandbox, Agent.CLAUDE, kit_agent("claude", None))
    with pytest.raises(TaskError, match="declares no program"):
        runner.command("explain")
    with pytest.raises(TaskError, match="declares no program"):
        await runner.prompt("explain")
    with pytest.raises(TaskError, match="declares no program"):
        _ = [line async for line in runner.stream("explain")]
    assert daemon.requests_to("POST", "/sandbox/{name}/exec/attach") == []


async def test_a_prompt_that_runs_over_its_timeout_is_stopped(
    daemon: FakeDaemon, sandbox: fastsandbox.Sandbox, claude_package: KitPackage
) -> None:
    release = asyncio.Event()

    @daemon.on_exec
    async def stuck(name: str, cmd: list[str]) -> ExecOutput:
        await release.wait()
        return ExecOutput(exit_code=0)

    assert claude_package.agent is not None
    runner = AgentRunner(sandbox, Agent.CLAUDE, claude_package.agent)
    try:
        with pytest.raises(SandboxTimeoutError, match="ran over"):
            await runner.prompt("explain", timeout="100ms")
    finally:
        release.set()


async def test_the_exit_wait_of_a_prompt_is_not_its_timeout(
    daemon: FakeDaemon,
    sandbox: fastsandbox.Sandbox,
    claude_package: KitPackage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The output ends, but the daemon never reports the exit code of the agent.
    @daemon.route("GET", "/sandbox/{name}/exec/{exec_id}")
    def still_running(request: Request) -> Response:
        return Response(200, {"id": request.params["exec_id"], "running": True})

    collect = Interactive.collect
    monkeypatch.setattr(
        Interactive, "collect", lambda self, stdin=b"": collect(self, stdin, exit_timeout=0.1)
    )
    assert claude_package.agent is not None
    runner = AgentRunner(sandbox, Agent.CLAUDE, claude_package.agent)
    for timeout in (None, "1m"):
        with pytest.raises(SandboxTimeoutError) as raised:
            await runner.prompt("explain", timeout=timeout)
        # The wait for the exit code expired, not the deadline of the prompt.
        assert raised.value.operation == "execution exit"
        assert raised.value.after == pytest.approx(0.1)


async def test_a_session_starts_the_agent_of_the_kit(
    daemon: FakeDaemon, client: fastsandbox.Client, tmp_path: Path
) -> None:
    daemon.on_exec(lambda name, cmd: ExecOutput(exit_code=0, stdout=" ".join(cmd)))
    package = fake_package(tmp_path / "claude", agent="claude")
    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        runner = AgentRunner(sandbox, Agent.CLAUDE, kit_agent("claude", "claude"))
        session = await runner.session("--version", tty=False)
        output = await session.collect()
    assert output.stdout == b"claude --version"
