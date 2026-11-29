"""`docs_src/tasks/launch_report.py`."""

from __future__ import annotations

import logging
from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_launch_report(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = load_example("tasks/launch_report.py").app
    with caplog.at_level(logging.INFO, logger="fastsandbox.task.launch_report"):
        report = await app.run("launch_report")
    # The base kit, by its digest, then the mixin of the host rules the launch generated.
    base, network = report["kits"]
    assert base.startswith("docker.io/sbx/shell@sha256:")
    assert network == "/kits/docker-sandbox-network"
    assert (report["allowed"], report["denied"]) == (["pypi.org"], ["example.org"])
    assert report["withheld"] == []
    [created] = fake_environment.requests_to("POST", "/sandbox")
    assert f"created {created.json()['name']}, identifier " in caplog.text
    assert fake_environment.sandboxes == {}
