"""The composition of a kit: a base kit, the mixins composed on it, and its arguments.

A composition names its kits as `sbx create` does, and `docker-sandbox-kit` reads them as the CLI
reads them, by rules its audit measured on the CLI: the base kit is an agent (`claude`, `shell`),
an image (`ghcr.io/acme/kit:1`, `oci://…`), a directory written as a path (`./kit`, `/…`, `~/…`)
or a Git repository (`git+https://…`); a mixin is a directory, a mixin written in Python, or, for
the CLI alone, an image, a ZIP file or a Git repository.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from .mixins import Mixin

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .. import _native

__all__ = ["Kit"]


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
    def of(cls, kit: Kit | str) -> Kit:
        """`kit` as a composition: itself, or the base kit it names, without mixins."""
        return kit if isinstance(kit, Kit) else cls(base=kit)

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
