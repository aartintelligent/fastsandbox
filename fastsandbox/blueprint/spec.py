"""A whole sandbox described as data, built as `docker-sandbox-blueprint` builds it.

A `SandboxSpec` holds everything a sandbox receives but its name and the values of its keys: its
kit (an agent, a published base kit or a compiled package, its arguments, its mixins), its
workspace and mounts, its network rules, the API keys the proxy writes for it, the MCP servers
of its agent, its variables and its resources. Each method is the one of the crate, which holds
the spec: its rules are those of the crate alone, and its JSON form, for a program in another
language, is the one of the crate, an unknown field refused. A spec is plain data until it is
checked (`check()`) or launched (`launch()`).
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any

from .. import _native
from ..models import wire
from ..utils import EVERY_PATH, unique_name
from .keys import Keys
from .lease import Launch

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..client import Client
    from ..kits import Agent, KitCache, KitPackage, McpServer, Mixin
    from ..models import Workspace
    from .keys import KeySpec

__all__ = ["SandboxSpec"]


class SandboxSpec:
    """A whole sandbox described as data: all it receives but its name and the values of its keys.

    Write it with chained methods, from `SandboxSpec.agent()`, `SandboxSpec.base()` or
    `SandboxSpec.package()`; each returns a new spec. One spec serves every sandbox of a job.
    `SandboxSpec()` names no base kit, for a launch on a package the program holds
    (`launch_package`).

    Example:
        >>> spec = (
        ...     SandboxSpec.agent(Agent.CLAUDE)
        ...     .with_workspace("/srv/project")
        ...     .with_network_deny("*.pastebin.com")
        ...     .with_key(KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic"))
        ... )
        >>> async with spec.launch(client, "job-42", Keys.from_env(spec)) as lease:
        ...     await lease.sandbox.exec("git status")
    """

    __slots__ = ("_native",)

    def __init__(self, native: _native.SandboxSpec | None = None) -> None:
        self._native = native if native is not None else _native.SandboxSpec()

    # The base kit.

    @classmethod
    def agent(cls, agent: Agent | str) -> SandboxSpec:
        """A sandbox of the kit of `agent`, resolved as `sbx create <agent>` resolves it.

        Raises:
            InvalidKitError: For an agent `sbx` does not know.
        """
        return cls(_native.SandboxSpec.agent(str(agent)))

    @classmethod
    def base(cls, reference: str) -> SandboxSpec:
        """A sandbox of the published kit `reference`, e.g. `docker.io/sbx/shell:latest`."""
        return cls(_native.SandboxSpec.base(reference))

    @classmethod
    def package(cls, dir: str | os.PathLike[str]) -> SandboxSpec:
        """A sandbox of the kit package of the directory `dir`, compiled by the CLI or saved.

        Without mixins, network rules or MCP servers in the spec, the package is launched as it
        is; with them, they are composed after every kit of the package, its own mixins and
        their images kept. It keeps the arguments it was compiled with, its agent is the one its
        base kit declares, and it must suit the daemon (`KitPackage.suits`).
        """
        return cls(_native.SandboxSpec.package(os.fspath(dir)))

    @classmethod
    def from_json(cls, form: dict[str, Any]) -> SandboxSpec:
        """The spec of its JSON form, the one of the crate; an unknown field is refused.

        Raises:
            InvalidSpecError: For a form that is not one of a spec.
        """
        return cls(_native.SandboxSpec.from_json(form))

    @property
    def native(self) -> _native.SandboxSpec:
        """The handle of the native extension."""
        return self._native

    def to_json(self) -> dict[str, Any]:
        """The JSON form of the spec, as a program in another language writes it."""
        return self._native.to_json()

    # The kit.

    def with_arg(self, name: str, value: str) -> SandboxSpec:
        """Gives the value `value` to the argument `name` of the base kit."""
        return SandboxSpec(self._native.with_arg(name, value))

    def with_mixin(self, mixin: Mixin) -> SandboxSpec:
        """Composes `mixin`, a mixin written in Python."""
        return SandboxSpec(self._native.with_mixin(mixin.to_json()))

    def with_mixin_dir(self, dir: str | os.PathLike[str]) -> SandboxSpec:
        """Composes the mixin of the directory `dir`, read when the spec is checked or launched."""
        return SandboxSpec(self._native.with_mixin_dir(os.fspath(dir)))

    # The workspace and the mounts.

    def with_workspace(self, dir: str) -> SandboxSpec:
        """Bind-mounts the host directory `dir`, by its absolute path, as the workspace."""
        return SandboxSpec(self._native.with_workspace(dir))

    def with_cloned_workspace(self, repository: str) -> SandboxSpec:
        """Runs the agent on a private clone of the Git repository at `repository`."""
        return SandboxSpec(self._native.with_cloned_workspace(repository))

    def with_mount(self, mount: Workspace) -> SandboxSpec:
        """Bind-mounts a further host directory or file.

        The daemon mounts further directories only beside a workspace: a spec with mounts and no
        workspace is refused when it is checked or launched.
        """
        return SandboxSpec(self._native.with_mount(wire(mount)))

    # The network.

    def with_network_allow(self, *hosts: str) -> SandboxSpec:
        """Allows `hosts`, host patterns, from the creation of the sandbox.

        A refusal wins over an allowance, and an allowance adds to the global policy of the
        daemon: where that policy allows every host, under the Open preset of `sbx`, it
        restricts nothing, which the report says.
        """
        return SandboxSpec(self._native.with_network_allow(list(hosts)))

    def with_network_deny(self, *hosts: str) -> SandboxSpec:
        """Refuses `hosts`, host patterns, whatever else allows them, from the creation."""
        return SandboxSpec(self._native.with_network_deny(list(hosts)))

    def with_http_allow(
        self, hosts: Iterable[str], methods: Iterable[str], path: str = EVERY_PATH
    ) -> SandboxSpec:
        """Allows the HTTP requests of `methods` (`GET`, …) to `path` (`/v1/**`) on `hosts`.

        Applied before the start of the sandbox, the rule covers its startup commands, not its
        install commands.
        """
        return SandboxSpec(self._native.with_http_allow(list(hosts), list(methods), path))

    def with_http_deny(
        self, hosts: Iterable[str], methods: Iterable[str], path: str = EVERY_PATH
    ) -> SandboxSpec:
        """Refuses the HTTP requests of `methods` to `path` on `hosts`, whatever else allows them.

        Applied before the start of the sandbox, the rule covers its startup commands, not its
        install commands.
        """
        return SandboxSpec(self._native.with_http_deny(list(hosts), list(methods), path))

    # The keys, the MCP servers, the variables and the resources.

    def with_key(self, key: KeySpec) -> SandboxSpec:
        """Gives the sandbox the API key `key`, whose value comes at launch."""
        return SandboxSpec(self._native.with_key(key.to_json()))

    def with_agent_keys(self) -> SandboxSpec:
        """Gives the sandbox every API key its agent takes, as its profile says (`Agent.keys`).

        An optional key of its service for each variable the agent reads it from, so that
        whichever the program has goes to the proxy and the others are left out;
        `Keys.from_env()` then reads their values. Nothing for a published base kit or a
        package, whose agent is known once its kit is forged: give it to `with_keys_of`.
        """
        return SandboxSpec(self._native.with_agent_keys())

    def with_keys_of(self, agent: Agent | str) -> SandboxSpec:
        """Gives the sandbox every API key `agent` takes, as its profile says (`Agent.keys`).

        As `with_agent_keys`, whatever the base kit of the spec: a published kit or a package
        the program knows to be of that agent. A variable the spec already gives a key keeps
        it. The variables the agent reads in clear (`Agent.forwarded_env`) stay out.

        Raises:
            InvalidKitError: For an agent `sbx` does not know.
        """
        return SandboxSpec(self._native.with_keys_of(str(agent)))

    def with_mcp(self, server: McpServer) -> SandboxSpec:
        """Registers the MCP server `server` in the agent, for claude, copilot or opencode.

        The token of a server of the host is drawn at each launch (`Lease.mcp_token`).
        """
        return SandboxSpec(self._native.with_mcp(server.model_dump()))

    def with_env(self, key: str, value: str) -> SandboxSpec:
        """Sets the variable `key` of the sandbox to `value`, in clear: a secret is a key."""
        return SandboxSpec(self._native.with_env(key, value))

    def with_cpus(self, cpus: int) -> SandboxSpec:
        """Sets the number of virtual CPUs."""
        return SandboxSpec(self._native.with_cpus(cpus))

    def with_memory(self, memory: str) -> SandboxSpec:
        """Sets the memory limit, in the notation of `sbx` (`4g`)."""
        return SandboxSpec(self._native.with_memory(memory))

    def keep_on_failure(self) -> SandboxSpec:
        """Keeps the sandbox when a launch fails after its creation, for a look inside."""
        return SandboxSpec(self._native.keep_on_failure())

    # Checks and launch.

    async def check(self, client: Client) -> None:
        """Checks the spec against the rules of a launch and the kit policy of the daemon.

        Nothing is pulled or written; the mixins of a directory are read.

        Raises:
            InvalidSpecError: For a rule the spec breaks.
            InvalidKitError: When a mixin or an MCP server is not one the forge takes.
            KitForgeError: When the forge refuses the kit.
        """
        await self._native.check(client.native)

    def check_keys(self, keys: Keys) -> None:
        """Checks that `keys` gives a value to every key that is not optional, and to no other.

        Raises:
            InvalidSpecError: For a key without a value that is not optional, or a value for a
                variable no key reads, most likely a misspelt one.
        """
        self._native.check_keys(keys.native)

    def launch(
        self,
        client: Client,
        name: str | None = None,
        keys: Keys | None = None,
        *,
        cache: KitCache | None = None,
    ) -> Launch:
        """Launches the sandbox `name` from the spec, its keys given `keys`.

        The steps, those of the crate: check the spec and the values of its keys; forge its kit,
        taken from `cache` when given (the sandboxes of a job then forge it once); draw a token
        for each MCP server of the host; prepare a `ProxiedKey` for each key; create the
        sandbox; start it, apply its HTTP rules and push its keys; return the lease. A failure
        once the sandbox exists removes it, unless the spec keeps it.

        Args:
            client: The client of the daemon.
            name: The name of the sandbox; a unique one by default.
            keys: The values of the keys of the spec; none by default.
            cache: The kit cache to take the kit from; the kit is forged for this launch alone
                by default.

        Raises:
            InvalidSpecError: For a rule the spec or the keys break.
            LaunchError: When the launch fails once the sandbox exists.
        """
        return Launch(self, client, name or unique_name(), keys or Keys(), cache)

    def launch_package(
        self,
        client: Client,
        name: str | None = None,
        keys: Keys | None = None,
        *,
        package: KitPackage,
    ) -> Launch:
        """Launches the sandbox `name` as `launch` does, its base kit the package `package`.

        A package the program holds, forged once in memory (`KitForge.build`, a `KitCache`
        without a directory) or compiled, with nothing written to a directory of its own. The
        spec names no base kit (`SandboxSpec()`), and the rules of `SandboxSpec.package` apply:
        the package suits the daemon, takes no arguments, and is launched as it is, or under the
        mixins, network rules and MCP servers of the spec, its own kits kept. The JSON form of a
        spec has no such base kit: a package in memory is a value of the program.

        Raises:
            InvalidSpecError: For a rule the spec or the keys break, a base kit of its own among
                them.
            LaunchError: When the launch fails once the sandbox exists.
        """
        return Launch(self, client, name or unique_name(), keys or Keys(), None, package)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SandboxSpec) and self._native == other._native

    def __hash__(self) -> int:
        return hash(json.dumps(self.to_json(), sort_keys=True))

    def __repr__(self) -> str:
        return f"SandboxSpec({json.dumps(self.to_json())})"
