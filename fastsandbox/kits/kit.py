"""The composition of a kit: a base kit, the mixins composed on it, and its arguments.

A composition names its kits as `sbx create` does, and `docker-sandbox-kit` reads them as the CLI
reads them, by rules its audit measured on the CLI: the base kit is an agent (`claude`, `shell`),
an image (`ghcr.io/acme/kit:1`, `oci://…`), a directory written as a path (`./kit`, `/…`, `~/…`)
or a Git repository (`git+https://…`); a mixin is a directory, a mixin written in Python, or, for
the CLI alone, an image, a ZIP file or a Git repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from .. import _native
from .agents import Agent
from .mixins import Mixin

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["Kit", "KitRef"]


@dataclass(frozen=True)
class KitRef:
    """A kit, as the `sbx` CLI reads it from its name.

    `KitRef.base(text)` reads a text as `sbx create <text>` reads its base kit, and
    `KitRef.mixin(text)` as `sbx create --kit <text>` reads a mixin, by the rules
    `docker-sandbox-kit` measured on the CLI.

    Example:
        >>> KitRef.base("claude")
        KitRef(kind='agent', value='claude')
        >>> KitRef.base("ghcr.io/acme/kit:1").kind
        'image'

    Attributes:
        kind: `agent`, an agent `sbx` knows, by its published kit; `image`, an image of a
            registry; `local`, a directory or a ZIP file of the host; `git`, a Git repository;
            `other`, a kind a newer crate reads.
        value: What names it: the agent, the image (without an `oci://` prefix), the path (`~`
            expanded) or the repository, as written.
    """

    kind: Literal["agent", "image", "local", "git", "other"]
    value: str

    @classmethod
    def base(cls, text: str) -> KitRef:
        """The kit `sbx create <text>` takes as base kit.

        A Git repository (`git+https://…`, `git+ssh://…`), an image (`oci://…`, or a name with
        a slash, even when a directory of that name exists), a path written as one (`./…`,
        `../…`, `/…`, `~/…`), and otherwise an agent.

        Raises:
            InvalidKitError: For a name without a slash that is not an agent `sbx` knows, as
                the CLI refuses it, and for an empty text.
        """
        kind, value = _native.kit_ref(text)
        return cls(kind, value)

    @classmethod
    def mixin(cls, text: str) -> KitRef:
        """The kit `sbx create --kit <text>` takes as mixin.

        A Git repository, an image written `oci://…`, a path written as one, a path relative to
        the working directory that exists (`tools`, `kits/tools`), and otherwise an image when
        the name holds a slash.

        Raises:
            InvalidKitError: For a name without a slash that names no directory, which the CLI
                takes neither for a path nor for an image, and for an empty text.
        """
        kind, value = _native.kit_ref(text, mixin=True)
        return cls(kind, value)

    @property
    def agent(self) -> Agent | None:
        """The agent the kit is, for an `agent` kit."""
        return Agent(self.value) if self.kind == "agent" else None

    def __str__(self) -> str:
        return self.value


class Kit(BaseModel):
    """A kit to create sandboxes from: a base kit, mixins and kit arguments.

    Attributes:
        base: The base kit, as `sbx create <kit>` takes it: an agent `sbx` knows (`shell`,
            `claude`…), an image (a name with a slash, `ghcr.io/acme/kit:1`, or `oci://…`), a
            directory written as a path (`./my-kit`, `/…`, `~/…`), or a Git repository
            (`git+https://…`). A name without a slash is an agent, whatever the working
            directory holds; only the `sbx` CLI builds a directory or a Git repository.
        mixins: Mixin kits composed on top of the base, in order: directories, mixins written
            in Python (`Mixin`), or, for the CLI alone, images, ZIP files and Git repositories,
            as `sbx create --kit` takes them. A text without a slash names a directory of the
            working directory.
        args: Kit arguments, as `sbx create --kit-arg` takes them: the forge gives them to the
            base kit, and an argument may name its kit, as `claude.model` for the base kit
            `claude`; a mixin declares none.
    """

    model_config = ConfigDict(frozen=True)

    base: str = "shell"
    mixins: tuple[str | Mixin, ...] = ()
    args: dict[str, str] = {}

    @classmethod
    def of(cls, kit: Kit | KitRef | str) -> Kit:
        """`kit` as a composition: itself, or the base kit it names, without mixins."""
        if isinstance(kit, Kit):
            return kit
        return cls(base=str(kit))

    @property
    def label(self) -> str:
        """A readable name of the composition, e.g. `shell+mixin@model=x`."""
        label = self.base
        for mixin in self.mixins:
            label += "+" + (mixin.name if isinstance(mixin, Mixin) else Path(mixin).name)
        if self.args:
            label += "@" + ",".join(f"{k}={v}" for k, v in sorted(self.args.items()))
        return label


def mixin_args(mixins: Iterable[str | Mixin]) -> list[_native.MixinArg]:
    """`mixins` as the extension takes them: their text, or the JSON form of a `Mixin`."""
    return [mixin.to_json() if isinstance(mixin, Mixin) else mixin for mixin in mixins]
