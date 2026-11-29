"""Kits forged into packages without the `sbx` CLI, through the socket alone.

The base kit is rebuilt from its published image, which the daemon pulls and exports; the mixins
are read from their directories, or written in Python. `docker-sandbox-kit` forges: this module
hands it a composition (`Kit`).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .. import _native
from .kit import Kit, KitRef, mixin_args
from .package import KitPackage

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..client import Client
    from .mixins import Mixin

__all__ = ["KitForge"]


class KitForge:
    """Forges kits into packages without the `sbx` CLI, through the socket alone.

    The base kit is rebuilt from its published image, which the daemon pulls and exports;
    the mixins are read from their directories, whose `spec.yaml` is written in the JSON
    subset of YAML, or written in Python. Kit arguments are checked as the CLI checks them.
    A forged package suits the daemon it was forged for while the crates keep their version.
    """

    def __init__(self, client: Client) -> None:
        """A forge for the daemon of `client`."""
        self._client = client

    async def forge(
        self, kit: Kit | KitRef | str, output: str | os.PathLike[str] | None = None
    ) -> KitPackage:
        """Forges `kit`: in memory, or into the package directory `output` when given.

        Raises:
            InvalidKitError: When a kit is not named as the CLI names one (a base kit without a
                slash that is not an agent, a mixin that names no directory), a mixin is one
                only the CLI resolves (an image, a ZIP file, a Git repository), or the forge
                refuses a descriptor or a kit argument.
            KitForgeError: When the base kit is one only the `sbx` CLI builds (a directory, a
                Git repository), or the kit policy of the daemon forbids forging it.
            HostFileError: When a mixin directory or its `spec.yaml` cannot be read.
        """
        forge = composition(self._client, Kit.of(kit))
        if output is None:
            return KitPackage(await forge.build())
        return KitPackage(await forge.forge(os.fspath(output)))

    async def check(self, kit: Kit | KitRef | str) -> None:
        """Checks `kit` before forging it, without pulling or writing anything.

        The base kit, the arguments that name it and the kit policy of the daemon are checked;
        the arguments are checked against the descriptor of the base kit only when it is forged,
        as the descriptor comes with its image.

        Raises:
            InvalidKitError: As `forge` does, for what can be told before forging.
            KitForgeError: When the base kit is one only the CLI builds, or the kit policy of
                the daemon refuses the composition.
        """
        await composition(self._client, Kit.of(kit)).check()

    async def forge_over(
        self,
        package: KitPackage,
        mixins: Iterable[str | Mixin] = (),
        output: str | os.PathLike[str] | None = None,
    ) -> KitPackage:
        """Forges `mixins` over every kit of `package`: in memory, or into `output` when given.

        The package keeps its kits, its base kit and its own mixins with their artifacts and
        their images, and `mixins` come after them, given as text (a directory) or written in
        Python. A kit only the CLI resolves (a mixin given by image or Git, a local base kit),
        compiled once (`KitCompiler`, a `KitCache` that compiles), takes mixins forged in code
        all the same. A spec composes its own mixins over a package this way; a spec without
        mixins launches the package as it is, while this method needs at least one mixin.

        Raises:
            InvalidKitError: When a mixin names no directory, is one only the CLI resolves, or
                the forge refuses its descriptor.
            KitForgeError: When `mixins` is empty, or the kit policy of the daemon forbids
                forging it.
            HostFileError: When a mixin directory or its `spec.yaml` cannot be read.
        """
        native = _native.KitForge.over_package(
            self._client.native, package.native, mixin_args(tuple(mixins))
        )
        if output is None:
            return KitPackage(await native.build())
        return KitPackage(await native.forge(os.fspath(output)))

    async def forge_over_base(
        self,
        package: KitPackage,
        mixins: Iterable[str | Mixin] = (),
        output: str | os.PathLike[str] | None = None,
    ) -> KitPackage:
        """Forges `mixins` over the base kit of `package` alone: in memory, or into `output`.

        The base kit is the first kit of the package, as it was forged or compiled, taken
        without pulling its image again; the other kits of the package and their images are
        left out, as `forge_over` would keep them. A package saved or compiled once is composed
        again this way with other mixins.

        Raises:
            InvalidKitError: When a mixin names no directory, is one only the CLI resolves, or
                the forge refuses its descriptor.
            KitForgeError: When `mixins` is empty, or the kit policy of the daemon forbids
                forging it.
            HostFileError: When a mixin directory or its `spec.yaml` cannot be read.
        """
        native = _native.KitForge.over_base_package(
            self._client.native, package.native, mixin_args(tuple(mixins))
        )
        if output is None:
            return KitPackage(await native.build())
        return KitPackage(await native.forge(os.fspath(output)))


def composition(client: Client, kit: Kit) -> _native.KitForge:
    """The forge of the crate for `kit`, for the daemon of `client`.

    Raises:
        InvalidKitError: When a kit is not named as the CLI names one, or a mixin is refused.
        HostFileError: When a mixin directory cannot be read.
    """
    return _native.KitForge(client.native, kit.base, mixin_args(kit.mixins), dict(kit.args))
