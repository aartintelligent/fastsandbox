"""Kit packages, made on first use and kept for the next sandboxes."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import TYPE_CHECKING

from .compiler import KitCompiler
from .forge import KitForge
from .kit import Kit
from .package import KitPackage

if TYPE_CHECKING:
    from collections.abc import Hashable

    from ..client import Client

__all__ = ["KitCache", "default_cache_dir"]


class KitCache:
    """Kit packages, made on first use and kept for the next sandboxes.

    By default kits are forged without the `sbx` CLI (`KitForge`) and kept in memory for the
    process: nothing is written on the host, and a later process forges them again, in a few
    seconds once the daemon holds the image of the base kit. Given a directory, the cache keeps
    its packages there, for later processes too. Given the `sbx` CLI, it compiles kits with it
    (`KitCompiler`), which can take a few minutes for an agent kit, into its directory.

    A package is used again while it suits the daemon: one compiled by the CLI for the `sbx`
    version it runs, one forged for the API it speaks. A cache that compiles with the CLI only
    takes the packages the CLI compiled, so that a package forged into its directory is
    compiled again.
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
        self._sbx = sbx
        self._timeout = timeout
        self._locks: dict[Hashable, tuple[asyncio.AbstractEventLoop, asyncio.Lock]] = {}
        self._packages: dict[tuple[str, str], KitPackage] = {}

    @classmethod
    def default(cls) -> KitCache:
        """The kit cache of the process, shared by the clients given none.

        One per value of `$FASTSANDBOX_KIT_CACHE`, so that a change of it takes effect.
        """
        return _SHARED.setdefault(os.environ.get(CACHE_ENV) or None, cls())

    async def package(self, client: Client, kit: Kit | str) -> KitPackage:
        """The package of `kit` for the daemon of `client`, made now unless already kept.

        Raises:
            KitForgeError: When the kit is one only the `sbx` CLI resolves, for a cache
                that forges.
            InvalidKitError: When the forge refuses a descriptor or a kit argument.
            HostFileError: When a path of the kit is no directory the forge can read, for a
                cache that forges.
            KitCompileError: When the `sbx` CLI cannot compile the kit, for a cache that
                compiles.
        """
        if isinstance(kit, str):
            kit = Kit(base=kit)
        key = (str(client.socket_path), kit.cache_key)
        output = self.directory / kit.cache_key if self.directory is not None else None
        compiled = self._sbx is not None
        # One package directory is written by one call at a time, whatever the daemon.
        async with self._lock(output if output is not None else key):
            held = self._packages.get(key)
            if held is not None and suits(held, client, compiled=compiled):
                return held
            if output is not None:
                try:
                    package: KitPackage | None = KitPackage.open(output)
                except Exception:
                    package = None
                if package is not None and suits(package, client, compiled=compiled):
                    self._packages[key] = package
                    return package
                output.parent.mkdir(parents=True, exist_ok=True)
            if self._sbx is not None and output is not None:
                compiler = KitCompiler(client, sbx=self._sbx, timeout=self._timeout)
                made = await compiler.compile(kit.base, output, mixins=kit.mixins, args=kit.args)
            else:
                made = await KitForge(client).forge(kit, output)
            self._packages[key] = made
            return made

    def _lock(self, key: Hashable) -> asyncio.Lock:
        """The lock of `key` in the running event loop.

        An asyncio lock belongs to the loop it first waits in, and a cache outlives the loops
        of `asyncio.run`, the cache of the process above all: each loop gets its own lock.
        """
        loop = asyncio.get_running_loop()
        held = self._locks.get(key)
        if held is None or held[0] is not loop:
            held = (loop, asyncio.Lock())
            self._locks[key] = held
        return held[1]

    def __repr__(self) -> str:
        where = str(self.directory) if self.directory is not None else "memory"
        how = f"sbx={os.fspath(self._sbx)!r}" if self._sbx is not None else "forged"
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


CACHE_ENV = "FASTSANDBOX_KIT_CACHE"
"""Environment variable overriding the directory of the kit cache."""


def suits(package: KitPackage, client: Client, *, compiled: bool = False) -> bool:
    """Whether `package` suits the daemon of `client`.

    A package compiled by the CLI suits the `sbx` version it was compiled with, a forged one
    the API it was forged for, unless `compiled` asks for a package the CLI compiled.
    """
    if package.compiled_with is not None:
        return package.compiled_with == client.health.version
    return not compiled and package.compiled_api == client.health.api_version


_SHARED: dict[str | None, KitCache] = {}
"""The caches `KitCache.default` gives, by value of `$FASTSANDBOX_KIT_CACHE`."""
