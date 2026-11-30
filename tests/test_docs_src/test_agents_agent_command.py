"""`docs_src/agents/agent_command.py`."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_agent_command(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    app = load_example("agents/agent_command.py").app
    command = await app.run("show_command", prompt="Explain this project")
    # The program and the run options come from the kit, forged from the published kit of the fake.
    assert command == [
        "claude",
        "--dangerously-skip-permissions",
        "-p",
        "Explain this project",
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    # The key goes to the proxy, for the hosts the kit declares for its service.
    [pushed] = [
        update.json()
        for update in fake_environment.requests_to("POST", "/sandbox/{name}/credentials")
        if update.json().get("custom_secrets")
    ]
    [secret] = pushed["custom_secrets"]
    assert (secret["targets"], secret["value"]) == (["api.anthropic.com"], "dummy-anthropic-key")
    create = fake_environment.requests_to("POST", "/sandbox")[0].json()
    assert "/kits/docker-sandbox-network" in create["kits"]
    assert fake_environment.sandboxes == {}
