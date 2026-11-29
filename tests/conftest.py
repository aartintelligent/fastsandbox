"""Fixtures: a fake daemon, a client connected to it, kit packages, a fake `sbx` CLI,
and an environment where code written for the real daemon runs against the fake one."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import fastsandbox
from fastsandbox import FastSandbox
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, fake_package

DOCS_SRC = Path(__file__).parent.parent / "docs_src"
"""The examples of the documentation, each tested by `tests/test_docs_src/`."""

SUPPORT = Path(__file__).parent / "support"
"""The programs the tests run in place of the tools they need."""

CLAUDE_ARTIFACT = {
    "manifest": {"name": "claude", "binary": "claude", "runOptions": ["--yolo"]},
    "caps": {"network": {"allow": ["api.anthropic.com:443", "statsig.anthropic.com:443"]}},
}


@pytest.fixture
async def daemon() -> AsyncIterator[FakeDaemon]:
    async with FakeDaemon() as fake:
        yield fake


@pytest.fixture
async def client(daemon: FakeDaemon) -> fastsandbox.Client:
    return await fastsandbox.connect(daemon.socket_path)


@pytest.fixture
def package(tmp_path: Path) -> fastsandbox.KitPackage:
    return fake_package(tmp_path / "shell")


@pytest.fixture
def claude_package(tmp_path: Path) -> fastsandbox.KitPackage:
    return fake_package(tmp_path / "claude", agent="claude", artifact=CLAUDE_ARTIFACT)


@pytest.fixture
def make_app(daemon: FakeDaemon, package: fastsandbox.KitPackage) -> Callable[..., FastSandbox]:
    """Builds an application on the fake daemon, its tasks on the shell package."""

    def build(**options: Any) -> FastSandbox:
        return FastSandbox("ci", socket=str(daemon.socket_path), kit=package, **options)

    return build


@dataclass(frozen=True)
class FakeSbx:
    """An `sbx` program that plays the CLI for the kit compiler (`tests/support/sbx.py`).

    Attributes:
        path: The program, to give the compiler as its `sbx`.
        log: Where each run is recorded, one JSON line each.
    """

    path: Path
    log: Path

    @property
    def runs(self) -> list[dict[str, Any]]:
        """What each run was given: the base kit, the mixins, the kit arguments, their specs."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


@pytest.fixture
def fake_sbx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeSbx:
    """An `sbx` program the kit compiler runs as it runs the CLI, against the fake daemon."""
    program = tmp_path / "bin" / "sbx"
    program.parent.mkdir()
    # The program reports how it ends on its standard error, whose last lines the compiler puts
    # in a `KitCompileError`: its exit status, 128 and the signal for a process killed by one,
    # and the Python stack of a fatal error (`-X faulthandler`).
    program.write_text(
        "#!/bin/sh\n"
        f"'{sys.executable}' -I -X faulthandler '{SUPPORT / 'sbx.py'}' \"$@\"\n"
        "status=$?\n"
        'if [ "$status" -ne 0 ]; then echo "the fake sbx exited with status $status" >&2; fi\n'
        'exit "$status"\n'
    )
    program.chmod(0o755)
    log = tmp_path / "sbx.jsonl"
    monkeypatch.setenv("FAKE_SBX_LOG", str(log))
    return FakeSbx(program, log)


@pytest.fixture
def fake_environment(
    daemon: FakeDaemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> FakeDaemon:
    """Points code written for the real daemon at the fake one.

    `DOCKER_SANDBOXES_API` names its socket, and the kit cache of the process
    keeps its packages in a directory of the test: `connect()`,
    `client.create(kit="shell")` and `FastSandbox()` need no change and no
    `sbx` CLI, their kits forged against the published kits of the fake.
    Commands echo their last argument.
    """
    monkeypatch.setenv(fastsandbox.SOCKET_ENV, str(daemon.socket_path))
    monkeypatch.setenv("FASTSANDBOX_KIT_CACHE", str(tmp_path / "kits"))
    daemon.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout=f"{cmd[-1]}\n"))
    return daemon


@pytest.fixture
def load_example() -> Callable[[str], ModuleType]:
    """Loads an example of `docs_src/` by its relative path."""

    def load(relative: str) -> ModuleType:
        path = DOCS_SRC / relative
        name = "docs_src." + relative.removesuffix(".py").replace("/", ".")
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    return load
