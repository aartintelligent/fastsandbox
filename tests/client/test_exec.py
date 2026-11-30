"""Commands run in a sandbox."""

from __future__ import annotations

import pytest

import fastsandbox
from fastsandbox.models import AgentSessionSpec, AttachSpec, ExecOutput, ExecSpec
from fastsandbox.testing import FakeDaemon


async def test_exec_runs_commands(
    client: fastsandbox.Client, daemon: FakeDaemon, package: fastsandbox.KitPackage
) -> None:
    seen: list[list[str]] = []

    @daemon.on_exec
    def answer(sandbox: str, cmd: list[str]) -> ExecOutput:
        seen.append(cmd)
        return ExecOutput(exit_code=0, stdout="hello\n")

    async with client.create(kit=package) as sandbox:
        output = await sandbox.exec("echo hello", env={"A": "1"}, timeout=30)
        assert output.ok
        assert output.stdout == "hello\n"
        await sandbox.exec(["ls", "-la"])
    assert seen == [["sh", "-c", "echo hello"], ["ls", "-la"]]
    body = daemon.requests_to("POST", "/sandbox/{name}/exec")[0].json()
    assert body["env"] == {"A": "1"}


async def test_failed_commands_raise_when_checked(
    client: fastsandbox.Client, daemon: FakeDaemon, package: fastsandbox.KitPackage
) -> None:
    daemon.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=3, stderr="no\n"))
    async with client.create(kit=package) as sandbox:
        assert (await sandbox.exec("false")).exit_code == 3
        with pytest.raises(fastsandbox.CommandFailedError):
            await sandbox.exec("false", check=True)


async def test_a_full_spec_takes_no_other_arguments(
    client: fastsandbox.Client, daemon: FakeDaemon, package: fastsandbox.KitPackage
) -> None:
    async with client.create(kit=package) as sandbox:
        exec_spec = ExecSpec(cmd=["id", "-u"])
        with pytest.raises(TypeError, match=r"exec\(\) takes no user with a full ExecSpec"):
            await sandbox.exec(exec_spec, user="0")
        with pytest.raises(TypeError, match="takes no working_dir, env with a full ExecSpec"):
            await sandbox.exec(exec_spec, working_dir="/work", env={})
        attach_spec = AttachSpec(cmd=["cat"])
        with pytest.raises(
            TypeError, match=r"attach\(\) takes no tty, size with a full AttachSpec"
        ):
            await sandbox.attach(attach_spec, tty=True, size=(80, 24))
        agent_spec = AgentSessionSpec(args=["--version"])
        with pytest.raises(TypeError, match=r"agent_session\(\) takes no env with a full"):
            await sandbox.agent_session(agent_spec, env={"A": "1"})
        # Nothing was sent; the deadline and the check of `exec` still go with a spec.
        assert daemon.requests_to("POST", "/sandbox/{name}/exec") == []
        assert daemon.requests_to("POST", "/sandbox/{name}/exec/attach") == []
        assert daemon.requests_to("POST", "/sandbox/{name}/agent/session") == []
        assert (await sandbox.exec(exec_spec, timeout=30, check=True)).ok
        assert (await (await sandbox.attach(attach_spec, tty=False)).collect()).ok
