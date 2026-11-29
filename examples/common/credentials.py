"""Agent keys read from the environment and given to one sandbox through its proxy.

The socket never reads the secrets stored with `sbx secret`: the daemon applies them itself. The
credential a kit declares for its agent (`anthropic` for `claude`, …) gets the value the daemon
holds for its service, a subscription for instance, when the daemon authorizes it; the creation
of the sandbox prints those it withholds. A key found in the environment goes as a `ProxiedKey`
instead: the sandbox is created with a placeholder in the variable the agent reads, and the proxy
of the sandbox writes the key in its place in the requests to the hosts the kit declares for the
service of the key. Nothing is stored, the key never enters the sandbox, and it goes away with
the sandbox.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fastsandbox import ProxiedKey
from fastsandbox.exceptions import InvalidRequestError

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastsandbox import AgentKey, KitPackage

__all__ = ["Found", "describe", "find_in_env", "proxied_keys"]


@dataclass(frozen=True)
class Found:
    """A key found in the environment.

    Attributes:
        service: The service of the key.
        env: The variable it was read from, which keeps its name inside the sandbox.
    """

    service: str
    env: str
    value: str = field(repr=False)


def find_in_env(keys: Iterable[AgentKey]) -> list[Found]:
    """The keys of `keys` found in the environment, from the first variable set of each."""
    found = []
    for key in keys:
        env = next((env for env in key.env if os.environ.get(env)), None)
        if env is not None:
            found.append(Found(key.service, env, os.environ[env]))
    return found


def proxied_keys(package: KitPackage, keys: Iterable[AgentKey]) -> list[ProxiedKey]:
    """The keys of `keys` found in the environment, each for the hosts of its service.

    The hosts are those the kits of `package` inject the key of its service into
    (`ProxiedKey.for_service`). A key whose service no kit declares is left out, with the
    reason: it would have nowhere to go.
    """
    proxied = []
    for found in find_in_env(keys):
        try:
            proxied.append(ProxiedKey.for_service(package, found.service, found.env, found.value))
        except InvalidRequestError as error:
            print(f"{found.env} is left out: {error}", file=sys.stderr)
    return proxied


def describe(keys: Iterable[ProxiedKey]) -> str:
    """A line naming `keys` and their hosts, for the terminal."""
    return "; ".join(f"{key.env} for {', '.join(key.hosts)}" for key in keys)
