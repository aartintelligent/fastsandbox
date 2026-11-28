"""`docs_src/client/kit_mcp.py`."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon


async def test_kit_mcp(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    await load_example("client/kit_mcp.py").main()
    out = capsys.readouterr().out
    assert re.fullmatch(
        r"fastsandbox-[0-9a-f]{8}: project-tools at http://host\.docker\.internal:47813/mcp, "
        r"its token in DOCKER_SANDBOX_MCP_PROJECT_TOOLS_TOKEN\n",
        out,
    )
    # The mixin of the crate is composed on the kit, and the token given at creation.
    created = fake_environment.requests_to("POST", "/sandbox")[-1].json()
    assert "/kits/docker-sandbox-mcp-claude" in created["kits"]
    assert len(created["environment"]["DOCKER_SANDBOX_MCP_PROJECT_TOOLS_TOKEN"]) >= 32
    assert fake_environment.sandboxes == {}
