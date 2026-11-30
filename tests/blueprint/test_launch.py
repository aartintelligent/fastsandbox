"""Sandboxes launched from their spec, against the published kits of the fake daemon."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import fastsandbox
from fastsandbox import (
    Agent,
    Keys,
    KeySpec,
    KitCache,
    KitCompiler,
    KitForge,
    KitPackage,
    McpServer,
    SandboxSpec,
)
from fastsandbox.exceptions import InvalidSpecError, LaunchError, NotFoundError
from fastsandbox.models import LeftOutReason
from fastsandbox.testing import FakeDaemon, Request, Response, fake_package

if TYPE_CHECKING:
    from tests.conftest import FakeSbx

PULL = ("POST", "/docker/images/create")
CLAUDE_KEY = KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic")


def deletions(daemon: FakeDaemon) -> list[Request]:
    """The deletions the fake daemon received."""
    return daemon.requests_to("DELETE", "/sandbox/{name}")


async def test_a_launch_gives_the_sandbox_its_kit_keys_tokens_and_rules(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    spec = (
        SandboxSpec.agent(Agent.CLAUDE)
        .with_network_deny("*.pastebin.com")
        .with_key(CLAUDE_KEY)
        .with_mcp(McpServer.host("tools", 47813))
        .with_env("MODE", "ci")
    )
    async with spec.launch(client, "job-1", Keys({"ANTHROPIC_API_KEY": "dummy-key"})) as lease:
        assert lease.held
        assert lease.sandbox.name == "job-1"
        assert lease.created.name == "job-1"
        assert lease.created.withheld == []
        assert repr(lease) == "Lease(sandbox='job-1', held=True)"
        assert lease.agent is not None
        assert lease.agent.name == "claude"
        environment = daemon.sandboxes["job-1"]["request"]["environment"]
        # The sandbox holds a placeholder, the token of its server, and its variables.
        assert environment["ANTHROPIC_API_KEY"].startswith("sbx-cs-")
        assert environment["DOCKER_SANDBOX_MCP_TOOLS_TOKEN"] == lease.mcp_token("tools")
        assert environment["MODE"] == "ci"
        # The key goes to the proxy, for the hosts the kit declares for its service.
        # Pushed before the start, whose own update of the credentials is empty.
        [pushed] = [
            update.json()
            for update in daemon.requests_to("POST", "/sandbox/{name}/credentials")
            if update.json().get("custom_secrets")
        ]
        [secret] = pushed["custom_secrets"]
        assert secret["value"] == "dummy-key"
        assert secret["sentinel"] == environment["ANTHROPIC_API_KEY"]
        report = lease.report
        assert report.kits[1:] == [
            "/kits/docker-sandbox-network",
            "/kits/docker-sandbox-mcp-claude",
        ]
        assert report.network.deny == ["*.pastebin.com"]
        assert [(key.env, key.hosts) for key in report.keys] == [
            ("ANTHROPIC_API_KEY", ["api.anthropic.com"])
        ]
        assert [(server.name, server.kind, server.agent) for server in report.mcp] == [
            ("tools", "host", "claude")
        ]
        assert "dummy-key" not in report.model_dump_json()
    # The sandbox the launch created is removed, by its identifier.
    assert daemon.sandboxes == {}
    [deletion] = deletions(daemon)
    assert deletion.query["expected_id"]


async def test_the_sandboxes_of_a_job_forge_their_kit_once(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    spec = SandboxSpec.agent(Agent.SHELL).with_network_deny("*.pastebin.com")
    cache = KitCache()
    for job in ("job-1", "job-2"):
        lease = await spec.launch(client, job, cache=cache)
        await lease.shutdown()
    assert len(daemon.requests_to(*PULL)) == 1
    assert daemon.sandboxes == {}


async def test_the_rules_of_a_spec_come_after_the_mixins_of_its_package(
    client: fastsandbox.Client, daemon: FakeDaemon, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    # A package the CLI compiled with a mixin of its own, as for a kit only the CLI resolves.
    package = await KitCompiler(client, sbx=fake_sbx.path).compile(
        "shell", tmp_path / "out", mixins=["./kits/other"]
    )
    spec = SandboxSpec.package(package.dir or "").with_network_deny("ads.example.com")
    async with spec.launch(client, "job-1") as lease:
        assert lease.report.kits == [*package.kit_refs, "/kits/docker-sandbox-network"]
    assert daemon.sandboxes == {}


async def test_a_spec_is_launched_on_a_package_held_in_memory(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    shell = await KitForge(client).forge("shell")
    spec = SandboxSpec().with_network_deny("ads.example.com")
    for job in ("job-1", "job-2"):
        async with spec.launch_package(client, job, package=shell) as lease:
            assert lease.report.kits == [*shell.kit_refs, "/kits/docker-sandbox-network"]
    # The package was forged once, and nothing was written for the launches.
    assert len(daemon.requests_to(*PULL)) == 1
    assert shell.dir is None
    assert daemon.sandboxes == {}


async def test_a_spec_launched_on_a_package_names_no_base_kit(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    with pytest.raises(InvalidSpecError):
        await SandboxSpec.agent(Agent.CLAUDE).launch_package(client, "job-1", package=package)
    # Nor is a spec without a base kit launched on its own.
    with pytest.raises(InvalidSpecError):
        await SandboxSpec().check(client)
    assert daemon.requests_to("POST", "/sandbox") == []


async def test_a_compiled_package_is_launched_as_it_is(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    package = fake_package(tmp_path / "shell")
    async with SandboxSpec.package(package.dir or "").launch(client, "job-1") as lease:
        assert lease.report.kits == package.kit_refs
    assert daemon.requests_to(*PULL) == []


async def test_an_optional_key_no_kit_declares_is_left_out(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    spec = (
        SandboxSpec.agent(Agent.SHELL)
        .with_key(KeySpec.for_service("GROQ_API_KEY", "groq").optional())
        .with_key(KeySpec.for_service("XAI_API_KEY", "xai").optional())
    )
    async with spec.launch(client, "job-1", Keys({"GROQ_API_KEY": "dummy-key"})) as lease:
        left_out = {(key.env, key.reason) for key in lease.report.keys_left_out}
        assert left_out == {
            ("GROQ_API_KEY", LeftOutReason.UNDECLARED_SERVICE),
            ("XAI_API_KEY", LeftOutReason.NO_VALUE),
        }
        assert lease.report.keys == []


async def test_the_http_rules_apply_to_the_sandbox_once_it_runs(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    spec = SandboxSpec.agent(Agent.SHELL).with_http_deny(["api.github.com"], ["DELETE"])
    async with spec.launch(client, "job-1") as lease:
        [change] = daemon.requests_to("POST", "/policy/network/rules")[-1].json()["actions"]
        assert change["resources"] == ["api.github.com"]
        assert change["sandbox_id"]
        [rule] = lease.report.network.http_deny
        assert (rule.methods, rule.path) == (["DELETE"], "/**")


@pytest.mark.parametrize("keep", [False, True], ids=["removed", "kept"])
async def test_a_launch_that_fails_once_the_sandbox_exists_says_so(
    client: fastsandbox.Client, daemon: FakeDaemon, keep: bool
) -> None:
    @daemon.route("POST", "/policy/network/rules")
    def refuse(request: Request) -> Response:
        return Response(400, {"message": "the rule is refused"})

    spec = SandboxSpec.agent(Agent.SHELL).with_http_deny(["api.github.com"], ["DELETE"])
    if keep:
        spec = spec.keep_on_failure()
    with pytest.raises(LaunchError) as failed:
        await spec.launch(client, "job-1")
    error = failed.value
    assert (error.sandbox, error.step, error.kept) == ("job-1", "network", keep)
    assert error.id
    assert isinstance(error.__cause__, fastsandbox.SandboxError)
    assert ("job-1" in daemon.sandboxes) is keep


async def test_a_detached_sandbox_stays_until_the_program_removes_it(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    lease = await SandboxSpec.agent(Agent.SHELL).launch(client, "job-1")
    sandbox, session = lease.detach()
    assert not lease.held
    with pytest.raises(RuntimeError, match="shut down or detached"):
        await lease.shutdown()
    assert "job-1" in daemon.sandboxes
    session.release()
    await sandbox.force_delete()
    with pytest.raises(NotFoundError):
        await sandbox.inspect()


async def test_a_launch_abandoned_on_the_way_removes_its_sandbox(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    pushing, release, removed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    @daemon.route("POST", "/sandbox/{name}/credentials")
    async def push(request: Request) -> Response:
        # The push of the keys waits; the one every creation makes goes through.
        if (request.json() or {}).get("custom_secrets"):
            pushing.set()
            await release.wait()
        return Response(200, {"message": "Credentials updated"})

    @daemon.route("DELETE", "/sandbox/{name}")
    def delete(request: Request) -> Response:
        assert request.query["expected_id"] == daemon.sandboxes["job-1"]["id"]
        del daemon.sandboxes["job-1"]
        removed.set()
        return Response(200, {"message": "deleted"})

    spec = SandboxSpec.agent(Agent.CLAUDE).with_key(CLAUDE_KEY)
    launching = asyncio.create_task(
        spec.launch(client, "job-1", Keys({"ANTHROPIC_API_KEY": "dummy-key"})).__aenter__()
    )
    async with asyncio.timeout(10):
        await pushing.wait()
    launching.cancel()
    with pytest.raises(asyncio.CancelledError):
        await launching
    # Nobody takes the lease any longer: once its steps end, the crate removes the sandbox.
    release.set()
    async with asyncio.timeout(10):
        await removed.wait()
    assert daemon.sandboxes == {}
