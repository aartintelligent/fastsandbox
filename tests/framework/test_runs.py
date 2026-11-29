"""The sandbox of a run, launched from the spec its task and its inputs describe."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import pytest

import fastsandbox
from fastsandbox import (
    FastSandbox,
    Kit,
    KitCache,
    KitDescriptor,
    KitForge,
    LifecycleStep,
    Mixin,
    Mounted,
    Network,
    Sandbox,
    WorkspaceDir,
)
from fastsandbox.exceptions import InvalidSpecError
from fastsandbox.testing import FakeDaemon

if TYPE_CHECKING:
    from tests.conftest import FakeSbx

TOOLS = Mixin(
    reference="/kits/tools",
    descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="echo tools")),
)
"""A mixin written in Python."""


def app_of(daemon: FakeDaemon, **options: Any) -> FastSandbox:
    """An application of one task, `name`, that returns the name of its sandbox."""
    app = FastSandbox("ci", socket=str(daemon.socket_path), **options)

    @app.task
    async def name(sandbox: Sandbox) -> str:
        return sandbox.name

    return app


async def test_a_composition_is_written_in_the_spec_and_forged_once(
    daemon: FakeDaemon,
) -> None:
    app = app_of(daemon, kit=Kit(base="shell", mixins=(TOOLS,)), kits=KitCache())
    async with app:
        await app.run("name")
        await app.run("name")
    created = daemon.requests_to("POST", "/sandbox")
    assert all(request.json()["kits"][1:] == ["/kits/tools"] for request in created)
    assert len(daemon.requests_to("POST", "/docker/images/create")) == 1
    assert daemon.sandboxes == {}


async def test_a_package_held_in_memory_is_the_kit_of_its_runs(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    package = await KitForge(client).forge("shell")
    assert package.dir is None
    app = app_of(daemon, kit=package)
    async with app:
        await app.run("name")
        await app.run("name")
    # Forged once, before the runs: they launch their sandboxes on it, nothing pulled again.
    assert len(daemon.requests_to("POST", "/docker/images/create")) == 1
    assert len(daemon.requests_to("POST", "/sandbox")) == 2
    assert daemon.sandboxes == {}


async def test_a_kept_sandbox_stays_after_the_run(daemon: FakeDaemon) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task(keep=True)
    async def kept(sandbox: Sandbox) -> str:
        return sandbox.name

    name = await app.run("kept")
    assert name in daemon.sandboxes
    assert daemon.requests_to("DELETE", "/sandbox/{name}") == []


async def test_a_cache_that_compiles_launches_the_package_it_compiled(
    daemon: FakeDaemon, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    app = app_of(daemon, kits=KitCache(tmp_path, sbx=fake_sbx.path))
    await app.run("name")
    [run] = fake_sbx.runs
    assert run["base"] == "shell"
    assert daemon.requests_to("POST", "/docker/images/create") == []
    assert daemon.sandboxes == {}


async def test_a_rule_that_is_not_one_fails_the_run_before_anything_is_created(
    daemon: FakeDaemon,
) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task(network=Network.deny("https://example.org/path"))
    async def refused() -> None:
        raise AssertionError("the task is not called")

    with pytest.raises(InvalidSpecError, match=r"network\.deny"):
        await app.run("refused")
    assert daemon.requests_to("POST", "/sandbox") == []


def test_the_rules_of_a_task_combine() -> None:
    rules = Network.allow("pypi.org") | Network.deny("example.org")
    rules |= Network.allow_http("api.github.com", methods=["GET"])
    assert rules.allowed == ("pypi.org",)
    assert rules.denied == ("example.org",)
    [http] = rules.http_allowed
    assert (http.hosts, http.methods, http.path) == (("api.github.com",), ("GET",), "/**")
    assert rules
    assert not Network()


async def test_a_task_mounts_host_paths_only_beside_a_workspace(
    daemon: FakeDaemon, tmp_path: Path
) -> None:
    app = FastSandbox("ci", socket=str(daemon.socket_path))

    @app.task
    async def read(data: Annotated[Path, Mounted("/data", read_only=True)]) -> None:
        """A further directory, and no workspace."""

    @app.task
    async def report(
        data: Annotated[Path, Mounted("/data", read_only=True)],
        out: Annotated[Path, WorkspaceDir()],
        sandbox: Sandbox,
    ) -> str:
        return (await sandbox.inspect()).workspace

    real = str(await asyncio.to_thread(tmp_path.resolve))
    # The spec of the run is refused before anything is forged or created, as the daemon
    # would refuse the creation.
    with pytest.raises(InvalidSpecError, match="further mounts need a workspace"):
        await app.run("read", data=tmp_path)
    assert daemon.requests_to("POST", "/sandbox") == []
    assert await app.run("report", data=tmp_path, out=tmp_path) == real
