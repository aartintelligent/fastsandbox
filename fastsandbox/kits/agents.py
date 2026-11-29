"""The agents `sbx` knows, each the published kit of its name, and their profiles.

Neither the daemon nor the kit of an agent says which variables the agent reads its API key from,
nor how it runs one prompt and exits: `docker-sandbox-kit` writes that down once, from the
documentation of each agent, for every program that runs agents unattended. The program and the
options its sessions start it with come from its kit (`KitAgent`).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from .. import _native

if TYPE_CHECKING:
    from .package import KitAgent

__all__ = ["Agent", "AgentKey", "Headless"]


class Agent(StrEnum):
    """An agent `sbx` knows, run by the published kit of its name, `docker.io/sbx/<name>:latest`.

    Its value is its name, as `sbx create <name>` takes it: `Agent("claude")` reads it.
    """

    CLAUDE = "claude"
    """Claude Code."""
    CODEX = "codex"
    """Codex."""
    COPILOT = "copilot"
    """GitHub Copilot."""
    CURSOR = "cursor"
    """Cursor."""
    DEVIN = "devin"
    """Devin."""
    DOCKER_AGENT = "docker-agent"
    """Docker Agent."""
    DROID = "droid"
    """Droid."""
    KIRO = "kiro"
    """Kiro."""
    OPENCODE = "opencode"
    """OpenCode."""
    SHELL = "shell"
    """A plain shell: no agent, the base of other kits."""

    @property
    def keys(self) -> tuple[AgentKey, ...]:
        """The API keys the agent takes, by the service of the kits.

        Each goes to the proxy, its value read from the first of its variables the program has.
        Empty for `shell`, and for `kiro`, which `sbx` knows no service for (`forwarded_env`).
        """
        return tuple(
            AgentKey(service, tuple(env)) for service, env in _native.agent_keys(self.value)
        )

    @property
    def forwarded_env(self) -> tuple[str, ...]:
        """The variables the agent reads a key from that `sbx` knows no service for.

        They go into the sandbox as they are, so their values are visible inside it:
        `KIRO_API_KEY` for `kiro`, none for the others.
        """
        return tuple(_native.agent_forwarded_env(self.value))

    def headless(self, kit_agent: KitAgent, prompt: str) -> Headless | None:
        """How the agent runs `prompt` without a terminal, and exits.

        Its program and the options of its sessions come from `kit_agent`, the agent its kit
        declares (`KitPackage.agent`). `None` for `shell`, and for a kit that declares no
        program for an agent whose command starts with the options of its sessions.
        """
        headless = _native.agent_headless(self.value, kit_agent.native, prompt)
        if headless is None:
            return None
        command, output = headless
        return Headless(tuple(command), output)


@dataclass(frozen=True)
class AgentKey:
    """An API key an agent takes.

    Attributes:
        service: The service of the key, as the kits and `sbx secret set` name it, e.g.
            `anthropic`.
        env: The variables the agent reads the key from, in order of preference.
    """

    service: str
    env: tuple[str, ...]


@dataclass(frozen=True)
class Headless:
    """How an agent runs one prompt without a terminal, and exits.

    Attributes:
        command: The command, the prompt included, to run in the sandbox.
        output: What it writes on its standard output: one JSON event per line (`jsonl`), or
            text for a person (`text`).
    """

    command: tuple[str, ...]
    output: Literal["jsonl", "text"]
