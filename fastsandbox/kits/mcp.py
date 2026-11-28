"""The MCP servers of the agent of a sandbox, registered by `Mixin.mcp()`.

`Mixin.mcp()` registers them in the configuration of the agent, inside the sandbox, so that
nothing is registered with the daemon or written on the host. A server is one of three kinds, as
`docker-sandbox-kit` makes them: served by a process of the host, remote, or started by the agent
inside the sandbox; the crate gives it the URL the agent reaches it at and the variable of its
token.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from .. import _native

__all__ = ["McpServer"]


class McpServer(BaseModel):
    """An MCP server for the agent of a sandbox, registered by `Mixin.mcp()`.

    Make one with `McpServer.host()`, `McpServer.remote()` or `McpServer.stdio()`, as the crate
    makes them; `Mixin.mcp()` checks it. `to_json()` is its JSON form, as a sandbox spec holds
    it, and `from_json()` reads one.

    Attributes:
        kind: `host`, a server a process of the host serves; `remote`, a server the agent calls
            over the network; `stdio`, a program the agent starts in the sandbox.
        name: The name the agent knows the server under: letters, digits, `-` and `_`.
        url: The URL of its endpoint, over streamable HTTP; `None` for a stdio server.
        token_env: The variable of the sandbox holding its bearer token, if it takes one.
        port: The port of the loopback of the host it listens on, for a server of the host.
        command: The program of a stdio server and its arguments.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["host", "remote", "stdio"]
    name: str
    url: str | None = None
    token_env: str | None = None
    port: int | None = None
    command: tuple[str, ...] = ()

    @classmethod
    def host(cls, name: str, port: int) -> McpServer:
        """A server a process of the host serves on `port` of its loopback, in any language.

        The sandbox reaches it at `http://host.docker.internal:<port>/mcp`; its proxy forwards
        the requests to the loopback of the host as `localhost:<port>`, so a server guarded
        against DNS rebinding takes them as it takes those of the host. Its bearer token is
        read from the variable `token_env`, `DOCKER_SANDBOX_MCP_<NAME>_TOKEN`, which the
        creation request sets (`env(token)`) and the server checks: the token, not the origin
        of a request, tells the sandbox apart from the other processes of the host. The proxy
        writes no secret into the requests to the host: the sandbox holds that token, which is
        to be random and its own.
        """
        return cls.from_json({"kind": "host", "name": name, "port": port})

    @classmethod
    def remote(cls, name: str, url: str) -> McpServer:
        """A remote server at `url`, called by the agent itself.

        It takes no token until `with_bearer_env()`.
        """
        return cls.from_json({"kind": "remote", "name": name, "url": url})

    @classmethod
    def stdio(cls, name: str, program: str) -> McpServer:
        """A server the agent starts inside the sandbox, as the user `agent`.

        The agent speaks to it over its standard input and output: `program`, a path or a name
        the `PATH` of the sandbox finds, with the arguments of `with_args()`. It inherits the
        environment of the sandbox, whose variables give it its secrets. Installing the program
        is the work of another mixin, or of the image of the kit. It takes no token.
        """
        return cls.from_json({"kind": "stdio", "name": name, "command": [program]})

    @classmethod
    def from_json(cls, form: dict[str, Any]) -> McpServer:
        """The server of its JSON form, e.g. `{"kind": "host", "name": "tools", "port": 47813}`.

        Raises:
            ValueError: When the form is not one of an MCP server.
        """
        return cls.model_validate(_native.mcp_server(form))

    def with_args(self, *args: str) -> McpServer:
        """The stdio server, its program given `args` after those it has.

        A server reached at a URL takes none: `Mixin.mcp()` refuses it.
        """
        return self.model_copy(update={"command": (*self.command, *args)})

    def with_bearer_env(self, env: str) -> McpServer:
        """The server, sent the content of the variable `env` of the sandbox as its bearer token.

        For a key the sandbox must not hold, give the sandbox a `ProxiedKey` read from `env`
        for the host of the server, or a key of its spec (`KeySpec.for_hosts`): the variable
        holds its placeholder, which the proxy replaces with the key. A stdio server takes
        none: `Mixin.mcp()` refuses it.
        """
        return self.model_copy(update={"token_env": env})

    def env(self, token: str) -> dict[str, str]:
        """The variables of a creation request that give the server its bearer token `token`.

        Raises:
            ValueError: When the server takes no token.
        """
        if self.token_env is None:
            raise ValueError(f"the MCP server {self.name} takes no token")
        return {self.token_env: token}

    def to_json(self) -> dict[str, Any]:
        """The JSON form of the server, as a sandbox spec holds it.

        Raises:
            InvalidKitError: For a server no JSON form describes: a stdio server given a token,
                or a server reached at a URL given arguments.
        """
        return _native.mcp_server_form(self.model_dump())
