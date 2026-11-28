"""`docs_src/client/blueprint_json.py`, on the form of `docs_src/client/blueprint_spec.json`."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon

FORM = Path(__file__).parents[2] / "docs_src" / "client" / "blueprint_spec.json"
"""The JSON form the page shows."""


async def test_blueprint_json(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    await load_example("client/blueprint_json.py").main(json.loads(FORM.read_text()))
    assert re.fullmatch(
        r"fastsandbox-[0-9a-f]{8}: keys \['ANTHROPIC_API_KEY'\]\n  servers \['tools'\]\n",
        capsys.readouterr().out,
    )
    created = fake_environment.requests_to("POST", "/sandbox")[-1].json()
    assert created["workspace"] == "/srv/project"
    assert "/kits/docker-sandbox-network" in created["kits"]
    assert "/kits/docker-sandbox-mcp-claude" in created["kits"]
    assert fake_environment.sandboxes == {}
