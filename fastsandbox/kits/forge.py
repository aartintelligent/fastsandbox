"""Kits forged into packages without the `sbx` CLI, through the socket alone.

The base kit is rebuilt from its published image, which the daemon pulls and exports; the mixins
are read from their directories, or written in Python.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from .. import _native
from ..exceptions import HostFileError, KitForgeError
from .kit import Kit
from .mixins import Mixin
from .package import KitPackage

if TYPE_CHECKING:
    from ..client import Client

__all__ = ["KitForge"]


class KitForge:
    """Forges kits into packages without the `sbx` CLI, through the socket alone.

    The base kit is rebuilt from its published image, which the daemon pulls and exports;
    the mixins are read from their directories, whose `spec.yaml` is written in the JSON
    subset of YAML. Kit arguments are checked as the CLI checks them. A forged package is
    tied to the API of the daemon it was forged for.
    """

    def __init__(self, client: Client) -> None:
        """A forge for the daemon of `client`."""
        self._client = client

    async def forge(
        self, kit: Kit | str, output: str | os.PathLike[str] | None = None
    ) -> KitPackage:
        """Forges `kit`: in memory, or into the package directory `output` when given.

        Raises:
            KitForgeError: When the kit is one only the `sbx` CLI resolves (the directory of
                a local base kit, a mixin given by reference), or the kit policy of the
                daemon forbids forging it.
            InvalidKitError: When the forge refuses a descriptor or a kit argument.
            HostFileError: When the base kit is a path to no directory, or a mixin directory
                or its `spec.yaml` cannot be read.
        """
        if isinstance(kit, str):
            kit = Kit(base=kit)
        forge = _native.KitForge(self._client.native)
        native = await forge.forge(
            published(kit.base),
            mixin_args(kit.mixins),
            dict(kit.args),
            os.fspath(output) if output is not None else None,
        )
        return KitPackage(native)


def published(base: str) -> str:
    """The reference of the published base kit `base`, as the CLI names it.

    A bare name is a kit of `docker.io/sbx`, e.g. `shell` or `claude`.

    Raises:
        KitForgeError: When `base` is the directory of a local kit.
        HostFileError: When `base` is a path to no directory.
    """
    if is_path(base):
        if not Path(base).expanduser().is_dir():
            raise HostFileError(f"cannot access {base}: not a directory", path=base)
        raise KitForgeError(
            f"the base kit {base} is the directory of a local kit, which only the sbx CLI "
            'resolves: give the kit cache the CLI, KitCache(sbx="sbx")'
        )
    if "/" in base or ":" in base or "@" in base:
        return base
    return f"docker.io/sbx/{base}:latest"


def is_path(kit: str) -> bool:
    """Whether the kit `kit` is given as a path, rather than by name or reference.

    A path starts with `.`, `/` or `~`, or names a directory with a `/`. A bare name, `shell`
    or `claude`, never is: it names the published kit, whatever the working directory holds.
    """
    if kit.startswith((".", "/", "~")):
        return True
    return "/" in kit and Path(kit).expanduser().is_dir()


def mixin_args(mixins: tuple[str | Mixin, ...]) -> list[str | tuple[str, str]]:
    """`mixins`, as the native forge takes them.

    Directories, and the reference and the descriptor in JSON of those written in Python. A
    path is given to the forge as it is, which reads it, or says it cannot.

    Raises:
        KitForgeError: When a mixin is not a directory, but a reference.
    """
    forged: list[str | tuple[str, str]] = []
    for mixin in mixins:
        if isinstance(mixin, Mixin):
            forged.append((mixin.reference, mixin.descriptor.model_dump_json()))
            continue
        path = Path(mixin).expanduser()
        if not is_path(mixin) and not path.is_dir():
            raise KitForgeError(
                f"the mixin {mixin} is not a directory: a mixin given by reference only the "
                'sbx CLI resolves, give the kit cache the CLI, KitCache(sbx="sbx")'
            )
        forged.append(os.fspath(path))
    return forged
