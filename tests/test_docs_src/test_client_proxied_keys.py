"""`docs_src/client/proxied_keys.py`."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_proxied_keys(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")
    await load_example("client/proxied_keys.py").main()
    out = capsys.readouterr().out
    assert re.fullmatch(
        r"ANTHROPIC_API_KEY is written for api\.anthropic\.com\n"
        r"fastsandbox-[0-9a-f]{8} holds sbx-cs-…, never the key\n",
        out,
    )
    # The creation carries the placeholder; the key goes to the proxy alone, for its host.
    created = fake_environment.requests_to("POST", "/sandbox")[-1].json()
    placeholder = created["environment"]["ANTHROPIC_API_KEY"]
    assert placeholder.startswith("sbx-cs-")
    [pushed] = [
        update.json()
        for update in fake_environment.requests_to("POST", "/sandbox/{name}/credentials")
        if update.json().get("custom_secrets")
    ]
    secret = pushed["custom_secrets"][0]
    assert (secret["sentinel"], secret["targets"], secret["value"]) == (
        placeholder,
        ["api.anthropic.com"],
        "dummy-anthropic-key",
    )
    assert fake_environment.sandboxes == {}
