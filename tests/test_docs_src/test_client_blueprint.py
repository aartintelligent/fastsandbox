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
    pushed = fake_environment.requests_to("POST", "/sandbox/{name}/credentials")[-1].json()
    assert pushed["custom_secrets"][0]["value"] == "dummy-anthropic-key"
