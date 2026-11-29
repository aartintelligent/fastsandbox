"""Kits compiled into packages by the `sbx` CLI, run once behind a capturing proxy."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from .. import _native
from .mixins import Mixin
from .package import KitPackage

if TYPE_CHECKING:
    from ..client import Client

__all__ = ["KitCompiler"]


class KitCompiler:
    """Compiles kits into packages with the `sbx` CLI.

    It runs the CLI once behind a capturing proxy, on a throw-away sandbox.
    """

    def __init__(
        self,
        client: Client,
        *,
        sbx: str | os.PathLike[str] = "sbx",
        work_dir: str | os.PathLike[str] | None = None,
        timeout: float | None = None,
    ) -> None:
        """A compiler for the daemon of `client`.

        Args:
            client: The client of the daemon.
            sbx: The `sbx` program, found on `PATH` by default.
            work_dir: Scratch directory of the compiler; a temporary one,
                removed after each compilation, by default.
            timeout: Deadline of a compilation, in seconds.
        """
        self._client = client
        self._sbx = os.fspath(sbx)
        self._work_dir = Path(work_dir) if work_dir is not None else None
        self._timeout = timeout

    async def compile(
        self,
        base: str,
        output: str | os.PathLike[str],
        *,
        mixins: tuple[str | Mixin, ...] | list[str | Mixin] = (),
        args: dict[str, str] | None = None,
    ) -> KitPackage:
        """Compiles a kit into the package directory `output`.

        `base` is `shell`, an agent, a reference or a kit directory, composed with `mixins` and
        kit `args`. A mixin written in Python is given to the CLI as a directory holding its
        `spec.yaml`, named after it and removed after the compilation: the CLI lists it under
        the path of that directory.

        Raises:
            KitCompileError: When the `sbx` CLI cannot compile the kit.

        """
        work = self._work_dir or Path(tempfile.mkdtemp(prefix="fastsandbox-kc-"))
        written = Path(tempfile.mkdtemp(prefix="fastsandbox-mixins-"))
        try:
            dirs = [
                os.fspath(write_mixin(mixin, written / str(index)))
                if isinstance(mixin, Mixin)
                else mixin
                for index, mixin in enumerate(mixins)
            ]
            compiler = _native.KitCompiler(self._sbx, self._client.native, work, self._timeout)
            native = await compiler.compile(base, output, dirs, dict(args or {}))
            return KitPackage(native)
        finally:
            shutil.rmtree(written, ignore_errors=True)
            if self._work_dir is None:
                shutil.rmtree(work, ignore_errors=True)


def write_mixin(mixin: Mixin, parent: Path) -> Path:
    """Writes the `spec.yaml` of `mixin` into a directory of `parent` named after it."""
    directory = parent / mixin.name
    directory.mkdir(parents=True)
    (directory / "spec.yaml").write_text(mixin.descriptor.to_spec())
    return directory
