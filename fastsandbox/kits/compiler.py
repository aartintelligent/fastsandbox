"""Kits compiled into packages by the `sbx` CLI, run once behind a capturing proxy.

`docker-sandbox-kit` compiles: it runs `sbx create` against a proxy that captures what the CLI
sends, then writes the package. This module hands it a composition and a scratch directory.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from typing import TYPE_CHECKING

from .. import _native
from .kit import Kit, mixin_args
from .package import KitPackage

if TYPE_CHECKING:
    from collections.abc import Iterator

    from ..client import Client
    from .mixins import Mixin

__all__ = ["KitCompiler"]


class KitCompiler:
    """Compiles kits into packages with the `sbx` CLI.

    It runs the CLI once behind a capturing proxy, on a throw-away sandbox,
    `sbx-kit-compile-<pid>-<n>`, which it removes when the compilation ends or fails; a
    compilation cancelled, or a process killed, can leave it.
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
        self._work_dir = os.fspath(work_dir) if work_dir is not None else None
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

        `base` is the base kit as `sbx create` takes it, composed with `mixins`, in the order
        given, and kit `args`. A mixin given as text goes to the CLI as it is (`--kit`); a mixin
        written in Python is
        written into a directory of the scratch directory, given to the CLI, and removed with
        it: the package lists it under the path of that directory, as the CLI lists a local
        kit.

        Raises:
            KitCompileError: When the `sbx` CLI cannot compile the kit.
            InvalidKitError: When the crate refuses a mixin written in Python.
            SandboxTimeoutError: When the compilation runs over the deadline.
        """
        job = compile_job(Kit(base=base, mixins=tuple(mixins), args=dict(args or {})), output)
        with native_compiler(self._client, self._sbx, self._work_dir, self._timeout) as compiler:
            return KitPackage(await compiler.compile(job))


@contextlib.contextmanager
def native_compiler(
    client: Client, sbx: str, work_dir: str | None, timeout: float | None
) -> Iterator[_native.KitCompiler]:
    """The compiler of the crate that runs `sbx` for the daemon of `client`.

    Its scratch directory is `work_dir`, or a temporary one, removed after it.
    """
    if work_dir is not None:
        yield _native.KitCompiler(sbx, client.native, work_dir, timeout)
        return
    with tempfile.TemporaryDirectory(prefix="fastsandbox-kc-") as work:
        yield _native.KitCompiler(sbx, client.native, work, timeout)


def compile_job(kit: Kit, output: str | os.PathLike[str]) -> _native.CompileJob:
    """The job of the crate that compiles `kit` into the package directory `output`.

    Raises:
        InvalidKitError: When the crate refuses a mixin written in Python.
    """
    return _native.CompileJob(kit.base, os.fspath(output), mixin_args(kit.mixins), dict(kit.args))
