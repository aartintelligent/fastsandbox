"""Kit packages, and the agent their base kit describes.

The daemon cannot resolve kit references by itself: a kit package holds what the `sbx` CLI would
send for a kit, and every sandbox of that kit is created from it through the socket alone. A
package is forged without the CLI (`KitForge`), compiled by it (`KitCompiler`), or opened from the
directory it was written into.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import _native
from ..models import Created, CreateRequest, PackageImage, SwapOutcome, wire

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from ..client import Client, Sandbox

__all__ = ["KitAgent", "KitPackage"]


class KitAgent:
    """The agent a kit describes: its program, run options and network needs."""

    def __init__(self, native: _native.KitAgent) -> None:
        self._native = native

    @property
    def native(self) -> _native.KitAgent:
        """The handle of the native extension."""
        return self._native

    @classmethod
    def from_artifact(cls, artifact: Any) -> KitAgent | None:
        """The agent described by a kit artifact, if it describes one."""
        native = _native.KitAgent.from_artifact(artifact)
        return cls(native) if native is not None else None

    @property
    def name(self) -> str:
        """The name of the agent, e.g. `claude`."""
        return self._native.name

    @property
    def display_name(self) -> str | None:
        """The display name of the agent."""
        return self._native.display_name

    @property
    def binary(self) -> str | None:
        """The program of the agent."""
        return self._native.binary

    @property
    def run_options(self) -> list[str]:
        """The options the kit runs the agent with."""
        return self._native.run_options

    @property
    def network(self) -> list[str]:
        """The network entries the kit declares."""
        return self._native.network

    def command(self, *args: str) -> list[str]:
        """The command line that runs the agent with `args`."""
        return self._native.command(list(args))

    def hosts(self) -> list[str]:
        """The hosts the agent needs to reach."""
        return self._native.hosts()

    def __repr__(self) -> str:
        return f"KitAgent(name={self.name!r})"


class KitPackage:
    """A kit package: forged without the `sbx` CLI, compiled by it, or opened from a directory.

    A package forged in memory has no directory, and its images are held in memory.
    """

    def __init__(self, native: _native.KitPackage) -> None:
        self._native = native

    @property
    def native(self) -> _native.KitPackage:
        """The handle of the native extension."""
        return self._native

    @classmethod
    def in_memory(
        cls,
        template: CreateRequest | Mapping[str, Any],
        images: Iterable[PackageImage],
        metadata: Mapping[str, Any] | None = None,
    ) -> KitPackage:
        """A package assembled by hand, held in memory: a creation request and its images.

        `template` is the creation request of every sandbox of the package, whose name
        `{{name}}` stands for the name of each one, as a forger of one's own assembles it
        (`CreateRequest.for_agent`, its kits and their artifacts). `images` hold their archives
        (`PackageImage.in_memory`), loaded under their reference when the daemon does not hold
        them yet. `metadata` is what `kit.json` holds besides, none by default.

        Raises:
            ValueError: When an image holds no archive (one listed by a package rather than
                made with `PackageImage.in_memory`).
            InvalidRequestError: When `template` or `metadata` is not a JSON object.
        """
        archives = []
        for image in images:
            if image.archive is None or image.reference is None:
                raise ValueError(
                    "an image of a package assembled by hand holds its archive and its "
                    "reference: make it with PackageImage.in_memory(reference, archive)"
                )
            archives.append((image.reference, image.archive))
        form = wire(template) if isinstance(template, CreateRequest) else dict(template)
        native = _native.KitPackage.in_memory(
            form, archives, dict(metadata) if metadata is not None else None
        )
        return cls(native)

    @classmethod
    def open(cls, dir: str | os.PathLike[str]) -> KitPackage:
        """Opens the package forged or compiled into `dir`.

        Raises:
            KitPackageError: When `dir` holds no valid package.
        """
        return cls(_native.KitPackage.open(dir))

    @property
    def dir(self) -> Path | None:
        """The directory of the package, `None` for a package held in memory."""
        native = self._native.dir
        return Path(native) if native is not None else None

    @property
    def compiled_with(self) -> str | None:
        """The `sbx` version the package was compiled with, `None` for a forged package."""
        return self._native.compiled_with

    @property
    def compiled_api(self) -> str | None:
        """The daemon API version the package was forged or compiled for."""
        return self._native.compiled_api

    def suits(self, client: Client) -> bool:
        """Whether the package suits the daemon of `client`, which can create sandboxes from it.

        A package compiled by the `sbx` CLI suits the daemon of the `sbx` version it was
        compiled with; a forged one, the daemon of the API it was forged for, forged by this
        version of the crates, which write their packages as they do. A package that records
        neither suits no daemon.
        """
        return self._native.suits(client.native)

    def save(self, dir: str | os.PathLike[str]) -> KitPackage:
        """Writes the package into `dir`, replacing a package already there.

        A package forged in memory is kept that way for later processes, or given to whatever
        takes a package by its directory. Returns the package of `dir`.

        Raises:
            KitPackageError: When the package cannot be written.
        """
        return KitPackage(self._native.save(os.fspath(dir)))

    @property
    def kit_refs(self) -> list[str]:
        """The kit references of the package, base kit first."""
        return self._native.kit_refs

    @property
    def agent(self) -> KitAgent | None:
        """The agent the base kit describes, if any."""
        native = self._native.agent
        return KitAgent(native) if native is not None else None

    @property
    def kit_artifacts(self) -> list[Any]:
        """The kit artifacts, as the daemon receives them."""
        return self._native.kit_artifacts

    @property
    def images(self) -> list[PackageImage]:
        """The image archives of the package, without their bytes (`image_archive`)."""
        return [PackageImage.model_validate(image) for image in self._native.images]

    def image_archive(self, index: int) -> bytes:
        """The archive of the image at `index` of `images`: held in memory, or of its file.

        Raises:
            IndexError: When the package has no image at `index`.
            HostFileError: When the file of the archive cannot be read.
        """
        return self._native.image_archive(index)

    def request(self, name: str) -> CreateRequest:
        """The creation request of a sandbox named `name` from this package."""
        return CreateRequest.model_validate(self._native.request(name))

    async def load_images(self, client: Client) -> int:
        """Loads the images of the package into the daemon; returns how many."""
        return await self._native.load_images(client.native)

    async def create(self, client: Client, name: str) -> Created:
        """Loads the images and creates the sandbox `name` from the package."""
        return Created.model_validate(await self._native.create(client.native, name))

    async def create_with(self, client: Client, request: CreateRequest) -> Created:
        """Loads the images and creates a sandbox from an adjusted request.

        `request` is the one `request(name)` gives, adjusted by the caller: a workspace,
        variables or ports added, for instance.
        """
        return Created.model_validate(await self._native.create_with(client.native, wire(request)))

    async def install_into(self, sandbox: Sandbox) -> int:
        """Installs the kits in place in a running sandbox.

        Returns how many artifacts were installed.
        """
        return await self._native.install_into(sandbox.native)

    async def add_to(self, sandbox: Sandbox) -> SwapOutcome:
        """Adds the kits to a sandbox by swapping its container."""
        return SwapOutcome.model_validate(await self._native.add_to(sandbox.native))

    def __repr__(self) -> str:
        where = str(self.dir) if self.dir is not None else "memory"
        return f"KitPackage(dir={where!r}, kits={self.kit_refs!r})"
