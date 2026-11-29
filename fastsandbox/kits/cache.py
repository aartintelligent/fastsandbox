"""Kit packages, made on first use and kept for the next sandboxes.

`docker-sandbox-kit` keeps them: one package per composition, its base kit, its arguments and its
mixins, the text of their descriptors included, reused while it suits the daemon and made again
otherwise. This module chooses where they are kept, and whether they are forged or compiled.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from .. import _native
from .compiler import compile_job, native_compiler
from .forge import composition
from .kit import Kit
from .package import KitPackage

if TYPE_CHECKING:
    from ..client import Client

__all__ = ["KitCache", "default_cache_dir"]

CACHE_ENV = "FASTSANDBOX_KIT_CACHE"
"""Environment variable overriding the directory of the kit cache."""


class KitCache:
    """Kit packages, made on first use and kept for the next sandboxes.

    By default kits are forged without the `sbx` CLI (`KitForge`) and kept in memory for the
    process: nothing is written on the host, and a later process forges them again, in a few
    seconds once the daemon holds the image of the base kit. Given a directory, the cache keeps
    its packages there too, one directory per composition, for later processes. Given the `sbx`
    CLI, it compiles kits with it (`KitCompiler`), which can take a few minutes for an agent
    kit, into its directory.

    A composition is its base kit, its arguments and its mixins, the text of the `spec.yaml` of a
    mixin directory and the descriptor of a mixin written in Python included: a mixin changed is
    made again. A package is used again while it suits the daemon (`KitPackage.suits`): one
    compiled by the CLI for the `sbx` version it runs, one forged by this version of the crates
    for the API it speaks. The packages the CLI compiles are kept apart from those forged. Each
    composition is made by one caller at a time, whatever their event loops.

    Attributes:
        directory: The directory the packages are kept in, `None` for a cache that keeps them
            in the memory of the process alone.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str] | None = None,
        *,
        sbx: str | os.PathLike[str] | None = None,
        timeout: float | None = None,
    ) -> None:
        """A cache in memory, or in `directory`, compiling with the `sbx` program `sbx` if given.

        Args:
            directory: Where packages are kept; `$FASTSANDBOX_KIT_CACHE` when not given, else
                the memory of the process, or `default_cache_dir()` for a cache that
                compiles with the CLI.
            sbx: The `sbx` program to compile kits with, e.g. `"sbx"`; kits are forged
                without the CLI when not given.
            timeout: Deadline of a compilation by the CLI, in seconds.
        """
        if directory is None:
            directory = os.environ.get(CACHE_ENV) or None
        if directory is None and sbx is not None:
            directory = default_cache_dir()
        self.directory = Path(directory) if directory is not None else None
        self._sbx = os.fspath(sbx) if sbx is not None else None
        self._timeout = timeout
        self._native = _native.KitCache(self.directory)

    @property
    def compiles(self) -> bool:
        """Whether the cache compiles its kits with the `sbx` CLI, rather than forging them."""
        return self._sbx is not None

    @property
    def native(self) -> _native.KitCache:
        """The handle of the native extension."""
        return self._native

    @classmethod
    def default(cls) -> KitCache:
        """The kit cache of the process, shared by the clients given none.

        One per value of `$FASTSANDBOX_KIT_CACHE`, so that a change of it takes effect.
        """
        return _SHARED.setdefault(os.environ.get(CACHE_ENV) or None, cls())

    async def package(self, client: Client, kit: Kit | str) -> KitPackage:
        """The package of `kit` for the daemon of `client`, made now unless one kept suits it.

        Raises:
            InvalidKitError: When a kit is not named as the CLI names one, or the forge refuses
                a mixin, a descriptor or a kit argument.
            KitForgeError: When the kit is one only the `sbx` CLI builds, for a cache that
                forges.
            HostFileError: When a mixin directory cannot be read, for a cache that forges.
            KitCompileError: When the `sbx` CLI cannot compile the kit, for a cache that
                compiles.
        """
        return await self._take(client, Kit.of(kit), again=False)

    async def refresh(self, client: Client, kit: Kit | str) -> KitPackage:
        """The package of `kit`, made again in place of the one kept.

        For a base kit of a registry or a Git repository that moved since it was made, which the
        cache does not see by itself.

        Raises:
            InvalidKitError: As `package` does.
            KitForgeError: As `package` does.
            HostFileError: As `package` does.
            KitCompileError: As `package` does.
        """
        return await self._take(client, Kit.of(kit), again=True)

    async def _take(self, client: Client, kit: Kit, *, again: bool) -> KitPackage:
        """The package of `kit`, reused unless `again`, else made, then kept."""
        if self._sbx is None:
            forge = composition(client, kit)
            made = self._native.refresh(forge) if again else self._native.package(forge)
            return KitPackage(await made)
        # A cache that compiles has a directory, where the crate writes the package of the
        # composition in place of the output of the job.
        job = compile_job(kit, self.directory or default_cache_dir())
        with native_compiler(client, self._sbx, None, self._timeout) as compiler:
            if again:
                return KitPackage(await self._native.recompile(compiler, job))
            return KitPackage(await self._native.compiled(compiler, job))

    def __repr__(self) -> str:
        where = str(self.directory) if self.directory is not None else "memory"
        how = f"sbx={self._sbx!r}" if self._sbx is not None else "forged"
        return f"KitCache({where!r}, {how})"


def default_cache_dir() -> Path:
    """The default directory of the kit cache.

    `$FASTSANDBOX_KIT_CACHE`, else `$XDG_CACHE_HOME/fastsandbox/kits`, else
    `~/.cache/fastsandbox/kits`.
    """
    if override := os.environ.get(CACHE_ENV):
        return Path(override)
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "fastsandbox" / "kits"


_SHARED: dict[str | None, KitCache] = {}
"""The caches `KitCache.default` gives, by value of `$FASTSANDBOX_KIT_CACHE`."""
