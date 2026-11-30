"""Tasks that run a coding agent."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from fastsandbox import (
    AgentRunner,
    Context,
    FastSandbox,
    KitPackage,
    McpServer,
    Network,
)
from fastsandbox.exceptions import TaskError
from fastsandbox.testing import FakeDaemon, Request, Response


async def test_agent_tasks(
    daemon: FakeDaemon, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.agent("claude", network=Network.deny("example.org"))
    async def fix(agent: AgentRunner, issue: str) -> list[str]:
        assert agent.name == "claude"
        return agent.command(f"Fix: {issue}")

    # The kit of the agent, forged from the published kit of the fake.
    command = await app.run("fix", issue="the build")
    assert command[:3] == ["claude", "--dangerously-skip-permissions", "-p"]
    assert command[3] == "Fix: the build"
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    # The refusal is a mixin of the kit, applied from the creation.
    assert "/kits/docker-sandbox-network" in created["kits"]
    # The sandbox holds a placeholder; the key goes to the proxy, for the hosts of its service.
    placeholder = created["environment"]["ANTHROPIC_API_KEY"]
    assert placeholder.startswith("sbx-cs-")
    [pushed] = [
        update.json()
        for update in daemon.requests_to("POST", "/sandbox/{name}/credentials")
        if update.json().get("custom_secrets")
    ]
    [secret] = pushed["custom_secrets"]
    assert (secret["sentinel"], secret["value"]) == (placeholder, "dummy-anthropic-key")
    assert secret["targets"] == ["api.anthropic.com"]
    assert daemon.sandboxes == {}
    # The daemon withholds nothing: nothing is reported.
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]


def agent_app(daemon: FakeDaemon, package: KitPackage) -> FastSandbox:
    """An application whose task `fix` runs the agent of `package` and returns its name."""
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.agent("claude", kit=None)
    async def fix(agent: AgentRunner) -> str:
        return agent.name

    fix.kit = package
    return app


def warnings_of(caplog: pytest.LogCaptureFixture, task: str) -> list[str]:
    """The warnings logged for the task `task`."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == f"fastsandbox.task.{task}" and record.levelno == logging.WARNING
    ]


async def test_a_key_no_kit_declares_is_left_out(
    daemon: FakeDaemon, claude_package: KitPackage, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The kit of this package declares no credential: the key has nowhere to go.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    assert await agent_app(daemon, claude_package).run("fix") == "claude"
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    assert "ANTHROPIC_API_KEY" not in created.get("environment", {})
    pushed = [r.json() for r in daemon.requests_to("POST", "/sandbox/{name}/credentials")]
    assert not [push for push in pushed if push.get("custom_secrets")]


async def test_a_credential_withheld_at_creation_is_reported(
    daemon: FakeDaemon,
    claude_package: KitPackage,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    @daemon.route("POST", "/sandbox")
    def create(request: Request) -> Response:
        body = request.json()
        created: dict[str, Any] = {
            "id": "sandbox-1",
            "name": body["name"],
            "agent": body["agent"],
            "status": "running",
            "workspace": "",
        }
        daemon.sandboxes[body["name"]] = {**created, "ports": [], "labels": {}, "request": body}
        return Response(200, lines=[{"result": {**created, "withheld": ["anthropic"]}}])

    assert await agent_app(daemon, claude_package).run("fix") == "claude"
    [warning] = warnings_of(caplog, "fix")
    assert "the daemon withholds the credentials anthropic" in warning
    assert "unless a key of the environment is given in their place" in warning


async def test_an_agent_task_gives_its_agent_mcp_servers_and_their_tokens(
    daemon: FakeDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    tools = McpServer.host("tools", 47813)
    app = FastSandbox("ci", socket=str(daemon.socket_path))
    tokens: list[str] = []

    @app.agent("claude", mcp=[tools])
    async def review(ctx: Context) -> None:
        tokens.append(ctx.mcp_token("tools"))
        with pytest.raises(TaskError, match="servers of the host are tools"):
            ctx.mcp_token("docs")
        assert ctx.lease.report.mcp[0].agent == "claude"

    assert app.get_task("review").mcp == (tools,)
    await app.run("review")
    await app.run("review")
    created = [request.json() for request in daemon.requests_to("POST", "/sandbox")]
    assert all(body["kits"][-1] == "/kits/docker-sandbox-mcp-claude" for body in created)
    # Each run draws a token of its own, which its sandbox holds.
    assert [body["environment"][tools.token_env] for body in created] == tokens
    assert len(set(tokens)) == 2


@pytest.mark.parametrize("kit", ["docker.io/sbx/claude:latest", "claude"], ids=["image", "agent"])
async def test_an_agent_task_gets_the_keys_of_its_agent_whatever_its_kit(
    daemon: FakeDaemon, monkeypatch: pytest.MonkeyPatch, kit: str
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.agent("claude", kit=kit)
    async def keys(ctx: Context) -> list[str]:
        return [key.env for key in ctx.lease.report.keys]

    assert await app.run("keys") == ["ANTHROPIC_API_KEY"]
