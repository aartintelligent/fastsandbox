"""Attached executions and agent sessions, against the fake daemon."""

from __future__ import annotations

import asyncio

import pytest

import fastsandbox
from fastsandbox import ConflictError, KitPackage, NotFoundError
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon


def answer(sandbox: str, cmd: list[str]) -> ExecOutput:
    """What the commands of these tests print and exit with."""
    return ExecOutput(exit_code=3, stdout=f"{sandbox}: {' '.join(cmd)}\n", stderr="warning\n")


async def test_an_attached_command_gives_its_outputs_and_exit_code(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    daemon.on_exec(answer)
    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        session = await sandbox.attach(["make", "test"], working_dir="/work", env={"CI": "1"})
        output = await session.collect(b"input the command does not read")
    assert (output.exit_code, output.stdout, output.stderr) == (
        3,
        b"job-1: make test\n",
        b"warning\n",
    )
    (sent,) = daemon.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert sent.headers["upgrade"] == "tcp"
    assert sent.json()["working_dir"] == "/work"
    assert sent.json()["env"] == {"CI": "1"}


async def test_the_output_of_an_attached_command_comes_by_stream(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    daemon.on_exec(answer)
    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        session = await sandbox.attach(["make"])
        chunks = [(chunk.stream, chunk.text) async for chunk in session]
        assert await session.wait(5) == 3
        # The command has ended: its terminal can no longer be resized.
        with pytest.raises(ConflictError) as ended:
            await session.resize(120, 40)
    assert chunks == [("stdout", "job-1: make\n"), ("stderr", "warning\n")]
    assert ended.value.code == "exec_not_running"


async def test_with_a_terminal_the_output_is_raw(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    daemon.on_exec(answer)
    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        session = await sandbox.attach(["bash"], tty=True, size=(120, 40))
        output = await session.collect()
    # A terminal mixes the two outputs.
    assert output.stdout == b"job-1: bash\nwarning\n"
    assert output.stderr == b""


async def test_an_agent_session_runs_the_agent_of_the_sandbox(
    client: fastsandbox.Client, daemon: FakeDaemon, claude_package: KitPackage
) -> None:
    daemon.on_exec(answer)
    async with client.create("job-1", kit=claude_package) as sandbox:
        await sandbox.stop()
        session = await sandbox.agent_session(["--version"], tty=True)
        output = await session.collect()
        # The daemon starts a stopped sandbox for the session.
        assert daemon.sandboxes["job-1"]["status"] == "running"
    assert output.stdout.startswith(b"job-1: claude --version\n")


async def test_a_command_waits_for_its_handler(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    release = asyncio.Event()

    @daemon.on_exec
    async def slow(sandbox: str, cmd: list[str]) -> ExecOutput:
        await release.wait()
        return ExecOutput(exit_code=0, stdout="done\n")

    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        session = await sandbox.attach(["sleep", "60"])
        # The command runs once the connection is switched, until its handler answers.
        assert (await session.inspect()).running
        # A running command takes the size of its terminal.
        await session.resize(120, 40)
        release.set()
        assert (await session.collect()).stdout == b"done\n"
        assert not (await session.inspect()).running


async def test_an_attached_command_needs_its_sandbox(client: fastsandbox.Client) -> None:
    with pytest.raises(NotFoundError):
        await client.sandbox("absent").attach(["true"])


async def test_an_execution_the_fake_did_not_start_is_not_found(daemon: FakeDaemon) -> None:
    reader, writer = await asyncio.open_unix_connection(daemon.socket_path)
    length = 0
    for request in (
        b"GET /sandbox/job-1/exec/none HTTP/1.1\r\nHost: d\r\n\r\n",
        b"POST /sandbox/job-1/exec/none/resize?h=40&w=120 HTTP/1.1\r\nHost: d\r\n\r\n",
    ):
        writer.write(request)
        await writer.drain()
        status = await reader.readline()
        assert b" 404 " in status
        while (line := await reader.readline()) not in (b"\r\n", b""):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        await reader.readexactly(length)
    writer.close()
    await writer.wait_closed()
