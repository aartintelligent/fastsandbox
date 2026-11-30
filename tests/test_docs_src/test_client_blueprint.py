"""`docs_src/client/blueprint.py`."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_blueprint(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    await load_example("client/blueprint.py").main()
    # The commands of the fake echo their last argument.
    assert capsys.readouterr().out == (
        "review-1: --short\n  kits: /kits/docker-sandbox-network\n"
        "review-2: --short\n  kits: /kits/docker-sandbox-network\n"
    )
    # The kit was forged once for the two sandboxes, both removed since.
    assert len(fake_environment.requests_to("POST", "/docker/images/create")) == 1
    assert fake_environment.sandboxes == {}
    # The key was pushed to each sandbox, before its start.
    pushed = [
        update.json()
        for update in fake_environment.requests_to("POST", "/sandbox/{name}/credentials")
        if update.json().get("custom_secrets")
    ]
    assert [push["custom_secrets"][0]["value"] for push in pushed] == ["dummy-anthropic-key"] * 2
