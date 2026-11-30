"""What a task declares, in the spec of the sandbox of its runs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Any

import pytest

import fastsandbox
from fastsandbox import (
    FastSandbox,
    Kit,
    KitDescriptor,
    LifecycleStep,
    Mixin,
    Network,
    Sandbox,
    WorkspaceDir,
)
from fastsandbox.exceptions import InvalidKitError, TaskError
from fastsandbox.testing import FakeDaemon, fake_package

KIRO = {"manifest": {"name": "kiro", "binary": "kiro-cli"}}
"""The artifact of a kit of `kiro`, which reads its key in clear."""


def app_of(daemon: FakeDaemon, **options: Any) -> FastSandbox:
    """An application of one task, `name`, that returns the name of its sandbox."""
    app = FastSandbox("ci", socket=str(daemon.socket_path), **options)

    @app.task
    async def name(sandbox: Sandbox) -> str:
        return sandbox.name

    return app


async def test_a_task_works_on_one_workspace(daemon: FakeDaemon, tmp_path: Path) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task
    async def both(
        repo: Annotated[Path, WorkspaceDir()], other: Annotated[Path, WorkspaceDir()]
    ) -> None:
        raise AssertionError("the task is not called")

    for directory in ("repo", "other"):
        (tmp_path / directory).mkdir()
    with pytest.raises(TaskError, match="more than one WorkspaceDir"):
        await app.run("both", repo=tmp_path / "repo", other=tmp_path / "other")
    assert daemon.requests_to("POST", "/sandbox") == []


async def test_the_variables_an_agent_reads_in_clear_go_into_its_sandbox(
    daemon: FakeDaemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KIRO_API_KEY", "dummy-key")
    kiro = fake_package(tmp_path / "kiro", agent="kiro", artifact=KIRO)
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.agent("kiro", kit=kiro)
    async def explain() -> None:
        pass

    @app.agent("kiro", kit=kiro, env={"KIRO_API_KEY": "dummy-key-of-the-task"})
    async def pinned() -> None:
        pass

    await app.run("explain")
    await app.run("pinned")
    # The value the task gives wins over that of the environment.
    assert [r.json()["environment"] for r in daemon.requests_to("POST", "/sandbox")] == [
        {"KIRO_API_KEY": "dummy-key"},
        {"KIRO_API_KEY": "dummy-key-of-the-task"},
    ]


async def test_an_agent_task_needs_a_kit_that_describes_an_agent(
    daemon: FakeDaemon, tmp_path: Path
) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.agent("claude", kit=fake_package(tmp_path / "shell"))
    async def fix() -> None:
        raise AssertionError("the task is not called")

    with pytest.raises(TaskError, match="describes no agent"):
        await app.run("fix")
    # The sandbox the launch created is removed.
    assert daemon.sandboxes == {}


async def test_the_arguments_of_a_kit_are_checked_against_the_kit(daemon: FakeDaemon) -> None:
    app = app_of(daemon, kit=Kit(base="claude", args={"model": "claude-haiku-5-5"}))
    # The kit of the fake declares no argument.
    with pytest.raises(InvalidKitError, match="declares no argument model"):
        await app.run("name")
    assert daemon.requests_to("POST", "/sandbox") == []


async def test_a_mixin_named_by_its_directory_is_read_from_it(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    tools = Mixin(
        reference="/kits/tools",
        descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="echo tools")),
    )
    saved = tools.save(tmp_path / "tools")
    app = app_of(daemon, kit=Kit(base="shell", mixins=(str(saved.reference),)))
    await app.run("name")
    [created] = daemon.requests_to("POST", "/sandbox")
    assert created.json()["kits"][1:] == [str(tmp_path / "tools")]


async def test_the_http_rules_a_task_refuses_apply_to_its_sandbox(daemon: FakeDaemon) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task(network=Network.deny_http("api.github.com", methods=["POST"], path="/repos/**"))
    async def read_only(sandbox: Sandbox) -> str:
        return sandbox.name

    name = await app.run("read_only")
    [rule] = daemon.rules
    assert (rule["decision"], rule["resources"], rule["sandbox_id"]) == (
        "deny",
        ["api.github.com"],
        name,
    )


ALLOW_ALL = {
    "id": "rule-0",
    "name": "default-allow-all",
    "decision": "allow",
    "resources": ["**"],
    "resource_type": "network",
    "scope": "global",
}
"""The global rule of the Open preset of `sbx`, which allows every host."""


@pytest.mark.parametrize("network", [Network.allow("pypi.org"), Network.deny("example.org")])
async def test_allowances_that_restrict_nothing_are_logged(
    daemon: FakeDaemon, caplog: pytest.LogCaptureFixture, network: Network
) -> None:
    daemon.rules.append(dict(ALLOW_ALL))
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task(network=network)
    async def fetch(sandbox: Sandbox) -> str:
        return sandbox.name

    caplog.set_level(logging.WARNING)
    name = await app.run("fetch")
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.name == "fastsandbox.task.fetch" and record.levelno == logging.WARNING
    ]
    if network.allowed:
        # The launch reads the policy only when the task allows hosts.
        [warning] = warnings
        assert warning.startswith(f"fetch [{name}] the global rule default-allow-all")
        assert "restrict nothing" in warning
    else:
        assert warnings == []
