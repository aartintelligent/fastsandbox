"""The network rules of the sandbox of a task.

They are those of a sandbox spec (`SandboxSpec`): host rules, which a mixin of the kit applies
from the creation of the sandbox, its install commands included, and HTTP rules on methods and
paths, applied once it runs. Both are scoped to the sandbox and go with it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..blueprint import SandboxSpec

__all__ = ["HttpRule", "Network"]

EVERY_PATH = "/**"
"""The path pattern of an HTTP rule that covers every path."""


@dataclass(frozen=True)
class HttpRule:
    """An HTTP rule: the requests of `methods` to `path` on `hosts`.

    Attributes:
        hosts: The hosts, host patterns.
        methods: The methods, e.g. `GET`; a rule names at least one.
        path: The path pattern, e.g. `/v1/**`.
    """

    hosts: tuple[str, ...]
    methods: tuple[str, ...]
    path: str = EVERY_PATH


@dataclass(frozen=True)
class Network:
    """The network rules of the sandbox of a task. Combine them with `|`.

    Every host is a host pattern: `api.example.com`, `*.example.com`, `example.com:8443` or a
    CIDR prefix. A URL or a path fails the run with `InvalidSpecError` before anything is
    created; an HTTP rule the daemon refuses, applied once the sandbox runs, fails it with
    `LaunchError` (step `network`). The rules add to the global policy of the daemon, and a
    refusal wins over any allowance. Under the Open preset of `sbx`, the global policy allows
    every host, so that an allowance restricts nothing and only a refusal keeps the sandbox
    from a host.

    Example:
        >>> Network.allow("pypi.org", "files.pythonhosted.org") | Network.deny("example.org")

    Attributes:
        allowed: The hosts allowed.
        denied: The hosts refused.
        http_allowed: The HTTP requests allowed.
        http_denied: The HTTP requests refused.
    """

    allowed: tuple[str, ...] = ()
    denied: tuple[str, ...] = ()
    http_allowed: tuple[HttpRule, ...] = field(default=())
    http_denied: tuple[HttpRule, ...] = field(default=())

    @classmethod
    def allow(cls, *hosts: str) -> Network:
        """Allows connections to `hosts`, from the creation of the sandbox."""
        return cls(allowed=hosts)

    @classmethod
    def deny(cls, *hosts: str) -> Network:
        """Refuses connections to `hosts`, whatever else allows them, from the creation."""
        return cls(denied=hosts)

    @classmethod
    def allow_http(cls, *hosts: str, methods: Iterable[str], path: str = EVERY_PATH) -> Network:
        """Allows the HTTP requests of `methods` to `path` on `hosts`, once the sandbox runs."""
        return cls(http_allowed=(HttpRule(hosts, tuple(methods), path),))

    @classmethod
    def deny_http(cls, *hosts: str, methods: Iterable[str], path: str = EVERY_PATH) -> Network:
        """Refuses the HTTP requests of `methods` to `path` on `hosts`, once the sandbox runs."""
        return cls(http_denied=(HttpRule(hosts, tuple(methods), path),))

    def __or__(self, other: Network) -> Network:
        return Network(
            self.allowed + other.allowed,
            self.denied + other.denied,
            self.http_allowed + other.http_allowed,
            self.http_denied + other.http_denied,
        )

    def __bool__(self) -> bool:
        return bool(self.allowed or self.denied or self.http_allowed or self.http_denied)

    def apply_to(self, spec: SandboxSpec) -> SandboxSpec:
        """`spec`, given the rules."""
        if self.allowed:
            spec = spec.with_network_allow(*self.allowed)
        if self.denied:
            spec = spec.with_network_deny(*self.denied)
        for rule in self.http_allowed:
            spec = spec.with_http_allow(rule.hosts, rule.methods, rule.path)
        for rule in self.http_denied:
            spec = spec.with_http_deny(rule.hosts, rule.methods, rule.path)
        return spec
