"""What a launch of `docker-sandbox-blueprint` did: its report."""

from __future__ import annotations

from enum import StrEnum

from ._base import Model

__all__ = [
    "HttpRuleReport",
    "KeyReport",
    "LeftOutKey",
    "LeftOutReason",
    "NetworkReport",
    "Report",
    "ServerReport",
]


class HttpRuleReport(Model):
    """An HTTP rule of a launch: the hosts, methods and path it allows or refuses.

    Attributes:
        hosts: The hosts of the rule, host patterns.
        methods: Its methods, e.g. `GET`.
        path: Its path pattern, e.g. `/v1/**`.
    """

    hosts: list[str] = []
    methods: list[str] = []
    path: str = "/**"


class NetworkReport(Model):
    """The network rules of a launch.

    Attributes:
        allow: The hosts the spec allows.
        deny: The hosts the spec refuses.
        http_allow: The HTTP requests the spec allows.
        http_deny: The HTTP requests the spec refuses.
        warning: Why the allowances restrict nothing, when the global policy of the daemon
            allows every host, as it does under the Open preset of `sbx`: a refusal is what
            keeps a sandbox from a host.
    """

    allow: list[str] = []
    deny: list[str] = []
    http_allow: list[HttpRuleReport] = []
    http_deny: list[HttpRuleReport] = []
    warning: str | None = None


class KeyReport(Model):
    """Where a key of a launch goes.

    Attributes:
        env: The variable of the sandbox holding its placeholder.
        hosts: The hosts the proxy writes it for.
    """

    env: str
    hosts: list[str] = []


class LeftOutReason(StrEnum):
    """Why a launch left an optional key out."""

    NO_VALUE = "no_value"
    """The key was given no value at launch."""
    UNDECLARED_SERVICE = "undeclared_service"
    """No kit of the sandbox declares the service of the key."""


class LeftOutKey(Model):
    """An optional key a launch left out, never its value.

    Attributes:
        env: The variable of the key.
        service: The service of the key, if it names one.
        reason: Why it was left out.
    """

    env: str
    service: str | None = None
    reason: LeftOutReason | str


class ServerReport(Model):
    """An MCP server a launch registered in the agent.

    Attributes:
        name: The name the agent knows it under.
        kind: Its kind: `host`, `remote` or `stdio`.
        agent: The agent it is registered in.
    """

    name: str
    kind: str
    agent: str


class Report(Model):
    """What a launch did. It never holds the value of a key or of a token.

    Attributes:
        kits: The kits of the sandbox, by reference: its base kit, then its mixins, the
            generated ones included (`/kits/docker-sandbox-network`,
            `/kits/docker-sandbox-mcp-<agent>`).
        network: The network rules of the spec.
        keys: Where each key goes.
        keys_left_out: The optional keys left out, and why.
        mcp: The MCP servers registered in the agent.
        withheld: The services whose credential, declared by a kit, the daemon withholds: the
            proxy injects nothing for them, the subscription of the agent included.
    """

    kits: list[str] = []
    network: NetworkReport = NetworkReport()
    keys: list[KeyReport] = []
    keys_left_out: list[LeftOutKey] = []
    mcp: list[ServerReport] = []
    withheld: list[str] = []
