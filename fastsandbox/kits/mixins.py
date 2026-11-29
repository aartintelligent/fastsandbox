"""Mixins written in Python: a descriptor, listed under a reference.

A mixin adds install and startup commands and network rules to a base kit. The crate checks a
`Mixin` when it is made, by the rules of the forge: an `InvalidKitError` is raised where the mixin
is written, not when a sandbox is created from it. `Mixin.mcp()` builds, as the crate does, the
mixin that gives the agent of a sandbox its `McpServer`s.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, model_validator

from .. import _native
from .descriptor import KitDescriptor

if TYPE_CHECKING:
    from .agents import Agent
    from .kit import KitRef
    from .mcp import McpServer

__all__ = ["Mixin"]


class Mixin(BaseModel):
    """A mixin written in Python: a descriptor, listed under a reference.

    The crate checks it when it is made, as the forge checks the mixins it reads from their
    directories: the hosts of its rules, its commands, the fields it names. `Kit.mixins` takes
    it as it takes a directory; the forge sends it to the daemon as it is, and the compiler
    writes it into a directory of its own for the CLI. `save()` writes it into a directory of
    one's choice, as the CLI reads a local kit.

    Attributes:
        reference: A path, as the CLI lists a local kit, whose last part names the mixin,
            e.g. `/kits/acme-tools`. The daemon finds the mixin by its image, so the path
            need not exist.
        descriptor: What the mixin declares.

    Raises:
        InvalidKitError: When the forge would refuse the mixin.
    """

    model_config = ConfigDict(frozen=True)

    reference: str
    descriptor: KitDescriptor

    @model_validator(mode="after")
    def _forgeable(self) -> Mixin:
        """Checks the mixin as the forge checks it."""
        _native.check_mixin(self.to_json())
        return self

    @property
    def name(self) -> str:
        """The name of the mixin, the last part of its reference."""
        return self.reference.rstrip("/").rsplit("/", 1)[-1]

    @classmethod
    def read(cls, directory: str | os.PathLike[str]) -> Mixin:
        """The mixin of `directory`, described by its `spec.yaml` written in JSON.

        It is listed under the canonical path of the directory.

        Raises:
            InvalidKitError: When the forge would refuse its descriptor.
            HostFileError: When the directory or its `spec.yaml` cannot be read.
        """
        return cls.model_validate(_native.read_mixin(os.fspath(directory)))

    @classmethod
    def from_ref(cls, text: str | KitRef) -> Mixin:
        """The mixin `text` names, read as `sbx create --kit` reads it: a directory.

        A path written as one (`./tools`, `/…`, `~/…`), or a name of a directory of the working
        directory (`tools`), is read from its `spec.yaml`; a `KitRef.mixin` of a directory too.

        Raises:
            InvalidKitError: For a text that names no directory, or an image, a ZIP file or a
                Git repository, which only the CLI resolves.
            HostFileError: When the directory or its `spec.yaml` cannot be read.
        """
        return cls.model_validate(_native.mixin_from_ref(str(text)))

    def save(self, directory: str | os.PathLike[str]) -> Mixin:
        """Writes the mixin into `directory`, created if needed, as the CLI reads a local kit.

        Its `spec.yaml` holds the descriptor in JSON behind its `# syntax=` line. Returns the
        mixin of that directory, named after it and listed under its canonical path, as the CLI
        lists the kit in the packages it compiles.

        Raises:
            HostFileError: When the directory or its `spec.yaml` cannot be written.
        """
        return type(self).model_validate(_native.save_mixin(self.to_json(), os.fspath(directory)))

    def to_json(self) -> dict[str, Any]:
        """The mixin as JSON, its reference and its descriptor, the form the crate reads."""
        return {"reference": self.reference, "descriptor": self.descriptor.to_json()}

    @classmethod
    def mcp(cls, agent: Agent | str, *servers: McpServer) -> Mixin:
        """The mixin that registers `servers` in the configuration of the agent `agent`.

        Built by the crate, for `claude`, `copilot` and `opencode`. Its install commands
        register the servers inside the sandbox, as the user `agent`, as the kit of the agent
        registers its MCP gateway (`claude mcp add` for `claude`), and it allows the hosts of
        those reached at a URL. The tokens are not part of it: they are given at creation, in
        the variables `token_env` of the servers (`McpServer.env()`), which the agent reads when
        it connects, so that one package serves sandboxes with tokens of their own. Its
        reference is `/kits/docker-sandbox-mcp-<agent>`.

        Raises:
            InvalidKitError: For an agent without an MCP adapter, no server, two servers of the
                same name, a name or a variable that is not one, a URL that is not an http or
                https one or holds a character a shell command cannot carry, a stdio server
                without a program or given a token, or a server reached at a URL given
                arguments.
        """
        form = _native.mcp_mixin(str(agent), [server.model_dump() for server in servers])
        return cls.model_validate(form)
