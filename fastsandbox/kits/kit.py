"""The composition of a kit: a base kit, the mixins composed on it, and its arguments."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .mixins import Mixin

__all__ = ["Kit"]


class Kit(BaseModel):
    """A kit to create sandboxes from: a base kit, mixins and kit arguments.

    Attributes:
        base: The base kit: an agent or `shell`, a kit reference, or the
            directory of a local kit, given as a path (`./my-kit`). A bare name
            is always the published kit of that name.
        mixins: Mixin kits composed on top of the base, in order: directories,
            mixins written in Python (`Mixin`), or, for the CLI only, references.
        args: Kit arguments, as `sbx create --kit-arg` takes them: the forge
            gives them to the base kit, and an argument may name its kit, as
            `claude.model` for the base kit `claude`; a mixin declares none.
    """

    model_config = ConfigDict(frozen=True)

    base: str = "shell"
    mixins: tuple[str | Mixin, ...] = ()
    args: dict[str, str] = {}

    @property
    def label(self) -> str:
        """A readable name of the composition, e.g. `shell+mixin@model=x`."""
        label = self.base
        for mixin in self.mixins:
            label += "+" + (mixin.name if isinstance(mixin, Mixin) else Path(mixin).name)
        if self.args:
            label += "@" + ",".join(f"{k}={v}" for k, v in sorted(self.args.items()))
        return label

    @property
    def cache_key(self) -> str:
        """The directory name of the composition in a kit cache."""
        digest = hashlib.sha256(
            json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()[:12]
        # No dot: the package is written beside its directory, under the name of the
        # directory with the extension `.staging` in place of whatever follows its last dot.
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(self.base).name).strip("-") or "kit"
        return f"{slug}-{digest}"
