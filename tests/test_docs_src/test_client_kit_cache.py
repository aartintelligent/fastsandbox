"""`docs_src/client/kit_cache.py`."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import KitPackage
from fastsandbox.testing import FakeDaemon


async def test_kit_cache(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # The cache of the snippet names its directory; the one in memory takes no variable.
    monkeypatch.delenv("FASTSANDBOX_KIT_CACHE")
    await load_example("client/kit_cache.py").main(tmp_path)
    out = capsys.readouterr().out
    assert re.fullmatch(
        r"kept: True, suits the daemon: True\n"
        r"fastsandbox-[0-9a-f]{8}: docker\.io/sbx/shell@sha256:[0-9a-f]{64}\n",
        out,
    )
    # One directory per composition, and the package saved where the spec found it.
    assert len(list((tmp_path / "kits").iterdir())) == 1
    assert KitPackage.open(tmp_path / "shell").kit_refs[0].startswith("docker.io/sbx/shell@")
    # Forged three times: kept, made again, and in memory.
    assert len(fake_environment.requests_to("POST", "/docker/images/create")) == 3
    assert fake_environment.sandboxes == {}
