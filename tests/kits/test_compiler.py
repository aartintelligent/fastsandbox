"""The kit compiler, which runs the `sbx` CLI for the daemon of a client."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import KitCompiler

if TYPE_CHECKING:
    from tests.conftest import FakeSbx


async def test_the_compiler_works_in_the_directory_it_is_given(
    client: fastsandbox.Client, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    # The compiler listens on a Unix socket of its directory, whose path must stay short (104
    # bytes on macOS): a directory of the system temporary one, as the compiler makes its own,
    # rather than one of `tmp_path`.
    with tempfile.TemporaryDirectory(prefix="fs-kc-") as work:
        compiler = KitCompiler(client, sbx=fake_sbx.path, work_dir=work)
        package = await compiler.compile("shell", tmp_path / "out")
        assert package.kit_refs[0].endswith("shell:latest")
        # A directory of its own is the caller's: it stays after the compilation.
        assert await asyncio.to_thread(Path(work).is_dir)
